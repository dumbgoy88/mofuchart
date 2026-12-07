"""Compare native chart arrangements with the official Mega Mix+ corpus."""

from bisect import bisect_left, bisect_right
from collections import Counter
from math import exp, hypot
from pathlib import Path

import numpy as np
import soundfile as sf

from .analysis.models import Analysis, Section
from .difficulty import DIFFICULTIES, button_change_rate, jack_ok, peak_count, single_face, star_prediction
from .generate.models import Event
from .generate.rhythm import gap_classes
from .layout import (
    APPROACH_AMPLITUDE, APPROACH_DISTANCE, APPROACH_FREQUENCY, MAX_X, MAX_Y, MIN_SEPARATION,
    MIN_X, MIN_Y, flight, path_conflict,
)
from .playfield import layout_metrics, onsets_from_events
from .priors import GAP_LABELS, PRIORS, SPACING
from .validate import VECTOR, local_file, read_object

FACES = ("△", "□", "×", "○")
# Median official chart per tier (tools/official_layout_stats.py, pv_610 excluded).
OFFICIAL_FIELD = tuple(dict(zip(("crowded", "monotonic", "face_within", "straight"), values)) for values in (
    (0., 1., 0., 1.), (0., 1., 0., .978), (0., .974, .039, .931), (.006, .914, .338, .862), (.016, .936, .460, .776),
))
WORDS = ("AAAA", "AABB", "ABAB", "other")
FORMS = ("line", "arc", "zigzag", "other")
# p10–p90 widths for densities and singleton changes from official.chart_metrics.
CORPUS_BANDS = (
    ((1.09, 1.85), (2.5, 4.), (2.25, 3.5), (.042, .129)),
    ((1.61, 2.49), (3.5, 5.5), (3.25, 4.75), (.087, .193)),
    ((1.87, 3.33), (4., 6.5), (3.5, 5.75), (.138, .343)),
    ((2.09, 3.82), (4.5, 9.), (4., 7.75), (.314, .580)),
    ((2.15, 3.92), (4.5, 10.), (4., 8.525), (.396, .683)),
)


def close_to(sorted_times, time, window=.050):
    i = bisect_left(sorted_times, time - window - 1e-9)
    return i < len(sorted_times) and sorted_times[i] <= time + window + 1e-9


def nearest_error(attacks, time):
    i = bisect_left(attacks, time)
    return min((abs(time - a) for a in attacks[max(0, i - 1):i + 1]), default=float("inf"))


def onset_metrics(events: list[Event], analysis: Analysis) -> dict:
    """Measure how well each charted note is explained by the audio.

    Every candidate slot exists only near a detected attack, so a plain
    "within 50 ms of any attack" rate is close to 100% by construction. The
    informative measures are the error against the stem that motivated each
    note, the share of notes with no attack of that stem nearby (ghost
    notes), and notes credited to the voice where no voice is active.
    """
    chart = [e.time / 1000 for e in events]
    stems = {name: sorted(t for t, _ in values) for name, values in analysis.stem_onsets.items()}
    mix = sorted(on.time for on in analysis.onsets)
    raw_stems = (stems if analysis.syllables is None else
                 {**stems, "vocals": [t for t, _ in analysis.vocal_stem_onsets]})
    all_attacks = sorted(set(mix).union(*raw_stems.values()))
    vocal_attacks = [t for t in stems.get("vocals", []) if analysis.is_vocal(t + .045)]
    singing = [t for t in chart if analysis.is_vocal(t)]
    stem_alignment = {
        name: round(sum(close_to(attacks, t) for t in chart) / len(chart), 4)
        for name, attacks in {"mix": mix, **stems}.items()
    } if chart else {}
    # A measured legato pitch step can support a note even without a transient.
    reference = {"mix": mix, "pitch": sorted(set(mix).union(stems.get("vocals", [])))}
    errors, by_source = [], {}
    for e, t in zip(events, chart):
        attacks = stems.get(e.source) or reference.get(e.source) or mix
        error = e.pitch_error if e.source == "pitch" and e.pitch_error is not None else nearest_error(attacks, t)
        errors.append(error)
        by_source.setdefault(e.source, []).append(error)
    errors = np.asarray(errors)
    notes = sum(len(e.buttons) for e in events)
    vocal_notes = sum(
        len(e.buttons) for e, t in zip(events, chart)
        if e.source == "vocals" and close_to(stems.get("vocals", []), t)
    )
    fill_notes = sum(len(e.buttons) for e in events if e.instrumental_fill)
    sung_sources = [e for e in events if e.source in ("vocals", "pitch")]
    sections = analysis.sections
    edges = [(s.start, s.end) for s in sections if s.label in ("intro", "outro")]
    syllables = sorted(part.time for part in analysis.syllables or ())
    word_starts = [part.time for part in analysis.syllables or () if part.word_start]
    return {
        "window_ms": 50,
        "syllable_recall": (
            round(sum(close_to(chart, t) for t in syllables) / len(syllables), 4) if syllables else None
        ),
        "note_on_syllable_precision": (
            round(sum(len(e.buttons) for e, t in zip(events, chart) if close_to(syllables, t)) / notes, 4)
            if notes and analysis.syllables is not None else None
        ),
        "word_start_recall": (
            round(sum(close_to(chart, t) for t in word_starts) / len(word_starts), 4) if word_starts else None
        ),
        "raw_onset_alignment": round(sum(close_to(all_attacks, t) for t in chart) / len(chart), 4) if chart else None,
        "stem_alignment": stem_alignment,
        "vocal_sourced_share": round(vocal_notes / notes, 4) if notes and "vocals" in stems else None,
        "instrumental_fill_share": round(fill_notes / notes, 4) if notes else None,
        "source_error_median_ms": round(1000 * float(np.median(errors)), 2) if chart else None,
        "source_error_p90_ms": round(1000 * float(np.percentile(errors, 90)), 2) if chart else None,
        "ghost_fraction": round(float(np.mean(errors > .050)), 4) if chart else None,
        "ghost_any_stem_fraction": (
            round(sum(not close_to(all_attacks, t) for t in chart) / len(chart), 4) if chart else None),
        "sources": {
            name: {"notes": len(values), "median_error_ms": round(1000 * float(np.median(values)), 2),
                   "ghosts": int(sum(v > .050 for v in values))}
            for name, values in sorted(by_source.items())
        },
        "notes_in_silence": sum(analysis.is_silent(t) for t in chart),
        "voice_gating_errors": sum(not analysis.is_vocal(e.time / 1000 + .045) and not analysis.is_vocal(e.time / 1000)
                                   for e in sung_sources),
        "intro_outro_voice_notes": sum(any(a <= e.time / 1000 < b for a, b in edges) for e in sung_sources),
        "vocal_activity_fraction": round(float(np.mean(np.asarray(analysis.vocal_activity) >= .16)), 4),
        "vocal_region_onsets": len(singing),
        "vocal_alignment": (
            round(sum(close_to(stems["vocals"], t) for t in singing) / len(singing), 4)
            if singing and "vocals" in stems else None
        ),
        "vocal_onsets_available": len(vocal_attacks),
        "vocal_coverage": (
            round(sum(close_to(chart, t) for t in vocal_attacks) / len(vocal_attacks), 4)
            if vocal_attacks else None
        ),
        "raw_onset_median_error_ms": median_error(chart, all_attacks),
        **percussion_following(events, analysis, chart, stems, mix),
    }


def percussion_following(events, analysis, chart, stems, mix) -> dict:
    """How much the chart follows percussive transients instead of the voice.

    - sung_instrument_share: notes inside sung passages with no vocal attack
      (or voiced pitch step) within 50 ms, i.e. not on the vocal line.
    - drum_capture: share of strong drum attacks (top quartile) inside sung
      passages, with no vocal attack within 50 ms, that have a note within
      50 ms. A chart that charts "every peak" scores high here; one that
      follows the vocal line scores low.
    - peak_capture: share of the strongest 10% of mix onsets with a note.
    - vocal_vs_drum_capture: vocal capture divided by drum capture.
    """
    sung = [e for e in events if analysis.is_vocal(e.time / 1000 + .045)]
    vocal_attacks = stems.get("vocals", [])
    instrument = sum(e.source != "pitch" and not close_to(vocal_attacks, e.time / 1000) for e in sung)
    drums = [(t, s) for t, s in analysis.stem_onsets.get("drums", []) if analysis.is_vocal(t + .045)]
    result = {"sung_instrument_share": round(instrument / len(sung), 4) if sung else None}
    if drums:
        floor = float(np.quantile([s for _, s in drums], .75))
        # Only drum hits away from any vocal attack: charting those means
        # following the percussion instead of the voice.
        strong = [t for t, s in drums if s >= floor and not close_to(vocal_attacks, t)] or [0.]
        result["drum_capture"] = round(sum(close_to(chart, t) for t in strong) / len(strong), 4)
        vocal = [t for t in stems.get("vocals", []) if analysis.is_vocal(t + .045)]
        if vocal:
            vocal_capture = sum(close_to(chart, t) for t in vocal) / len(vocal)
            result["vocal_vs_drum_capture"] = round(vocal_capture / max(.01, result["drum_capture"]), 3)
    if analysis.onsets:
        confidences = [on.confidence for on in analysis.onsets]
        floor = float(np.quantile(confidences, .9))
        peaks = [on.time for on in analysis.onsets if on.confidence >= floor]
        result["peak_capture"] = round(sum(close_to(chart, t) for t in peaks) / len(peaks), 4)
    return result


def median_error(chart, attacks):
    if not chart or not attacks:
        return None
    return round(1000 * float(np.median([nearest_error(attacks, t) for t in chart])), 2)


def centroid(e):
    return np.mean(e.positions, axis=0)


def formation(points):
    steps = np.diff(points, axis=0)
    lengths = np.linalg.norm(steps, axis=1)
    if np.any(lengths < 15):
        return "other"
    bearings = np.arctan2(steps[:, 1], steps[:, 0])
    turns = (np.degrees(np.diff(bearings)) + 180) % 360 - 180
    if max(abs(turns)) <= 20 and np.linalg.norm(points[-1] - points[0]) >= .92 * sum(lengths):
        return "line"
    if turns[0] * turns[1] < 0 and all(20 <= abs(t) <= 160 for t in turns):
        return "zigzag"
    if turns[0] * turns[1] > 0 and all(12 <= abs(t) <= 110 for t in turns):
        # Circle fit, using the official detector's 17% radius variation allowance.
        xy = points - points.mean(axis=0)
        center, *_ = np.linalg.lstsq(2 * xy, np.sum(xy * xy, axis=1) - np.mean(np.sum(xy * xy, axis=1)), rcond=None)
        radii = np.linalg.norm(xy - center, axis=1)
        if radii.std() <= .17 * radii.mean() and max(lengths) / min(lengths) <= 3:
            return "arc"
    return "other"


def matching_shape(a, b):
    def normalize(group):
        points = np.array([centroid(e) for e in group])
        points -= points.mean(axis=0)
        return points / max(1., np.linalg.norm(points) / np.sqrt(len(points)))

    p, q = normalize(a), normalize(b)
    # Orthogonal Procrustes includes rotations and reflections.
    u, _, v = np.linalg.svd(p.T @ q)
    return bool(np.linalg.norm(p @ u @ v - q) / np.sqrt(len(p)) <= .18)


def playability(events, rank, motion=None):
    bad = Counter(impossible_combos=0, fast_jacks=0, short_intervals=0, target_overlaps=0,
                  approach_conflicts=0, outside_style_bounds=0, sustain_conflicts=0, burst_violations=0,
                  chain_target_overlaps=0, face_during_chain=0, fast_alternations=0)
    last_face = {}
    sustain_end = {}
    visible = []
    event_times = []
    for event in events:
        if len(set(event.buttons)) != len(event.buttons) or len(event.buttons) > 2 or (
            len(event.buttons) > 1 and any(b >= 4 for b in event.buttons)
        ):
            bad["impossible_combos"] += 1
        if event_times and event.time - event_times[-1] < list(DIFFICULTIES.values())[rank].min_gap_ms:
            bad["short_intervals"] += 1
        event_times.extend([event.time] * (2 if event.kind == "DoubleNote" else len(event.buttons)))
        for button in event.buttons:
            if button < 4 and not jack_ok(event.time - last_face.get(button, -10000), event.period, rank):
                bad["fast_jacks"] += 1
            if event.time <= sustain_end.get(button, -1):
                bad["sustain_conflicts"] += 1
            last_face[button] = event.time
            if event.end_time is not None:
                sustain_end[button] = event.end_time
        for i, ((x, y), angle) in enumerate(zip(event.positions, event.angles, strict=True)):
            parameters = motion.get((event.time, event.buttons[i])) if motion is not None else None
            note = (event.time, x, y, angle, *(parameters or (flight(event),)))
            if not MIN_X <= x <= MAX_X or not MIN_Y <= y <= MAX_Y:
                bad["outside_style_bounds"] += 1
            for other in reversed(visible):
                delta = event.time - other[0]
                if delta > note[4]:
                    break
                if hypot(x - other[1], y - other[2]) < MIN_SEPARATION:
                    bad["target_overlaps"] += 1
                if delta <= 610 and path_conflict(note, other):
                    bad["approach_conflicts"] += 1
            visible.append(note)
    for event in events:
        for t, x, y in event.chain:
            bad["outside_style_bounds"] += not (MIN_X <= x <= MAX_X and MIN_Y <= y <= MAX_Y)
            bad["chain_target_overlaps"] += sum(
                abs(t - ot) <= vision and hypot(x - ox, y - oy) < 32
                for ot, ox, oy, _, vision, *_ in visible if ot != event.time
            )
    # A chain occupies the thumb that plays the face buttons. Official charts
    # never put a face hit on the same timestamp as a new slide action.
    for event in events:
        if not event.chain:
            continue
        end = event.chain[-1][0]
        bad["face_during_chain"] += sum(
            1 for other in events if event.time < other.time <= end + 20 and any(b < 4 for b in other.buttons))
    # Below Extreme, sixteenth figures of three or more hits stay on one face.
    if rank <= 2:
        run = []
        for event in events:
            if run and event.beat - run[-1].beat > .30:
                run = []
            run.append(event)
            faces = [single_face(e) for e in run]
            if len(run) >= 3 and (None in faces or len(set(faces)) > 1) and event is run[-1]:
                bad["fast_alternations"] += 1
    rules = list(DIFFICULTIES.values())[rank]
    bad["burst_violations"] = (int(peak_count(event_times, 1000) > rules.peak)
                               + int(peak_count(event_times, 500) > rules.burst))
    return dict(bad)


def summarize_gestures(events, gaps):
    breaks = np.flatnonzero(gaps >= .96) + 1
    groups = [events[a:b] for a, b in zip([0, *breaks], [*breaks, len(events)]) if b > a]
    words, forms, opening = Counter(), Counter(), Counter()
    motifs = {}
    eligible = repeats = shapes = exact_buttons = 0
    for group in groups:
        for i in range(len(group) - 3):
            span = group[i:i+4]
            if all(len(e.buttons) == 1 for e in span):
                style = formation(np.array([centroid(e) for e in span]))
                forms[style] += 1
                if i == 0:
                    opening[style] += 1
            if all(single_face(e) is not None for e in span):
                letters = {}
                for event in span:
                    letters.setdefault(event.buttons[0], chr(65 + len(letters)))
                word = "".join(letters[e.buttons[0]] for e in span)
                words[word if word in WORDS else "other"] += 1
        signature = tuple(round((b.beat - a.beat) * 24) for a, b in zip(group, group[1:]))
        if len(group) >= 5 and len(set(signature)) > 1:
            eligible += 1
            instances = motifs.setdefault(signature, [])
            old = next((prior for prior in reversed(instances) if group[0].beat - prior[0].beat >= 8), None)
            if old:
                repeats += 1
                shapes += matching_shape(old, group)
                exact_buttons += all(a.buttons == b.buttons for a, b in zip(old, group))
            instances.append(group)
    return groups, words, forms, opening, (eligible, repeats, shapes, exact_buttons)


def word_pattern(buttons):
    letters = {}
    return tuple(letters.setdefault(b, len(letters)) for b in buttons)


def repeated_sections(events, sections):
    """Compare each later occurrence of a section cluster with its first occurrence.

    Notes are keyed by their offset from the section start in twelfths of a
    beat, using cumulative beats through any tempo changes. A later phrase
    is matched when at least three notes share offsets in a single earlier
    phrase. One or two targets do not define a formation.
    Shape reuse allows translation, scaling, rotation and reflection.
    "Related" buttons keep the same pattern of repeats and changes (for
    example ○○×× and △△□□) and "exact" buttons are identical.
    """
    first = {}
    results = []
    for section in sections:
        in_section = [e for e in events if section.start <= e.time / 1000 < section.end]
        if not in_section:
            continue
        origin = in_section[0].beat - (in_section[0].time - 1000 * section.start) / in_section[0].period
        phases = {round((e.beat - origin) * 12): e for e in in_section}
        phrase_ids = {}
        phrase_id = 0
        for i, (phase, event) in enumerate(phases.items()):
            if i and event.beat - in_section[i - 1].beat >= .96:
                phrase_id += 1
            phrase_ids[phase] = phrase_id
        before, before_ids = first.setdefault(section.cluster, (phases, phrase_ids))
        if before is phases:
            continue
        keys = sorted(before.keys() & phases.keys())
        horizon = min(max(before), max(phases))
        compared = {k for k in phases if k <= horizon} | {k for k in before if k <= horizon}
        matched = shapes = exact = related = 0
        matched_groups = {}
        for key in keys:
            matched_groups.setdefault((phrase_ids[key], before_ids[key]), []).append(key)
        for matched_keys in matched_groups.values():
            if len(matched_keys) < 3 or any(not phases[k].positions or not before[k].positions for k in matched_keys):
                continue
            old = [before[k] for k in matched_keys]
            new = [phases[k] for k in matched_keys]
            matched += 1
            shapes += matching_shape(old, new)
            exact += all(a.buttons == b.buttons for a, b in zip(old, new))
            related += word_pattern([a.buttons for a in old]) == word_pattern([b.buttons for b in new])
        pairs = list(zip(keys, keys[1:]))
        agreement = sum((before[a].buttons == before[b].buttons) == (phases[a].buttons == phases[b].buttons)
                        for a, b in pairs)
        results.append({
            "cluster": section.cluster, "start_sec": section.start,
            "button_relation_agreement": round(agreement / len(pairs), 4) if pairs else None,
            "relation_pairs": len(pairs), "relation_agreements": agreement,
            "rhythm_jaccard": round(len(keys) / max(1, len(compared)), 4),
            "matched_phrases": matched, "shape_reuse": shapes, "exact_buttons": exact, "related_buttons": related,
            "exact_button_fraction": round(sum(before[k].buttons == phases[k].buttons for k in keys) / len(keys), 4)
            if keys else None,
        })
    return results


def evaluate_chart(events: list[Event], duration: float, name: str, sections=(), motion=None) -> dict:
    rank = DIFFICULTIES[name].rank
    prior = PRIORS[rank]
    n = len(events)
    if not n:
        return {"officialness": 0., "metrics": {}, "playability": {}, "measurements": {"onsets": 0}}
    measured, metrics = {}, {}

    def measure(metric, value, target, scale, *, z=False, weight=1.):
        if value is None:
            return
        distance = abs(value - target) / scale
        metrics[metric] = {"value": round(value, 4), "prior": target,
                           "distance": round(distance, 4), "weight": weight}
        if z:
            metrics[metric]["estimated_z"] = round((value - target) / scale, 4)

    def compare(metric, values, targets, labels, weight=1.):
        total = sum(values)
        if not total:
            return
        fractions = np.array(values) / total
        tv = .5 * sum(abs(fractions - targets))
        metrics[metric] = {
            "value": dict(zip(labels, map(float, np.round(fractions, 4)))),
            "prior": dict(zip(labels, targets)),
            "total_variation": round(float(tv), 4), "distance": round(float(tv / .19), 4),
            "samples": int(total), "weight": weight * min(1., total / 15),
        }

    times = [event.time for event in events]
    beats = [event.beat for event in events]
    gaps = np.diff(beats)
    average = n / duration
    peak2, peak4 = peak_count(times, 2000) / 2, peak_count(times, 4000) / 4
    hold_count = sum(e.hold or e.end_time is not None for e in events)
    slide_count = sum(e.buttons[0] in (4, 5) for e in events)
    chain_count = sum(bool(e.chain) for e in events)
    chord_count = sum(len(e.buttons) > 1 for e in events)
    console_count = sum(e.kind != "Note" for e in events)
    for i, (key, value, target) in enumerate([
        ("average_nps", average, prior.nps), ("peak_nps_2s", peak2, prior.peak_2s),
        ("peak_nps_4s", peak4, prior.peak_4s), ("button_switch_rate", button_change_rate(events), prior.switch),
    ]):
        lo, hi = CORPUS_BANDS[rank][i]
        measure(key, value, target, (hi - lo) / 2.563, z=True)
    measure("peak_to_average", peak2 / average, prior.peak_ratio, .54)
    measure("holds", hold_count / n, prior.holds, max(.025, .60 * prior.holds))
    measure("chords", chord_count / n, prior.chords, max(.025, .64 * prior.chords))
    measure("slides", slide_count / n, prior.slides, max(.018, .55 * prior.slides))
    measure("chains", chain_count / n, prior.chains, max(.012, .60 * prior.chains), weight=.65)
    measure("console_inputs", console_count / n, 0., .025, weight=.55)
    compare("ioi", np.bincount(gap_classes(gaps), minlength=7), prior.gaps, GAP_LABELS, 1.9)
    compare("face_palette", [sum(e.buttons.count(b) for e in events) for b in range(4)], prior.faces, FACES)

    groups, words, forms, opening, (eligible, repeats, shapes, exact_buttons) = summarize_gestures(events, gaps)
    compare("button_words", [words[w] for w in WORDS], prior.words, WORDS)
    compare("formations", [forms[f] for f in FORMS], prior.formations, FORMS)
    measure("opening_lines", opening["line"] / opening.total() if opening else None, .881, .26,
            weight=min(.65, opening.total() / 20))
    measure("gesture_p90", float(np.percentile([len(g) for g in groups], 90)), prior.gesture_p90, 2., weight=.8)
    measure("repeat_shape_reuse", shapes / repeats if repeats else None, prior.reuse, .29, weight=min(1., repeats / 8))
    measure("repeat_rhythm_matches", repeats / eligible if eligible else None,
            (.355, .464, .486, .457, .437)[rank], .32, weight=min(.7, eligible / 18))
    positions = np.array([centroid(e) for e in events])
    distances = np.linalg.norm(np.diff(positions, axis=0), axis=1)
    spacing_bins = ((.20, .35), (.35, .65), (.65, .96), (.96, 1.5), (1.5, float("inf")))
    spacing_names = ("sixteenth", "eighth", "dotted eighth", "quarter", "long rest")
    for i, (lo, hi) in enumerate(spacing_bins):
        selected = distances[(gaps >= lo) & (gaps < hi)]
        measure("spacing_" + spacing_names[i], float(np.median(selected)) if selected.size else None,
                SPACING[i], max(32, SPACING[i] * .33), weight=min(.55, selected.size / 32))
    early = bisect_left(times, duration * 250)
    late = bisect_left(times, duration * 750)
    measure("finale_over_middle", 2 * (n - late) / (late - early) if late > early else None, prior.finale, .25)
    chorus = [(s.start, s.end) for s in sections if s.label == "chorus"]
    chorus_span = sum(b - a for a, b in chorus)
    if 0 < chorus_span < duration:
        count = sum(bisect_left(times, b*1000) - bisect_left(times, a*1000) for a, b in chorus)
        contrast = count / chorus_span / ((n - count) / (duration - chorus_span)) if count < n else None
        measure("chorus_over_remainder", contrast, prior.highlight, .24)

    hold_windows, with_action = [], 0
    for i, e in enumerate(events):
        if not e.hold:
            continue
        end = e.end_time or min(e.time + 5000, duration * 1000)
        for following in events[i + 1:]:
            if following.time >= end:
                break
            if any(b in following.buttons for b in e.buttons):
                end = following.time
                break
        hold_windows.append((end - e.time) / e.period)
        with_action += bisect_left(times, end) > i + 1
    if hold_windows:
        measured["hold_window_beats_median"] = round(float(np.median(hold_windows)), 3)
        measure("hold_windows_with_other_actions", with_action / len(hold_windows),
                (0., .581, .627, .806, .804)[rank], .28, weight=min(.65, len(hold_windows) / 15))

    # Official playfield structure (docs/research/mm_official_layout.md).
    field = layout_metrics(onsets_from_events(events))
    if field:
        official = OFFICIAL_FIELD[rank]
        measure("screen_crowding", field["crowded"], official["crowded"], .015, weight=1.4)
        measure("path_reversals", field["reversals"], 0., .02, weight=1.)
        measure("monotonic_phrases", field["monotonic_phrases"] if field["long_phrases"] else None,
                official["monotonic"], .12, weight=.8)
        measure("phrase_face_changes", field["phrase_face_change_within"], official["face_within"], .10, weight=1.)
        measure("straight_turns", field["straight_turns"] if field["within_phrase_turns"] else None,
                official["straight"], .10, weight=.6)
        measured["playfield"] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in field.items()}
    checks = playability(events, rank, motion)
    repeats_by_section = repeated_sections(events, sections)
    unsafe = sum(checks[key] for key in ("impossible_combos", "fast_jacks", "short_intervals",
                                         "sustain_conflicts", "burst_violations", "face_during_chain",
                                         "fast_alternations"))
    readability_loss = 3 * checks["target_overlaps"] + checks["approach_conflicts"] + checks["chain_target_overlaps"]
    penalty = 4 * unsafe / max(25, n) + 4 * (readability_loss + checks["outside_style_bounds"]) / max(25, n)
    distance = sum(m["distance"] * m["weight"] for m in metrics.values()) / sum(m["weight"] for m in metrics.values())
    return {
        "officialness": round(100 * exp(-.56 * distance - penalty), 1),
        "metrics": metrics, "playability": checks,
        "measurements": {
            "onsets": n, "holds": hold_count, "chords": chord_count, "slides": slide_count, "chains": chain_count,
            "star_prediction": round(star_prediction(events, duration), 3),
            "repeat_matches": repeats, "repeat_shapes": shapes, "repeat_exact_buttons": exact_buttons,
            "repeated_sections": repeats_by_section,
            "section_repeat_phrases": sum(r["matched_phrases"] for r in repeats_by_section),
            "section_repeat_shapes": sum(r["shape_reuse"] for r in repeats_by_section),
            "section_repeat_exact_buttons": sum(r["exact_buttons"] for r in repeats_by_section),
            "section_repeat_related_buttons": sum(r["related_buttons"] for r in repeats_by_section),
            "section_repeat_relation_agreement": (
                round(sum(r["relation_agreements"] for r in repeats_by_section)
                      / sum(r["relation_pairs"] for r in repeats_by_section), 4)
                if sum(r["relation_pairs"] for r in repeats_by_section) else None),
            **measured,
        },
    }


def load_events(chart, song):
    changes = song["timing_changes"]
    starts, bpms = [c["time"] for c in changes], [c["bpm"] for c in changes]
    accumulated = [0.]
    for i in range(1, len(starts)):
        accumulated.append(accumulated[-1] + (starts[i] - starts[i-1]) * bpms[i-1] / 60000)
    groups, motion = {}, {}
    for layer in chart["layers"]:
        head = None
        for note in sorted(layer["timing_points"], key=lambda n: n["time"]):
            if note["type"] not in ("Note", "DoubleNote", "SustainNote"):
                continue
            t, button = note["time"], note.get("note_type", 3)
            x, y = map(float, VECTOR.fullmatch(note.get("position", "Vector2(960, 540)")).groups())
            if button in (6, 7):
                if head is not None:
                    head.chain.append((t, x, y))
                continue
            i = max(0, bisect_right(starts, t) - 1)
            period = 60000 / bpms[i]
            beat = accumulated[i] + (t - starts[i]) / period
            phase = (t - starts[i]) / period % 1
            subdivision = min((0, .25, 1/3, .5, 2/3, .75, 1), key=lambda candidate: abs(phase - candidate))
            e = groups.setdefault(t, Event(t, subdivision % 1, 0., (0, 0), 0, 0, 1., 0., 0.,
                                           buttons=(), beat=beat, period=period))
            if button in (4, 5):
                head = e
            e.buttons += (button,)
            e.kind = note["type"]
            e.hold |= note.get("hold", False)
            e.end_time = note.get("end_time")
            e.positions.append((x, y))
            e.angles.append(note.get("entry_angle", 0.))
            motion[t, button] = (
                note.get("time_out", flight(e)) if not note.get("auto_time_out", True) else flight(e),
                note.get("distance", APPROACH_DISTANCE), note.get("oscillation_amplitude", APPROACH_AMPLITUDE),
                note.get("oscillation_frequency", APPROACH_FREQUENCY),
            )
    return sorted(groups.values(), key=lambda e: e.time), motion


def evaluate_folder(folder: Path) -> dict:
    song = read_object(local_file(folder, "song.json"))
    duration = sf.info(local_file(folder, song["audio"])).duration
    quality_path = folder / "quality.json"
    quality = read_object(quality_path) if quality_path.is_file() else {}
    sections = [Section(**s) for s in quality.get("sections", [])]
    result = {}
    for name, meta in song["charts"].items():
        if name not in DIFFICULTIES:
            continue
        chart = read_object(local_file(folder, meta["file"]))
        events, motion = load_events(chart, song)
        result[name] = evaluate_chart(events, duration, name, sections, motion)
    return result
