from random import Random

import numpy as np
import soundfile as sf

from mofuchart.analysis import analyze
from mofuchart.difficulty import DIFFICULTIES
from mofuchart.evaluate import evaluate_chart, onset_metrics
from mofuchart.generate import generate_chart, generate_charts
from mofuchart.generate.models import Event
from mofuchart.layout import MAX_X, MAX_Y, MIN_X, MIN_Y, place
from mofuchart.profiles import PROFILES


def event(beat, button=3):
    return Event(round(500 * beat), beat % 1, float(beat // 4 * 2), (0, 0), round(beat % 4 * 12),
                 0, .9, 0., 0., buttons=(button,), beat=beat)


def test_nested_onsets_and_arcade_holds(tmp_path):
    rate = 22050
    seconds = np.arange(16 * rate) / rate
    intervals = np.mod(seconds - .08, 1.5)
    samples = .38 * np.sin(2 * np.pi * 330 * seconds) * ((intervals < .83) & (seconds < 13.65))
    for beat in np.arange(.08, 13.65, .25):
        start = round(beat * rate)
        clicks = np.arange(145) / rate
        samples[start:start + len(clicks)] += .25 * np.cos(2 * np.pi * 1550 * clicks) * np.exp(-clicks * 850)
    path = tmp_path / "sustained-tone.wav"
    sf.write(path, samples, rate)
    analysis = analyze(path, bpm=120, offset_ms=80, cached=False)
    charts = generate_charts(analysis, list(DIFFICULTIES), PROFILES["balanced"], 0)
    times = {name: {e.time for e in chart} for name, chart in charts.items()}
    # Easy ⊂ Normal ⊂ Hard ⊂ Extreme. Extra Extreme is Extreme's sibling on Hard's anchors.
    ladder = ("easy", "normal", "hard", "extreme")
    assert all(times[a] <= times[b] for a, b in zip(ladder, ladder[1:]))
    assert times["hard"] <= times["extra extreme"]
    for name, chart in charts.items():
        assert all(not analysis.is_silent(e.time / 1000) for e in chart)
        assert all(e.kind == "Note" and e.end_time is None for e in chart)
        assert chart == generate_chart(analysis, name, PROFILES["balanced"], 0)
    assert any(e.hold for e in charts["extreme"])
    timings = onset_metrics(charts["extreme"], analysis)
    assert timings["vocal_alignment"] is None  # HPSS is not an independent vocal stem.
    assert 0 < timings["raw_onset_alignment"] <= 1
    assert timings["raw_onset_median_error_ms"] > 0


def test_spacing_is_timed_and_bounds_are_preserved():
    pattern = [event(b) for b in (0, .25, .75, 1.5, 2.5, 4.5)]
    place(pattern, Random(14), 1.)
    points = np.array([e.positions[0] for e in pattern])
    distances = np.linalg.norm(np.diff(points, axis=0), axis=1)
    assert np.allclose(distances, [48, 96, 144, 192, 384], rtol=.17)
    assert MIN_X <= points[:, 0].min() <= points[:, 0].max() <= MAX_X
    assert MIN_Y <= points[:, 1].min() <= points[:, 1].max() <= MAX_Y


def test_evaluator_penalizes_spam_and_unreadable_targets():
    rng = Random(83)
    phrases = ((0, .5, 1, 1.5, 1.75, 3), (0, 1, 2, 2.5), (0, .5, .75, 1.5, 2, 2.5, 3.5))
    rhythmic = [
        event(4 * bar + beat, (bar + i // 2) % 4)
        for bar in range(20) for i, beat in enumerate(phrases[bar % len(phrases)])
    ]
    place(rhythmic, Random(70), 1.)
    spam = [event(i * .125, rng.randrange(4)) for i in range(600)]
    for hit in spam:
        hit.positions, hit.angles = [(480, 480)], [0.]
    reference = evaluate_chart(rhythmic, 40, "extreme")
    random = evaluate_chart(spam, 40, "extreme")
    assert reference["officialness"] > random["officialness"] + 25
    assert random["playability"]["fast_jacks"] > 0
    assert random["playability"]["target_overlaps"] > 0
    assert not reference["playability"]["impossible_combos"]
