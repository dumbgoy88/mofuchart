"""Vocal-source gates and charting on synthetic stems and attacks."""

from dataclasses import replace

import librosa
import numpy as np
import pytest

from mofuchart.analysis.features import HOP, STEP
from mofuchart.analysis.models import Section
from mofuchart.analysis.vocals import clean_vocal_attacks, for_note_source, vocal_presence
from mofuchart.audio import SAMPLE_RATE
from mofuchart.cli import build_parser
from mofuchart.evaluate import onset_metrics
from mofuchart.generate import generate_charts
from mofuchart.profiles import PROFILES

from test_motifs_and_grids import synthetic


def test_presence_follows_stem_level_with_hysteresis():
    time = np.arange(3 * SAMPLE_RATE) / SAMPLE_RATE
    amplitude = np.select([time < .8, time < 1.35, time < 2., time < 2.5], [1., .095, .004, .095], .8)
    wave = .032 * amplitude * np.sin(2 * np.pi * 330 * time)
    rms = librosa.feature.rms(y=wave, frame_length=1024, hop_length=HOP)[0]
    active = vocal_presence(rms)
    assert np.array_equal(active, vocal_presence(rms * .02))
    # The same intermediate energy keeps a vowel active but cannot open the gate.
    assert list(active[np.rint(np.array([.45, 1.1, 1.6, 2.2, 2.7]) / STEP).astype(int)]) == [
        True, True, False, False, True,
    ]


def test_filter_rejects_quiet_echo_and_unpitched_drum_bleed():
    frames = np.arange(round(4 / STEP)) * STEP
    onsets = [[t, .8] for t in (1., 1.4, 2., 2.6, 3.2)]
    rms = np.full(len(frames), .025)
    rms[abs(frames - 1.4) < .10] = .001  # tiny echo while the gate is still open
    voice = np.full(len(frames), .1)
    drums = np.zeros(len(frames))
    drums[[round((t + .012) / STEP) for t in (2., 2.6)]] = .5
    pitched = (frames >= 2.63) & (frames < 2.7)
    active = np.ones(len(frames), dtype=bool)
    active[frames >= 3.15] = False
    assert clean_vocal_attacks(onsets, rms, active, pitched, voice, drums) == [onsets[0], onsets[3]]


def test_fill_uses_quarter_grid_only_in_extended_gaps():
    attacks = [t for t in np.arange(.5, 20., .25) if not (4 <= t < 12 or 15 <= t < 16)]
    analysis = synthetic(20., attacks, [Section(0., 20., "verse", 0, .5)])
    analysis = replace(
        analysis,
        vocal_stem_activity=[int(not (4 <= t < 12 or 15 <= t < 16))
                             for t in np.arange(len(analysis.intensity)) * analysis.feature_step],
        vocal_stem_onsets=analysis.stem_onsets["vocals"],
        stem_onsets={**analysis.stem_onsets,
                     "other": [[t, .75] for t in np.arange(4., 16., .25)],
                     "drums": [[t, 1.] for t in np.arange(.125, 20., .125)]},
    )
    profile = replace(PROFILES["balanced"], note_source="vocals")
    charts = generate_charts(analysis, ("easy", "normal", "hard", "extreme", "extra extreme"), profile, 0)
    hard_anchors = {e.time for e in charts["hard"]}
    for name, notes in charts.items():
        fills = [e for e in notes if e.instrumental_fill]
        assert fills
        assert all(4000 <= e.time < 12000 and e.source == "other" and e.subdivision == 0 for e in fills)
        assert all(a.beat + (2 if name in ("easy", "normal", "hard") else 1) <= b.beat
                   for a, b in zip(fills, fills[1:]))
        assert all(e.source in ("vocals", "pitch") for e in notes if not e.instrumental_fill)
        assert all(len(e.buttons) == 1 and e.buttons[0] < 4 and not e.hold for e in fills)
        metrics = onset_metrics(notes, for_note_source(analysis, "vocals"))
        assert metrics["ghost_fraction"] == 0
        assert metrics["vocal_sourced_share"] > 0 and metrics["instrumental_fill_share"] > 0
    assert {e.time for e in charts["easy"]} <= {e.time for e in charts["normal"]} <= hard_anchors
    assert all(hard_anchors <= {e.time for e in charts[name]} for name in ("extreme", "extra extreme"))
    hard = charts["hard"]
    assert all(e.subdivision in (0, .5) for e in hard)
    assert all(a.buttons == b.buttons for a, b in zip(hard, hard[1:]) if b.beat - a.beat < .96)


def test_vocal_note_source_is_available_in_batch_and_requires_stems():
    assert build_parser().parse_args(["batch", ".", "--note-source", "vocals"]).note_source == "vocals"
    analysis = synthetic(2., [], [Section(0., 2., "verse", 0, .5)])
    with pytest.raises(ValueError, match="requires Demucs"):
        for_note_source(analysis, "vocals")
