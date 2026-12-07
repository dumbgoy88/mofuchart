"""Rank measured attacks, then build a nested rhythm ladder."""

from bisect import bisect_left, bisect_right, insort
from collections import Counter
from math import log2
from random import Random

import numpy as np

from mofuchart.analysis.models import Analysis
from mofuchart.difficulty import Difficulty, peak_count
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


def beat_grids(analysis: Analysis, beats: np.ndarray, *, vocals_only=False) -> np.ndarray:
    """Classify each beat as binary (16ths) or ternary (triplets) from its raw attacks.

    Every attack inside a beat votes for the grid that explains it with a clear
    margin. Charting one grid per beat avoids figures such as 2.33 then 2.75,
    which no musician would play inside a single beat.
    """
    count = max(0, len(beats) - 1)
    if not count:
        return np.zeros(0, dtype=bool)
    if vocals_only:
        attacks = [(time, 1.3 * strength) for time, strength in analysis.stem_onsets["vocals"]]
    else:
        attacks = [(on.time, on.confidence) for on in analysis.onsets]
        for stem, values in analysis.stem_onsets.items():
            weight = 1.3 if stem == "vocals" else 1.
            attacks.extend((time, weight * strength) for time, strength in values)
    if not attacks:
        return np.zeros(count, dtype=bool)
    times, weights = map(np.asarray, zip(*attacks))
    index = np.searchsorted(beats, times, side="right") - 1
    inside = (index >= 0) & (index < count)
    times, weights, index = times[inside], weights[inside], index[inside]
    period = np.diff(beats)[index]
    fraction = (times - beats[index]) / period
    binary = np.min(abs(fraction[:, None] - np.array([.25, .5, .75])), axis=1)
    ternary = np.min(abs(fraction[:, None] - np.array([1/3, 2/3])), axis=1)
    inner = (fraction > .12) & (fraction < .88)
    votes = np.zeros((count, 2))
    for column, vote in enumerate((inner & (binary + .025 < ternary), inner & (ternary + .025 < binary))):
        np.add.at(votes[:, column], index[vote], weights[vote])
    return votes[:, 1] > np.maximum(.6, 1.5 * votes[:, 0])


def swing_share(pool) -> float:
    """Share of beats with off-beat material that sit on a triplet grid."""
    beats = {}
    for event, _ in pool:
        if event.subdivision:
            beats[int(event.beat)] = event.ternary
    return sum(beats.values()) / len(beats) if beats else 0.


def source_of(contributions: dict, voicing: bool) -> str:
    """The stem that motivated a slot. While the voice sings, a clear vocal
    attack names the slot even if a drum hit coincides with it."""
    strongest = max(contributions, key=contributions.get)
    if voicing and contributions["vocals"] >= max(.12, .45 * contributions[strongest]):
        return "vocals"
    return strongest


def instrumental_gaps(analysis: Analysis, beats: np.ndarray) -> list[tuple[float, float]]:
    quiet = np.array(analysis.vocal_activity) < .16
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
    windows = []
    for a, b in zip(edges[::2], edges[1::2]):
        start, end = a * analysis.feature_step, min(analysis.duration, b * analysis.feature_step)
        first, last = np.interp([start, end], beats, np.arange(len(beats)))
        if last - first >= 2 * analysis.timing.meter:
            windows.append((start, end))
    return windows


def quantize_syllables(analysis, grid, ternary_beats):
    """Give each nucleus one fine-grid slot and, where supported, an eighth anchor."""
    sub = np.tile(SUBDIVISIONS, len(ternary_beats))
    triplet = (sub == 1/3) | (sub == 2/3)
    valid = (sub == 0) | (triplet == np.repeat(ternary_beats, len(SUBDIVISIONS)))
    fine = np.flatnonzero(valid)
    eighths = np.flatnonzero(valid & ((sub == 0) | (sub == .5)))
    grids = [(True, fine, grid[fine]), (False, eighths, grid[eighths])]
    slots = {}
    for index, part in enumerate(analysis.syllables):
        for primary, choices, times in grids:
            i = np.searchsorted(times, part.time)
            nearest = choices[max(0, i - 1):i + 1]
            slot = int(min(nearest, key=lambda cell: abs(grid[cell] - part.time)))
            error = abs(grid[slot] - part.time)
            if error > .0495:
                continue
            # A true eighth takes priority when nearby sixteenths collapse
            # into the same slot. Resolve same-grid collisions by salience.
            score = (.90 * primary + .44 * part.word_start + .22 * part.stressed
                     + .22 * part.phrase_edge + .47 * part.confidence - 8 * error)
            if slot not in slots or score > slots[slot][0]:
                slots[slot] = (score, index, primary, error)
    return slots


def candidates(analysis: Analysis, profile: Profile, rng: Random) -> list[tuple[Event, float]]:
    beats = np.asarray(analysis.timing.beats)
    grid = (beats[:-1, None] + np.diff(beats)[:, None] * SUBDIVISIONS).ravel()
    if not grid.size:
        return []
    vocal_mode = profile.note_source == "vocals"
    measured_syllables = vocal_mode and analysis.syllables is not None
    ternary_beats = beat_grids(analysis, beats, vocals_only=vocal_mode)
    syllable_slots = quantize_syllables(analysis, grid, ternary_beats) if measured_syllables else {}
    gaps = instrumental_gaps(analysis, beats) if vocal_mode else []
    evidence = np.zeros((len(grid), 6))
    errors = np.full_like(evidence, np.inf)

    def register(time, strengths):
        i = np.searchsorted(grid, time)
        for slot in range(max(0, i - 4), min(len(grid), i + 4)):
            error = abs(grid[slot] - time)
            # Leave half a millisecond for the editor's timestamp rounding.
            if error > .0495:
                continue
            # The same attack can propose more than one metrical interpretation.
            # Prefer the closest one and reduce the chance of charting two echoes.
            weight = np.exp(-.5 * (error / .032) ** 2)
            np.maximum(evidence[slot], weight * np.asarray(strengths), out=evidence[slot])
            errors[slot] = np.minimum(errors[slot], np.where(strengths > 0, error, np.inf))

    separated = bool(analysis.stem_onsets)
    for onset in (() if vocal_mode else analysis.onsets):
        confidence = onset.confidence
        strengths = (0., 0., 0., 0.) if separated else (
            onset.vocal * .76, onset.percussion * .73, onset.melody * .64, onset.bass * .65,
        )
        register(onset.time, np.array((confidence, *strengths, 0.)))
    for column, stem in enumerate(("vocals", "drums", "other", "bass"), 1):
        if vocal_mode and stem not in ("vocals", "other"):
            continue
        if measured_syllables and stem == "vocals":
            continue
        for time, strength in analysis.stem_onsets.get(stem, ()):
            if vocal_mode and stem == "other" and not any(start <= time < end for start, end in gaps):
                continue
            weights = np.zeros(6)
            weights[column] = strength
            register(time, weights)
    # Voiced note changes sometimes have no transient at all (legato singing).
    previous_pitch = last_step = None
    stride = max(1, round(.023 / analysis.feature_step))
    for frame in (() if measured_syllables else range(0, len(analysis.intensity), stride)):
        time = frame * analysis.feature_step
        pitch = analysis.pitch[frame] if analysis.is_vocal(time) else None
        if pitch and previous_pitch:
            change = 12 * log2(pitch / previous_pitch)
            if abs(change) >= 1.15 and (last_step is None or time - last_step >= .092):
                if analysis.is_vocal(time + .043) and not analysis.is_silent(time):
                    register(time - .012, np.array((0, 0, 0, 0, 0, min(1, abs(change) / 3))))
                    last_step = time
        previous_pitch = pitch

    for slot, (_, index, _, error) in syllable_slots.items():
        evidence[slot, 1] = analysis.syllables[index].confidence
        errors[slot, 1] = error

    bars = analysis.timing.downbeats
    starts = [s.start for s in analysis.sections]
    result = []
    for slot in np.flatnonzero(np.isfinite(errors).any(axis=1)):
        time = float(grid[slot])
        if not .04 <= time < analysis.duration - .035 or analysis.is_silent(time):
            continue
        i, sub = divmod(int(slot), len(SUBDIVISIONS))
        beat_part = SUBDIVISIONS[sub]
        on_triplet = beat_part in (1/3, 2/3)
        if beat_part and on_triplet != bool(ternary_beats[i]):
            continue
        bar = max(0, bisect_right(bars, time + .003) - 1)
        bar_start = bars[bar] if bars else 0.
        section_index = max(0, bisect_right(starts, time + .003) - 1)
        section = analysis.sections[section_index]
        section_bar = max(0, bar - max(0, bisect_right(bars, section.start + .003) - 1))
        period = float(beats[i + 1] - beats[i])
        bar_beat = np.searchsorted(beats, bar_start - .003)
        if bar_start < beats[0] - .003:
            bar_beat = round((bar_start - beats[0]) / (beats[1] - beats[0]))
        phase = round((i - bar_beat + beat_part) * 12)
        mix, voice, drums, melody, bass, pitch_attack = map(float, evidence[slot])
        voicing = analysis.is_vocal(time + .045)
        if not voicing:
            pitch_attack = 0.
        fill = vocal_mode and not voice and not pitch_attack
        if vocal_mode:
            if fill and (beat_part or not any(start <= time < end for start, end in gaps)):
                continue
            if not fill:
                melody = 0.
        vocal = voice * (1. if voicing or slot in syllable_slots else .27)
        percussion = .72 * drums + .28 * bass
        activity = analysis.intensity[analysis.frame(time + .045)]
        phrase_start = voicing and not analysis.is_vocal(time - .19)
        drum_stem = "drums" if .72 * drums >= .28 * bass else "bass"
        contributions = {
            "mix": .29 * mix, "vocals": .75 * profile.vocal_emphasis * vocal,
            "other": .49 * profile.instrumental_emphasis * melody * (.72 if voicing else 1.),
            drum_stem: .50 * profile.percussion * percussion * (.55 if voicing and separated else 1.),
            "pitch": .34 * pitch_attack,
        }
        if not any(contributions.values()):
            continue
        score = sum(contributions.values()) + .10 * activity
        score += .09 * phrase_start + .055 * (phase == 0) + rng.uniform(0., .024)
        if vocal_mode:
            source = "other" if fill else "vocals" if voice else "pitch"
        else:
            source = source_of(contributions, voicing)
        source_column = ("mix", "vocals", "drums", "other", "bass", "pitch").index(source)
        error = float(errors[slot, source_column])
        score -= .10 * min(1., error / .05)
        event = Event(round(time * 1000), beat_part, bar_start, (section.cluster, section_bar), phase,
                      section_index, max(mix, vocal, percussion, melody), error, vocal,
                      beat=i + beat_part, period=1000 * period, pitch=analysis.melody_at(time + .064),
                      pitch_change=pitch_attack, accent=percussion, gesture_start=phrase_start,
                      source=source, ternary=bool(ternary_beats[i]), melodic_attack=melody,
                      pitch_error=float(errors[slot, 5]) if pitch_attack else None,
                      instrumental_fill=fill)
        if slot in syllable_slots:
            _, event.syllable_index, event.syllable_primary, _ = syllable_slots[slot]
        result.append((event, score))
    # A phase heard in multiple audio occurrences becomes a more useful anchor.
    recurrence = Counter((e.motif, e.phase) for e, s in result if s >= .47)
    return [(e, s + .10 * min(2, max(0, recurrence[e.motif, e.phase] - 1))) for e, s in result]


# Per tier: bonus for a vocal-led slot, penalty for an instrumental slot
# while the voice sings, penalty for any slot in a vocal gap.
VOCAL_LEAD = ((.37, .46, .10), (.37, .46, .10), (.35, .44, .10), (.32, .42, .04), (.30, .40, .03))
SIXTEENTH_CAP = (0., 0., 0., .09, .085)
# Relative density of instrumental stretches (no voice) by tier.
GAP_DENSITY = (.65, .65, .70, .80, .85)


def voiced_share(analysis: Analysis, start: float, end: float) -> float:
    if end <= start:
        return 0.
    a, b = analysis.frame(start), analysis.frame(end)
    values = analysis.vocal_activity[a:b]
    return sum(v >= .16 for v in values) / max(1, len(values))


def thin_fills(pool, anchors, spacing):
    """Keep melody attacks at least a beat apart (two beats through Hard)."""
    fills = [event.beat for event in anchors if event.instrumental_fill]
    keep = {event.time for event in anchors}
    for event, _ in sorted(pool, key=lambda pair: -pair[1]):
        if event.instrumental_fill and all(abs(event.beat - beat) >= spacing for beat in fills):
            fills.append(event.beat)
            keep.add(event.time)
    return [(event, score) for event, score in pool if not event.instrumental_fill or event.time in keep]


def select_rhythm(analysis: Analysis, difficulty: Difficulty, profile: Profile, pool,
                  anchors: list[Event], density: float) -> list[Event]:
    rank = difficulty.rank
    prior = PRIORS[rank]
    # Arcade priors govern changes to IOIs, not repeating measure templates.
    # Official charts use triplets almost only in swung songs (per-tier median
    # triplet share is zero, p90 ~39%). Hard keeps them for clearly swung music.
    vocal_mode = profile.note_source == "vocals"
    measured_syllables = vocal_mode and analysis.syllables is not None
    anchor_times = {event.time for event in anchors}
    triplets = rank >= 3 or (rank == 2 and not vocal_mode and swing_share(pool) >= .25)
    allowed = [(e, s) for e, s in pool if e.subdivision in difficulty.subdivisions
               and (triplets or e.subdivision not in (1/3, 2/3))
               and (rank < 3 or e.syllable_primary or e.time in anchor_times)
               and (rank != 0 or e.subdivision == 0 or (analysis.stem_onsets and e.vocal > .50))]
    if vocal_mode:
        allowed = thin_fills(allowed, anchors, 2 if rank <= 2 else 1)
    elif analysis.stem_onsets.get("vocals"):
        # Keep syllables and countermelodies in sung phrases. Percussion
        # alone can mark a strong downbeat or fill a gap in the singing.
        percussion_only = {e.time for e, _ in allowed if analysis.is_vocal(e.time / 1000 + .045)
                           and max(e.vocal, e.pitch_change) < .12
                           and e.melodic_attack < (.32 if rank <= 2 else .24)}
        allowed = [(e, s - .44 if e.time in percussion_only else s) for e, s in allowed
                   if e.time not in percussion_only or (e.phase == 0 and e.accent >= .65)]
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
    factor = (.22, .30, .40, .42, .42)[rank]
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
            if analysis.stem_onsets.get("vocals"):
                # Instrumental stretches get fewer notes than sung ones.
                weight *= GAP_DENSITY[rank] + (1 - GAP_DENSITY[rank]) * voiced_share(analysis, start, end)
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
         -(.17 if rank == 2 else .24 if e.subdivision in (.25, .75) else .14) / max(.5, profile.complexity))
        for e in events
    ])
    # Follow the vocal line. Official Hard and below chart the sung melody
    # simplified to the tier's grid; drums and other instruments only fill
    # the gaps between sung phrases, and sparingly. Higher tiers add more
    # instrumental detail, but the voice still leads.
    sung = np.array([analysis.is_vocal(e.time / 1000 + .045) for e in events])
    voice = np.array([min(1., (e.vocal + .5 * e.pitch_change * s) / .45) for e, s in zip(events, sung)])
    lead, cover, fill = VOCAL_LEAD[rank]
    if analysis.stem_onsets.get("vocals"):
        scores += lead * voice - cover * sung * (1 - voice) - fill * ~sung
    syllable_ids = np.array([-1 if e.syllable_index is None else e.syllable_index for e in events])
    if measured_syllables:
        for i in np.flatnonzero(syllable_ids >= 0):
            part = analysis.syllables[syllable_ids[i]]
            scores[i] += (
                (1.10, .86, .82, .31, .31)[rank] * part.word_start
                + (.73, .60, .31, .17, .17)[rank] * part.stressed
                + .24 * part.phrase_edge + .34 * events[i].syllable_primary - 6.5 * events[i].error
            )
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
    # Official 2 s peaks are 2.0-2.3x the chart average: let busy passages
    # collect runs and leave quieter ones open.
    # Easy to Hard keep a steadier flow: a sung passage may be about 1.5x the
    # average, not every syllable of a busy line.
    low, span = ((.55, 1.0), (.55, 1.0), (.55, 1.0), (.30, 1.55), (.30, 1.55))[rank]
    local_goal = np.maximum(2.5, 8 * period * density * (low + span * activity_bias))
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
        if syllable_ids[index] >= 0:
            enabled[syllable_ids == syllable_ids[index]] = False
        for window, limit in [(500, difficulty.burst), (1000, difficulty.peak),
                              (2000, round(prior.peak_2s * 2)), (4000, round(prior.peak_4s * 4))]:
            for start in range(max(0, i - limit + 1), min(i + 1, len(selected) - limit + 1)):
                low, high = selected[start], selected[start + limit - 1]
                if high - low < window:
                    a, b = np.searchsorted(times, (high - window + 1, low + window))
                    enabled[a:b] = False

    for anchor in anchors:
        add(assigned[anchor.time])

    # Reserve a simple melodic hit in each fill bar that has an eligible
    # attack, even when the global selection favors dense vocal passages.
    fixed = set(accepted)
    filled_bars = {events[i].bar_start for i in accepted if events[i].instrumental_fill}
    for i in sorted((i for i, e in enumerate(events) if e.instrumental_fill), key=lambda i: -scores[i]):
        if len(accepted) >= target:
            break
        event = events[i]
        if enabled[i] and event.bar_start not in filled_bars:
            add(i)
            fixed.add(i)
            filled_bars.add(event.bar_start)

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
            else:
                # Sixteenth gaps stay near the official share (Extreme pooled
                # 9.7%, median chart 4.3%) even where the voice runs in 16ths.
                share = np.mean(np.diff(current) < .3) if len(current) > 1 else 0.
                if share >= SIXTEENTH_CAP[rank]:
                    selection -= 1.2 * ((beats - before < .3) | (after - beats < .3))
            # Official phrases (runs without a ~1 beat rest) rarely exceed the
            # p90 length. Long unbroken runs read as a stream, not a gesture.
            breaks = np.concatenate(([0], np.cumsum(np.diff(current) >= .96)))
            run_length = np.bincount(breaks)[breaks]
            join_left = valid_before & (beats - before < .96)
            join_right = valid_after & (after - beats < .96)
            left_run = np.where(join_left, run_length[np.maximum(0, insertion - 1)], 0)
            right_run = np.where(join_right, run_length[np.minimum(insertion, len(current) - 1)], 0)
            same_run = join_left & join_right & (
                breaks[np.maximum(0, insertion - 1)] == breaks[np.minimum(insertion, len(current) - 1)])
            merged = np.where(same_run, left_run + 1, left_run + right_run + 1)
            excess = np.maximum(0, merged - prior.gesture_p90)
            selection -= np.minimum(1.4, .16 * excess + .04 * excess ** 2)
            enabled &= merged <= 2 * prior.gesture_p90 + 1
            selection += np.fromiter(
                (.28 * motif_hits[key] / (repeated[key] - 1) if repeated[key] > 1 else 0 for key in keys),
                float, count=len(keys),
            )
        if not enabled.any():
            break
        add(int(np.argmax(np.where(enabled, selection, -np.inf))))
    if not measured_syllables:
        accepted = align_repeats(analysis, difficulty, events, np.asarray(base_scores), accepted, fixed)
    return [events[index] for index in accepted]


def section_bars(events) -> Counter:
    bars = Counter()
    for e in events:
        bars[e.section] = max(bars[e.section], e.motif[1] + 1)
    return bars


def align_repeats(analysis: Analysis, difficulty: Difficulty, events, scores, accepted, anchors):
    """Copy the first occurrence's rhythm onto later occurrences of the same section cluster.

    A slot is copied only if the repeat has its own measured attack at the same
    bar and phase (the pool contains no slot without one). Repeats whose audio
    supports fewer than 60% of the reference onsets are left alone. Lower-tier
    anchors are always retained so the difficulty ladder stays nested.
    """
    rank = difficulty.rank
    prior = PRIORS[rank]
    slots = {(e.section, e.motif[1], e.phase): i for i, e in enumerate(events)}
    bars = section_bars(events)
    occurrences = {}
    for index, section in enumerate(analysis.sections):
        occurrences.setdefault(section.cluster, []).append(index)
    chosen = set(accepted)
    for indexes in occurrences.values():
        reference = next((i for i in indexes if any(events[j].section == i for j in chosen)), None)
        for repeat in indexes:
            if reference is None or repeat <= reference:
                continue
            limit = min(bars[reference], bars[repeat])
            wanted = [(e.motif[1], e.phase) for e in (events[j] for j in chosen)
                      if e.section == reference and e.motif[1] < limit]
            available = [slots[repeat, bar, phase] for bar, phase in wanted if (repeat, bar, phase) in slots]
            if len(wanted) < 4 or len(available) < .6 * len(wanted):
                continue
            current = [j for j in chosen if events[j].section == repeat and events[j].motif[1] < limit]
            kept = (chosen - set(current)) | (set(current) & anchors)
            order = sorted(set(available) - kept, key=lambda j: -scores[j])
            leftovers = sorted(set(current) - set(available) - anchors, key=lambda j: -scores[j])
            times = sorted(events[j].time for j in kept)
            beats = sorted(events[j].beat for j in kept)
            added = 0
            goal = round(.92 * len(current)) - len(set(current) & anchors)
            for j in order + leftovers:
                if j in leftovers and added >= goal:
                    break
                if fits(events[j], times, beats, difficulty, prior):
                    kept.add(j)
                    insort(times, events[j].time)
                    insort(beats, events[j].beat)
                    added += 1
            chosen = kept
    return sorted(chosen, key=lambda j: events[j].time)


def fits(event, times, beats, difficulty, prior) -> bool:
    i = bisect_left(times, event.time)
    if (i < len(times) and times[i] - event.time < difficulty.min_gap_ms) or (
            i and event.time - times[i - 1] < difficulty.min_gap_ms):
        return False
    k = bisect_left(beats, event.beat)
    if (k < len(beats) and beats[k] - event.beat < .239) or (k and event.beat - beats[k - 1] < .239):
        return False
    for window, limit in [(500, difficulty.burst), (1000, difficulty.peak),
                          (2000, round(prior.peak_2s * 2)), (4000, round(prior.peak_4s * 4))]:
        local = times[bisect_left(times, event.time - window):bisect_right(times, event.time + window)]
        if peak_count(local + [event.time], window) > limit:
            return False
    return True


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
