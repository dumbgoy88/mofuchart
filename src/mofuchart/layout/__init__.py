"""Lay out targets as official Mega Mix+ charts do: one constant-speed path.

Measured on 1,042 official charts (docs/research/mm_official_layout.md):

- Consecutive targets are 192 px apart per beat of gap, on every tier and
  tempo, and the jump from one phrase to the next keeps about that speed.
- Steps are horizontal, a shallow (5:3) diagonal or vertical, so targets sit
  on a 16 px grid.
- A phrase (no rest of about one beat) is a straight, monotonic line. Turns,
  new rows and reversals happen at rests.
- Targets that share the screen are never crowded. Two targets at least one
  beat apart that are visible together are almost never within 100 px.
- Below Extreme, chords are wide horizontal pairs mirrored about the center.
  On Extreme and above they are compact stacks next to the path.

Each phrase is placed by scoring every combination of entry jump, heading
and optional bend against those priors, with crowding as a hard constraint.
"""

from itertools import combinations
from math import atan2, cos, degrees, hypot, log, pi, sin
from random import Random

import numpy as np

from mofuchart.generate.models import Event
from mofuchart.generate.rhythm import gesture_key
from mofuchart.priors import HEATMAP, PRIORS

MIN_X, MAX_X = 96, 1824
MIN_Y, MAX_Y = 144, 912
TARGET_X, TARGET_Y = (192, 1728), (160, 896)
# Official p10 margins (288 / 216 px). Targets beyond them are uncommon.
SOFT_X, SOFT_Y = (288, 1632), (216, 864)
MIN_SEPARATION = 42
VISUAL_WINDOW_MS = 750  # Legacy validation uses this minimum visibility overlap.
APPROACH_DISTANCE = 1200
APPROACH_AMPLITUDE = 500
APPROACH_FREQUENCY = 2
PX_PER_BEAT = 192.
CROWD_PX = 100.
GRID = 16
REST = .96

# Unit headings per beat: horizontal, 5:3 diagonal, vertical (official
# half-beat steps are (96, 0), (80, 48) and (0, 96)).
HEADINGS = np.array([
    (192, 0), (-192, 0),
    (160, 96), (160, -96), (-160, 96), (-160, -96),
    (0, 192), (0, -192),
], dtype=float)
HEADING_CLASS = np.array([0, 0, 1, 1, 1, 1, 2, 2])
# Official half-beat steps by tier: horizontal / diagonal / vertical.
VOCABULARY = ((.79, .18, .03), (.69, .25, .06), (.61, .30, .09), (.59, .33, .08), (.56, .38, .06))
# Heading change across a rest of 1-2 beats: same / bend / cross / back.
BOUNDARY = ((.60, .10, .03, .27), (.53, .13, .04, .30), (.40, .17, .07, .36),
            (.38, .18, .07, .37), (.36, .18, .04, .42))
# Share of four-plus-onset phrases that bend (official "curved" share, part
# of which are rim bounces).
BEND = (.10, .10, .15, .22, .28)
JUMP_FACTORS = np.array([1., 1.25, 1.5, 2.])
JUMP_COST = np.array([0., 1.6, 2.6, 4.0])


def flight(event):
    return round(4 * event.period)


def moving_position(x, y, angle, remaining, visibility, distance=APPROACH_DISTANCE,
                    amplitude=APPROACH_AMPLITUDE, frequency=APPROACH_FREQUENCY):
    # HBUtils.calculate_note_sine. 0° in PH points right in canvas coordinates.
    phase = remaining / max(1, visibility)
    longitudinal = phase * distance
    lateral = sin(phase * pi * frequency) * amplitude / 12
    c, s = cos(angle * pi / 180), sin(angle * pi / 180)
    return x + longitudinal * c - lateral * s, y + longitudinal * s + lateral * c


def path_conflict(a, b):
    """Sample simultaneous incoming targets near their judgement windows."""
    ta, xa, ya, aa, fa = a[:5]
    tb, xb, yb, ab, fb = b[:5]
    before = min(ta, tb)
    for lookback in (0, 75, 150, 250):
        d1, d2 = ta - before + lookback, tb - before + lookback
        if d1 > fa or d2 > fb:
            continue
        p = moving_position(xa, ya, aa, d1, fa, *a[5:])
        q = moving_position(xb, yb, ab, d2, fb, *b[5:])
        if hypot(p[0] - q[0], p[1] - q[1]) < 32 and 0 <= p[0] <= 1920 and 0 <= p[1] <= 1080:
            return True
    return False


def phrases(events: list[Event]):
    """Split at rests of about one beat, where official charts turn."""
    start = 0
    for i, (a, b) in enumerate(zip(events, events[1:]), 1):
        if b.beat - a.beat >= REST:
            yield start, events[start:i]
            start = i
    if events:
        yield start, events[start:]


def step_distance(gap):
    """Official spacing: 192 px per beat, capped for long rests."""
    return PX_PER_BEAT * min(gap, 3.)


def fold(values, low, high):
    """Reflect coordinates into [low, high], like a target bouncing off the rim."""
    span = high - low
    t = np.mod(values - low, 2 * span)
    return low + np.where(t <= span, t, 2 * span - t), np.floor((values - low) / span) != 0


def turn_class(a, b):
    """same / bend / cross / back for the angle between two headings."""
    turn = abs((degrees(atan2(b[1], b[0]) - atan2(a[1], a[0])) + 180) % 360 - 180)
    return 0 if turn <= 15 else 1 if turn <= 75 else 2 if turn <= 105 else 3


TURN_CLASS = np.array([[turn_class(a, b) for b in HEADINGS] for a in HEADINGS])
CLASS_SIZE = np.array([[np.sum(TURN_CLASS[i] == c) for c in range(4)] for i in range(len(HEADINGS))])
HEAT = np.array(HEATMAP, dtype=float)
HEAT_COST = np.log(HEAT.max() / np.maximum(.15, HEAT))


def neighbor_headings(h):
    """Headings one vocabulary step away (31° or 59°) for a bend."""
    angle = np.degrees(np.arctan2(HEADINGS[:, 1], HEADINGS[:, 0]))
    base = angle[h]
    turn = np.abs((angle - base + 180) % 360 - 180)
    return [int(i) for i in np.flatnonzero((turn > 15) & (turn <= 62))]


def shape_offsets(beats, rank, long):
    """Relative point offsets for every (heading, bend) shape of a phrase.

    Returns offsets (S, n, 2), heading index per shape, final heading per
    shape and a prior cost per shape.
    """
    rel = np.asarray(beats) - beats[0]
    vocab = np.asarray(VOCABULARY[rank])
    shapes, first, last, costs = [], [], [], []
    straight_cost = -log(1 - BEND[rank]) if long else 0.
    gaps = np.diff(rel)
    # Bend after the longest internal gap in the middle of the phrase.
    pivot = None
    if long and len(rel) >= 5:
        inner = range(2, len(rel) - 2)
        pivot = max(inner, key=lambda i: (round(gaps[i - 1], 2), -abs(i - len(rel) / 2)))
    for h, heading in enumerate(HEADINGS):
        # Weak heading prior: the boundary-turn prior already carries most
        # of the direction structure; this keeps the overall mix official.
        cls_cost = -.8 * log(vocab[HEADING_CLASS[h]] / np.sum(HEADING_CLASS == HEADING_CLASS[h]))
        shapes.append(rel[:, None] * heading)
        first.append(h)
        last.append(h)
        costs.append(cls_cost + straight_cost)
        if pivot is not None:
            for g in neighbor_headings(h):
                offsets = rel[:, None] * heading
                turn = rel[pivot]
                offsets[pivot:] = turn * heading + (rel[pivot:, None] - turn) * HEADINGS[g]
                shapes.append(offsets)
                first.append(h)
                last.append(g)
                costs.append(cls_cost - log(BEND[rank] / 4))
    return np.array(shapes), np.array(first), np.array(last), np.array(costs)


def chord_partner(points, rank, heading):
    """Second target of a two-face chord, for every candidate primary point."""
    x, y = points[..., 0], points[..., 1]
    if rank <= 2:
        # Wide horizontal pair mirrored about the screen center.
        mirror = 1920 - x
        side = np.where(x < 960, 1, -1)
        px = np.where(np.abs(mirror - x) >= 400, mirror, x + side * 480)
        return np.stack([px, y], axis=-1)
    # Compact stack beside the path. Axis-aligned pairs keep their full
    # separation even at the ends of a diagonal or vertical phrase.
    hx, hy = heading[..., 0], heading[..., 1]
    vertical = abs(hx) >= abs(hy)
    px = np.where(vertical, x, x + np.where(x < 960, 192, -192))
    py = np.where(vertical, y + np.where(y < 540, 192, -192), y)
    return np.stack([px, py], axis=-1)


def clearance(beat_gap):
    """Minimum distance for two targets on screen together, by rhythm gap."""
    return np.minimum(CROWD_PX, np.maximum(44., .75 * PX_PER_BEAT * np.abs(beat_gap)))


def snap(points):
    return np.round(points / GRID) * GRID


def place(events: list[Event], rng: Random, complexity: float = 1., rank: int = 3, *, straight=False) -> None:
    """Assign positions and approach angles along one constant-speed path."""
    visible = []  # time ms, x, y, beat, approach angle, flight ms
    previous_point = None
    previous_heading = None
    previous_beat = None
    motifs = {}
    for _, group in phrases(events):
        beats = [e.beat for e in group]
        times = np.array([e.time for e in group], dtype=float)
        flights = np.array([flight(e) for e in group], dtype=float)
        long = len(group) >= 4 and not straight
        offsets, first, last, shape_cost = shape_offsets(beats, rank, long)
        # Entry jumps: from the previous phrase's last target, 192 px per beat
        # of rest, in any vocabulary direction (stretched only if needed).
        if previous_point is None or beats[0] - previous_beat >= 8:
            # Opening phrase, or after a long break: start anywhere sensible.
            xs = np.arange(384, 1537, 96)
            ys = np.array([240, 336, 720, 816, 528])
            starts = np.array([(x, y) for x in xs for y in ys], dtype=float)
            start_cost = np.zeros(len(starts))
            start_turn = None
        else:
            gap = beats[0] - previous_beat
            length = step_distance(gap)
            jumps = (HEADINGS[None, :, :] / PX_PER_BEAT * length * JUMP_FACTORS[:, None, None]).reshape(-1, 2)
            starts = previous_point + jumps
            start_cost = np.repeat(JUMP_COST * (1.5 if len(group) == 1 else 1.), len(HEADINGS))
            start_turn = previous_heading
        starts = np.round(starts / 48) * 48
        # Candidates: starts × shapes.
        points = starts[:, None, None, :] + offsets[None, :, :, :]
        C = points.shape[0] * points.shape[1]
        points = points.reshape(C, len(group), 2)
        shape_index = np.tile(np.arange(len(offsets)), len(starts))
        start_index = np.repeat(np.arange(len(starts)), len(offsets))
        cost = start_cost[start_index] + shape_cost[shape_index]
        if start_turn is not None:
            prior = np.asarray(BOUNDARY[rank])
            classes = TURN_CLASS[start_turn][first[shape_index]]
            cost += -np.log(prior[classes] / CLASS_SIZE[start_turn][classes])
        # Rim bounces keep the path inside the playfield. They are allowed
        # (official charts bounce long diagonals) but cost something.
        fx, bx = fold(points[..., 0], *TARGET_X)
        fy, by = fold(points[..., 1], *TARGET_Y)
        points = snap(np.stack([fx, fy], axis=-1))
        bounces = (bx | by).any(axis=1)
        cost += np.where(bounces, (4., 4., 3., 1.6, 1.4)[rank], 0.)
        # Chord partners join the candidate's targets for every check.
        chord = [i for i, e in enumerate(group) if len(e.buttons) == 2]
        heading_vec = HEADINGS[first[shape_index]]
        all_points = [points]
        all_times, all_beats = [times], [np.asarray(beats)]
        for i in chord:
            partner = snap(chord_partner(points[:, i, :], rank, heading_vec))
            all_points.append(partner[:, None, :])
            all_times.append(times[i:i + 1])
            all_beats.append(np.asarray(beats[i:i + 1]))
        stacked = np.concatenate(all_points, axis=1)
        ptimes = np.concatenate(all_times)
        pbeats = np.concatenate(all_beats)
        pflight = np.concatenate([flights] + [flights[i:i + 1] for i in chord])
        # Crowding against targets still on screen from earlier phrases. A
        # pair at least a beat apart must keep 100 px; closer rhythm pairs
        # keep most of their timed spacing (never under the 44 px overlap).
        crowd = np.zeros(C)
        near = np.zeros(C)
        if visible:
            v = np.array(visible)
            # Target pairs visible together: the earlier one is still unhit
            # when the later one spawns.
            together = v[None, :, 0] >= (ptimes - pflight)[:, None]
            if together.any():
                d = np.linalg.norm(stacked[:, :, None, :] - v[None, None, :, 1:3], axis=-1)
                crowd += np.sum((d < clearance(pbeats[:, None] - v[None, :, 3])) & together[None], axis=(1, 2))
                # Official phrase entries keep ~190 px or more from earlier
                # phrases. The previous phrase's last target is the path itself.
                mask = together & ((pbeats[:, None] - v[None, :, 3]) >= .99)
                near += np.sum(np.clip((190 - d) / 90, 0, None) ** 2 * mask[None], axis=(1, 2))
        # Crowding inside the phrase (after a bounce or bend) and around
        # chord partners.
        if stacked.shape[1] >= 2:
            d = np.linalg.norm(stacked[:, :, None, :] - stacked[:, None, :, :], axis=-1)
            spread = np.abs(pbeats[None, :] - pbeats[:, None])
            pairs = np.triu(np.ones_like(spread, dtype=bool), 1)
            crowd += np.sum((d < clearance(spread)) & pairs[None], axis=(1, 2))
        cost += 60. * crowd + 2.8 * near
        # Official targets favor the upper and lower bands and avoid the rim.
        rows = np.clip((stacked[..., 1] // 180).astype(int), 0, 5)
        cols = np.clip((stacked[..., 0] // 192).astype(int), 0, 9)
        cost += .55 * HEAT_COST[rows, cols].mean(axis=1)
        outside = ((stacked[..., 0] < SOFT_X[0]) | (stacked[..., 0] > SOFT_X[1])).sum(axis=1) \
            + ((stacked[..., 1] < SOFT_Y[0]) | (stacked[..., 1] > SOFT_Y[1])).sum(axis=1)
        cost += 2.6 * outside / stacked.shape[1]
        # Compare relative distances, invariant to reflection and rotation.
        # Keep a repeated formation only when a clean placement supports it.
        key = None
        if len(group) >= 3 and group[0].section == group[-1].section:
            key = gesture_key(group)
            distances = np.linalg.norm(points[:, :, None] - points[:, None, :], axis=-1)
            reference = motifs.get(key)
            if reference and reference[0] != group[0].section and rng.random() < PRIORS[rank].reuse:
                mismatch = np.mean(abs(distances - reference[1]), axis=(1, 2))
                cost += np.minimum(4., mismatch / 10)
        # Gumbel noise samples candidates in proportion to exp(-cost), so the
        # turn and heading priors come out at their official rates instead of
        # the single most likely choice every time.
        uniform = np.array([rng.random() for _ in range(C)])
        cost -= -np.log(-np.log(np.clip(uniform, 1e-9, 1 - 1e-9)))
        order = np.argsort(cost)
        best_score = float("inf")
        # Use the actual approach angles for both notes, including pairs in
        # the same phrase. Keep geometry and crowding as the primary costs.
        for c in order[:12]:
            if cost[c] >= best_score:
                break
            heading = HEADINGS[first[shape_index[c]]]
            end_heading = HEADINGS[last[shape_index[c]]]
            notes = approach_notes(group, stacked[c], chord, heading, end_heading)
            conflicts = sum(path_conflict(n, o) for n in notes for o in recent_notes(visible, n))
            conflicts += sum(path_conflict(a, b) for a, b in combinations(notes, 2) if abs(a[0] - b[0]) <= 610)
            candidate_score = cost[c] + 3.5 * conflicts
            if candidate_score < best_score:
                best, best_notes, best_score = int(c), notes, candidate_score
        if key is not None:
            motifs.setdefault(key, (group[0].section, distances[best]))
        apply(group, best_notes, chord)
        for e in group:
            for (x, y), angle in zip(e.positions, e.angles, strict=True):
                visible.append((e.time, x, y, e.beat, angle, flight(e)))
        # Keep only targets that could still share the screen.
        horizon = group[-1].time - 6 * group[-1].period
        visible = [v for v in visible if v[0] >= horizon]
        endpoint = np.array(group[-1].positions[0], dtype=float)
        if len(group) > 1:
            delta = np.array(group[-1].positions[0], dtype=float) - np.array(group[-2].positions[0], dtype=float)
            previous_heading = nearest_heading(delta) if np.hypot(*delta) > 1 else int(last[shape_index[best]])
        elif previous_point is not None and np.hypot(*(endpoint - previous_point)) > 1:
            previous_heading = nearest_heading(endpoint - previous_point)
        else:
            previous_heading = int(last[shape_index[best]])
        previous_point = endpoint
        previous_beat = group[-1].beat
    place_chains(events)


def nearest_heading(delta) -> int:
    angle = atan2(delta[1], delta[0])
    angles = np.arctan2(HEADINGS[:, 1], HEADINGS[:, 0])
    return int(np.argmin(np.abs((angles - angle + pi) % (2 * pi) - pi)))


def approach_angle(x, y, heading):
    """Approach perpendicular to the path, from the nearer screen side."""
    hx, hy = heading
    norm = max(1., hypot(hx, hy))
    nx, ny = -hy / norm, hx / norm
    if (x - 960) * nx + (y - 540) * ny < 0:
        nx, ny = -nx, -ny
    return round(degrees(atan2(ny, nx)), 1)


def approach_notes(group, points, chord, heading, end_heading):
    notes = []
    for i, e in enumerate(group):
        x, y = points[i]
        direction = heading if i < len(group) / 2 else end_heading
        notes.append((e.time, x, y, approach_angle(x, y, direction), flight(e)))
    for k, i in enumerate(chord):
        x, y = points[len(group) + k]
        notes.append((group[i].time, x, y, approach_angle(x, y, heading), flight(group[i])))
    return notes


def recent_notes(visible, note):
    t = note[0]
    return [(vt, vx, vy, angle, vision) for vt, vx, vy, _, angle, vision in visible if 0 < t - vt <= 610]


def apply(group, notes, chord):
    partner_of = {i: len(group) + k for k, i in enumerate(chord)}
    for i, e in enumerate(group):
        _, x, y, angle, _ = notes[i]
        e.positions = [(int(x), int(y))]
        e.angles = [angle]
        if i in partner_of:
            _, px, py, partner_angle, _ = notes[partner_of[i]]
            e.positions.append((int(px), int(py)))
            e.angles.append(partner_angle)


def place_chains(events):
    for e in events:
        if e.chain_beats <= 0:
            continue
        x, y = e.positions[0]
        pieces = round(e.chain_beats * 8)
        direction = -1 if e.buttons[0] == 4 else 1
        nearby = [other for other in events if other is not e
                  and abs(other.time - e.time) < max(flight(e), flight(other)) + e.period * e.chain_beats]
        best = (float("inf"), [])
        for slope in (0, -.22, .22, -.58, .58, -1., 1.):
            chain = [
                (e.time + round(e.period * i / 8), round(x + direction * i * 29), round(y + slope * i * 29))
                for i in range(1, pieces + 1)
            ]
            if any(not (MIN_X <= cx <= MAX_X and MIN_Y <= cy <= MAX_Y) for _, cx, cy in chain):
                continue
            score = sum(abs(t - other.time) <= flight(other) and hypot(cx - nx, cy - ny) < 32
                        for t, cx, cy in chain for other in nearby for nx, ny in other.positions)
            if score < best[0]:
                best = score, chain
            if score == 0:
                break
        if best[0] == 0:
            e.chain = best[1]
