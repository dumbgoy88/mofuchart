"""Synthetic audio, lyric alignment and vocal-grid regression tests."""

from dataclasses import replace
import sys
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.signal import fftconvolve

from mofuchart.analysis import transcript
from mofuchart.analysis.models import Section, Syllable, VocalWord
from mofuchart.analysis.syllables import acoustic_syllables, measure, syllables_from_words
from mofuchart.analysis.vocals import for_note_source
from mofuchart.audio import SAMPLE_RATE
from mofuchart.cli import build_parser
from mofuchart.evaluate import onset_metrics
from mofuchart.generate import generate_charts
from mofuchart.listen import lyric_view
from mofuchart.profiles import PROFILES

from test_motifs_and_grids import synthetic


def vowel_signal(attacks, *, legato):
    time = np.arange(SAMPLE_RATE * 2) / SAMPLE_RATE
    pitch = np.full_like(time, 260.)
    amplitude = np.zeros_like(time)
    for i, start in enumerate(attacks):
        end = attacks[i + 1] if i + 1 < len(attacks) else 1.54
        active = (time >= start) & (time < end)
        elapsed = time[active] - start
        if legato:
            amplitude[active] = .25 + .75 * np.minimum(1, elapsed / .032)
        else:
            amplitude[active] = np.clip(np.minimum(elapsed / .016, (end - .09 - time[active]) / .025), 0, 1)
        direction = 1 if i % 2 else -1
        pitch[active] += direction * 110 * np.clip(elapsed / max(.08, end - start), 0, 1)
    phase = np.cumsum(2 * np.pi * pitch / SAMPLE_RATE)
    signal = .2 * amplitude * (np.sin(phase) + .42 * np.sin(2 * phase) + .22 * np.sin(3 * phase))
    decay = np.exp(-np.arange(round(.10 * SAMPLE_RATE)) / (.027 * SAMPLE_RATE))
    signal += .45 * fftconvolve(signal, decay / decay.sum(), mode="full")[:len(signal)]
    tracked = np.where(amplitude[::128] > .12, pitch[::128], np.nan)
    return measure(signal, SAMPLE_RATE, tracked, 128 / SAMPLE_RATE)


@pytest.mark.parametrize("legato", [False, True])
def test_expected_and_acoustic_nuclei_on_gap_and_legato_vowels(legato):
    attacks = [.22, .51, .82, 1.16]
    novelty = vowel_signal(attacks, legato=legato)
    words = [VocalWord("banana", .25, 1.08, 0), VocalWord("glide", 1.20, 1.57, 0)]
    reading = [[("ba", False), ("na", True), ("na", False)], [("glide", True)]]
    known = syllables_from_words(novelty, words, reading)
    assert len(known) == len(attacks)
    assert [part.time for part in known] == pytest.approx(attacks, abs=.052)
    assert [part.word_start for part in known] == [True, False, False, True]
    assert all(0 <= part.confidence <= 1 for part in known)
    assert [part.time for part in acoustic_syllables(novelty)] == pytest.approx(attacks, abs=.057)


def test_melisma_is_one_long_syllable():
    novelty = vowel_signal([.24], legato=True)
    parts = syllables_from_words(novelty, [VocalWord("glide", .25, 1.50, 0)], [[("glide", True)]])
    assert len(parts) == 1 and parts[0].sustain > 1.
    assert len(acoustic_syllables(novelty)) == 1


def test_acoustic_peaks_correct_compressed_and_stretched_whisper_spans():
    attacks = [.22, .51, .82, 1.16]
    novelty = vowel_signal(attacks, legato=False)
    words = [VocalWord("bay", .22, .39, 0), VocalWord("by", .65, .67, 0),
             VocalWord("bee", .82, .98, 0), VocalWord("bow", .93, 1.57, 0)]
    detected = syllables_from_words(novelty, words, [[(word.text, True)] for word in words])
    assert [part.time for part in detected] == pytest.approx(attacks, abs=.05)


def test_supplied_lyrics_repair_short_word_spans():
    words = [VocalWord(word, i * .23, (i + 1) * .23, 0)
             for i, word in enumerate(("hold", "the", "wrong", "light", "now"))]
    aligned = transcript.lyric_alignment(words, "[Verse]\nHold the warm light now", "en")
    assert [word.text for word in aligned] == ["Hold", "the", "warm", "light", "now"]
    assert aligned[2].start == pytest.approx(words[2].start)
    assert aligned[-1].end == words[-1].end
    options = build_parser().parse_args(["batch", ".", "--note-source", "vocals", "--lyrics", "local.txt",
                                         "--vocal-language", "ja", "--vocal-model", "small"])
    assert options.lyrics.name == "local.txt" and options.vocal_language == "ja"


def test_english_pronunciation_and_japanese_mora():
    assert len(transcript.word_reading("couple", "en")) == 2
    assert [k for k, _ in transcript.word_reading("きゃっぷ", "ja")] == ["きゃ", "っ", "ぷ"]
    pytest.importorskip("pykakasi")
    assert [k for k, _ in transcript.word_reading("無重力", "ja")] == ["む", "じゅ", "う", "りょ", "く"]
    pieces = [VocalWord(character, i * .1, (i + 1) * .1, 0) for i, character in enumerate("無重力")]
    assert transcript.japanese_words(pieces)[0].text == "無重力"


def test_whisper_receives_pcm_instead_of_a_media_path(monkeypatch):
    class FakeWhisper:
        def __init__(self, model, **kwargs):
            assert model == "small" and kwargs["device"] == "cpu" and kwargs["compute_type"] == "int8"

        def transcribe(self, samples, **kwargs):
            assert samples.shape == (16000,) and samples.dtype == np.float32
            assert kwargs["word_timestamps"] and kwargs["language"] == "en"
            assert kwargs["initial_prompt"] == "Hello"
            word = SimpleNamespace(word=" Hello", start=.1, end=.45, probability=.8)
            return [SimpleNamespace(words=[word])], SimpleNamespace(language="en")

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=FakeWhisper))
    language, words = transcript.transcribe(np.ones(SAMPLE_RATE), "small", "en", "[Verse]\nHello")
    assert language == "en" and words == [VocalWord("Hello", .1, .45, 0, .8)]


def test_cache_separates_language_and_lyrics(monkeypatch, tmp_path):
    novelty = vowel_signal([.22, .51], legato=False)
    base = synthetic(2., [], [Section(0., 2., "verse", 0, .5)])
    base = replace(base, vocal_stem_activity=[1])
    monkeypatch.setattr(transcript, "cache_directory", lambda: tmp_path)
    monkeypatch.setattr(transcript, "resolve_model", lambda model: model or "test-model")
    monkeypatch.setattr(transcript, "measure", lambda *args: novelty)
    calls = []

    def stub(samples, model, lang, lyrics):
        calls.append((model, lang, lyrics))
        return lang or "en", [VocalWord("blue", .22, .41, 0), VocalWord("moon", .51, .75, 0)]

    monkeypatch.setattr(transcript, "transcribe", stub)
    for language, lyrics in [(None, ""), (None, ""), ("en", ""), ("en", "blue moon")]:
        result = transcript.add_syllables(base, lambda: np.array([]), True, lyrics, None, language)
        assert result.syllables
    assert len(calls) == 3
    monkeypatch.setattr(transcript, "resolve_model", lambda model: None)
    result = transcript.add_syllables(base, lambda: np.array([]), True, "", None, None)
    assert result.vocal_timing == "acoustic"
    assert len(result.syllables) == 2 and len(calls) == 3


def test_charts_use_only_syllable_quantization_and_keep_hard_on_eighths():
    attacks = [1.22, 1.625, 2.02, 2.65, 3.103, 3.60, 4.095, 4.65, 5.11, 5.64, 6.095]
    analysis = synthetic(8., [t for t in np.arange(.5, 7.5, .125)], [Section(0., 8., "verse", 0, .5)])
    analysis = replace(analysis, vocal_stem_activity=[1] * len(analysis.intensity),
                       vocal_words=[VocalWord("blue", 1.22, 1.42, 0)],
                       syllables=[Syllable(t, .9, 0, "blue", word_start=True) for t in attacks])
    charts = generate_charts(analysis, ["hard", "extreme"], replace(PROFILES["technical"], note_source="vocals"), 0)
    hard, extreme = charts["hard"], charts["extreme"]
    assert hard and extreme
    assert all(event.subdivision in (0, .5) for event in hard)
    assert {event.time for event in hard} <= {event.time for event in extreme}
    for events in charts.values():
        picked = {event.syllable_index for event in events}
        assert len(picked) == len(events) and None not in picked
        metrics = onset_metrics(events, for_note_source(analysis, "vocals"))
        assert metrics["note_on_syllable_precision"] == 1
        assert metrics["word_start_recall"] == metrics["syllable_recall"]
    assert "blue [" in "\n".join(lyric_view(extreme, analysis))
