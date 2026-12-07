"""The official path model: constant speed, straight phrases, uncrowded screens."""

from random import Random

import numpy as np

from mofuchart.generate.models import Event
from mofuchart.layout import MAX_X, MAX_Y, MIN_X, MIN_Y, place
from mofuchart.playfield import layout_metrics, onsets_from_events, phrases

PERIOD = 60000 / 135


def song(seed=3, chords=()):
    """Sixteen bars of eighth-note phrases separated by one- to two-beat rests."""
    rng = Random(seed)
    beats, beat = [], 0.
    while beat < 64:
        for _ in range(rng.choice((3, 4, 5, 6, 8))):
            beats.append(beat)
            beat += rng.choice((.5, .5, .5, 1.))
        beat += rng.choice((1., 1.5, 2.))
    return [Event(round(PERIOD * b), b % 1, 0., (0, 0), 0, 0, .9, 0., .5,
                  buttons=(3, 2) if i in chords else (3,), beat=b, period=PERIOD)
            for i, b in enumerate(beats)]


def test_phrases_are_straight_constant_speed_lines():
    for rank in range(5):
        events = song(rank)
        place(events, Random(rank), 1., rank)
        points = np.array([e.positions[0] for e in events], dtype=float)
        assert (points[:, 0] >= MIN_X).all() and (points[:, 0] <= MAX_X).all()
        assert (points[:, 1] >= MIN_Y).all() and (points[:, 1] <= MAX_Y).all()
        assert (points % 16 == 0).all()
        steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
        gaps = np.diff([e.beat for e in events])
        inside = gaps < .96
        # 192 px per beat inside phrases (grid rounding allows a few px).
        assert np.allclose(steps[inside], 192 * gaps[inside], atol=12)
        m = layout_metrics(onsets_from_events(events))
        assert m["crowded"] == 0
        assert m["reversals"] == 0
        assert m["monotonic_phrases"] >= .9
        if rank <= 2:
            assert m["straight_turns"] >= .9


def test_next_phrase_never_lands_on_visible_targets():
    events = song(11)
    place(events, Random(5), 1., 2)
    onsets = onsets_from_events(events)
    for i, a in enumerate(onsets):
        for b in onsets[i + 1:]:
            if b.time - b.flight >= a.time:
                break
            if b.beat - a.beat >= .99:
                assert np.hypot(a.center[0] - b.center[0], a.center[1] - b.center[1]) >= 100


def test_chord_geometry_follows_the_tier():
    events = song(7, chords=set(range(2, 200, 9)))
    place(events, Random(2), 1., 2)
    hard = [e for e in events if len(e.buttons) == 2]
    assert hard and all(abs(e.positions[0][1] - e.positions[1][1]) == 0 for e in hard)
    assert all(abs(e.positions[0][0] - e.positions[1][0]) >= 400 for e in hard)
    events = song(7, chords=set(range(2, 200, 9)))
    place(events, Random(2), 1., 3)
    extreme = [e for e in events if len(e.buttons) == 2]
    assert all(np.hypot(e.positions[0][0] - e.positions[1][0], e.positions[0][1] - e.positions[1][1]) <= 200
               for e in extreme)
    assert layout_metrics(onsets_from_events(events))["crowded"] == 0


def test_phrase_split_matches_one_beat_rests():
    events = song(1)
    groups = phrases(onsets_from_events(events))
    assert sum(len(g) for g in groups) == len(events)
    for g in groups:
        assert all(events[j].beat - events[i].beat < .96 for i, j in zip(g, g[1:]))


def test_evaluator_flags_crowding_reversals_and_phrase_face_changes():
    from mofuchart.evaluate import evaluate_chart

    clean = song(5)
    place(clean, Random(5), 1., 2)
    messy = song(5)
    rng = Random(9)
    for i, e in enumerate(messy):
        # Doubling back inside phrases over the same small screen region,
        # with a new face on every note.
        x = 900 + (96 if i % 2 else -96) + rng.choice((0, 16))
        e.positions, e.angles, e.buttons = [(x, 540 + 16 * (i % 3))], [0.], (i % 4,)
    good = evaluate_chart(clean, 40, "hard")
    bad = evaluate_chart(messy, 40, "hard")
    assert good["metrics"]["screen_crowding"]["value"] == 0
    assert bad["metrics"]["screen_crowding"]["value"] > .5
    assert bad["metrics"]["path_reversals"]["value"] > .5 >= good["metrics"]["path_reversals"]["value"]
    assert bad["metrics"]["phrase_face_changes"]["value"] > .5
    assert good["officialness"] > bad["officialness"] + 10


def test_all_tiers_follow_the_voice_through_drum_fills():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    from test_motifs_and_grids import synthetic

    from mofuchart.analysis.models import Onset, Section
    from mofuchart.evaluate import onset_metrics
    from mofuchart.generate import generate_charts
    from mofuchart.profiles import PROFILES

    # The voice sings eighth-note phrases with rests; drums play sixteenths throughout.
    voice = [bar * 2. + .25 * k for bar in range(16) for k in (0, 1, 2, 3, 4)]
    analysis = synthetic(33., voice, [Section(0., 33., "verse", 0, .5)])
    drums = [round(.125 * k, 3) for k in range(1, 260)]
    analysis.stem_onsets["drums"] = [[t, .95] for t in drums]
    analysis.onsets.extend(Onset(t, .95, 0., .9, .2, .2) for t in drums if t not in voice)
    analysis.onsets.sort(key=lambda on: on.time)
    from mofuchart.difficulty import DIFFICULTIES

    charts = generate_charts(analysis, list(DIFFICULTIES), PROFILES["percussion-focus"], 0)
    hard = charts["hard"]
    assert all(e.subdivision in (0, .5) for e in hard)  # No sixteenths on Hard.
    for chart in charts.values():
        metrics = onset_metrics(chart, analysis)
        assert metrics["sung_instrument_share"] <= .25
        assert metrics["drum_capture"] < .5
    sung = sum(any(abs(e.time / 1000 - t) < .05 for e in hard) for t in voice)
    assert sung >= .7 * len(voice)
