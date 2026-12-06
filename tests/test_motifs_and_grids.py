"""Motif memory, per-beat grids and mechanic exclusivity on synthetic analyses."""

from dataclasses import replace
from random import Random

import numpy as np

from mofuchart.analysis.models import Analysis, Onset, Section, TimingMap, TempoSegment
from mofuchart.difficulty import DIFFICULTIES, jack_ok
from mofuchart.evaluate import evaluate_chart, matching_shape, onset_metrics, playability, repeated_sections
from mofuchart.generate import generate_charts
from mofuchart.generate.models import Event
from mofuchart.generate.rhythm import beat_grids, candidates
from mofuchart.layout import place
from mofuchart.listen import listen_grid
from mofuchart.profiles import PROFILES

STEP = .01
PERIOD = .5  # 120 BPM


def synthetic(duration, attacks, sections, *, ternary_beats=(), vocal=True, risers=()):
    """An Analysis with a steady 120 BPM grid and the given attack times.

    Every attack is reported by the mix detector and by a vocal stem, the
    voice is active and steadily pitched around each attack, and each riser
    (start, end) ramps the accompaniment's brightness and level.
    """
    frames = round(duration / STEP) + 1
    beats = list(np.arange(0, duration + 1e-9, PERIOD))
    downbeats = beats[::4]
    pitch = [None] * frames
    activity = [0.] * frames
    intensity = [.3] * frames
    brightness = [.2] * frames
    for t in attacks:
        for f in range(round(t / STEP), min(frames, round((t + .18) / STEP))):
            pitch[f] = 440. * 2 ** (round(t * 3) % 5 / 12)
            activity[f] = .6 if vocal else 0.
    for start, end in risers:
        for f in range(round(start / STEP), min(frames, round(end / STEP))):
            progress = (f * STEP - start) / (end - start)
            brightness[f] = .2 + .7 * progress
            intensity[f] = .3 + .5 * progress
    onsets = [Onset(t, .9, .8 if vocal else 0., .2, .5, .2) for t in attacks]
    stems = {"vocals": [[t, .8] for t in attacks]} if vocal else {"other": [[t, .8] for t in attacks]}
    timing = TimingMap(120., beats, downbeats, [TempoSegment(0., 120.)], 4, .9)
    return Analysis("synthetic", duration, -10., timing, onsets, sections, [], STEP, intensity, pitch,
                    activity, "Demucs htdemucs (CPU)", stems, [], brightness)


def phrase(bar_start, offsets):
    return [bar_start + PERIOD * o for o in offsets]


def test_each_beat_uses_one_grid():
    # Even beats carry sixteenths, odd beats carry triplets.
    attacks = []
    for beat in range(32):
        base = beat * PERIOD
        fractions = (0, .25, .5, .75) if beat % 2 == 0 else (0, 1 / 3, 2 / 3)
        attacks += [base + PERIOD * f for f in fractions]
    analysis = synthetic(16.5, attacks, [Section(0., 16.5, "verse", 0, .5)])
    grids = beat_grids(analysis, np.asarray(analysis.timing.beats))
    assert list(grids[:32]) == [beat % 2 == 1 for beat in range(32)]
    by_beat = {}
    for event, _ in candidates(analysis, PROFILES["balanced"], Random(0)):
        if event.subdivision:
            by_beat.setdefault(int(event.beat), set()).add(event.subdivision in (1 / 3, 2 / 3))
    assert by_beat and all(len(kinds) == 1 for kinds in by_beat.values())


def test_triplets_stay_out_of_lower_tiers_in_straight_music():
    # Straight eighths and sixteenths, with one clear triplet figure.
    attacks = [b * PERIOD + PERIOD * f for b in range(60) for f in (0, .5)]
    attacks += [b * PERIOD + PERIOD * .75 for b in range(0, 60, 4)]
    attacks += [40 * PERIOD + PERIOD / 3, 40 * PERIOD + 2 * PERIOD / 3]
    sections = [Section(0., 15., "verse", 0, .5), Section(15., 30.5, "chorus", 1, .7)]
    analysis = synthetic(30.5, sorted(attacks), sections)
    charts = generate_charts(analysis, list(DIFFICULTIES), PROFILES["balanced"], 0)
    for name in ("easy", "normal", "hard"):
        assert not [e for e in charts[name] if e.subdivision in (1 / 3, 2 / 3)], name
    for chart in charts.values():
        for beat in {int(e.beat) for e in chart}:
            kinds = {e.subdivision in (1 / 3, 2 / 3) for e in chart if int(e.beat) == beat and e.subdivision}
            assert len(kinds) <= 1


def repeated_song():
    # A 4-bar chorus motif heard twice, around a different verse.
    motif = [(0, .5, 1, 1.5, 2.5, 3), (0, 1, 1.5, 2, 3), (0, .5, 1, 2, 2.5, 3, 3.5), (0, 1, 2, 2.5, 3)]
    verse = [(0, 2), (1, 3), (0, 1.5, 3), (0.5, 2)]
    attacks = []
    sections = []
    for index, (start, bars, cluster, label) in enumerate(
            [(0., verse, 0, "verse"), (8., motif, 1, "chorus"), (16., verse, 2, "verse"), (24., motif, 1, "chorus")]):
        for bar, offsets in enumerate(bars):
            attacks += phrase(start + 2 * bar, offsets)
        sections.append(Section(start, start + 8., label, cluster, .5 + .1 * index))
    return synthetic(32.5, sorted(attacks), sections)


def test_repeated_sections_reuse_rhythm_shape_and_related_buttons():
    analysis = repeated_song()
    charts = generate_charts(analysis, list(DIFFICULTIES), PROFILES["balanced"], 0)
    for name in ("hard", "extreme"):
        repeats = [r for r in repeated_sections(charts[name], analysis.sections) if r["cluster"] == 1]
        assert len(repeats) == 1
        repeat = repeats[0]
        assert repeat["rhythm_jaccard"] >= .9
        assert repeat["button_relation_agreement"] >= .7
        assert repeat["matched_phrases"] >= 2
    # Positions of the second chorus come from the first, possibly mirrored.
    extreme = charts["extreme"]
    first = [e for e in extreme if 8 <= e.time / 1000 < 16]
    second = [e for e in extreme if 24 <= e.time / 1000 < 32]
    assert [round(e.beat - 16, 3) for e in first] == [round(e.beat - 48, 3) for e in second]


def test_layout_reuses_geometry_for_repeated_phrases():
    def chorus(section, start_beat):
        events = []
        for bar, offsets in enumerate(((0, .5, 1, 1.5, 2), (0, .5, 1, 2, 2.5, 3))):
            for o in offsets:
                beat = start_beat + 4 * bar + o
                events.append(Event(round(500 * beat), o % 1, 0., (1, bar), round(o * 12), section, .9, 0., .5,
                                    buttons=(3,), beat=beat))
        return events

    def offsets(group):
        x0, y0 = group[0].positions[0]
        return [(x - x0, y - y0) for x, y in (e.positions[0] for e in group)]

    transforms = []
    for seed in range(16):
        events = chorus(0, 0) + chorus(1, 32)
        place(events, Random(seed), 1., 3)
        first, second = offsets(events[:5]), offsets(events[11:16])
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            if all(abs(sx * a - c) <= 2 and abs(sy * b - d) <= 2 for (a, b), (c, d) in zip(first, second)):
                transforms.append((sx, sy))
                break
        else:
            transforms.append(None)
        # Shape matching tolerates scale, rotation and reflection.
        assert matching_shape(events[:5], events[11:16]) or transforms[-1] is None
    reused = [t for t in transforms if t]
    assert 4 <= len(reused) < len(transforms)  # Frequent, not mechanical.
    assert any(t != (1, 1) for t in reused)  # Mirrored or rotated, not only copied.


def test_slides_never_share_time_with_faces_or_sit_in_syllable_runs():
    attacks = []
    for bar in range(24):
        attacks += phrase(2 * bar, (0, .5, 1, 1.25, 1.5, 2.5, 3) if bar % 2 else (0, 1, 2, 3))
    risers = [(2 * bar + 1.4, 2 * bar + 2.0) for bar in range(0, 24, 3)]
    sections = [Section(0., 24., "verse", 0, .5), Section(24., 48.5, "chorus", 1, .8)]
    analysis = synthetic(48.5, sorted(attacks), sections, risers=risers)
    charts = generate_charts(analysis, list(DIFFICULTIES), replace(PROFILES["balanced"], slides=2.), 0)
    slides = 0
    for name, chart in charts.items():
        rank = DIFFICULTIES[name].rank
        checks = playability(chart, rank)
        assert checks["impossible_combos"] == 0
        assert checks["face_during_chain"] == 0
        assert checks["fast_alternations"] == 0
        for e in chart:
            assert not (any(b >= 4 for b in e.buttons) and any(b < 4 for b in e.buttons))
            if e.chain:
                end = e.chain[-1][0]
                assert not [o for o in chart if e.time < o.time <= end]
        slides += sum(e.buttons[0] >= 4 for e in chart)
    assert slides


def test_evaluator_flags_chord_slide_overlap_and_fast_alternation():
    chained = Event(0, 0., 0., (0, 0), 0, 0, .9, 0., 0., buttons=(5,), beat=0., period=500.,
                    positions=[(600, 400)], angles=[0.], chain=[(62, 630, 400), (125, 660, 400)])
    face = Event(100, .25, 0., (0, 0), 3, 0, .9, 0., 0., buttons=(3,), beat=.2, period=500.,
                 positions=[(900, 700)], angles=[0.])
    assert playability([chained, face], 3)["face_during_chain"] == 1
    run = [Event(round(500 * b), b % 1, 0., (0, 0), 0, 0, .9, 0., 0., buttons=(button,), beat=b, period=500.,
                 positions=[(400 + 100 * i, 500)], angles=[0.])
           for i, (b, button) in enumerate(((0, 3), (.25, 2), (.5, 3), (.75, 2)))]
    assert playability(run, 2)["fast_alternations"] >= 1
    assert playability(run, 3)["fast_alternations"] == 0
    # A same-face sixteenth at 120 BPM is an ordinary figure, not a fast jack.
    assert jack_ok(125, 500, 2) and not jack_ok(70, 500, 4)


def test_alignment_metrics_and_listen_grid():
    analysis = repeated_song()
    chart = generate_charts(analysis, ["hard"], PROFILES["balanced"], 0)["hard"]
    metrics = onset_metrics(chart, analysis)
    assert metrics["ghost_fraction"] == 0
    assert metrics["source_error_median_ms"] is not None and metrics["source_error_median_ms"] < 20
    assert metrics["notes_in_silence"] == 0 and metrics["voice_gating_errors"] == 0
    assert set(metrics["sources"]) <= {"vocals", "drums", "bass", "other", "mix", "pitch"}
    # A note far from any attack is a ghost.
    ghost = replace(chart[0], time=chart[0].time + 120, source="vocals")
    assert onset_metrics([ghost], analysis)["ghost_fraction"] == 1
    grid = listen_grid(chart, analysis, range(5, 7))
    assert grid.startswith("bar   5") and "chart" in grid and "v-att" in grid
    evaluation = evaluate_chart(chart, analysis.duration, "hard", analysis.sections)
    assert evaluation["measurements"]["section_repeat_phrases"] >= 1
