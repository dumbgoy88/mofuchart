"""Rank measured attacks, then build a nested rhythm ladder."""

from bisect import bisect_left, bisect_right
from collections import Counter
from math import log2
from random import Random

import numpy as np

from mofuchart.analysis.models import Analysis
from mofuchart.difficulty import Difficulty
from mofuchart.priors import PRIORS
from mofuchart.profiles import Profile

from .models import Event

SUBDIVISIONS = (0, .25, 1/3, .5, 2/3, .75)


def gap_classes(gaps):
    gaps = np.asarray(gaps)
    return np.select(
        [abs(gaps - .25) <= .041, (abs(gaps - 1/3) <= .041) | (abs(gaps - 2/3) <= .041),
         abs(gaps - .5) <= .041, abs(gaps - .75) <= .041, abs(gaps - 1) <= .041, gaps > 1.041],
        [0, 1, 2, 3, 4, 5], default=6,
    )


def candidates(analysis: Analysis, profile: Profile, rng: Random) -> list[tuple[Event, float]]:
    beats = np.asarray(analysis.timing.beats)
    grid = (beats[:-1, None] + np.diff(beats)[:, None] * SUBDIVISIONS).ravel()
    if not grid.size:
        return []
    evidence = np.zeros((len(grid), 6))
    errors = np.full(len(grid), np.inf)

    def register(time, strengths):
        i = np.searchsorted(grid, time)
        for slot in range(max(0, i - 4), min(len(grid), i + 4)):
            error = abs(grid[slot] - time)
            if error > .066:
                continue
            # The same attack can propose more than one metrical interpretation.
            # Prefer the closest one and reduce the chance of charting two echoes.
            weight = np.exp(-.5 * (error / .032) ** 2)
            np.maximum(evidence[slot], weight * np.asarray(strengths), out=evidence[slot])
            errors[slot] = min(errors[slot], error)

    separated = bool(analysis.stem_onsets)
    for onset in analysis.onsets:
        confidence = onset.confidence
        register(onset.time, (confidence, onset.vocal * (.34 if separated else .76),
                              onset.percussion * .73, onset.melody * .64, onset.bass * .65, 0))
    for column, stem in enumerate(("vocals", "drums", "other", "bass"), 1):
        for time, strength in analysis.stem_onsets.get(stem, ()):
            weights = [0.] * 6
            weights[column] = strength
            register(time, weights)
    # Voiced note changes sometimes have no transient at all (legato singing).
    previous_pitch = last_step = None
    stride = max(1, round(.023 / analysis.feature_step))
    for frame in range(0, len(analysis.intensity), stride):
        time = frame * analysis.feature_step
        pitch = analysis.melody_at(time)
        if pitch and previous_pitch:
            change = 12 * log2(pitch / previous_pitch)
            if abs(change) >= 1.15 and (last_step is None or time - last_step >= .092):
                if analysis.melody_at(time + .043) and not analysis.is_silent(time):
                    register(time - .012, (0, 0, 0, 0, 0, min(1, abs(change) / 3)))
                    last_step = time
        previous_pitch = pitch

    bars = analysis.timing.downbeats
    starts = [s.start for s in analysis.sections]
    result = []
    for slot in np.flatnonzero(np.isfinite(errors)):
        time = float(grid[slot])
        if not .04 <= time < analysis.duration - .035 or analysis.is_silent(time):
            continue
        i, sub = divmod(int(slot), len(SUBDIVISIONS))
        beat_part = SUBDIVISIONS[sub]
        bar = max(0, bisect_right(bars, time + .003) - 1)
        bar_start = bars[bar] if bars else 0.
        section_index = max(0, bisect_right(starts, time + .003) - 1)
        section = analysis.sections[section_index]
        section_bar = max(0, bar - max(0, bisect_right(bars, section.start + .003) - 1))
        period = float(beats[i + 1] - beats[i])
        phase = round((time - bar_start) / period * 12)
        mix, voice, drums, melody, bass, pitch_attack = map(float, evidence[slot])
        voicing = analysis.is_vocal(time + .045)
        vocal = voice * (1. if voicing else .27)
        melody *= .56 if voicing else 1.
        drums = .72 * drums + .28 * bass
        activity = analysis.intensity[analysis.frame(time + .045)]
        phrase_start = voicing and not analysis.is_vocal(time - .19)
        score = .29 * mix + .75 * profile.vocal_emphasis * vocal
        score += .49 * profile.instrumental_emphasis * melody + .50 * profile.percussion * drums
        score += (.27 if voicing else .16) * pitch_attack + .10 * activity
        score += .09 * phrase_start + .055 * (phase == 0) + rng.uniform(0., .024)
        score -= .10 * min(1., errors[slot] / .05)
        event = Event(round(time * 1000), beat_part, bar_start, (section.cluster, section_bar), phase,
                      section_index, max(mix, vocal, drums, melody), float(errors[slot]), vocal,
                      beat=i + beat_part, period=1000 * period, pitch=analysis.melody_at(time + .064),
                      pitch_change=pitch_attack, accent=drums, gesture_start=phrase_start)
        result.append((event, score))
    # A phase heard in multiple audio occurrences becomes a more useful anchor.
    recurrence = Counter((e.motif, e.phase) for e, s in result if s >= .47)
    return [(e, s + .10 * min(2, max(0, recurrence[e.motif, e.phase] - 1))) for e, s in result]


def select_rhythm(analysis: Analysis, difficulty: Difficulty, profile: Profile, pool,
                  anchors: list[Event], density: float) -> list[Event]:
    rank = difficulty.rank
    prior = PRIORS[rank]
    # Arcade priors govern changes to IOIs, not repeating measure templates.
    allowed = [(e, s) for e, s in pool if e.subdivision in difficulty.subdivisions
               and (rank != 0 or e.subdivision == 0 or (analysis.stem_onsets and e.vocal > .50))]
    if not allowed:
        return []
    events, base_scores = zip(*allowed, strict=True)
    times = np.array([e.time for e in events])
    beats = np.array([e.beat for e in events])
    period = 60 / analysis.timing.bpm
    target = max(len(anchors), round(density * analysis.duration))
    # Each insertion sees the actual interval it splits and its neighborhood
    # density. Soft budgets create peaks and rests without stamping a bar pattern.
    target_gaps = np.asarray(prior.gaps)
    factor = (.18, .23, .28, .25, .25)[rank]
    sections = np.array([e.section for e in events])
    window = np.array([0 if e.time < 250 * analysis.duration else 2 if e.time >= 750 * analysis.duration else 1
                       for e in events])
    regions = sections * 3 + window
    region_sizes = []
    for part in analysis.sections:
        for i, (begin, finish) in enumerate(zip((0., .25, .75), (.25, .75, 1.))):
            start, end = max(part.start, begin * analysis.duration), min(part.end, finish * analysis.duration)
            active = max(0., end - start - sum(max(0., min(end, b) - max(start, a)) for a, b in analysis.silence))
            weight = (1.04, 1., prior.finale)[i]
            if part.label == "chorus":
                weight *= prior.highlight
            region_sizes.append(active * weight)
    region_sizes = np.asarray(region_sizes)
    region_targets = np.maximum(1., target * region_sizes / max(1., region_sizes.sum()))
    region_load = np.zeros(len(region_sizes))
    scores = np.array(base_scores)
    scores += np.array([
        (0.29, .17, .07, .035, .035)[rank] if e.subdivision == 0 else
        (-.07 if e.subdivision == .5 and rank == 0 else .02 if e.subdivision == .5 else
         -(.17 if rank == 2 else .14) / max(.5, profile.complexity))
        for e in events
    ])
    enabled = np.ones(len(events), dtype=bool)
    selected, accepted = [], []
    motif_hits = Counter()
    occupancy = np.zeros(len(events))
    left = np.searchsorted(beats, beats - 4.)
    right = np.searchsorted(beats, beats + 4., side="right")
    assigned = {e.time: i for i, e in enumerate(events)}
    # Let attack-rich windows collect longer runs and leave space elsewhere.
    # Quantile-normalizing distinguishes repeated syllable bursts even in a
    # loud, mastered track with little variation in mix RMS.
    beat_cells = np.floor(beats).astype(int)
    activity = np.bincount(beat_cells, weights=np.maximum(0, scores - .36))
    buildup = np.convolve(activity, [.25, .50, 1., .50, .25], mode="full")[2:2 + len(activity)][beat_cells]
    activity_bias = np.zeros(len(events))
    for section_id in set(sections):
        inside = sections == section_id
        lo, hi = np.quantile(buildup[inside], (.15, .94))
        activity_bias[inside] = np.clip((buildup[inside] - lo) / max(.15, hi - lo), 0, 1)
    local_goal = np.maximum(2.5, 8 * period * density * (.52 + .99 * activity_bias))
    scores += .11 * activity_bias

    def add(index):
        time = int(times[index])
        i = bisect_left(selected, time)
        selected.insert(i, time)
        accepted.insert(i, index)
        motif_hits[events[index].motif, events[index].phase] += 1
        occupancy[left[index]:right[index]] += 1
        region_load[regions[index]] += 1
        a, b = np.searchsorted(times, (time - difficulty.min_gap_ms + 1, time + difficulty.min_gap_ms))
        enabled[a:b] = False
        for window, limit in [(500, difficulty.burst), (1000, difficulty.peak),
                              (2000, round(prior.peak_2s * 2)), (4000, round(prior.peak_4s * 4))]:
            for start in range(max(0, i - limit + 1), min(i + 1, len(selected) - limit + 1)):
                low, high = selected[start], selected[start + limit - 1]
                if high - low < window:
                    a, b = np.searchsorted(times, (high - window + 1, low + window))
                    enabled[a:b] = False

    for anchor in anchors:
        add(assigned[anchor.time])

    keys = [(e.motif, e.phase) for e in events]
    repeated = Counter(keys)
    while len(accepted) < target and enabled.any():
        selection = scores - .42 * (occupancy / local_goal) ** 2
        selection -= 1.19 * (region_load[regions] / region_targets[regions]) ** 2
        if accepted:
            current = beats[accepted]
            insertion = np.searchsorted(current, beats)
            before = np.where(insertion > 0, current[np.maximum(0, insertion - 1)], -1000.)
            after = np.where(insertion < len(current), current[np.minimum(insertion, len(current) - 1)], 10000.)
            valid_before, valid_after = insertion > 0, insertion < len(current)
            have = np.bincount(gap_classes(np.diff(current)), minlength=7)
            deficit = np.clip((target_gaps - have / max(1, len(current) - 1)) / np.maximum(.05, target_gaps), -1.5, 1.)
            selection += factor * (
                valid_before * deficit[gap_classes(beats - before)] + valid_after * deficit[gap_classes(after - beats)]
                - (valid_before & valid_after) * deficit[gap_classes(after - before)]
            )
            # Do not use almost coincident ternary and straight slots as two hits.
            enabled &= (beats - before >= .239) & (after - beats >= .239)
            if rank < 3:
                selection -= (0.25 if rank == 0 else .10) * ((beats - before < .48) | (after - beats < .48))
            selection += np.fromiter(
                (.28 * motif_hits[key] / (repeated[key] - 1) if repeated[key] > 1 else 0 for key in keys),
                float, count=len(keys),
            )
        if not enabled.any():
            break
        add(int(np.argmax(np.where(enabled, selection, -np.inf))))
    return [events[index] for index in accepted]


def gestures(events: list[Event]):
    """Reset formations at musical breaths and gaps of approximately one beat."""
    if not events:
        return
    start = 0
    for i, (a, b) in enumerate(zip(events, events[1:]), 1):
        if b.beat - a.beat >= .96 or a.section != b.section or b.gesture_start:
            yield start, events[start:i]
            start = i
    yield start, events[start:]


def gesture_key(group):
    return group[0].motif, group[0].phase, tuple(round((b.beat - a.beat) * 12) for a, b in zip(group, group[1:]))
