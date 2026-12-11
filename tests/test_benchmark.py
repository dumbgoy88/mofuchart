import struct
from types import SimpleNamespace

import numpy as np
import pytest

from mofuchart.analysis.models import Analysis, Onset, TempoSegment, TimingMap
from mofuchart.benchmark.alignment import alignment_errors, choose_timing
from mofuchart.benchmark.corpus import EXCLUDED, SPLITS, Reference, action_onsets
from mofuchart.benchmark.diagnostics import Bar, failure_patterns, flow_contributions
from mofuchart.benchmark.metrics import (
    bar_edges, beat_positions, compare, flow, follow_sources, onset_f1, rest_agreement,
    rest_intervals, sixteenth_slots,
)
from mofuchart.export.megamix import (
    BAR_TIME_SET, END, MUSIC_PLAY, PV_BRANCH_MODE, PV_END, TARGET, TARGET_FLYING_TIME, TIME, VERSION,
)


def test_fixed_split_is_disjoint_and_excludes_reserved_song():
    assert len(SPLITS["dev"]) == len(set(SPLITS["dev"])) == 20
    assert len(SPLITS["holdout"]) == len(set(SPLITS["holdout"])) == 10
    assert not set(SPLITS["dev"]).intersection(SPLITS["holdout"])
    assert all(EXCLUDED not in ids for ids in SPLITS.values())


def test_dsc_alignment_flight_music_offset_and_action_landmarks():
    def target(button):
        return [TARGET, button, 0, 0, 0, 0, 0, 0]

    words = [
        VERSION, BAR_TIME_SET, 120, 3, TIME, 25_123, *target(0), TIME, 25_323, *target(1),
        TIME, 100_001, MUSIC_PLAY, TIME, 180_003, TARGET_FLYING_TIME, 600, *target(15),
        TIME, 185_003, *target(15), *target(3),
        TIME, 190_003, *target(15),
        TIME, 195_003, *target(16),
        TIME, 210_003, PV_BRANCH_MODE, 1, *target(3), PV_BRANCH_MODE, 0,
        TIME, 240_000, *target(15),
        TIME, 400_000, PV_END, END,
    ]
    payload = struct.pack(f"<{len(words)}i", *words)
    reference = Reference(5., SimpleNamespace(read=lambda: payload))
    assert action_onsets(reference, "hard") == pytest.approx([1.25122, 1.40002, 1.45002, 1.55002, 1.99999])


def test_f1_matches_once_and_includes_fifty_millisecond_boundary():
    assert onset_f1([1., 1.1], [1.05]) == pytest.approx(2 / 3)
    assert onset_f1([1., 1.1], [1.05, 1.15]) == 1.
    assert onset_f1([1.], [1.0501]) == 0.
    assert onset_f1([], []) == 1.


def test_grid_tracks_variable_beats_and_merges_snapped_slots():
    beats = [.1, .6, 1., 1.3]
    assert beat_positions([0., .35, .8, 1.15, 1.6], beats) == pytest.approx([-.2, .5, 1.5, 2.5, 4.])
    assert sixteenth_slots([.11, .13, .23, .36, .83], beats).tolist() == [0, 1, 2, 6]


def test_flow_and_rest_agreement():
    beats = np.arange(0., 7., .5)
    expected = np.array([.1, .6, 1.1, 3.1, 3.6])
    actual = np.array([.1, 2.1, 2.6, 3.1, 3.6])
    measured = flow(expected, 5., beats)
    assert measured["pauses_per_min"] == 12.
    assert measured["longest_gap"] == 2.
    assert measured["empty_share"] == .4
    assert measured["jump"] == 1.5
    assert measured["ioi"]["1"] == 3 and measured["ioi"]["2+"] == 1
    rests1, rests2 = (rest_intervals(chart, 5., beats, 4) for chart in (expected, actual))
    agreement = rest_agreement(rests1, rests2)
    assert agreement == pytest.approx(dict(official_s=2., ours_s=2., overlap_s=1., iou=1 / 3))
    assert rest_agreement([], [])["iou"] is None
    assert rest_intervals([2.5, 3.], 5., beats, 4) == [(0., 2.5), (3., 5.)]


def test_bar_metrics_share_edges_and_allow_rounded_downbeat():
    timing = TimingMap(120, list(np.arange(-.1, 5., .5)), [-.1, 1.9, 3.9], [TempoSegment(-.1, 120)], 4, 1.)
    edges = bar_edges(4.5, timing)
    assert edges.tolist() == [0., 1.9, 3.9, 4.5]
    result, expected, actual = compare([.2, 1.9, 2.2, 4.3], [.2, 1.899, 4.3], 4.5, timing, edges)
    assert expected.tolist() == [1, 2, 1]
    assert actual.tolist() == [1, 1, 1]
    assert result["bar_mae"] == pytest.approx(1 / 3)
    assert result["bar_bias"] == pytest.approx(-1 / 3)
    assert result["bar_correlation"] is None


def test_tempo_override_requires_audio_lock_and_improvement():
    duration = 32.
    onsets = [Onset(float(t), .9, .8, .8, .8, .8) for t in np.arange(.1, duration, .5)]
    beats = np.arange(-.4, duration + .6, .6).tolist()
    timing = TimingMap(100, beats, beats[::4], [TempoSegment(-.4, 100)], 4, .5)
    analysis = Analysis("synthetic", duration, None, timing, onsets, [], [], .01,
                        [0.] * 3200, [], [], "synthetic", {})
    corrected, info = choose_timing(analysis, 120.)
    assert info["overridden"] and corrected.timing.bpm == 120.
    residuals = alignment_errors(np.array([.1, .6, 1.1]), corrected)
    assert abs(residuals["nearest audio 1/16 grid"]).max() < .004
    assert abs(residuals["nearest strong mix attack"]).max() < .001
    assert abs(residuals["mix attack control (+125 ms)"]).min() > .12
    retained, info = choose_timing(analysis, 149.)
    assert retained is analysis and info["status"] == "unresolved mismatch"


def test_source_attribution_counts_overlaps_and_unmatched():
    analysis = SimpleNamespace(vocal_stem_onsets=[[1.01, .8]], stem_onsets={
        "other": [[2.01, .8]], "bass": [[1.03, .5]], "drums": [[3.02, .7]],
    })
    result = follow_sources(np.array([1., 2., 3., 4.]), analysis)
    assert {key: result[key] for key in ("vocal", "melody/other", "drums", "none", "multiple")} == {
        "vocal": 1, "melody/other": 1, "drums": 1, "none": 1, "multiple": 1,
    }
    assert result["vocal within 20 ms"] == 1
    assert result["vocal control within 20 ms"] == 0
    assert result["drums within 20 ms"] == 1


def test_failure_labels_and_flow_contributions():
    bars = [
        Bar(0, 1, "intro", .8, official=1, ours=1),
        Bar(1, 2, "verse", .1, official=4, ours=1),
        Bar(2, 3, "verse", .9, official=1, ours=5, syllables=5),
        Bar(3, 4, "verse", .9, official=6, ours=0, syllables=1, sustained_syllables=1),
        Bar(4, 5, "outro", .0, official=0, ours=5),
        Bar(5, 6, "outro", .0, official=0, ours=0),
    ]
    assert failure_patterns(bars, 1) == [("hole", "gap of ≤2 bars between vocal bars")]
    assert failure_patterns(bars, 2) == [("burst", "fast syllable run")]
    assert failure_patterns(bars, 3) == [("hole", "sustained voice, ≤2 syllables")]
    assert failure_patterns(bars, 4) == [("missing rest", "multi-bar official rest"), ("burst", "low voice")]
    pauses, excess = flow_contributions([.1, .6, 1.1, 1.6, 2.1], [.1, .3, .4, 2.1], 3., [0, 1, 2, 3])
    assert pauses == {1: 1}
    assert excess.sum() > 0.


def test_raw_grid_audit_uses_all_reference_tiers_and_bounded_constant_offset():
    from mofuchart.benchmark.grid import grid_audit

    beat = .5
    beats = np.arange(0., 45. + beat, beat)
    timing = TimingMap(120., beats.tolist(), beats[::4].tolist(), [TempoSegment(0., 120.)], 4, 1.)
    hard = beats[:-1] + .027 + beat / 4
    extreme = beats[:-1] + .027 + beat / 3
    # The Easy outlier counts toward the reference phase fit but is
    # excluded from the Hard/Extreme lattice comparison.
    report = grid_audit({"easy": np.array([.235]), "hard": hard, "extreme": extreme}, timing, 120.)
    assert report["tempo_ratio"] == 1.
    assert report["official_fit_within_12ms"] == (len(hard) + len(extreme)) / (len(hard) + len(extreme) + 1)
    assert report["on_lattice_within_30ms"] == 1.

    early = beats[1:-1] - .032
    report = grid_audit({"hard": early}, timing, 120.)
    assert report["on_lattice_within_30ms"] == 0.
    assert report["on_lattice_after_offset"] == 1.
    assert report["official_offset_ms"] == -2
