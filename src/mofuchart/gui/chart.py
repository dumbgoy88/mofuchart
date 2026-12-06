"""Editable Project Heartbeat chart drafts with slide chains and manual-edit locks.

Locks and deletions are tracked per ``(time, button)`` slot in a MofuChart
sidecar, so the native chart JSON only ever holds fields the game already reads.
"""

import json
from bisect import bisect_left
from dataclasses import dataclass
from math import hypot
from pathlib import Path

from ..difficulty import DIFFICULTIES, JACK_MS, peak_count
from ..export.heartbeat import NOTE_LAYERS, chart_data
from ..layout import APPROACH_AMPLITUDE, APPROACH_DISTANCE, APPROACH_FREQUENCY, MIN_SEPARATION, VISUAL_WINDOW_MS
from ..validate import VECTOR, Validation, inspect_chart


NOTE_KINDS = ("Note", "DoubleNote", "SustainNote")
SLIDES = (4, 5)
PIECES = (6, 7)
ARCADE_HOLD_MS = 5000  # Longest arcade hold bonus, as the evaluator measures it.
TOMBSTONE_MS = 40


@dataclass(eq=False)
class Note:
    raw: dict
    layer: dict
    x: float
    y: float
    locked: bool = False

    @property
    def time(self) -> int:
        return self.raw["time"]

    @property
    def button(self) -> int:
        return self.raw.get("note_type", 3)

    @property
    def piece(self) -> bool:
        return self.button in PIECES

    @property
    def slot(self) -> tuple[int, int]:
        return self.time, self.button


def read_note(raw: dict, layer: dict) -> Note | None:
    if raw.get("type") not in NOTE_KINDS or type(raw.get("time")) is not int:
        return None
    position = VECTOR.fullmatch(raw.get("position", "Vector2(960, 540)"))
    return Note(raw, layer, *map(float, position.groups())) if position else None


@dataclass
class Splice:
    added: int
    removed: int
    kept: int
    skipped: int


class Chart:
    """Editable chart draft, with note identity kept stable across timeline edits."""

    def __init__(self, path: Path, edits: dict | None = None):
        self.path = path
        self.original = path.read_bytes()
        self.data = json.loads(self.original.decode("utf-8-sig"))
        if self.data.get("format_version") != 2:
            raise ValueError(f"{path.name} must use Project Heartbeat chart format 2")
        self.notes = []
        self.dirty = False
        for layer in self.data.get("layers", []):
            for raw in layer["timing_points"]:
                note = read_note(raw, layer)
                if note:
                    self.notes.append(note)
        edits = edits or {}
        locked = {tuple(slot) for slot in edits.get("locked", [])}
        self.deleted = {tuple(slot) for slot in edits.get("deleted", [])}
        for note in self.notes:
            note.locked = not note.piece and note.slot in locked
        self.sort_notes()

    def edits(self) -> dict:
        return {
            "locked": sorted(list(note.slot) for note in self.notes if note.locked),
            "deleted": sorted(list(slot) for slot in self.deleted),
        }

    def sort_notes(self):
        """Re-index times, chain membership, and hold windows after a change."""
        self.notes.sort(key=lambda note: (note.time, note.button))
        self.times = [note.time for note in self.notes]
        # Pieces bind to the latest slide head on their own layer, as the game does.
        self.chains, self.heads = {}, {}
        current = {}
        for note in self.notes:
            key = id(note.layer)
            if note.button in SLIDES:
                current[key] = note
            elif note.piece and key in current:
                head = current[key]
                self.chains.setdefault(head, []).append(note)
                self.heads[note] = head
        self.hold_ends = {}
        upcoming = {}
        for note in reversed(self.notes):
            if note.raw["type"] == "SustainNote" and type(note.raw.get("end_time")) is int:
                self.hold_ends[note] = note.raw["end_time"]
            elif note.raw.get("hold"):
                self.hold_ends[note] = min(note.time + ARCADE_HOLD_MS, upcoming.get(note.button, 10**12))
            upcoming[note.button] = note.time
        self.longest_tail = max((self.end_of(note) - note.time for note in self.notes), default=0)

    def end_of(self, note: Note) -> int:
        """Last moment this input is on screen: hold release or final chain piece."""
        pieces = self.chains.get(note)
        return max(note.time, self.hold_ends.get(note, 0), pieces[-1].time if pieces else 0)

    def head_of(self, note: Note) -> Note:
        return self.heads.get(note, note)

    def lock(self, note: Note):
        self.head_of(note).locked = True
        self.dirty = True

    def move(self, note: Note, x: float, y: float):
        x, y = round(min(1920, max(0, x))), round(min(1080, max(0, y)))
        if (note.x, note.y) == (x, y):
            return
        dx, dy = x - note.x, y - note.y
        for target in (note, *self.chains.get(note, ())):
            target.x = round(min(1920, max(0, target.x + dx)))
            target.y = round(min(1080, max(0, target.y + dy)))
            target.raw.update(position=f"Vector2({target.x}, {target.y})", pos_modified=True)
        self.lock(note)

    def _layer(self, button: int) -> dict:
        name = NOTE_LAYERS[button]
        layer = next((layer for layer in self.data["layers"] if layer["name"] == name), None)
        if layer is None:
            layer = {"name": name, "timing_points": []}
            self.data["layers"].append(layer)
        return layer

    def _check_free(self, time: int, button: int, layer: dict, ignore: tuple = ()):
        for other in self.notes:
            if other in ignore:
                continue
            if other.button == button and other.time == time:
                raise ValueError("That button already has a note at this time.")
            end = other.raw.get("end_time")
            if other.button == button and type(end) is int and other.time < time <= end:
                raise ValueError("That button is still holding a sustain at this time.")
        if button in SLIDES:
            for head, pieces in self.chains.items():
                if head not in ignore and head.layer is layer and head.time <= time <= pieces[-1].time:
                    raise ValueError("A slide chain is still running at this time.")

    def add(self, button: int, time: int, x: float, y: float) -> Note:
        layer = self._layer(button)
        self._check_free(time, button, layer)
        x, y = round(min(1920, max(0, x))), round(min(1080, max(0, y)))
        raw = {
            "type": "Note", "time": time, "note_type": button, "entry_angle": 270.0,
            "oscillation_amplitude": APPROACH_AMPLITUDE, "oscillation_frequency": APPROACH_FREQUENCY,
            "distance": APPROACH_DISTANCE, "position": f"Vector2({x}, {y})", "pos_modified": True,
        }
        # Match a neighbour's flight so the new note arrives like the rest of the chart.
        neighbours = [note for note in self.notes if "time_out" in note.raw]
        if neighbours:
            nearest = min(neighbours, key=lambda note: abs(note.time - time))
            raw.update(auto_time_out=nearest.raw.get("auto_time_out", True), time_out=nearest.raw["time_out"],
                       entry_angle=nearest.raw.get("entry_angle", 270.0))
        note = Note(raw, layer, x, y, locked=True)
        layer["timing_points"].append(raw)
        self.notes.append(note)
        self.deleted.discard(note.slot)
        self.sort_notes()
        self.dirty = True
        return note

    def delete(self, note: Note):
        if note.piece:
            self.lock(note)
        else:
            self.deleted.add(note.slot)
        for target in (*self.chains.get(note, ()), note):
            target.layer["timing_points"].remove(target.raw)
            self.notes.remove(target)
        self.sort_notes()
        self.dirty = True

    def retime(self, note: Note, time: int, duration: int):
        """Move a note in time, carrying its sustain end or chain pieces with it."""
        if time == note.time:
            return
        delta = time - note.time
        pieces = self.chains.get(note, [])
        end = note.raw.get("end_time")
        new_end = None if end is None else end + delta
        last = max(time, new_end or 0, pieces[-1].time + delta if pieces else 0)
        if not 0 <= time or last >= duration:
            raise ValueError("The note would extend past the audio.")
        if note.piece:
            head = self.heads.get(note)
            if head is None or time <= head.time:
                raise ValueError("A chain piece must stay after its slide.")
            if any(other.time > head.time and other.time <= time and other.button in SLIDES
                   and other.layer is note.layer for other in self.notes):
                raise ValueError("A chain piece cannot cross the next slide.")
        else:
            self._check_free(time, note.button, note.layer, (note, *pieces))
            if note.button in SLIDES and any(
                other.button in SLIDES and other is not note and other.layer is note.layer
                and time < other.time <= last for other in self.notes
            ):
                raise ValueError("The slide chain would run into the next slide.")
        old = note.slot
        self.lock(note)
        for target in (note, *pieces):
            target.raw["time"] += delta
        if new_end is not None:
            note.raw["end_time"] = new_end
        if not note.piece:
            self.deleted.add(old)
            self.deleted.discard(note.slot)
        self.sort_notes()

    def splice(self, events, start: float, end: float, name: str, duration: float, keep_locked=True) -> Splice:
        """Replace the inputs in ``[start, end)`` with regenerated events.

        Everything outside the range stays as it is. Locked notes stay too, and
        generated notes that would collide with what is kept are left out.
        """
        rules = DIFFICULTIES.get(name)
        removed = [
            note for note in self.notes
            if not note.piece and start <= note.time < end and not (keep_locked and note.locked)
        ]
        dropped = set(removed)
        for note in removed:
            dropped.update(self.chains.get(note, ()))
        kept = [note for note in self.notes if note not in dropped]
        inputs = [note for note in kept if not note.piece]
        locked_kept = sum(note.locked and start <= note.time < end for note in inputs)
        tombstones = self.deleted if keep_locked else {
            slot for slot in self.deleted if not start <= slot[0] < end
        }
        input_times = [note.time for note in inputs for _ in range(2 if note.raw["type"] == "DoubleNote" else 1)]
        added, skipped = [], 0
        for event in sorted(events, key=lambda item: item.time):
            if not start <= event.time < end:
                continue
            points = [
                (layer["name"], raw) for layer in chart_data([event])["layers"] for raw in layer["timing_points"]
            ]
            heads = [(layer, read_note(raw, {})) for layer, raw in points if raw["note_type"] not in PIECES]
            if keep_locked and any(
                slot_button == head.button and abs(slot_time - head.time) <= TOMBSTONE_MS
                for _, head in heads for slot_time, slot_button in tombstones
            ):
                skipped += 1
                continue
            if any(self._collides(head, layer, inputs, rules) for layer, head in heads):
                skipped += 1
                continue
            if rules:
                extra = [head.time for _, head in heads for _ in range(2 if head.raw["type"] == "DoubleNote" else 1)]
                nearby = [time for time in input_times if abs(time - event.time) <= 1000] + extra
                if peak_count(nearby, 1000) > rules.peak or peak_count(nearby, 500) > rules.burst:
                    skipped += 1
                    continue
                input_times += extra
            # A new chain stops short of the next kept slide on its layer.
            for layer_name, raw in points:
                if raw["note_type"] in PIECES and any(
                    other.button in SLIDES and other.layer["name"] == layer_name
                    and event.time < other.time <= raw["time"] for other in inputs
                ):
                    continue
                if raw["time"] < duration:
                    added.append((layer_name, raw))

        existing = {layer["name"] for layer in self.data["layers"]}
        layers = []
        for layer in [*self.data["layers"], *(
            {"name": name_, "timing_points": []}
            for name_ in dict.fromkeys(name_ for name_, _ in added) if name_ not in existing
        )]:
            gone = {id(note.raw) for note in dropped if note.layer is layer}
            points = [raw for raw in layer["timing_points"] if id(raw) not in gone]
            points += [raw for name_, raw in added if name_ == layer["name"]]
            points.sort(key=lambda raw: raw["time"])
            layers.append((layer, points))

        before, after = Validation(), Validation()
        inspect_chart(self.data, duration / 1000, name, before)
        candidate = {**self.data, "layers": [{**layer, "timing_points": points} for layer, points in layers]}
        inspect_chart(candidate, duration / 1000, name, after)
        problems = [error for error in after.errors if error not in before.errors]
        if problems:
            raise ValueError("The regenerated section would not validate: " + "; ".join(problems[:3]))

        for layer, points in layers:
            layer["timing_points"] = points
        self.data["layers"] = [layer for layer, _ in layers]
        by_name = {layer["name"]: layer for layer in self.data["layers"]}
        new_notes = [read_note(raw, by_name[layer_name]) for layer_name, raw in added]
        self.notes = kept + new_notes
        self.deleted = set(tombstones)
        self.sort_notes()
        self.dirty = True
        return Splice(
            sum(not note.piece for note in new_notes), len(removed), locked_kept, skipped,
        )

    def _collides(self, head: Note, layer_name: str, inputs: list[Note], rules) -> bool:
        """Whether a generated input clashes with any input that is staying."""
        times = [note.time for note in inputs]
        reach = max(VISUAL_WINDOW_MS, self.longest_tail, head.raw.get("end_time", head.time) - head.time)
        for other in inputs[bisect_left(times, head.time - reach):]:
            gap = head.time - other.time
            if gap < -reach:
                break
            if rules and abs(gap) < rules.min_gap_ms:
                return True
            if rules and head.button == other.button and head.button < 4 and abs(gap) < JACK_MS[rules.rank]:
                return True
            if abs(gap) < VISUAL_WINDOW_MS and hypot(head.x - other.x, head.y - other.y) < MIN_SEPARATION:
                return True
            if head.button == other.button:
                end = other.raw.get("end_time")
                if end is not None and 0 <= gap and head.time <= end:
                    return True
                end = head.raw.get("end_time")
                if end is not None and 0 <= -gap and other.time <= end:
                    return True
        if head.button in SLIDES:
            return any(
                chain_head.layer["name"] == layer_name and chain_head.time <= head.time <= pieces[-1].time
                and chain_head in inputs
                for chain_head, pieces in self.chains.items()
            )
        return False


def chart_summary(notes: list[Note]) -> dict:
    """Song metadata derived from chart notes, matching the exporter's rules."""
    inputs = [note for note in notes if not note.piece]
    sustains = sum(note.raw["type"] == "SustainNote" for note in inputs)
    usage = []
    for note in sorted(inputs, key=lambda note: note.time, reverse=True):
        if note.raw["type"] in ("DoubleNote", "SustainNote") or note.button == 8:
            mode = 1
        elif note.raw.get("hold") or note.button in SLIDES:
            mode = 0
        else:
            continue
        if mode not in usage:
            usage.append(mode)
    return {"note_usage": usage, "max_score": 1000 * (len({note.time for note in inputs}) + sustains)}
