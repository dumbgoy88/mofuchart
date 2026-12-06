"""Project Heartbeat chart format 2 and native local song metadata."""

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from mofuchart.analysis.models import Analysis
from mofuchart.audio import write_ogg
from mofuchart.difficulty import DIFFICULTIES, estimate_stars
from mofuchart.generate.models import Event
from mofuchart.layout import APPROACH_AMPLITUDE, APPROACH_DISTANCE, APPROACH_FREQUENCY, flight

NOTE_LAYERS = {0: "UP", 1: "LEFT", 2: "DOWN", 3: "RIGHT", 4: "SLIDE_LEFT", 5: "SLIDE_RIGHT", 8: "HEART"}
LAYER_NAMES = (*NOTE_LAYERS.values(), "SLIDE_LEFT2", "SLIDE_RIGHT2", "Events")


@dataclass
class Metadata:
    title: str
    artist: str = "Unknown artist"
    composers: tuple[str, ...] = ()
    vocals: tuple[str, ...] = ()
    preview_image: Path | None = None
    background_image: Path | None = None


def _json_default(value):
    # numpy scalars/arrays leak in from analysis-derived report values.
    if hasattr(value, "item") and getattr(value, "ndim", 0) == 0:
        return value.item()
    if hasattr(value, "tolist"):
        return value.tolist()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def write_json(path: Path, data) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False, default=_json_default)
    path.write_text(text + "\n", encoding="utf-8")


def chart_data(events: list[Event]) -> dict:
    layers = {name: [] for name in LAYER_NAMES}
    for event in events:
        for button, (x, y), angle in zip(event.buttons, event.positions, event.angles, strict=True):
            note = {
                "type": event.kind, "time": event.time, "note_type": button,
                "position": f"Vector2({x}, {y})", "pos_modified": True,
                "entry_angle": angle, "oscillation_amplitude": APPROACH_AMPLITUDE,
                "oscillation_frequency": APPROACH_FREQUENCY, "distance": APPROACH_DISTANCE,
                "auto_time_out": False, "time_out": flight(event),
            }
            if event.end_time is not None:
                note["end_time"] = event.end_time
            if event.hold:
                note["hold"] = True
            points = layers[NOTE_LAYERS[button]]
            points.append(note)
            for time, px, py in event.chain:
                points.append({**note, "time": time, "note_type": button + 2, "position": f"Vector2({px}, {py})"})
    return {
        "format_version": 2, "editor_settings": {"type": "PerSongEditorSettings"},
        "layers": [{"name": name, "timing_points": points} for name, points in layers.items()],
    }


def export_song(
    folder: Path, source: Path, analysis: Analysis, charts: dict[str, list[Event]], metadata: Metadata,
) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    write_ogg(source, folder / "audio.ogg")
    chorus = [section for section in analysis.sections if section.label == "chorus"]
    preview = max(chorus or analysis.sections, key=lambda section: section.intensity).start
    # Keep enough audio for the menu preview on short clips.
    preview = min(preview, max(0, analysis.duration - 12))
    timing_changes = [
        {
            "type": "TimingChange", "time": round(segment.start * 1000), "bpm": round(segment.bpm, 3),
            "time_signature": {"numerator": analysis.timing.meter, "denominator": 4},
        }
        for segment in analysis.timing.segments
    ]
    tempo = sorted({point["bpm"] for point in timing_changes})
    song = {
        "type": "Song", "title": metadata.title, "artist": metadata.artist,
        "composers": list(metadata.composers), "vocals": list(metadata.vocals), "creator": "MofuChart",
        "audio": "audio.ogg", "use_youtube_for_audio": False, "use_youtube_for_video": False,
        "bpm": round(analysis.timing.bpm, 3), "bpm_string": f"{tempo[0]:g}" if len(tempo) == 1 else f"{tempo[0]:g}-{tempo[-1]:g}",
        "preview_start": round(preview * 1000), "timing_changes": timing_changes, "charts": {},
    }
    if analysis.loudness is not None:
        song.update(has_audio_loudness=True, audio_loudness=analysis.loudness)
    for name, events in charts.items():
        path = folder / f"{name.replace(' ', '_')}.json"
        write_json(path, chart_data(events))
        usage = []
        for event in reversed(events):
            if event.kind in ("DoubleNote", "SustainNote"):
                mode = 1
            elif event.hold or any(button in (4, 5) for button in event.buttons):
                mode = 0
            else:
                continue
            if mode not in usage:
                usage.append(mode)
        song["charts"][name] = {
            "file": path.name, "stars": estimate_stars(events, analysis.duration, DIFFICULTIES[name]),
            "hash": hashlib.sha1(path.read_bytes()).hexdigest(), "note_usage": usage,
            "max_score": 1000 * (len(events) + sum(e.kind == "SustainNote" for e in events)),
        }
    for key in ("preview_image", "background_image"):
        image = getattr(metadata, key)
        if image is not None:
            suffix = image.suffix.lower()
            if suffix not in (".png", ".jpg", ".jpeg", ".webp"):
                raise ValueError(f"Unsupported image format for {key}")
            filename = key + suffix
            shutil.copyfile(image, folder / filename)
            song[key] = filename
    write_json(folder / "song.json", song)
    return song
