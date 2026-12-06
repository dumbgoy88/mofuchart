"""Place readable gestures in Project Heartbeat's 1920 × 1080 space."""

from collections import deque
from math import atan2, cos, degrees, hypot, log, pi, radians, sin
from random import Random

from mofuchart.generate.models import Event
from mofuchart.priors import HEATMAP
from mofuchart.generate.rhythm import gesture_key


def phrases(events: list[Event]):
    """Split at rests of about one beat. Official formations run across vocal
    breaths shorter than that, so a new direction starts only after a rest."""
    start = 0
    for i, (a, b) in enumerate(zip(events, events[1:]), 1):
        if b.beat - a.beat >= .96:
            yield start, events[start:i]
            start = i
    if events:
        yield start, events[start:]

MIN_X, MAX_X = 96, 1824
MIN_Y, MAX_Y = 144, 912
MIN_SEPARATION = 42
VISUAL_WINDOW_MS = 750  # Legacy validation uses this minimum visibility overlap.
APPROACH_DISTANCE = 1200
APPROACH_AMPLITUDE = 500
APPROACH_FREQUENCY = 2
HEAT_WEIGHT = 1.6


def step_distance(gap):
    # Official Extreme medians: 48 / 96 / 144 / 192 / 419 px.
    if gap >= 1.48:  # The official 1.5+ beat bin includes 1.5.
        return 419.
    if gap >= .96:
        return 192.
    return max(46., 192. * gap)


def flight(event):
    return round(4 * event.period)


def moving_position(x, y, angle, remaining, visibility, distance=APPROACH_DISTANCE,
                    amplitude=APPROACH_AMPLITUDE, frequency=APPROACH_FREQUENCY):
    # HBUtils.calculate_note_sine. 0° in PH points right in canvas coordinates.
    phase = remaining / max(1, visibility)
    longitudinal = phase * distance
    lateral = sin(phase * pi * frequency) * amplitude / 12
    c, s = cos(radians(angle)), sin(radians(angle))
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


def path_offsets(group, shape, orientation, mirror):
    x = y = 0.
    points = [(x, y, orientation)]
    for i, (a, b) in enumerate(zip(group, group[1:])):
        direction = orientation
        # Official phrases open with a readable line (88% of first four-target
        # windows). Curves and turns develop from the fourth target onward.
        bend = max(0, i - 2) if len(group) > 4 else i
        if shape == "arc":
            direction += mirror * bend * .45
        elif shape == "zigzag":
            direction += mirror * (bend % 2) * .62 if bend else 0
        elif shape in ("circle", "square"):
            direction += mirror * i * (pi / 2 if shape == "square" else 2 * pi / max(5, len(group) - 1))
        elif shape == "bend":
            direction += mirror * (pi / 3 if i >= 3 else 0)
        width = step_distance(b.beat - a.beat)
        x += width * cos(direction)
        y += width * sin(direction)
        points.append((x, y, direction))
    if len(points) > 1:
        points[0] = (0., 0., points[1][2])
    return points


def notes_at(group, curve, origin, bearing):
    result = []
    ox, oy = origin
    for event, (x, y, angle) in zip(group, curve):
        offsets = (-55, 55) if len(event.buttons) == 2 else (0,)
        # Offset chords symmetrically along the flight direction, preserving
        # the centroid and keeping the corresponding faces distinguishable.
        result.append([
            (event.time, round(ox + x + shift * cos(angle + pi / 2)), round(oy + y + shift * sin(angle + pi / 2)),
             round(degrees(angle) + 90 * bearing, 1), flight(event))
            for shift in offsets
        ])
    return result


def cost_of(rows, visible):
    previous = list(visible)
    overlaps = conflicts = 0
    for row in rows:
        for note in row:
            t, x, y, _, f = note
            if not (MIN_X <= x <= MAX_X and MIN_Y <= y <= MAX_Y):
                return float("inf")
            for other in reversed(previous):
                if other[0] < t - max(f, VISUAL_WINDOW_MS):
                    break
                if hypot(x - other[1], y - other[2]) < MIN_SEPARATION:
                    overlaps += 1
                if t - other[0] <= 610 and path_conflict(note, other):
                    conflicts += 1
            previous.append(note)
    return 110 * overlaps + 5 * conflicts


PEAK_HEAT = max(max(row) for row in HEATMAP)


def heat_cost(rows) -> float:
    """Mean surprise of target positions under the official screen heatmap."""
    total = count = 0
    for row in rows:
        for _, x, y, _, _ in row:
            cell = HEATMAP[min(5, max(0, int(y // 180)))][min(9, max(0, int(x // 192)))]
            total += log(PEAK_HEAT / max(.15, cell))
            count += 1
    return total / max(1, count)


def choose_shape(group, rank, complexity, rng, avoid=None):
    if len(group) < 4:
        return "line"
    if len(group) >= 5 and any(e.hold for e in group) and rng.random() < .018:
        return rng.choice(("circle", "square"))
    # Opening lines dominate official four-event windows (~88%). Bends can
    # establish the first four targets on a line before turning out of it.
    shapes = ("line", "arc", "zigzag", "bend")
    # Curves start after the opening line, so a long phrase still reads as a
    # line first. Official Extreme windows are ~68% line, 13% arc, 5% zigzag.
    long = len(group) > 4
    weights = [.52 if long else .84, (.26 if long else .13) * complexity,
               ((.05 + .025 * rank) if long else .01 * rank) * complexity, .15 if long else 0]
    if avoid in shapes and long:
        weights[shapes.index(avoid)] = 0
    return rng.choices(shapes, weights)[0]


TRANSFORMS = (
    lambda x, y, a: (x, y, a),               # same shape
    lambda x, y, a: (-x, y, pi - a),         # mirrored left-right
    lambda x, y, a: (x, -y, -a),             # mirrored top-bottom
    lambda x, y, a: (-x, -y, a + pi),        # rotated half a turn
)


def place(events: list[Event], rng: Random, complexity: float, rank: int = 3) -> None:
    visible, forms, rhythm_forms, geometry = deque(), {}, {}, {}
    previous_center = None
    previous_beat = None
    for _, gesture in phrases(events):
        # Extremely long streams can exceed the screen at the official speed.
        # Break them at the weakest nearby attack and lay out a new direction.
        groups = []
        while gesture:
            split = next((i for i, note in enumerate(gesture) if note.beat - gesture[0].beat > 5.6), len(gesture))
            if split < len(gesture):
                split = min(range(max(1, split - 4), split + 1),
                            key=lambda i: gesture[i].strength - .20 * (gesture[i].subdivision == 0))
            groups.append(gesture[:split])
            gesture = gesture[split:]
        for part, group in enumerate(groups):
            first = group[0]
            while visible and visible[0][0] < first.time - max(2400, flight(first)):
                visible.popleft()
            key = gesture_key(group)
            signature = key[-1]
            spacing = step_distance(first.beat - previous_beat) if previous_beat is not None else None
            best = (float("inf"), None, None, None)
            # A repeated musical phrase (same section cluster, bar, phase and
            # rhythm) reuses the earlier formation, often reflected or rotated.
            memory = geometry.get(key)
            # Equal-gap lines already match each other, so deliberate reuse is
            # set below the official 64% (Extreme) measured reuse rate.
            if memory is not None and len(group) >= 3 and rng.random() < (.75, .70, .55, .45, .40)[rank]:
                curve, origin, _ = memory
                order = [0, 1, 2, 3] if rng.random() < .25 else [1, 2, 3, 0]
                for t in order:
                    moved = [TRANSFORMS[t](x, y, a) for x, y, a in curve]
                    starts = [origin] if t == 0 else []
                    if previous_center is not None:
                        starts += [(previous_center[0] + spacing * cos(angle), previous_center[1] + spacing * sin(angle))
                                   for angle in (rng.uniform(-pi, pi) for _ in range(10))]
                    else:
                        starts += [(rng.uniform(380, 1540), rng.uniform(254, 802)) for _ in range(10)]
                    for start in starts:
                        rows = notes_at(group, moved, start, rng.choice((-1, 1)))
                        cost = cost_of(rows, visible) + HEAT_WEIGHT * heat_cost(rows)
                        if cost < best[0]:
                            best = (cost, rows, curve, start)
                    if best[0] < 2.3 + HEAT_WEIGHT * .6:
                        break
                if best[0] >= 2.3 + HEAT_WEIGHT * 1.2:
                    best = (float("inf"), None, None, None)
            if best[1] is None:
                shape = forms.get(key) if rng.random() < .80 else None
                if shape is None and len(signature) >= 4 and len(set(signature)) > 1 and rng.random() < .63:
                    shape = rhythm_forms.get(signature)
                # A repeat that is not reused on purpose gets a fresh shape.
                shape = shape if memory is None else None
                shape = shape or choose_shape(group, rank, complexity, rng, memory[2] if memory else None)
                forms.setdefault(key, shape)
                rhythm_forms.setdefault(signature, shape)
                for attempt in range(42):
                    orientation = rng.choice((0, pi, .20, pi - .20, -.20, pi + .20, pi/2, -pi/2, .48, pi + .48))
                    actual_shape = shape if attempt < 32 else "line"
                    if part and attempt < 24:
                        # A long stream split for screen space continues its
                        # heading, so the join reads as a bend, not a jump.
                        orientation = heading + rng.choice((0, .25, -.25, .5, -.5, .8, -.8)) * (1 + attempt // 8)
                        actual_shape = "line"
                    curve = path_offsets(group, actual_shape, orientation, rng.choice((-1, 1)))
                    if part and attempt < 24:
                        origin = (previous_center[0] + spacing * cos(orientation),
                                  previous_center[1] + spacing * sin(orientation))
                    elif previous_center is None:
                        origin = rng.uniform(380, 1540), rng.uniform(254, 802)
                    else:
                        angle = rng.uniform(-pi, pi)
                        radius = spacing * rng.uniform(.84, 1.16) if attempt < 32 else spacing * rng.uniform(.6, 2.1)
                        origin = previous_center[0] + radius * cos(angle), previous_center[1] + radius * sin(angle)
                    bearing = rng.choice((-1, 1))
                    rows = notes_at(group, curve, origin, bearing)
                    # Among clear options, prefer where official charts put
                    # targets: upper and lower bands, away from the rim.
                    cost = cost_of(rows, visible) + HEAT_WEIGHT * heat_cost(rows)
                    if cost < best[0]:
                        best = (cost, rows, curve, origin)
                    if cost < 2.3 + HEAT_WEIGHT * .45 and attempt >= 4:
                        break
            rows = best[1]
            if rows is None or best[0] >= 110:
                # Preserve readable targets even for an unusually long flight
                # or a congested turn. Keep the selected local path if possible.
                for x in (960, 480, 1440):
                    for y in (530, 310, 760):
                        for orientation in (0, pi, .36, pi + .36):
                            curve = path_offsets(group, "line", orientation, 1)
                            trial = notes_at(group, curve, (x, y), 1)
                            cost = cost_of(trial, visible)
                            if cost < best[0]:
                                best = cost, trial, curve, (x, y)
                rows = best[1]
            if memory is None:
                geometry[key] = (best[2], best[3], shape)
            for event, row in zip(group, rows, strict=True):
                event.positions = [(x, y) for _, x, y, _, _ in row]
                event.angles = [angle for _, _, _, angle, _ in row]
                visible.extend(row)
            previous_center = (sum(x for x, _ in group[-1].positions) / len(group[-1].positions),
                               sum(y for _, y in group[-1].positions) / len(group[-1].positions))
            if len(group) > 1:
                (ax, ay), (bx, by) = group[-2].positions[0], group[-1].positions[0]
                heading = atan2(by - ay, bx - ax)
            else:
                heading = rng.uniform(-pi, pi)
            previous_beat = group[-1].beat
    place_chains(events)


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
