"""Toolkit-independent bridge to MofuChart and the native chart documents."""

import hashlib
import json
import math
import re
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import soundfile as sf

from ..analysis import analyze, cache_entries
from ..audio import decode, ffmpeg
from ..cli import AUDIO_EXTENSIONS
from ..difficulty import DIFFICULTIES
from ..export.heartbeat import NOTE_LAYERS, Metadata, export_song, write_json
from ..generate import generate_chart
from ..install import MANIFEST, data_directory, install, uninstall
from ..profiles import KNOBS, PROFILES
from ..report import write_report
from ..steam import detect_installs
from ..validate import VECTOR, local_file, read_object, validate


VIDEO_EXTENSIONS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v"}
PROFILE_WEIGHTS = {
    name: {knob: getattr(profile, knob) for knob in KNOBS} for name, profile in PROFILES.items()
}
DIFFICULTY_NAMES = tuple(DIFFICULTIES)


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class Options:
    title: str
    artist: str = "Unknown artist"
    composers: tuple[str, ...] = ()
    creator: str = "MofuChart"
    vocals: tuple[str, ...] = ()
    difficulties: tuple[str, ...] = DIFFICULTY_NAMES
    style: str = "balanced"
    weights: dict[str, float] = field(default_factory=dict)
    seed: int = 0
    bpm: float | None = None
    offset_ms: float | None = None


@dataclass
class TimelineData:
    duration: int  # milliseconds
    beats: tuple[float, ...]
    downbeats: tuple[float, ...]
    sections: list[tuple[float, float, str]] = field(default_factory=list)
    vocals: list[float] = field(default_factory=list)
    peaks: np.ndarray | None = None


@dataclass
class Media:
    timeline: TimelineData
    artwork: bytes
    bpm: float
    meter: int
    offset: float
    backend: str


def waveform(path: Path) -> np.ndarray:
    samples = decode(path)
    block = max(1, math.ceil(len(samples) / 8000))
    padded = np.pad(samples, (0, -len(samples) % block)).reshape(-1, block)
    return np.column_stack((padded.min(axis=1), padded.max(axis=1)))


def artwork(path: Path) -> bytes:
    try:
        return ffmpeg([
            "-loglevel", "error", "-i", str(path.resolve()), "-map", "0:v:disp:attached_pic",
            "-an", "-frames:v", "1", "-vf", "scale=512:512:force_original_aspect_ratio=decrease",
            "-c:v", "png", "-f", "image2pipe", "pipe:1",
        ]).stdout
    except ValueError:
        return b""


def timeline(analysis, peaks=None) -> TimelineData:
    return TimelineData(
        round(analysis.duration * 1000), tuple(t * 1000 for t in analysis.timing.beats),
        tuple(t * 1000 for t in analysis.timing.downbeats),
        [(part.start * 1000, part.end * 1000, part.label) for part in analysis.sections],
        [t * 1000 for t, _ in analysis.stem_onsets["vocals"]] if "vocals" in analysis.stem_onsets
        else [onset.time * 1000 for onset in analysis.onsets if onset.vocal >= 0.5],
        peaks,
    )


def inspect_audio(path, bpm, offset, progress, check, previous=None) -> Media:
    progress(0, "Analyzing audio and tempo…", "thinking")
    detected = analyze(path, separation="auto")
    check()
    effective = detected if bpm is None and offset is None else analyze(
        path, bpm=bpm, offset_ms=offset, separation="auto"
    )
    progress(80, "Reading waveform and cover art…", "thinking")
    peaks = previous.timeline.peaks if previous else waveform(path)
    check()
    cover = previous.artwork if previous else artwork(path)
    return Media(
        timeline(effective, peaks), cover, detected.timing.bpm, detected.timing.meter,
        detected.timing.segments[0].start * 1000, detected.separation,
    )


@dataclass
class Generation:
    folder: Path
    timeline: TimelineData


def generate(path: Path, output: Path, options: Options, progress, check, peaks=None) -> Generation:
    """Publish a completed, validated export with the same pipeline as the CLI."""
    if not options.title.strip() or not options.difficulties:
        raise ValueError("Enter a song title and select at least one difficulty.")
    progress(0, "Analyzing audio and tempo…", "thinking")
    check()
    analysis = analyze(path, bpm=options.bpm, offset_ms=options.offset_ms, separation="auto")
    check()
    profile = replace(PROFILES[options.style], **options.weights)
    if peaks is None:
        peaks = waveform(path)
        check()
    data = timeline(analysis, peaks)
    charts = {}
    for index, name in enumerate(options.difficulties):
        progress(15 + 60 * index // len(options.difficulties), f"Charting {name.title()}…", "working")
        charts[name] = generate_chart(analysis, name, profile, options.seed)
        check()
    stem = re.sub(r"[^\w-]+", "-", options.title, flags=re.UNICODE).strip("-_")[:48] or "song"
    stem = f"{stem}-{analysis.audio_hash[:8]}"
    output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".mofuchart-gui-", dir=output) as scratch:
        stage = Path(scratch) / "song"
        progress(78, "Writing Project Heartbeat files…", "working")
        metadata = Metadata(options.title, options.artist, options.composers, options.vocals)
        song = export_song(stage, path, analysis, charts, metadata)
        song["creator"] = options.creator or "MofuChart"
        write_json(stage / "song.json", song)
        check()
        progress(92, "Validating the export…", "working")
        validation = validate(stage)
        write_report(stage, analysis, charts, song, validation, options.style, options.seed)
        if not validation.valid:
            raise ValueError("Export validation failed\n" + "\n".join(validation.errors))
        check()
        number = 1
        while True:
            folder = output / (stem if number == 1 else f"{stem}-{number}")
            if not folder.exists() and not folder.is_symlink():
                try:
                    stage.rename(folder)
                    return Generation(folder, data)
                except OSError:
                    if not folder.is_dir():
                        raise
            number += 1


@dataclass(eq=False)
class Note:
    raw: dict
    layer: dict
    x: float
    y: float

    @property
    def time(self) -> int:
        return self.raw["time"]

    @property
    def button(self) -> int:
        return self.raw.get("note_type", 3)


class Chart:
    """Editable chart draft, with note identity kept stable across timeline edits."""

    def __init__(self, path: Path):
        self.path = path
        self.original = path.read_bytes()
        self.data = json.loads(self.original.decode("utf-8-sig"))
        if self.data.get("format_version") != 2:
            raise ValueError(f"{path.name} must use Project Heartbeat chart format 2")
        self.notes = []
        self.dirty = False
        for layer in self.data.get("layers", []):
            for raw in layer["timing_points"]:
                if raw.get("type") not in ("Note", "DoubleNote", "SustainNote"):
                    continue
                position = VECTOR.fullmatch(raw.get("position", "Vector2(960, 540)"))
                if position and type(raw.get("time")) is int:
                    self.notes.append(Note(raw, layer, *map(float, position.groups())))
        self.sort_notes()

    def sort_notes(self):
        self.notes.sort(key=lambda note: note.time)
        self.times = [note.time for note in self.notes]

    def move(self, note: Note, x: float, y: float):
        x, y = round(min(1920, max(0, x))), round(min(1080, max(0, y)))
        if (note.x, note.y) != (x, y):
            note.x, note.y = x, y
            note.raw.update(position=f"Vector2({x}, {y})", pos_modified=True)
            self.dirty = True

    def add(self, button: int, time: int, x: float, y: float) -> Note:
        if any(note.time == time and note.button == button for note in self.notes):
            raise ValueError("That button already has a note at this time.")
        name = NOTE_LAYERS[button]
        layer = next((layer for layer in self.data["layers"] if layer["name"] == name), None)
        if layer is None:
            layer = {"name": name, "timing_points": []}
            self.data["layers"].append(layer)
        raw = {
            "type": "Note", "time": time, "note_type": button, "entry_angle": 0,
            "oscillation_amplitude": 280.0, "oscillation_frequency": 2,
            "position": f"Vector2({round(x)}, {round(y)})", "pos_modified": True,
        }
        note = Note(raw, layer, round(x), round(y))
        layer["timing_points"].append(raw)
        self.notes.append(note)
        self.sort_notes()
        self.dirty = True
        return note

    def delete(self, note: Note):
        note.layer["timing_points"].remove(note.raw)
        self.notes.remove(note)
        self.sort_notes()
        self.dirty = True

    def retime(self, note: Note, time: int, duration: int):
        if time == note.time:
            return
        end = note.raw.get("end_time")
        new_end = None if end is None else end + time - note.time
        if not 0 <= time < duration or (new_end is not None and new_end >= duration):
            raise ValueError("The note would extend past the audio.")
        if any(other is not note and other.time == time and other.button == note.button for other in self.notes):
            raise ValueError("That button already has a note at this time.")
        note.raw["time"] = time
        if new_end is not None:
            note.raw["end_time"] = new_end
        self.sort_notes()
        self.dirty = True


class Export:
    def __init__(self, folder: Path):
        self.folder = folder
        self.song_path = local_file(folder, "song.json")
        self.song = read_object(self.song_path)
        self.audio = local_file(folder, self.song["audio"])
        self.duration = math.ceil(sf.info(self.audio).duration * 1000)
        self.charts = {
            name: Chart(local_file(folder, details["file"]))
            for name, details in self.song["charts"].items()
        }
        if not self.charts:
            raise ValueError("This export has no charts.")
        self.video = local_file(folder, self.song["video"]) if self.song.get("video") else None
        if self.song.get("preview_image"):
            self.cover = local_file(folder, self.song["preview_image"]).read_bytes()
        else:
            self.cover = b""

    def grid(self, peaks=None) -> TimelineData:
        changes = self.song.get("timing_changes") or [
            {"time": 0, "bpm": self.song.get("bpm", 120), "time_signature": {"numerator": 4}},
        ]
        beats, downbeats = [], []
        for index, change in enumerate(changes):
            start = change["time"]
            stop = changes[index + 1]["time"] if index + 1 < len(changes) else self.duration
            signature = change["time_signature"]
            period = 60000 / change["bpm"] * 4 / signature.get("denominator", 4)
            meter = signature["numerator"]
            first = math.floor(-start / period) if index == 0 else max(0, math.ceil(-start / period))
            last = math.ceil((stop - start) / period) + (index == len(changes) - 1)
            for beat in range(first, last):
                time = start + beat * period
                beats.append(time)
                if beat % meter == 0:
                    downbeats.append(time)
        return TimelineData(self.duration, tuple(beats), tuple(downbeats), peaks=peaks)

    @property
    def dirty(self):
        return any(chart.dirty for chart in self.charts.values())

    def save(self):
        dirty = {name: chart for name, chart in self.charts.items() if chart.dirty}
        if not dirty:
            return
        song_before = self.song_path.read_bytes()
        song = json.loads(song_before.decode("utf-8-sig"))
        for name, chart in dirty.items():
            if song["charts"][name]["file"] != chart.path.name or chart.path.read_bytes() != chart.original:
                raise ValueError(f"{chart.path.name} changed on disk. Reopen the export before editing.")
        with tempfile.TemporaryDirectory(prefix=".mofuchart-edit-", dir=self.folder) as scratch:
            stage = Path(scratch)
            for name, chart in dirty.items():
                for layer in chart.data["layers"]:
                    layer["timing_points"].sort(key=lambda point: point["time"])
                file = stage / chart.path.name
                write_json(file, chart.data)
                usage = []
                inputs = [note for note in chart.notes if note.button not in (6, 7)]
                sustains = sum(note.raw["type"] == "SustainNote" for note in inputs)
                for note in reversed(inputs):
                    if note.raw["type"] in ("DoubleNote", "SustainNote") or note.button == 8:
                        mode = 1
                    elif note.raw.get("hold") or note.button in (4, 5):
                        mode = 0
                    else:
                        continue
                    if mode not in usage:
                        usage.append(mode)
                song["charts"][name].update(
                    hash=hashlib.sha1(file.read_bytes()).hexdigest(), note_usage=usage,
                    max_score=1000 * (len({note.time for note in inputs}) + sustains),
                )
            write_json(stage / "song.json", song)
            originals = {chart.path: chart.original for chart in dirty.values()}
            originals[self.song_path] = song_before
            for path, original in originals.items():
                backup = stage / (path.name + ".bak")
                backup.write_bytes(original)
                backup.replace(path.with_name(backup.name))
            replaced = []
            try:
                for path in originals:
                    (stage / path.name).replace(path)
                    replaced.append(path)
            except OSError:
                for path in reversed(replaced):
                    restore = stage / path.name
                    restore.write_bytes(originals[path])
                    restore.replace(path)
                raise
            for chart in dirty.values():
                chart.original = chart.path.read_bytes()
                chart.dirty = False
            self.song = song


def clear_cache() -> int:
    entries = cache_entries()
    for path in entries:
        path.unlink(missing_ok=True)
    return len(entries)


def installed_songs(data_root: Path) -> list[str]:
    root = data_root / "editor_songs"
    return sorted(path.parent.name for path in root.glob(f"*/{MANIFEST}") if path.is_file())


def check_export(folder: Path):
    return validate(folder)
