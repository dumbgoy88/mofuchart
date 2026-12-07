"""Playfield geometry measures shared by the official-corpus study and the evaluator.

Both sides reduce a chart to `Onset`s (simultaneous targets grouped, chain
links dropped) so the official aggregates in docs/research/mm_official_layout.md
and the checks on generated charts use one definition.
"""

from dataclasses import dataclass
from math import atan2, degrees, hypot

import numpy as np

# Official charts move 192 px per beat along the path on every tier and tempo
# (median step / gap ratio 1.00 for gaps of a quarter beat to two beats).
PX_PER_BEAT = 192.
CROWD_PX = 100.


@dataclass
class Onset:
    time: float  # seconds
    beat: float
    points: list[tuple[float, float]]
    faces: tuple[int, ...]  # face buttons pressed (0-3), empty for a slide
    slide: bool = False
    hold: bool = False
    flight: float = 2.  # seconds the target is on screen before its hit

    @property
    def center(self) -> tuple[float, float]:
        return (sum(p[0] for p in self.points) / len(self.points), sum(p[1] for p in self.points) / len(self.points))

    @property
    def single(self):
        return self.faces[0] if len(self.faces) == 1 and not self.slide and len(self.points) == 1 else None


GAP_BINS = ("sixteenth", "eighth", "dotted", "beat", "two", "longer")


def gap_bin(gap: float) -> str:
    """Gap class in beats: <.3, <.6, <.96, <1.49, <2.1, longer."""
    for label, limit in zip(GAP_BINS, (.3, .6, .96, 1.49, 2.1)):
        if gap < limit:
            return label
    return "longer"


def phrases(onsets: list[Onset], rest: float = .96) -> list[list[int]]:
    """Index runs split at rests of about one beat or more."""
    if not onsets:
        return []
    result, current = [], [0]
    for i in range(1, len(onsets)):
        if onsets[i].beat - onsets[i - 1].beat >= rest:
            result.append(current)
            current = []
        current.append(i)
    result.append(current)
    return result


def turn_angles(onsets: list[Onset]):
    """Turn between consecutive steps, with the gaps on either side."""
    out = []
    for a, b, c in zip(onsets, onsets[1:], onsets[2:]):
        if any(len(o.points) != 1 for o in (a, b, c)):
            continue
        (ax, ay), (bx, by), (cx, cy) = a.center, b.center, c.center
        if hypot(bx - ax, by - ay) < 10 or hypot(cx - bx, cy - by) < 10:
            continue
        turn = (degrees(atan2(cy - by, cx - bx) - atan2(by - ay, bx - ax)) + 180) % 360 - 180
        out.append((abs(turn), b.beat - a.beat, c.beat - b.beat))
    return out


def monotonic(points) -> bool:
    """Whether every step advances along the phrase's start-to-end direction."""
    p = np.asarray(points, dtype=float)
    axis = p[-1] - p[0]
    length = np.linalg.norm(axis)
    if length < 1:
        return False
    progress = np.diff(p @ (axis / length))
    return bool(np.all(progress > -1.))


def visible_together(a: Onset, b: Onset) -> bool:
    """Both targets are on screen at once (b is later)."""
    return b.time - b.flight < a.time


def crowding(onsets: list[Onset], limit: float = CROWD_PX):
    """Closest simultaneously visible pair that is not a path neighbor.

    Notes at least one beat apart sit 192 px apart on a straight official
    path, so a pair closer than `limit` is a different part of the path (or
    a different phrase) crossing back. Returns per-onset minimum distances
    and the share of onsets with such a pair.
    """
    mins = []
    crowded = 0
    for i, a in enumerate(onsets):
        best = float("inf")
        for j in range(i + 1, len(onsets)):
            b = onsets[j]
            if not visible_together(a, b):
                break
            if b.beat - a.beat < .99:
                continue
            for p in a.points:
                for q in b.points:
                    best = min(best, hypot(p[0] - q[0], p[1] - q[1]))
        if best < float("inf"):
            mins.append(best)
            crowded += best < limit
    return mins, crowded / max(1, len(onsets))


def reversals(onsets: list[Onset]) -> float:
    """Share of within-phrase turns sharper than 135° (the path doubles back)."""
    turns = [t for t, g1, g2 in turn_angles(onsets) if g1 < .96 and g2 < .96]
    return sum(t > 135 for t in turns) / max(1, len(turns))


def percentile(values, q):
    return float(np.percentile(values, q)) if len(values) else None


def layout_metrics(onsets: list[Onset]) -> dict:
    """Geometry, button grouping and mechanic shares of one chart."""
    n = len(onsets)
    if n < 3:
        return {}
    centers = np.array([o.center for o in onsets])
    beats = np.array([o.beat for o in onsets])
    gaps = np.diff(beats)
    steps = np.linalg.norm(np.diff(centers, axis=0), axis=1)
    singles = np.array([len(o.points) == 1 for o in onsets])
    pair = singles[1:] & singles[:-1]
    ratio = {}
    for label, gap in (("quarter", .25), ("half", .5), ("one", 1.), ("two", 2.)):
        mask = pair & (abs(gaps - gap) < .04)
        if mask.sum():
            ratio[label] = float(np.median(steps[mask] / (PX_PER_BEAT * gap)))
    points = np.array([p for o in onsets for p in o.points])
    turns = turn_angles(onsets)
    short = [t for t, g1, g2 in turns if g1 < .96 and g2 < .96]
    groups = phrases(onsets)
    long_groups = [g for g in groups if len(g) >= 4 and all(len(onsets[i].points) == 1 for i in g)]
    same_within = changes_within = same_across = changes_across = 0
    one_face = eligible_faces = 0
    for g in groups:
        faces = [onsets[i].single for i in g if onsets[i].single is not None]
        for a, b in zip(faces, faces[1:]):
            changes_within += a != b
            same_within += 1
        if len(faces) >= 3:
            eligible_faces += 1
            one_face += len(set(faces)) == 1
    for g, h in zip(groups, groups[1:]):
        a = next((onsets[i].single for i in reversed(g) if onsets[i].single is not None), None)
        b = next((onsets[i].single for i in h if onsets[i].single is not None), None)
        if a is not None and b is not None:
            changes_across += a != b
            same_across += 1
    # Distance from each phrase start to the nearest still-visible note of
    # earlier phrases (excluding the previous phrase's last note).
    entry = []
    for g, h in zip(groups, groups[1:]):
        first = onsets[h[0]]
        best = float("inf")
        for i in range(h[0] - 2, -1, -1):
            if not visible_together(onsets[i], first):
                break
            for p in onsets[i].points:
                for q in first.points:
                    best = min(best, hypot(p[0] - q[0], p[1] - q[1]))
        if best < float("inf"):
            entry.append(best)
    chords = [o for o in onsets if len(o.points) == 2]
    chord_gap = [hypot(o.points[0][0] - o.points[1][0], o.points[0][1] - o.points[1][1]) for o in chords]
    chord_mirror = sum(abs(o.points[0][0] + o.points[1][0] - 1920) <= 60 and abs(o.points[0][1] - o.points[1][1]) <= 34
                       for o in chords)
    chord_stacked = sum(g <= 200 for g in chord_gap)
    # Straight phrases: rows (horizontal), columns (vertical) or diagonals.
    orient = {"row": 0, "column": 0, "diagonal": 0, "curved": 0}
    rows, row_steps = [], []
    for g in long_groups:
        p = centers[g]
        straight = all(t < 6 for t, _, _ in turn_angles([onsets[i] for i in g]))
        if not straight:
            orient["curved"] += 1
        elif np.ptp(p[:, 1]) <= 8:
            orient["row"] += 1
            rows.append(float(np.mean(p[:, 1])))
        elif np.ptp(p[:, 0]) <= 8:
            orient["column"] += 1
        else:
            orient["diagonal"] += 1
    previous_row = None
    for g in groups:
        p = centers[g]
        if len(g) >= 3 and np.ptp(p[:, 1]) <= 8:
            if previous_row is not None:
                row_steps.append(abs(float(p[0, 1]) - previous_row))
            previous_row = float(p[0, 1])
    # Line phrases: split only at rests of 1.5 beats or more. Official Hard
    # lines run through one-beat gaps at the same 192 px per beat.
    lines = phrases(onsets, 1.49)
    line_within = line_pairs = line_one_face = line_eligible = 0
    for g in lines:
        faces = [onsets[i].single for i in g if onsets[i].single is not None]
        line_within += sum(a != b for a, b in zip(faces, faces[1:]))
        line_pairs += max(0, len(faces) - 1)
        if len(faces) >= 3:
            line_eligible += 1
            line_one_face += len(set(faces)) == 1
    long_lines = [g for g in lines if len(g) >= 4 and all(len(onsets[i].points) == 1 for i in g)]
    # Face change probability by the gap before the note.
    change_bins = {label: [0, 0] for label in GAP_BINS}
    for i in range(1, n):
        a, b = onsets[i - 1].single, onsets[i].single
        if a is None or b is None:
            continue
        label = gap_bin(gaps[i - 1])
        change_bins[label][0] += a != b
        change_bins[label][1] += 1
    # Half-beat step vocabulary: horizontal, shallow diagonal, vertical.
    vocab = {"horizontal": 0, "diagonal": 0, "vertical": 0, "other": 0}
    for gap, (dx, dy) in zip(gaps[pair], np.diff(centers, axis=0)[pair]):
        if abs(gap - .5) >= .04:
            continue
        dx, dy = abs(dx), abs(dy)
        key = ("horizontal" if dy <= 8 and dx > 8 else "vertical" if dx <= 8 and dy > 8 else
               "diagonal" if dx > 8 and 20 <= dy <= .8 * dx + 8 else "other")
        vocab[key] += 1
    # Heading change across a rest of one to two beats.
    boundary = {"same": 0, "bend": 0, "cross": 0, "back": 0}
    jumps = []
    for g, h in zip(groups, groups[1:]):
        if len(g) < 2 or len(h) < 2 or not all(singles[i] for i in (g[-2], g[-1], h[0], h[1])):
            continue
        gap = beats[h[0]] - beats[g[-1]]
        before, jump, after = centers[g[-1]] - centers[g[-2]], centers[h[0]] - centers[g[-1]], centers[h[1]] - centers[h[0]]
        if gap > 2.1 or min(np.linalg.norm(before), np.linalg.norm(jump), np.linalg.norm(after)) < 10:
            continue
        turn = abs((degrees(atan2(after[1], after[0]) - atan2(before[1], before[0])) + 180) % 360 - 180)
        boundary["same" if turn <= 15 else "bend" if turn <= 75 else "cross" if turn <= 105 else "back"] += 1
        jumps.append(float(np.linalg.norm(jump) / (PX_PER_BEAT * gap)))
    mins, crowded = crowding(onsets)
    sixteenth = np.mean(abs(gaps - .25) < .04)
    return {
        "onsets": n,
        "spacing_ratio": ratio,
        "grid16": float(np.mean(np.all(np.round(points) % 16 == 0, axis=1))),
        "grid48": float(np.mean(np.all(np.round(points) % 48 == 0, axis=1))),
        "straight_turns": sum(t < 5 for t in short) / max(1, len(short)),
        "within_phrase_turns": len(short),
        "reversals": sum(t > 135 for t in short) / max(1, len(short)),
        "monotonic_phrases": sum(monotonic(centers[g]) for g in long_groups) / max(1, len(long_groups)),
        "long_phrases": len(long_groups),
        "phrase_face_change_within": changes_within / max(1, same_within),
        "phrase_face_change_across": changes_across / max(1, same_across),
        "one_face_phrases": one_face / max(1, eligible_faces),
        "line_face_change_within": line_within / max(1, line_pairs),
        "line_one_face": line_one_face / max(1, line_eligible),
        "line_monotonic": sum(monotonic(centers[g]) for g in long_lines) / max(1, len(long_lines)),
        "line_onsets_p50": percentile([len(g) for g in lines], 50),
        "line_beats_p50": percentile([beats[g[-1]] - beats[g[0]] for g in lines], 50),
        "step_vocabulary": vocab,
        "face_change_by_gap": change_bins,
        "boundary_turns": boundary,
        "boundary_jump_ratio_p50": percentile(jumps, 50),
        "phrase_entry_px_p10": percentile(entry, 10),
        "phrase_entry_px_p50": percentile(entry, 50),
        "crowded": crowded,
        "crowd_min_px_p1": percentile(mins, 1),
        "crowd_min_px_p5": percentile(mins, 5),
        "crowd_min_px_p50": percentile(mins, 50),
        "chord_px_p50": percentile(chord_gap, 50),
        "chord_mirror": chord_mirror / max(1, len(chords)) if chords else None,
        "chord_stacked": chord_stacked / max(1, len(chords)) if chords else None,
        "orientation": orient,
        "row_change_px_p50": percentile(row_steps, 50),
        "sixteenth_gaps": float(sixteenth),
        "chords": len(chords) / n,
        "slides": sum(o.slide for o in onsets) / n,
        "holds": sum(o.hold for o in onsets) / n,
        "phrase_beats_p50": percentile([beats[g[-1]] - beats[g[0]] for g in groups], 50),
        "phrase_onsets_p50": percentile([len(g) for g in groups], 50),
        "phrase_start_on_beat": sum(abs(beats[g[0]] - round(beats[g[0]])) < .04 for g in groups) / len(groups),
    }


def onsets_from_events(events) -> list[Onset]:
    """Generated or loaded chart events as playfield onsets."""
    return [
        Onset(e.time / 1000, e.beat, list(e.positions) or [(960., 540.)],
              tuple(b for b in e.buttons if b < 4), slide=any(b >= 4 for b in e.buttons),
              hold=bool(e.hold or e.end_time is not None), flight=4 * e.period / 1000)
        for e in events
    ]
