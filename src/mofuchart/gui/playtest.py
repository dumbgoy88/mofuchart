"""Toolkit-independent keyboard practice judging for the preview.

These windows are the studio's own practice feedback. They approximate the
series' feel and have not been checked against any game's judge.
"""

from collections import Counter

from .chart import SLIDES, Chart, Note


WINDOWS = (("COOL", 30), ("FINE", 70), ("SAFE", 100), ("SAD", 130))
RATINGS = (*(name for name, _ in WINDOWS), "MISS")
LATEST = WINDOWS[-1][1]
PLAYABLE = (0, 1, 2, 3, *SLIDES)


def rate(delta: float) -> str:
    return next((name for name, limit in WINDOWS if abs(delta) <= limit), "MISS")


class Judge:
    """Score presses against one chart, starting from the current playhead."""

    def __init__(self, chart: Chart, position: float = 0):
        self.chart = chart
        self.reset(position)

    def reset(self, position: float = 0):
        self.inputs = [note for note in self.chart.notes if note.button in PLAYABLE]
        self.done = {note for note in self.inputs if note.time < position}
        self.pieces = [piece for pieces in self.chart.chains.values() for piece in pieces if piece.time >= position]
        self.pieces.sort(key=lambda note: note.time)
        self.partial: dict[Note, str] = {}
        self.tally = Counter()
        self.combo = self.best_combo = 0
        self.chain_hits = self.chain_total = 0

    def score(self, rating: str):
        self.tally[rating] += 1
        self.combo = self.combo + 1 if rating in ("COOL", "FINE") else 0
        self.best_combo = max(self.best_combo, self.combo)

    def press(self, button: int, position: float) -> tuple[str, int] | None:
        """Judge one key press. A press with nothing in range is ignored."""
        matches = [
            note for note in self.inputs
            if note.button == button and note not in self.done and abs(position - note.time) <= LATEST
        ]
        if not matches:
            return None
        note = min(matches, key=lambda candidate: abs(candidate.time - position))
        delta = round(position - note.time)
        if note.raw["type"] == "DoubleNote" and note not in self.partial:
            self.partial[note] = rate(delta)
            return "DOUBLE", delta
        rating = self.partial.pop(note, rate(delta))
        self.done.add(note)
        self.score(rating)
        return rating, delta

    def advance(self, position: float, held=()) -> int:
        """Count notes that went by, and chain pieces swept while a slide key is held."""
        missed = 0
        for note in self.inputs:
            if note.time + LATEST >= position:
                break
            if note not in self.done:
                self.done.add(note)
                self.partial.pop(note, None)
                self.score("MISS")
                missed += 1
        while self.pieces and self.pieces[0].time <= position:
            piece = self.pieces.pop(0)
            self.chain_total += 1
            self.chain_hits += piece.button - 2 in held
        return missed

    def summary(self) -> str:
        parts = [f"{name} {self.tally[name]}" for name in RATINGS]
        if self.chain_total:
            parts.append(f"CHAIN {self.chain_hits}/{self.chain_total}")
        return " · ".join(parts) + f" · COMBO {self.combo} (best {self.best_combo})"
