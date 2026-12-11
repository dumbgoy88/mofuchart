"""Author melodic button words, optional holds, accented chords and slides."""

from bisect import bisect_left, bisect_right, insort
from collections import Counter
from math import log2
from random import Random

import numpy as np

from mofuchart.analysis.models import Analysis
from mofuchart.difficulty import Difficulty, jack_ok, peak_count
from mofuchart.priors import PRIORS
from mofuchart.profiles import Profile

from mofuchart.playfield import GAP_BINS, gap_bin

from .models import Event
from .rhythm import gesture_key, gestures

# Adjacent pairs on the controller diamond, covering 80% of official two-face chords.
BUTTON_RING = (0, 3, 2, 1)
# Rotations and reflections of the diamond. A repeated phrase keeps its button
# relationships (which faces repeat, which neighbor follows) under a new mapping.
SYMMETRIES = tuple(
    {BUTTON_RING[i]: BUTTON_RING[(sign * i + shift) % 4] for i in range(4)}
    for sign in (1, -1) for shift in range(4)
)
VOCAL_SOURCES = ("vocals", "pitch")
# Official probability that a single note changes face, by the gap before it
# (docs/research/mm_official_layout.md, rule 8). Easy to Hard keep one face
# through a phrase and change at rests.
CHANGE_BY_GAP = tuple(dict(zip(GAP_BINS, rates)) for rates in (
    (0., 0., .012, .034, .11, .255),
    (0., .004, .057, .10, .34, .62),
    (.002, .042, .176, .349, .633, .721),
    (.305, .345, .509, .622, .776, .766),
    (.587, .423, .593, .665, .784, .731),
))


def stem_attacks(analysis: Analysis) -> dict[str, list[float]]:
    """Clearly audible attacks per stem, used to end a sustain at the next syllable."""
    result = {}
    for stem, values in analysis.stem_onsets.items():
        if values:
            # Strong attacks only: Demucs stems also report consonants and
            # vibrato wobble. Instrumental stems keep only their accents.
            floor = float(np.quantile([s for _, s in values], .6 if stem == "vocals" else .85))
            result[stem] = sorted(t for t, s in values if s >= floor)
    if not result:
        # Without stems, only pitched attacks end a sustain; drum hits do not.
        result["mix"] = sorted(on.time for on in analysis.onsets
                               if on.confidence >= .2 and max(on.vocal, on.melody) > on.percussion)
    return result


def sustain_duration(event, analysis, attacks=None, *, use_vocal_stem=False):
    """Milliseconds the note's pitch holds steady with no new attack of its stem."""
    start = event.time / 1000
    if event.syllable_index is not None:
        part = analysis.syllables[event.syllable_index]
        return max(0., 1000 * (part.time + part.sustain - start)) if part.sustain else 0.
    vocal_stem = use_vocal_stem and event.source in VOCAL_SOURCES
    pitch = analysis.pitch[analysis.frame(start + .11)] if vocal_stem else analysis.melody_at(start + .11)
    if not pitch:
        return 0.
    # Use the originating instrument through the sustain, even if the vocalist
    # drops below the activity threshold on a held syllable.
    voiced = vocal_stem or analysis.is_vocal(start + .085) or not analysis.melody_pitch
    pitches = analysis.pitch if voiced else analysis.melody_pitch
    limit = min(1750, round((analysis.duration - start) * 1000))
    if attacks:
        stem = attacks.get("vocals" if voiced else "other") or attacks.get("mix") or []
        i = bisect_right(stem, start + .09)
        if i < len(stem):
            # A repeated syllable on one pitch is a new note, not a sustain.
            limit = min(limit, round((stem[i] - start) * 1000) - 40)
    in_tune = end = 0.
    for offset in range(120, limit, 35):
        seconds = start + offset / 1000
        value = pitches[analysis.frame(seconds)]
        if not value or abs(log2(value / pitch)) > .093 or analysis.is_silent(seconds):
            if offset - end > 85:
                break
            continue
        end = offset
        in_tune += 35
    return end if in_tune >= end * .69 else 0.


def in_syllable_run(events, i, analysis) -> bool:
    """Whether a note sits inside a sung run, where a slide would break the line."""
    e = events[i]
    before = e.beat - events[i - 1].beat if i else 99.
    after = events[i + 1].beat - e.beat if i + 1 < len(events) else 99.
    sung = e.source in VOCAL_SOURCES or analysis.is_vocal(e.time / 1000)
    return sung and before < .74 and after < .74


def choose_mechanics(events, analysis, difficulty, profile, rng):
    rank = difficulty.rank
    prior = PRIORS[rank]
    n = len(events)
    times = [e.time for e in events]
    attacks = stem_attacks(analysis)
    hard_vocals = rank == 2 and profile.note_source == "vocals"
    sustain = [
        float(e.guide_hold) if e.guide_hold > 0 else 0. if e.instrumental_fill else sustain_duration(
            e, analysis, attacks, use_vocal_stem=profile.note_source == "vocals",
        ) for e in events
    ]
    # A practical window can contain other actions. The serialization carries
    # no release timestamp for the arcade hold bonus.
    following = [times[i + 1] - times[i] if i + 1 < n else 10_000 for i in range(n)]
    scores = [
        duration / 950 + .20 * (e.pitch is not None) + .14 * e.vocal + rng.random() * .18
        + .25 * (following[i] < max(duration, 2.5 * e.period)) + 10 * (e.guide_hold > 0)
        for i, (e, duration) in enumerate(zip(events, sustain))
    ]
    hold_until = {}
    last_holds = []
    for i in sorted(range(n), key=scores.__getitem__, reverse=True):
        e = events[i]
        if len(hold_until) >= round(prior.holds * profile.holds * n) and e.guide_hold <= 0:
            break
        if e.guide_hold < 0:
            continue  # The player tapped this note short.
        if not e.guide_hold:
            if hard_vocals and i + 1 < n and events[i + 1].beat - e.beat < .96:
                continue
            if sustain[i] < max(390, 1.0 * e.period) or any(abs(e.time - t) < 610 for t in last_holds):
                continue
        end = e.time + round(sustain[i])
        if e.guide_hold > 0:
            e.kind, e.end_time = "SustainNote", min(end, times[i + 1] - 60 if i + 1 < n else end)
            hold_until[i] = e.end_time
            last_holds.append(e.time)
            continue
        if not profile.arcade_holds:
            end = min(end, times[i + 1] - 90 if i + 1 < n else end)
            if end - e.time < 390:
                continue
            e.kind, e.end_time = "SustainNote", end
        else:
            # Ask the word author to leave room for the bonus while the melody
            # sustains, extending to at least 2.5 beats when the chart permits.
            e.hold = True
            end = min(e.time + 1900, max(end, e.time + round(2.5 * e.period)))
        hold_until[i] = end
        last_holds.append(e.time)

    if hard_vocals:
        return hold_until, set()

    brightness = analysis.brightness
    slide_scores = []
    for i, e in enumerate(events):
        seconds = e.time / 1000
        span = max(.16, e.period / 1000)
        sweep = abs(brightness[analysis.frame(seconds + span)] - brightness[analysis.frame(seconds - .09)]) if brightness else 0.
        before, after = analysis.melody_at(seconds - .06), analysis.melody_at(seconds + span * .65)
        glide = min(1., abs(log2(after / before)) * 2.5) if before and after else 0.
        swell = max(0., analysis.intensity[analysis.frame(seconds + span * .50)]
                    - analysis.intensity[analysis.frame(seconds - .09)])
        gap_after = (events[i + 1].beat - e.beat) if i + 1 < n else 4.
        score = 2.6 * sweep + .8 * swell + .52 * glide + .18 * e.pitch_change + .24 * e.accent
        score += .22 * min(1., max(0., gap_after - .5))  # phrase ends and fills
        score -= .27 * e.vocal + .13 * (e.subdivision in (.25, .75))
        slide_scores.append(score + rng.random() * .15)
    slide_times = []
    chains = 0
    for i in sorted(range(n), key=slide_scores.__getitem__, reverse=True):
        if len(slide_times) >= round(prior.slides * profile.slides * n):
            break
        e = events[i]
        if e.instrumental_fill or i in hold_until or slide_scores[i] < .30 or any(abs(e.time - t) < 670 for t in slide_times):
            continue
        # Slides belong on sweeps, risers and phrase boundaries, never in the
        # middle of a sung syllable run.
        if in_syllable_run(events, i, analysis):
            continue
        if any(abs(e.time - t) < 750 for t in last_holds) and (rank < 3 or rng.random() < .55):
            continue
        # A chain occupies the thumb that plays face buttons. It ends before
        # the next action and never runs into silence.
        next_silence = next((a * 1000 for a, _ in analysis.silence if a * 1000 > e.time), analysis.duration * 1000)
        room = min(next_silence, times[i + 1] if i + 1 < n else analysis.duration * 1000) - e.time - 70
        if (chains < round(prior.chains * profile.slides * n) and slide_scores[i] > .48
                and room > e.period * .5):
            beats = rng.choices((.5, 1., 1.5, 2.), (1, 6, 2, .3))[0]
            e.chain_beats = min(beats, .125 * int(room / (.125 * e.period)))
            chains += e.chain_beats > 0
        e.buttons = (4 if (e.pitch and i and events[i-1].pitch and e.pitch < events[i-1].pitch) else 5,)
        slide_times.append(e.time)

    chord_indexes = set()
    accent_order = sorted(range(n), key=lambda i: (
        1.0 * events[i].accent + .54 * (events[i].subdivision == 0)
        + .28 * (events[i].phase == 0) + .25 * events[i].strength + rng.random() * .50
    ), reverse=True)
    for i in accent_order:
        if len(chord_indexes) >= round(prior.chords * profile.multi_notes * n):
            break
        e = events[i]
        if e.instrumental_fill or e.buttons[0] >= 4 or i in hold_until:
            continue
        if rank <= 2 and i and e.beat - events[i - 1].beat < .30:
            continue  # Hard sixteenth figures stay a single face to the end.
        if any(abs(e.time - events[j].time) < (220 if rank > 2 else 340) for j in chord_indexes):
            continue
        local = times[bisect_right(times, e.time - 1000):bisect_left(times, e.time + 1000)]
        if peak_count(local + [e.time], 1000) > difficulty.peak or peak_count(local + [e.time], 500) > difficulty.burst:
            continue
        insort(times, e.time)
        if not profile.arcade_holds and rank == 2:
            e.kind = "DoubleNote"
        chord_indexes.add(i)
    return hold_until, chord_indexes


def author_word(group, prior, rank, complexity, rng, remembered):
    if remembered and rng.random() < .67:
        return remembered
    changes = [0.]
    for a, b in zip(group, group[1:]):
        pitch_change = min(1.5, abs(log2(b.pitch / a.pitch)) * 5) if a.pitch and b.pitch else 0.
        changes.append(pitch_change + .44 * b.pitch_change + .11 * b.vocal)
    switches = [False] * len(group)
    returns = [None] * len(group)
    for start in range(0, len(group), 4):
        length = min(4, len(group) - start)
        if length == 4:
            weights = prior.words
            word = rng.choices(("AAAA", "AABB", "ABAB", "other"), weights)[0]
            if word == "ABAB":
                # The third and fourth hits return to the first two faces.
                returns[start + 2], returns[start + 3] = start, start + 1
            if word == "other":
                # Prefer a new face on a melodic boundary. Never force a switch
                # on every syllable or short note.
                edges = sorted(range(1, 4), key=lambda i: changes[start + i] + rng.random() * .8, reverse=True)
                for i in edges[:rng.choices((1, 2, 3), (4, 5, 1))[0]]:
                    switches[start + i] = True
            else:
                for i in range(1, 4):
                    switches[start + i] = word[i] != word[i - 1]
        else:
            for i in range(start + 1, start + length):
                rate = prior.switch * (.70 + .53 * min(1.8, changes[i])) * min(1.3, complexity)
                switches[i] = rng.random() < rate
        if start:
            switches[start] = rng.random() < prior.switch * .84
    return switches, returns


def repeat_mapping(rank, rng):
    """Face mapping for a repeated phrase. Official Extreme repeats keep the
    shape 64% of the time but the exact buttons only 3.2% of the time."""
    if rank <= 1 or (rank == 2 and rng.random() < .5) or rng.random() < .04:
        return SYMMETRIES[0]
    return rng.choice(SYMMETRIES[1:])


def assign_buttons(events: list[Event], analysis: Analysis, difficulty: Difficulty, profile: Profile, rng: Random):
    rank = difficulty.rank
    prior = PRIORS[rank]
    hold_until, chords = choose_mechanics(events, analysis, difficulty, profile, rng)
    words, used = {}, Counter()
    # Faces of each note in a cluster's first occurrence, keyed by bar and
    # phase, and one face mapping per later occurrence of that section.
    faces, owners, mappings = {}, {}, {}
    last_hit = [-10_000] * 4
    held = [-10_000] * 4
    matches = switches = 0
    previous = previous_pitch = previous_beat = None
    last_face = last_face_beat = None
    change_counts = {label: [0, 0] for label in GAP_BINS}
    hard_vocals = rank == 2 and profile.note_source == "vocals"

    def deficit_by_gap(rank, label):
        made, total = change_counts[label]
        return CHANGE_BY_GAP[rank][label] - made / total if total >= 6 else 0.
    hold_face = None
    contour = rng.choice((-1, 1))
    for start, group in gestures(events):
        key = gesture_key(group)
        word, returns = author_word(group, prior, rank, profile.complexity, rng, words.get(key))
        words.setdefault(key, (word, returns))
        for index, e in enumerate(group, start):
            if e.buttons[0] >= 4:
                previous = previous_pitch = previous_beat = None
                continue
            slot = index - start
            desired = word[slot]
            deficit = prior.switch - switches / max(1, matches)
            if slot == 0:
                pitch_motion = abs(log2(e.pitch / previous_pitch)) * 4 if e.pitch and previous_pitch else 0.
                desired = rng.random() < max(.025, prior.switch * (.76 + min(.42, pitch_motion)) + 1.9 * deficit)
            # Below Extreme, sixteenth figures stay on one face. Alternating
            # faces at sixteenth speed is an Extreme technique.
            if rank <= 2:
                # Easy through Hard keep one face per phrase and change at
                # rests, at the official rate for the gap before the note.
                gap = e.beat - last_face_beat if last_face_beat is not None else 8.
                rate = CHANGE_BY_GAP[rank][gap_bin(gap)]
                desired = rng.random() < max(0., min(1., rate + .8 * (rate and deficit_by_gap(rank, gap_bin(gap)))))
            sixteenth = previous_beat is not None and e.beat - previous_beat < .30
            if sixteenth and rank <= 2:
                desired = False

            def allowed(button):
                return jack_ok(e.time - last_hit[button], e.period, rank) and (rank < 2 or e.time >= held[button])

            choice = previous if hard_vocals and previous_beat is not None and e.beat - previous_beat < .96 else None
            note_key = (e.motif, e.phase)
            remembered = faces.get(note_key) if owners.get(e.motif[0], e.section) != e.section else None
            if choice is None and remembered is not None:
                if e.section not in mappings:
                    mappings[e.section] = repeat_mapping(rank, rng)
                candidate = mappings[e.section][remembered]
                if allowed(candidate) and not (sixteenth and rank <= 2 and previous is not None
                                               and candidate != previous):
                    choice = candidate
            if choice is None:
                weights = []
                for button in range(4):
                    palette = prior.faces[button] * len(events)
                    score = 1.6 * log2(max(.005, prior.faces[button]) * 4)
                    score += max(-4., min(3., (palette - used[button] * len(events) / max(1, index))
                                          / max(1., .12 * len(events))))
                    score += rng.uniform(0, 1.05)
                    if previous is not None and (button != previous) != desired:
                        score -= 7. if not (sixteenth and rank <= 2) else 40.
                    if (previous is not None and e.pitch and previous_pitch and button != previous
                            and abs(log2(e.pitch / previous_pitch)) > .08):
                        step = contour if e.pitch > previous_pitch else -contour
                        if button == BUTTON_RING[(BUTTON_RING.index(previous) + step) % 4]:
                            score += .95
                    if e.time < held[button]:
                        score -= 5.5 if rank >= 2 else 1.8
                    if button == hold_face and rank >= 2:
                        # Official holds are bonus opportunities where another
                        # face comes next (80.6% on Extreme), not a lone press.
                        score -= 9.
                    if returns[slot] is not None and button == group[returns[slot]].buttons[0]:
                        score += 8.
                    if not jack_ok(e.time - last_hit[button], e.period, rank):
                        score -= 100.
                    weights.append(score)
                choice = max(range(4), key=weights.__getitem__)
            button = choice
            e.buttons = (button,)
            hold_face = None
            if index in hold_until:
                held[button] = hold_until[index]
                hold_face = button if rng.random() < .82 else None
            if index in chords and e.kind == "Note":
                step = rng.choice((-1, 1)) if rng.random() < .80 else 2
                neighbor = BUTTON_RING[(BUTTON_RING.index(button) + step) % 4]
                if e.time >= held[neighbor] and jack_ok(e.time - last_hit[neighbor], e.period, rank):
                    e.buttons += (neighbor,)
            used.update(e.buttons)
            for face in e.buttons:
                last_hit[face] = e.time
            if previous is not None and len(e.buttons) == 1:
                switches += button != previous
                matches += 1
            previous = button if len(e.buttons) == 1 else None
            previous_pitch = e.pitch
            previous_beat = e.beat
            if len(e.buttons) == 1:
                if last_face_beat is not None:
                    label = gap_bin(e.beat - last_face_beat)
                    change_counts[label][0] += button != last_face
                    change_counts[label][1] += 1
                last_face, last_face_beat = button, e.beat
        for e in group:
            owner = owners.setdefault(e.motif[0], e.section)
            if owner == e.section and e.buttons[0] < 4:
                faces[(e.motif, e.phase)] = e.buttons[0]
    apply_guide_buttons(events)


def apply_guide_buttons(events):
    """The player's own button choice wins over the authored word.

    With automatic buttons, keys pressed together still ask for a multi:
    the authored face gains a neighbor on the controller diamond.
    """
    for e in events:
        if e.guide_buttons and len(e.guide_buttons) >= min(e.guide_multi, 2):
            e.buttons = tuple(e.guide_buttons)
            e.chain, e.chain_beats = [], 0.
        elif e.guide_multi >= 2:
            face = e.guide_buttons[0] if e.guide_buttons else e.buttons[0] if e.buttons[0] < 4 else 0
            e.buttons = (face, BUTTON_RING[(BUTTON_RING.index(face) + 1) % 4])
            e.chain, e.chain_beats = [], 0.
