"""Difficulty budgets and the Mega Mix+ corpus star model."""

from collections import deque
from math import floor
from dataclasses import dataclass

from .priors import PRIORS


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
    "easy": Difficulty(0, (0, .5), PRIORS[0].nps, 220, 4, 3, 2.5),
    "normal": Difficulty(1, (0, .5), PRIORS[1].nps, 155, 6, 4, 4.5),
    # Official Hard has no sixteenth gaps in the median chart (pooled 3%):
    # the vocal line is simplified to eighths. Triplets stay for swung songs.
    "hard": Difficulty(2, (0, 1/3, .5, 2/3), PRIORS[2].nps, 105, 8, 5, 6.5),
    "extreme": Difficulty(3, (0, .25, 1/3, .5, 2/3, .75), PRIORS[3].nps, 76, 11, 6, 8.5),
    "extra extreme": Difficulty(4, (0, .25, 1/3, .5, 2/3, .75), PRIORS[4].nps, 76, 13, 7, 9.5),
}
JACK_MS = (185, 145, 123, 103, 98)


def jack_ok(gap_ms: float, period_ms: float, rank: int) -> bool:
    """Whether one face may repeat after gap_ms.

    A same-face sixteenth at a moderate tempo is a normal official figure
    (AAAA dominates Hard words). Faster repeats need the other hand.
    """
    return gap_ms >= 85 and gap_ms >= min(JACK_MS[rank], .235 * period_ms)


def peak_count(times_ms: list[int], window_ms: int) -> int:
    queue = deque()
    peak = 0
    for time in sorted(times_ms):
        while queue and time - queue[0] >= window_ms:
            queue.popleft()
        queue.append(time)
        peak = max(peak, len(queue))
    return peak


def single_face(event):
    return event.buttons[0] if len(event.buttons) == 1 and event.buttons[0] < 4 else None


def button_change_rate(events) -> float:
    pairs = [(a, b) for a, b in zip(map(single_face, events), map(single_face, events[1:]))
             if a is not None and b is not None]
    return sum(a != b for a, b in pairs) / max(1, len(pairs))


def star_prediction(events, duration: float) -> float:
    if not events:
        return 1.
    times = [event.time for event in events]
    n = len(times)
    # Exact fitted coefficients, official.star_regression in mm_official_stats.json.
    return (
        .03739275 + 1.35081478 * n / duration
        + .04305901 * peak_count(times, 2000) / 2
        + .10756583 * peak_count(times, 4000) / 4
        + .74550443 * sum(e.subdivision != 0 for e in events) / n
        + 1.18534886 * sum(e.subdivision in (.25, .75) for e in events) / n
        - .66200269 * sum(e.subdivision in (1/3, 2/3) for e in events) / n
        + 2.57240599 * sum(len(e.buttons) > 1 or e.kind == "DoubleNote" for e in events) / n
        + 9.93468139 * sum(e.hold or e.end_time is not None for e in events) / n
        + 1.37671704 * sum(e.buttons[0] in (4, 5) for e in events) / n
        + 3.17725281 * button_change_rate(events)
    )


def estimate_stars(events, duration: float, difficulty: Difficulty) -> float:
    # Round halves up (8.25 → 8.5); Python's round() would send them to even.
    return max(1., min(10., floor(2 * star_prediction(events, duration) + .5) / 2))
