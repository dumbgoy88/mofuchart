import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from mofuchart.analysis import analyze, cache_entries
from mofuchart.cli import main
from mofuchart.difficulty import DIFFICULTIES
from mofuchart.generate import generate_chart
from mofuchart.install import install, uninstall
from mofuchart.profiles import PROFILES
from mofuchart.steam import libraries, parse_vdf
from mofuchart.validate import validate

SAMPLE_RATE = 22050


def write_clicks(path: Path, beats, duration, *, melody=False, silence=None):
    time = np.arange(round(duration * SAMPLE_RATE)) / SAMPLE_RATE
    samples = np.zeros(len(time))
    for i, beat in enumerate(beats):
        for offset, strength in ((0, 1.0 if i % 4 == 0 else 0.72), (0.25, 0.39)) if melody else ((0, 1),):
            index = round((beat + offset) * SAMPLE_RATE)
            click = time[:220]
            if index + len(click) <= len(time):
                samples[index:index + len(click)] += strength * 0.6 * np.cos(2 * np.pi * 1200 * click) * np.exp(-430 * click)
    if melody:
        pitch = np.where((time % 2) < 1, 330, 440)
        phase = np.cumsum(pitch) / SAMPLE_RATE
        envelope = np.minimum(1, (time % .5) / .020)
        samples += .17 * envelope * np.sin(2 * np.pi * phase)
    if silence:
        samples[(time >= silence[0]) & (time < silence[1])] = 0
    sf.write(path, samples, SAMPLE_RATE)


@pytest.fixture(scope="module")
def music(tmp_path_factory):
    root = tmp_path_factory.mktemp("music")
    audio = root / "合成メロディー.wav"
    beats = np.arange(.12, 16, .5)
    write_clicks(audio, beats, 16, melody=True, silence=(6, 8))
    return audio, analyze(audio, cached=False)


@pytest.fixture(scope="module")
def song(music, tmp_path_factory):
    root = tmp_path_factory.mktemp("song")
    assert main(["generate", str(music[0]), "--out", str(root), "--title", "テスト", "--composer", "合成",
                 "--bpm", "120", "--offset", "120", "--separation", "hpss"]) == 0
    return next(root.iterdir())


@pytest.mark.parametrize(("bpm", "offset"), [(96, 0.18), (120, 0.13), (126, 0.12), (126.5, 0.16), (156, 0.29)])
def test_click_track(tmp_path, bpm, offset):
    path = tmp_path / "clicks.wav"
    expected = np.arange(offset, 10, 60 / bpm)
    write_clicks(path, expected, 10)
    timing = analyze(path, cached=False).timing
    assert timing.bpm == bpm
    assert len(timing.segments) == 1
    assert max(min(abs(np.asarray(timing.beats) - beat)) for beat in expected) <= .020


def test_tempo_change(tmp_path):
    path = tmp_path / "tempo.wav"
    part_a = np.arange(.1, 12, .5)
    part_b = np.arange(12.1, 24, .4)
    write_clicks(path, np.r_[part_a, part_b], 24)
    timing = analyze(path, cached=False).timing
    assert [segment.bpm for segment in timing.segments] == [120., 150.]
    assert timing.segments[1].start == pytest.approx(part_b[0], abs=.02)
    assert max(min(abs(np.asarray(timing.beats) - beat)) for beat in np.r_[part_a, part_b]) <= .020


def test_steady_tempo_checks_an_alternative_to_the_autocorrelation_peak():
    from scipy.ndimage import gaussian_filter1d

    from mofuchart.analysis.timing import estimate_timing

    duration, step, offset = 48, .005, .13
    beats = np.arange(offset, duration, 60 / 188)
    def clicks(times):
        signal = np.zeros(round(duration / step))
        signal[np.rint(times / step).astype(int)] = 1.
        return gaussian_filter1d(signal, 1.5)

    # The onset envelope has a competing rhythm every three eighths.
    pulse = 1.4 * clicks(np.arange(.17, duration, 90 / 188)) + clicks(beats)
    accents = clicks(beats[::4])
    timing = estimate_timing(pulse, accents, beats, step, duration, np.ones(len(beats)))
    assert timing.bpm == 188.
    assert timing.meter == 4
    measured = np.asarray(timing.downbeats)
    assert max(min(abs(measured - beat)) for beat in beats[::4]) <= step


def test_weighted_stem_attacks_recover_a_dotted_quarter_pulse():
    from mofuchart.analysis.timing import estimate_timing, tracked_bpm

    step, duration, phase = .005, 48., .13
    period = 60 / 188.
    beats = np.arange(phase, duration, period)
    dotted = np.arange(phase, duration, 1.5 * period)
    pulse = np.zeros(round(duration / step))
    pulse[np.rint(dotted / step).astype(int)] = 1.
    accents = np.zeros_like(pulse)
    accents[np.rint(beats[::4] / step).astype(int)] = 1.
    stems = {"drums": np.c_[dotted, np.ones(len(dotted))],
             "bass": np.c_[beats, np.ones(len(beats))]}
    assert tracked_bpm(pulse, step) == pytest.approx(188 * 2 / 3, abs=.5)
    timing = estimate_timing(pulse, accents, dotted, step, duration, np.ones(len(dotted)), stem_onsets=stems)
    assert timing.bpm == 188.
    assert len(timing.segments) == 1
    assert max(min(abs(np.asarray(timing.downbeats) - b)) for b in beats[::4]) <= .005


def test_noisy_fractional_tempo_stays_single_segment_without_drift():
    from mofuchart.analysis.timing import estimate_timing

    step, duration, phase = .005, 92., .12
    expected = 126.13
    beats = np.arange(phase, duration, 60 / expected)
    pulse = np.zeros(round(duration / step))
    pulse[np.rint(beats / step).astype(int)] = np.tile([1., .5, .5, .5], len(beats))[:len(beats)]
    rng = np.random.default_rng(2)
    noise = rng.uniform(29., 56., 100)
    transients = np.r_[beats + rng.normal(0., .004, len(beats)), noise]
    weights = np.r_[np.ones(len(beats)), np.full(len(noise), .35)]
    order = np.argsort(transients)
    timing = estimate_timing(pulse, pulse, transients[order], step, duration, weights[order])
    assert len(timing.segments) == 1
    assert timing.bpm == pytest.approx(expected, abs=.012)
    assert max(min(abs(np.asarray(timing.beats) - b)) for b in beats) <= .008


def test_section_recurrence_distinguishes_arrangements_with_shared_chords():
    import librosa

    from mofuchart.analysis.features import HOP, STEP
    from mofuchart.analysis.models import TempoSegment, TimingMap
    from mofuchart.analysis.structure import section_structure

    duration = 80
    time = np.arange(duration * SAMPLE_RATE) / SAMPLE_RATE
    section = (time // 16).astype(int)
    beat = (time // .5).astype(int) % 8
    refrain = np.array([220, 220, 262, 262, 330, 330, 262, 262])
    verse = np.array([277, 330, 370, 415, 277, 330, 370, 415])
    frequency = np.where(np.isin(section, [0, 1, 3]), refrain[beat], verse[beat])
    phase = np.cumsum(frequency) * (2 * np.pi / SAMPLE_RATE)
    overtones = np.cos(4 * phase) + np.cos(7 * phase) + np.cos(10 * phase)
    signal = .25 * np.cos(phase) + np.where(section == 0, .12, .015) * overtones
    harmonic = abs(librosa.stft(signal, n_fft=1024, hop_length=HOP))
    sung = np.isin(np.arange(harmonic.shape[1]) * STEP // 16, [1, 3])
    beats = np.arange(0, duration + .5, .5).tolist()
    timing = TimingMap(120., beats, beats[::4], [TempoSegment(0., 120.)], 4, 1.)
    sections = section_structure(harmonic, np.where(sung, .8, .5), .6 * sung, timing, duration, HOP)
    chorus = [s for s in sections if s.label == "chorus"]
    assert [s.start for s in chorus] == [16., 48.]
    assert chorus[0].cluster == chorus[1].cluster != sections[0].cluster


def test_melody_silence_and_syncopation(music):
    _, analysis = music
    assert analysis.pitch[analysis.frame(.4)] == pytest.approx(330, abs=10)
    assert analysis.pitch[analysis.frame(1.4)] == pytest.approx(440, abs=12)
    assert analysis.is_silent(7)
    easy = generate_chart(analysis, "easy", PROFILES["balanced"], 0)
    normal = generate_chart(analysis, "normal", PROFILES["balanced"], 0)
    assert easy and normal
    assert all(event.subdivision == 0 for event in easy)
    assert any(event.subdivision == .5 for event in normal)
    assert not any(6.05 <= event.time / 1000 <= 7.95 for event in normal)


def test_difficulty_order_and_seed(music):
    _, analysis = music
    profile = PROFILES["balanced"]
    charts = [generate_chart(analysis, name, profile, 42) for name in DIFFICULTIES]
    counts = [sum(len(event.buttons) for event in chart) for chart in charts]
    assert counts == sorted(counts) and counts[0] < counts[-1]
    assert charts[1] == generate_chart(analysis, "normal", profile, 42)
    other = generate_chart(analysis, "normal", profile, 43)
    assert charts[1] != other
    assert charts[0] == generate_chart(analysis, "easy", profile, 42)


def test_cache_and_manual_overrides(music, tmp_path, monkeypatch):
    audio, analysis = music
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    import mofuchart.analysis as module

    calls = []

    def extract(path, digest, backend):
        calls.append(path)
        assert digest == analysis.audio_hash
        return analysis

    monkeypatch.setattr(module, "extract", extract)
    first = analyze(audio)
    same_contents = tmp_path / "異なる名前.wav"
    same_contents.write_bytes(audio.read_bytes())
    second = analyze(same_contents, bpm=141, offset_ms=-125)
    assert calls == [audio]
    assert len(cache_entries()) == 1
    assert first.timing.bpm != second.timing.bpm == 141
    assert second.timing.segments[0].start == -.125
    assert main(["cache", "clear"]) == 0
    assert not cache_entries()


def test_demucs_falls_back_to_hpss(music, monkeypatch, capsys):
    import mofuchart.analysis as module

    def fail_separation(path, sample_count):
        raise RuntimeError("test separation failure")

    monkeypatch.setattr(module, "available", lambda: True)
    monkeypatch.setattr(module, "separate", fail_separation)
    result = analyze(music[0], separation="demucs", cached=False)
    assert result.separation == "HPSS" and result.onsets and result.stem_onsets == {}
    assert "test separation failure" in capsys.readouterr().err


def test_round_trip(song):
    assert main(["validate", str(song / "song.json")]) == 0
    info = json.loads((song / "song.json").read_text())
    assert info["title"] == "テスト"
    assert info["composers"] == ["合成"]
    assert info["type"] == "Song" and info["audio"] == "audio.ogg"
    assert info["timing_changes"][0] == {
        "time": 120, "bpm": 120, "time_signature": {"numerator": 4, "denominator": 4}, "type": "TimingChange",
    }
    assert list(info["charts"]) == list(DIFFICULTIES)
    for chart in info["charts"].values():
        file = song / chart["file"]
        assert chart["hash"] == hashlib.sha1(file.read_bytes()).hexdigest()
        data = json.loads(file.read_text())
        assert data["format_version"] == 2
        assert data["editor_settings"]["type"] == "PerSongEditorSettings"
        assert len(data["layers"]) == 10
    report = json.loads((song / "quality.json").read_text())
    assert report["validation"]["valid"]
    assert (song / "quality.md").exists()


def test_injected_errors(song, tmp_path):
    import shutil

    folder = tmp_path / "broken"
    shutil.copytree(song, folder)
    path = folder / "easy.json"
    chart = json.loads(path.read_text())
    layer = next(layer for layer in chart["layers"] if layer["timing_points"])
    notes = layer["timing_points"]
    note = notes[0]
    original = dict(note)
    note["position"] = "Vector2(2000, -20)"
    note["type"] = "SustainNote"
    note["end_time"] = -5
    notes[1:1] = [original, {**original, "time": -1}, {**original, "time": 999999}]
    path.write_text(json.dumps(chart))
    result = validate(folder)
    assert not result.valid
    for error in ["out-of-bounds", "invalid hold", "duplicate input", "invalid timestamp"]:
        assert any(error in message for message in result.errors)


def test_install_and_uninstall_preserve_other_content(song, tmp_path):
    target = install(song, tmp_path)
    assert target == tmp_path / "editor_songs" / song.name
    assert validate(target).valid
    with pytest.raises(FileExistsError):
        install(song, tmp_path)
    (target / "author-notes.txt").write_text("keep this")
    assert install(song, tmp_path, force=True) == target
    (target / "easy.json").write_text("editor changes")
    assert uninstall(song.name, tmp_path) == ["easy.json"]
    assert (target / "author-notes.txt").is_file()
    assert (target / "easy.json").read_text() == "editor changes"
    assert not (target / "audio.ogg").exists()
    with pytest.raises(ValueError):
        uninstall(song.name, tmp_path)


def test_vdf(tmp_path):
    nested = parse_vdf(r'"root" { "path" "C:\\Steam\\Library" // comment' + '\n' + '"apps" { "1" "42" } }')
    assert nested["root"]["path"] == r"C:\Steam\Library"
    assert nested["root"]["apps"]["1"] == "42"
    steamapps = tmp_path / "steamapps"
    steamapps.mkdir()
    (steamapps / "libraryfolders.vdf").write_text(
        '"libraryfolders" { "0" { "path" "/mnt/G/SteamLibrary" } "1" "/run/media/Steam Drive" }'
    )
    assert libraries(tmp_path) == [tmp_path, Path("/mnt/G/SteamLibrary"), Path("/run/media/Steam Drive")]
    with pytest.raises(ValueError):
        parse_vdf('"unclosed" { "a" "b"')
