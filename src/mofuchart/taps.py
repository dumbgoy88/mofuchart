"""Tap guides: notes a player taps along to the song, cleaned up for charting.

A guide stores latency-corrected taps in song time and the ranges the player
tapped through. Inside a covered range only tapped slots may hold notes; the
chosen target tier and every tier above keep every tap, and lower tiers thin
them. Outside covered ranges charting stays automatic.
"""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from mofuchart.difficulty import DIFFICULTIES

GUIDE_VERSION = 1
CHORD_WINDOW = .035  # presses this close together form one multi-note
HOLD_BEATS = .9  # a press held this long (and at least HOLD_MIN) asks for a hold
HOLD_MIN = .30
SNAP_LATTICE = (0, 3, 4, 6, 8, 9)  # 16ths and 8th-note triplets, in 12 ticks per beat
TRIPLET_PENALTY = .6
SNAP_SIGMA = .035
SPACING_SLACK = .055


@dataclass(frozen=True)
class Tap:
    time: float  # seconds, song time, latency-corrected
    buttons: tuple[int, ...] = ()  # faces 0-3 (triangle, square, cross, circle); empty = automatic
    release: float | None = None
    multi: int = 1  # keys pressed together; 2+ asks for a multi-note even with automatic buttons


@dataclass
class TapGuide:
    taps: list[Tap] = field(default_factory=list)
    covered: list[tuple[float, float]] = field(default_factory=list)
    target: str = "extreme"
    use_buttons: bool = True

    @property
    def target_rank(self) -> int:
        return DIFFICULTIES[self.target].rank

    def covers(self, times) -> np.ndarray:
        times = np.asarray(times, dtype=float)
        mask = np.zeros(times.shape, dtype=bool)
        for start, end in self.covered:
            mask |= (times >= start) & (times <= end)
        return mask

    def record(self, start: float, end: float, taps: list[Tap]) -> None:
        """Replace everything in [start, end] with a new take."""
        start, end = min(start, end), max(start, end)
        kept = [tap for tap in self.taps if not start <= tap.time <= end]
        self.taps = sorted(kept + [tap for tap in taps if start <= tap.time <= end], key=lambda tap: tap.time)
        self.covered = merge_ranges([*self.covered, (start, end)])

    def clear(self, start: float, end: float) -> None:
        self.taps = [tap for tap in self.taps if not start <= tap.time <= end]
        self.covered = subtract_range(self.covered, start, end)

    def to_json(self) -> dict:
        return {"version": GUIDE_VERSION, "target": self.target, "use_buttons": self.use_buttons,
                "covered": [list(span) for span in self.covered],
                "taps": [{**asdict(tap), "buttons": list(tap.buttons)} for tap in self.taps]}

    @classmethod
    def from_json(cls, data: dict) -> "TapGuide":
        if data.get("version") != GUIDE_VERSION:
            raise ValueError("Unsupported tap guide version")
        target = data.get("target", "extreme")
        if target not in DIFFICULTIES:
            raise ValueError(f"Unknown tap guide difficulty {target!r}")
        taps = [Tap(float(tap["time"]), tuple(int(b) for b in tap.get("buttons", ()) if 0 <= int(b) <= 3),
                    None if tap.get("release") is None else float(tap["release"]),
                    max(1, min(4, int(tap.get("multi", 1))))) for tap in data.get("taps", ())]
        covered = merge_ranges([(float(a), float(b)) for a, b in data.get("covered", ())])
        return cls(sorted(taps, key=lambda tap: tap.time), covered, target, bool(data.get("use_buttons", True)))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.to_json(), indent=1) + "\n", encoding="utf-8")
        temporary.replace(path)

    @classmethod
    def load(cls, path: Path) -> "TapGuide":
        return cls.from_json(json.loads(Path(path).read_text(encoding="utf-8")))


def merge_ranges(spans):
    result = []
    for start, end in sorted((min(a, b), max(a, b)) for a, b in spans):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return result


def subtract_range(spans, start, end):
    result = []
    for a, b in spans:
        if b < start or a > end:
            result.append((a, b))
            continue
        if a < start:
            result.append((a, start))
        if b > end:
            result.append((end, b))
    return result


@dataclass(frozen=True)
class Press:
    """One raw button event from the keyboard or a controller."""
    time: float  # seconds on the playback clock, before latency correction
    button: int | None  # face 0-3, or None for automatic
    down: bool
    key: object = None  # physical key or pad button; defaults to the face

    @property
    def source(self):
        return self.button if self.key is None else self.key


def presses_to_taps(presses, latency: float = 0., rate: float = 1.) -> list[Tap]:
    """Pair downs with releases, merge near-simultaneous downs into chords.

    Presses pair by physical key, so alternating two keys for the same face
    (d-pad down, then cross) gives two taps even when the presses overlap.

    `time` is media time of a file played at `rate` (0.5 = half speed); the
    latency is measured on the same clock, so it is removed before scaling.
    """
    def song(t):
        return (t - latency) * rate

    held: dict = {}
    downs = []
    for press in sorted(presses, key=lambda p: p.time):
        if press.down:
            if press.source in held:
                continue
            entry = [press.time, press.button, None]
            held[press.source] = entry
            downs.append(entry)
        elif press.source in held:
            held.pop(press.source)[2] = press.time
    taps = []
    group = []
    for entry in downs + [None]:
        if entry is not None and group and entry[0] - group[0][0] <= CHORD_WINDOW / max(rate, 1e-3):
            group.append(entry)
            continue
        if group:
            start = float(np.mean([item[0] for item in group]))
            buttons = tuple(sorted({item[1] for item in group if item[1] is not None}))
            releases = [item[2] for item in group if item[2] is not None]
            taps.append(Tap(round(song(start), 4), buttons, round(song(min(releases)), 4) if releases else None,
                            min(4, len(group))))
        group = [entry] if entry is not None else []
    return taps


def calibrate(clicks, taps, window: float = .25) -> float | None:
    """Median delay from each click to the tap answering it (seconds)."""
    clicks, taps = np.asarray(clicks, dtype=float), np.asarray(taps, dtype=float)
    if not len(clicks) or not len(taps):
        return None
    delays = []
    for tap in taps:
        nearest = clicks[np.argmin(abs(clicks - tap))]
        if abs(tap - nearest) <= window:
            delays.append(tap - nearest)
    if len(delays) < 4:
        return None
    return float(np.median(delays))


def snap_taps(guide: TapGuide, times, ticks, periods, evidence) -> dict[int, int]:
    """Map each tap to its own grid slot: near the tap, on a sound, on 16ths first.

    Returns {slot: tap index}. Taps keep their order; two taps never share a
    slot. Triplet slots must be clearly closer to win over a 16th.
    """
    times, ticks, periods = np.asarray(times), np.asarray(ticks) % 12, np.asarray(periods)
    candidates = np.flatnonzero(np.isin(ticks, SNAP_LATTICE))
    slot_times = times[candidates]
    result = {}
    previous = -1
    for index, tap in enumerate(guide.taps):
        reach = min(.10, .40 * float(np.interp(tap.time, times, periods)))
        lo, hi = np.searchsorted(slot_times, (tap.time - reach, tap.time + reach))
        lo = max(lo, previous + 1)
        if previous >= 0:
            # Keep the take's spacing: two taps an 8th apart must not collapse
            # onto neighboring 16ths.
            interval = tap.time - guide.taps[index - 1].time
            lo = max(lo, int(np.searchsorted(slot_times, slot_times[previous] + interval - SPACING_SLACK)))
        if lo >= hi:
            continue
        window = candidates[lo:hi]
        error = (times[window] - tap.time) / SNAP_SIGMA
        score = (-.5 * error ** 2 + 1.2 * np.asarray(evidence)[window]
                 - TRIPLET_PENALTY * np.isin(ticks[window], (4, 8)))
        best = lo + int(np.argmax(score))
        result[int(candidates[best])] = index
        previous = best
    return result


def hold_ms(tap: Tap, period: float) -> int:
    if tap.release is None:
        return 0
    duration = tap.release - tap.time
    return round(1000 * duration) if duration >= max(HOLD_MIN, HOLD_BEATS * period) else 0
