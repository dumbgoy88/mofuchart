"""Lay out targets in readable, repeating phrase formations."""

from collections import deque
from math import atan2, cos, degrees, hypot, pi, sin
from random import Random

from mofuchart.generate.models import Event

MIN_X, MAX_X = 210, 1710
MIN_Y, MAX_Y = 175, 905
MIN_SEPARATION = 105
VISUAL_WINDOW_MS = 750


def position(form: int, phase: float, direction: int, x: int, y: int):
    horizontal = direction * (phase - .5)
    if form == 0:
        return x + horizontal * 1230, y
    if form == 1:
        return x, y + horizontal * 575
    if form == 2:
        return x + horizontal * 1060, y + horizontal * 470
    if form == 3:
        theta = pi * (0.15 + 0.70 * phase)
        return x + direction * 600 * cos(theta), y + 335 - 475 * sin(theta)
    if form == 4:
        theta = phase * 2 * pi - pi / 2
        return x + direction * 455 * cos(theta), y + 300 * sin(theta)
    return x + horizontal * 1150, y + (115 if int(phase * 8) % 2 else -115)


def place(events: list[Event], rng: Random, complexity: float) -> None:
    used = deque()
    motifs = {}
    fallback = [(x, y) for y in range(MIN_Y, MAX_Y + 1, 115) for x in range(MIN_X, MAX_X + 1, 115)]
    groups = {}
    for event in events:
        groups.setdefault(event.bar_start, []).append(event)
    for group in groups.values():
        first, last = group[0].time, group[-1].time
        motif = group[0].motif
        if motif not in motifs:
            forms = (0, 0, 2, 3, 1) if complexity < 0.95 else (0, 2, 3, 4, 5, 1)
            motifs[motif] = (rng.choice(forms), rng.choice((-1, 1)), rng.randint(840, 1080), rng.randint(415, 670))
        form, direction, cx, cy = motifs[motif]
        for event in group:
            while used and event.time - used[0][0] >= VISUAL_WINDOW_MS:
                used.popleft()
            phase = (event.time - first) / (last - first) if last > first else 0.5
            x, y = position(form, phase, direction, cx, cy)
            for i, _ in enumerate(event.buttons):
                target = (round(x), round(y + (140 * i)))
                tx = max(MIN_X, min(MAX_X, target[0]))
                ty = max(MIN_Y, min(MAX_Y, target[1]))
                selected = (tx, ty)
                if any(hypot(tx - px, ty - py) < MIN_SEPARATION for _, px, py in used):
                    selected = min(
                        ((fx, fy) for fx, fy in fallback
                         if all(hypot(fx - px, fy - py) >= MIN_SEPARATION for _, px, py in used)),
                        key=lambda point: hypot(point[0] - tx, point[1] - ty),
                    )
                used.append((event.time, *selected))
                event.positions.append(selected)
                before = position(form, phase - 0.01, direction, cx, cy)
                after = position(form, phase + 0.01, direction, cx, cy)
                tangent = degrees(atan2(after[1] - before[1], after[0] - before[0]))
                # Let the moving note enter from the nearest vertical edge of the pattern.
                event.angles.append(round(tangent + (90 if selected[1] > 540 else -90), 1))
