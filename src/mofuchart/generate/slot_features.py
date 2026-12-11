"""Shared audio features for the 12-tick logistic slot model."""

from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from mofuchart.analysis.levels import LEVEL_STEP

TICKS = 12
CELL = 2 * TICKS
STEMS = ("drums", "bass", "other", "vocals")
GRID_CLASSES = ("beat", "eighth", "sixteenth", "triplet", "other_tick")
EVIDENCE = ("syl", "syl_ws", "syl_st", "syl_sus", "syl8", *(f"on_{stem}" for stem in STEMS), "drum_melody")
LEVELS = (*(f"lv_{stem}" for stem in STEMS), "vact", "silent")
CONTEXT = ("syl_dens", "drum_dens", "oth_dens", "syl_wide", "energy", "phrase_start")
FEATURE_NAMES = (
    *GRID_CLASSES,
    *(f"{grid}:{ev}" for grid in GRID_CLASSES for ev in EVIDENCE),
    *(f"{grid}:vact" for grid in GRID_CLASSES[:3]),
    *LEVELS, "down", *CONTEXT,
    *(f"{grid}:{ctx}" for grid in GRID_CLASSES[:2] for ctx in CONTEXT),
)
NO_SYLLABLES = tuple(i for i, name in enumerate(FEATURE_NAMES)
                     if not name.split(":")[-1].startswith("syl") and not name.endswith("phrase_start"))


@dataclass(frozen=True)
class Slots:
    times: np.ndarray
    periods: np.ndarray
    beats: np.ndarray

    @property
    def ticks(self):
        return np.arange(len(self.times)) % CELL


def grid_from_beats(beats, first_beat=0):
    """Interpolate each beat independently, including tempo changes."""
    beats = np.asarray(beats)
    periods = np.diff(beats)
    fractions = np.arange(TICKS) / TICKS
    return Slots((beats[:-1, None] + periods[:, None] * fractions).ravel(),
                 np.repeat(periods, TICKS),
                 (np.arange(first_beat, first_beat + len(periods))[:, None] + fractions).ravel())


def nearest_strength(times, attacks, strengths, tolerance, *, periods=None):
    """Maximum Gaussian-weighted strength from the bracketing attacks."""
    if not len(attacks):
        return np.zeros(len(times))
    order = np.argsort(attacks, kind="stable")
    attacks, strengths = np.asarray(attacks)[order], np.asarray(strengths)[order]
    right = np.clip(np.searchsorted(attacks, times), 1, len(attacks) - 1)
    neighbors = np.clip(np.stack((right - 1, right)), 0, len(attacks) - 1)
    error = abs(attacks[neighbors] - times)
    weight = strengths[neighbors]
    if periods is not None:
        weight = np.minimum(weight / periods, 4) / 4
    return np.where(error < tolerance, weight * np.exp(-.5 * (error / (tolerance / 2)) ** 2), 0.).max(axis=0)


SYLLABLE_SIGMA = .028  # Estimated syllable onsets scatter by about 20-45 ms.
SYLLABLE_LIMIT = .060
ALIGNED_LIMIT = .025


def snap_strength(times, ticks, attacks, strengths, lattice, limit, sigma):
    """Give each attack to its single nearest slot on `lattice` (ticks within a beat).

    Syllable estimates are too imprecise for the stem-onset tolerance (0.6 of a
    tick, 16 ms at 188 BPM), which loses most syllables in fast songs. Each
    syllable instead claims exactly one slot, so it never votes twice.
    """
    result = np.zeros(len(times))
    candidates = np.flatnonzero(np.isin(ticks % TICKS, lattice))
    if not len(attacks) or not len(candidates):
        return result
    attacks, strengths = np.asarray(attacks, dtype=float), np.asarray(strengths, dtype=float)
    slot_times = times[candidates]
    right = np.clip(np.searchsorted(slot_times, attacks), 1, len(slot_times) - 1)
    left = right - 1
    nearest = np.where(abs(slot_times[left] - attacks) <= abs(slot_times[right] - attacks), left, right)
    error = abs(slot_times[nearest] - attacks)
    use = error < limit if np.ndim(limit) == 0 else error < np.asarray(limit)[candidates[nearest]]
    np.maximum.at(result, candidates[nearest[use]],
                  strengths[use] * np.exp(-.5 * (error[use] / sigma) ** 2))
    return result


def syllable_times(analysis, limit=.06, strength=.3):
    """Pin each estimated syllable to the nearest clear vocal-stem attack.

    Word alignment smears syllable onsets by 20-45 ms and leans toward the
    beat; the separated vocal stem's attacks mark where the voice lands. Off-
    grid flows (a rap a little behind the beat) otherwise collapse onto the
    kick and hi-hat grid.
    """
    times = np.asarray([s.time for s in analysis.syllables or []], dtype=float)
    if "forced alignment" in (getattr(analysis, "vocal_timing", None) or ""):
        # Aligned syllables already sit on their attack; a wide search would
        # hand a fast syllable its neighbor's attack.
        limit = min(limit, ALIGNED_LIMIT)
    attacks = np.asarray([t for t, value in analysis.stem_onsets.get("vocals", ()) if value >= strength])
    if not len(times) or not len(attacks):
        return times
    attacks.sort()
    right = np.clip(np.searchsorted(attacks, times), 1, len(attacks) - 1)
    left = right - 1
    nearest = np.where(abs(attacks[left] - times) <= abs(attacks[right] - times), left, right)
    error = abs(attacks[nearest] - times)
    refined = np.where(error <= limit, attacks[nearest], times)
    # Keep the order; two syllables must not land on one attack.
    duplicate = np.r_[False, np.diff(nearest) == 0] & (error <= limit)
    return np.where(duplicate, times, refined)


def feature_columns(grid, analysis, levels):
    times, periods = grid.times, grid.periods
    tolerance = np.minimum(.045, periods / TICKS * .6)
    result = {"tick": grid.ticks}
    syllables = analysis.syllables or []
    syllable_times_ = syllable_times(analysis)
    fine = (0, 3, 4, 6, 8, 9)
    for name, strengths in (
        ("syl", np.ones(len(syllables))), ("syl_ws", [s.word_start for s in syllables]),
        ("syl_st", [s.stressed for s in syllables]),
    ):
        result[name] = snap_strength(times, grid.ticks, syllable_times_, strengths, fine,
                                     SYLLABLE_LIMIT, SYLLABLE_SIGMA)
    result["syl_sus"] = snap_strength(times, grid.ticks, syllable_times_,
                                      [min(s.sustain / 0.5, 4) / 4 for s in syllables], fine,
                                      SYLLABLE_LIMIT, SYLLABLE_SIGMA)
    # Where a syllable falls on a 16th, an official Hard usually keeps it on
    # the nearest 8th. Measure that collapse explicitly (up to a 16th away).
    result["syl8"] = snap_strength(times, grid.ticks, syllable_times_, np.ones(len(syllables)), (0, 6),
                                   periods / 4 + .012, 2 * SYLLABLE_SIGMA)

    for stem in STEMS:
        attacks = np.asarray(analysis.stem_onsets.get(stem, ()), dtype=float).reshape(-1, 2)
        if not analysis.stem_onsets:
            field = {"vocals": "vocal", "drums": "percussion", "other": "melody", "bass": "bass"}[stem]
            attacks = np.asarray([(o.time, o.confidence * getattr(o, field)) for o in analysis.onsets]).reshape(-1, 2)
        ref = np.percentile(attacks[:, 1], 90) if len(attacks) else 1.
        result[f"on_{stem}"] = np.minimum(1, nearest_strength(
            times, attacks[:, 0], attacks[:, 1] / max(ref, 1e-6), tolerance))
        values = np.asarray(levels.get(stem, ()))
        if len(values):
            upper = values[values > np.percentile(values, 10)]
            median = np.median(upper) if len(upper) else np.median(values)
            indices = np.clip((times * (1 / LEVEL_STEP)).astype(int), 0, len(values) - 1)
            result[f"lv_{stem}"] = np.minimum(3, values[indices] / max(median, 1e-6))
        else:
            result[f"lv_{stem}"] = np.zeros(len(times))
    activity = np.asarray(analysis.vocal_activity)
    indices = np.clip((times / analysis.feature_step).astype(int), 0, max(0, len(activity) - 1))
    result["vact"] = (activity[indices] >= .16).astype(float) if len(activity) else np.zeros(len(times))
    result["silent"] = np.zeros(len(times))
    for start, end in analysis.silence:
        a, b = np.searchsorted(times, (start, end))
        result["silent"][a:b] = 1.
    return result


def moving_mean(values, half):
    kernel = np.full(2 * half + 1, 1 / (2 * half + 1))
    return np.convolve(np.pad(values, half), kernel, "valid")


def design(features):
    """Expand raw columns exactly in the research prototype's order."""
    tick = features["tick"] % TICKS
    if not len(tick):
        return np.zeros((0, len(FEATURE_NAMES)))
    grid = np.stack((tick == 0, tick == 6, np.isin(tick, [3, 9]), np.isin(tick, [4, 8]),
                     ~np.isin(tick, [0, 3, 4, 6, 8, 9])), axis=1).astype(float)
    melody = np.maximum(features["on_other"], features["on_bass"])
    evidence = np.column_stack([*(features[name] for name in EVIDENCE[:-1]), features["on_drums"] * melody])
    levels = np.column_stack([features[name] for name in LEVELS])
    syllables = features["syl"]
    previous = sliding_window_view(np.pad(syllables, (24, 0)), 24)[:-1].max(axis=1)
    previous[:TICKS] = 0.
    context = np.column_stack((
        moving_mean(syllables, 24), moving_mean(features["on_drums"], 24), moving_mean(melody, 24),
        moving_mean(syllables, 96),
        moving_mean(features["lv_drums"] + features["lv_other"] + features["lv_bass"], 96),
        syllables * (previous < .3),
    ))
    return np.column_stack((
        grid, (grid[:, :, None] * evidence[:, None, :]).reshape(len(grid), -1),
        grid[:, :3] * features["vact"][:, None], levels, features["tick"] == 0, context,
        (grid[:, :2, None] * context[:, None, :]).reshape(len(grid), -1),
    ))
