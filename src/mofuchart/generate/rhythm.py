"""Select grid-aligned attacks independently for each difficulty."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from random import Random

import numpy as np

from mofuchart.analysis.models import Analysis
from mofuchart.difficulty import Difficulty, peak_count
from mofuchart.profiles import Profile

from .models import Event


def candidates(analysis: Analysis, difficulty: Difficulty, profile: Profile, rng: Random):
    beats = np.asarray(analysis.timing.beats)
    subdivisions = np.asarray(difficulty.subdivisions)
    grid = (beats[:-1, None] + np.diff(beats)[:, None] * subdivisions).ravel()
    bars = analysis.timing.downbeats
    starts = [section.start for section in analysis.sections]
    by_slot = {}
    if not len(grid):
        return []
    for onset in analysis.onsets:
        insertion = np.searchsorted(grid, onset.time)
        slot = min((max(0, insertion - 1), min(len(grid) - 1, insertion)),
                   key=lambda index: abs(grid[index] - onset.time))
        time = float(grid[slot])
        error = abs(time - onset.time)
        if not 0.05 <= time < analysis.duration - 0.035 or analysis.is_silent(time):
            continue
        tolerance = (0.098, 0.082, 0.070, 0.058, 0.054)[difficulty.rank]
        if error > tolerance:
            continue
        beat_index, sub_index = divmod(slot, len(subdivisions))
        subdivision = float(subdivisions[sub_index])
        bar_index = max(0, bisect_right(bars, time + 0.001) - 1)
        bar_start = bars[bar_index] if bars else 0
        section_index = max(0, bisect_right(starts, time) - 1)
        section = analysis.sections[section_index]
        activity = analysis.vocal_activity[analysis.frame(time)]
        vocal_strength = onset.vocal * min(1, activity * 1.8)
        melody_strength = onset.melody * (1 - 0.50 * activity)
        drum_strength = (0.65 * onset.percussion + 0.35 * onset.bass) * (1 - 0.38 * activity)
        score = 0.66 * onset.confidence + 0.54 * vocal_strength * profile.vocal_emphasis
        score += 0.48 * melody_strength * profile.instrumental_emphasis + 0.35 * drum_strength * profile.percussion
        score -= 0.20 * (error / tolerance) ** 1.5
        if subdivision == 0:
            score += (0.15, 0.14, 0.11, 0.07, 0.05)[difficulty.rank]
        elif subdivision != .5:
            score -= (0.23 if difficulty.rank == 2 else 0.075) / max(0.4, profile.complexity)
        if abs(time - bar_start) < 0.017:
            score += 0.13
        position = (time - section.start) / max(0.001, section.end - section.start)
        if position > 0.88 and time > bar_start + 0.1:
            score -= 0.14
        score += {"chorus": 0.09, "break": -0.10, "outro": -0.05}.get(section.label, 0)
        score += 0.09 * section.intensity + rng.uniform(0, 0.025)
        period = beats[beat_index + 1] - beats[beat_index]
        phase = round((time - bar_start) / max(0.01, period) * 12)
        section_bar = max(0, bar_index - max(0, bisect_right(bars, section.start + 0.001) - 1))
        event = Event(
            round(time * 1000), subdivision, bar_start, (section.cluster, section_bar), phase,
            section_index, onset.confidence, error, vocal_strength,
        )
        if slot not in by_slot or by_slot[slot][0] < score:
            by_slot[slot] = (score, event)
    repeats = Counter((event.motif, event.phase) for _, event in by_slot.values())
    return [
        (score + min(0.18, (repeats[event.motif, event.phase] - 1) * 0.08), event)
        for score, event in by_slot.values()
    ]


def fits_limits(times: list[int], time: int, difficulty: Difficulty) -> bool:
    index = bisect_left(times, time)
    if index and time - times[index - 1] < difficulty.min_gap_ms:
        return False
    if index < len(times) and times[index] - time < difficulty.min_gap_ms:
        return False
    local = times[bisect_right(times, time - 1000):bisect_left(times, time + 1000)] + [time]
    return peak_count(local, 1000) <= difficulty.peak and peak_count(local, 500) <= difficulty.burst


def select_rhythm(analysis: Analysis, difficulty: Difficulty, profile: Profile, rng: Random) -> list[Event]:
    ranked = sorted(candidates(analysis, difficulty, profile, rng), key=lambda item: -item[0])
    active_duration = analysis.duration - sum(end - start for start, end in analysis.silence)
    target = round(active_duration * difficulty.target_nps * profile.density)
    accepted = {}
    times = []
    per_bar = defaultdict(int)
    def accept(event: Event):
        if event.time in accepted:
            return
        if not fits_limits(times, event.time, difficulty):
            return
        section = analysis.sections[event.section]
        bar_duration = 60 * analysis.timing.meter / analysis.timing.bpm
        limit = max(2, round(difficulty.target_nps * bar_duration * profile.density * (
            1.33 if section.label == "chorus" else 1.15
        )))
        if per_bar[event.bar_start] >= limit:
            return
        times.insert(bisect_left(times, event.time), event.time)
        accepted[event.time] = event
        per_bar[event.bar_start] += 1

    # Preserve a modest share of clear syncopated attacks so a succession of
    # loud kicks does not crowd all the eighth notes out of Normal.
    offbeat_target = round(target * (0, .12, .20, .25, .30)[difficulty.rank] * min(1.5, profile.complexity))
    for _, event in ranked:
        if len(times) >= offbeat_target:
            break
        if event.subdivision and event.strength >= 0.40 and event.error <= 0.05:
            accept(event)
    for _, event in ranked:
        if len(times) >= target:
            break
        accept(event)
    return [accepted[time] for time in times]
