"""Physical limits and star anchors from the local Workshop reference set."""

from collections import deque
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Difficulty:
    rank: int
    subdivisions: tuple[float, ...]
    target_nps: float
    min_gap_ms: int
    peak: int
    burst: int
    star_anchor: float


DIFFICULTIES = {
    "easy": Difficulty(0, (0,), 0.94, 330, 3, 2, 2.5),
    "normal": Difficulty(1, (0, .5), 1.67, 220, 5, 3, 4.5),
    "hard": Difficulty(2, (0, .25, .5, .75), 2.55, 132, 8, 4, 6.5),
    "extreme": Difficulty(3, (0, .25, .5, .75), 3.24, 94, 11, 6, 8.5),
    "extra extreme": Difficulty(4, (0, .25, 1/3, .5, 2/3, .75), 3.88, 82, 13, 7, 9.5),
}


def peak_count(times_ms: list[int], window_ms: int) -> int:
    queue = deque()
    peak = 0
    for time in sorted(times_ms):
        while queue and time - queue[0] >= window_ms:
            queue.popleft()
        queue.append(time)
        peak = max(peak, len(queue))
    return peak


def estimate_stars(events, duration: float, difficulty: Difficulty) -> float:
    if not events:
        return 1.0
    nps = sum(len(event.buttons) for event in events) / duration
    peak = peak_count([event.time for event in events for _ in range(2 if event.kind == "DoubleNote" else len(event.buttons))], 1000)
    special = np.mean([len(e.buttons) > 1 or e.kind != "Note" or e.hold or e.buttons[0] >= 4 for e in events])
    offbeat = np.mean([event.subdivision != 0 for event in events])
    shifts = [np.hypot(a.positions[0][0] - b.positions[0][0], a.positions[0][1] - b.positions[0][1])
              for a, b in zip(events, events[1:]) if b.time - a.time < 400]
    reading = float(np.mean(shifts)) / 500 if shifts else 0
    # The anchors encode difficulty-specific subdivision and input constraints.
    score = difficulty.star_anchor + 0.94 * (nps - difficulty.target_nps)
    score += 0.06 * (peak - (3, 5, 8, 10, 12)[difficulty.rank])
    score += 0.8 * (special - 0.06) + 0.24 * (offbeat - difficulty.rank * 0.12) + 0.16 * (reading - 0.4)
    return float(np.clip(round(score * 2) / 2, 1, 10))
