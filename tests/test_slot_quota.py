import numpy as np

from mofuchart.generate.planner import TemplatePlan
from mofuchart.generate.slot_features import CELL, TICKS, grid_from_beats, snap_strength


def test_each_syllable_claims_one_slot_even_when_early():
    grid = grid_from_beats(np.arange(9) * .32)  # 187.5 BPM: one tick is 26.7 ms
    attacks = [.32 - .037, .64 + .02]  # syllable estimates run 20-45 ms off the beat
    snapped = snap_strength(grid.times, grid.ticks, attacks, np.ones(2), (0, 3, 4, 6, 8, 9), .06, .028)
    assert np.count_nonzero(snapped) == 2
    assert snapped[TICKS] > .3 and snapped[2 * TICKS] > .7


def test_quota_keeps_notes_in_uniformly_moderate_cells():
    cells = 8
    times = np.arange(cells * CELL) * 10.
    odds = np.full(cells * CELL, -6.)
    eighths = np.flatnonzero(np.arange(cells * CELL) % 6 == 0)
    odds[eighths[: len(eighths) // 2]] = 3.0  # a few strong cells (sung line)
    odds[eighths[len(eighths) // 2:]] = -.3   # a busy but moderate drop
    patterns = ((), (0,), (0, 12), (0, 6, 12, 18))
    expected = 1 / (1 + np.exp(-odds))
    plain = TemplatePlan(times, odds, np.ones(len(times), bool), patterns, 0., [])
    quota = TemplatePlan(times, odds, np.ones(len(times), bool), patterns, 0., [], expected=expected)
    drop = times >= times[len(times) // 2]
    # A global threshold is all-or-nothing: the drop stays empty until it is full.
    for beta in np.linspace(-3, 3, 61):
        chosen = plain.choose(beta)
        assert np.count_nonzero(drop[chosen]) in (0, 16)
    budget = len(plain.choose(-1.))
    # Quotas give every drop cell a note at a budget only slightly larger.
    assert any(len(chosen) <= 1.25 * budget and all(np.bincount(chosen // CELL, minlength=8)[4:] >= 1)
               for chosen in (quota.choose(beta) for beta in np.linspace(-3, 1, 81)))


def test_quota_scale_is_monotone():
    cells = 6
    times = np.arange(cells * CELL) * 10.
    odds = np.linspace(-2, 1, cells * CELL)
    plan = TemplatePlan(times, odds, np.ones(len(times), bool), ((), (0,), (0, 12), (0, 6, 12, 18)), 0., [],
                        expected=1 / (1 + np.exp(-odds)))
    counts = [len(plan.choose(beta)) for beta in (-2., -1., 0., 1.)]
    assert counts == sorted(counts)
