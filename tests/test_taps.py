import numpy as np
import pytest

from mofuchart.generate.slot_features import grid_from_beats
from mofuchart.taps import Press, Tap, TapGuide, calibrate, hold_ms, presses_to_taps, snap_taps


def test_presses_pair_releases_and_merge_chords():
    presses = [Press(1.000, 2, True), Press(1.020, 3, True), Press(1.100, 2, False), Press(1.110, 3, False),
               Press(2.000, None, True), Press(2.900, None, False)]
    taps = presses_to_taps(presses, latency=.05)
    assert taps[0] == Tap(.96, (2, 3), 1.05, multi=2)
    assert taps[1] == Tap(1.95, (), 2.85)


def test_slowed_playback_maps_back_to_song_time():
    taps = presses_to_taps([Press(4.0, 0, True), Press(4.2, 0, False)], latency=.1, rate=.5)
    assert taps == [Tap(1.95, (0,), 2.05)]


def test_calibration_uses_median_delay_and_ignores_strays():
    clicks = np.arange(1, 9) * .6
    taps = list(clicks + .07) + [3.95]
    assert calibrate(clicks, taps) == pytest.approx(.07)
    assert calibrate(clicks, [.6]) is None


def test_record_replaces_a_retaken_range():
    guide = TapGuide([Tap(1.), Tap(2.), Tap(5.)], [(0., 6.)])
    guide.record(1.5, 3., [Tap(1.8), Tap(2.5), Tap(4.)])
    assert [tap.time for tap in guide.taps] == [1., 1.8, 2.5, 5.]
    guide.clear(0., 2.)
    assert [tap.time for tap in guide.taps] == [2.5, 5.] and guide.covered == [(2., 6.)]
    assert TapGuide.from_json(guide.to_json()) == guide


def test_snap_prefers_sounds_and_keeps_the_take_spacing():
    grid = grid_from_beats(np.arange(0, 4.01, .5))  # 120 BPM, 12 ticks per beat
    evidence = np.zeros(len(grid.times))
    evidence[np.flatnonzero(np.isclose(grid.times, 2.125))] = 1.  # a sound on a 16th
    # Late, sloppy 8ths; a tap between a beat and a sounding 16th; and two
    # taps 10 ms apart: the second has no free slot nearby and is dropped.
    guide = TapGuide([Tap(1.02), Tap(1.29), Tap(2.07), Tap(3.0), Tap(3.01)], [(0., 4.)])
    slots = snap_taps(guide, grid.times, grid.ticks, grid.periods, evidence)
    times = [round(float(grid.times[slot]), 3) for slot in sorted(slots)]
    assert times == [1., 1.25, 2.125, 3.]


def test_short_and_held_taps():
    assert hold_ms(Tap(1., (), 1.1), .5) == 0
    assert hold_ms(Tap(1., (), 1.6), .5) == 600


def test_alternating_keys_for_one_face_make_separate_taps():
    # D-pad down, then cross, overlapping: both are face 2 but distinct keys.
    presses = [Press(1.00, 2, True, "dpad"), Press(1.08, 2, True, "cross"),
               Press(1.10, 2, False, "dpad"), Press(1.16, 2, True, "dpad"),
               Press(1.17, 2, False, "cross"), Press(1.20, 2, False, "dpad")]
    taps = presses_to_taps(presses)
    assert [tap.time for tap in taps] == [1.0, 1.08, 1.16] and all(tap.multi == 1 for tap in taps)


def test_two_keys_together_ask_for_a_multi_even_when_automatic():
    from mofuchart.generate.buttons import apply_guide_buttons
    from mofuchart.generate.models import Event

    taps = presses_to_taps([Press(1.0, 1, True, "left"), Press(1.01, 3, True, "circle")])
    assert taps[0].multi == 2 and taps[0].buttons == (1, 3)
    event = Event(1000, 0., 0., (0, 0), 0, 0, 1., 0., 0., buttons=(2,), guide_multi=2)
    apply_guide_buttons([event])
    assert len(event.buttons) == 2 and event.buttons[0] == 2
