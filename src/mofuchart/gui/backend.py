"""Toolkit-independent bridge to MofuChart and the native chart documents."""

import hashlib
import json
import math
import re
import tempfile
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import numpy as np
import soundfile as sf

from ..analysis import analyze, cache_entries
from ..audio import decode, ffmpeg
from ..cli import AUDIO_EXTENSIONS
from ..difficulty import DIFFICULTIES
from ..evaluate import evaluate_folder
from ..export import megamix, ppd
from ..export.heartbeat import Metadata, chart_data, export_song, write_json
from ..export.ph_reader import require_local_output
from ..generate import generate_chart
from ..generate.selection import select_arrangement
from ..install import MANIFEST, data_directory, install, uninstall
from ..profiles import KNOBS, NOTE_SOURCES, PROFILES
from ..report import write_report
from ..steam import detect_installs
from ..validate import Validation, inspect_chart, local_file, read_object, validate
from .chart import Chart, Note, chart_summary, read_note


VIDEO_EXTENSIONS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v"}
STYLES = ("auto", *PROFILES)
PROFILE_WEIGHTS = {
    name: {knob: getattr(profile, knob) for knob in KNOBS} for name, profile in PROFILES.items()
}
# The auto sliders start from balanced; only the ones you move override candidates.
STYLE_WEIGHTS = {"auto": PROFILE_WEIGHTS["balanced"], **PROFILE_WEIGHTS}
FORMATS = {
    "heartbeat": "Project Heartbeat · Native",
    "megamix": "Mega Mix+ · Experimental",
    "ppd": "PPD · Experimental",
}
DIFFICULTY_NAMES = tuple(DIFFICULTIES)
SIDECAR = "mofuchart-studio.json"  # Studio state; the games never read it.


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
    style: str = "auto"
    weights: dict[str, float] = field(default_factory=dict)
    seed: int = 0
    bpm: float | None = None
    offset_ms: float | None = None
    format: str = "heartbeat"
    note_source: str = "auto"
    lyrics: str = ""
    vocal_model: str = ""
    vocal_language: str = ""
    taps: str = ""  # Tap guide JSON path; charts with the slot planner when set


def overrides(style: str, weights: dict[str, float]) -> dict[str, float]:
    """Keep only weights that differ from the style, as the CLI does with flags."""
    base = STYLE_WEIGHTS[style]
    return {knob: value for knob, value in weights.items() if knob in base and abs(value - base[knob]) > 0.004}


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
    style: str
    converted: Path | None = None
    warnings: tuple[str, ...] = ()


def convert_package(source: Path, output: Path, format_name: str):
    """Write one EXPERIMENTAL package from a Project Heartbeat folder."""
    require_local_output(output)
    if format_name == "megamix":
        return megamix.export_song(source, output)
    if format_name == "ppd":
        return ppd.export_song(source, output)
    raise ValueError(f"Unknown export format {format_name}")


def convert_export(folder: Path, format_name: str):
    """Convert an open export into a fresh subfolder, never replacing one."""
    number = 1
    while True:
        output = folder / (format_name if number == 1 else f"{format_name}-{number}")
        if not output.exists() and not output.is_symlink():
            return convert_package(folder, output, format_name)
        number += 1


def generate(path: Path, output: Path, options: Options, progress, check, peaks=None) -> Generation:
    """Publish a completed, validated export with the same pipeline as the CLI."""
    if not options.title.strip() or not options.difficulties:
        raise ValueError("Enter a song title and select at least one difficulty.")
    if options.format not in FORMATS:
        raise ValueError(f"Unknown export format {options.format}")
    require_local_output(output)
    progress(0, "Analyzing audio and tempo…", "thinking")
    check()
    guide, levels = None, None
    if options.taps:
        from ..analysis.levels import analyze_with_levels
        from ..taps import TapGuide

        guide = TapGuide.load(Path(options.taps))
        analysis, levels = analyze_with_levels(
            path, bpm=options.bpm, offset_ms=options.offset_ms, separation="auto",
            **vocal_analysis_options(options.note_source, asdict(options)),
        )
    else:
        analysis = analyze(
            path, bpm=options.bpm, offset_ms=options.offset_ms, separation="auto",
            **vocal_analysis_options(options.note_source, asdict(options)),
        )
    check()
    if peaks is None:
        peaks = waveform(path)
        check()
    data = timeline(analysis, peaks)
    comparing = options.style == "auto" and "extreme" in options.difficulties and analysis.duration >= 24
    progress(15, "Comparing Extreme arrangements across styles…" if comparing else "Charting difficulties…", "working")
    charts, style, comparison, alternatives = select_arrangement(
        analysis, list(options.difficulties), options.seed, overrides(options.style, options.weights), options.style,
        note_source=options.note_source, levels=levels, guide=guide,
    )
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
        progress(88, "Validating the export…", "working")
        validation = validate(stage)
        if alternatives:
            (stage / "candidates").mkdir()
            for name, events in alternatives.items():
                write_json(stage / comparison[name]["file"], chart_data(events))
        write_report(stage, analysis, charts, song, validation, style, options.seed, candidates=comparison,
                     note_source=options.note_source)
        if not validation.valid:
            raise ValueError("Export validation failed\n" + "\n".join(validation.errors))
        write_json(stage / SIDECAR, {
            "version": 1, "source": str(path.resolve()), "options": asdict(options), "charts": {},
        })
        check()
        converted = None
        if options.format != "heartbeat":
            progress(93, f"Writing EXPERIMENTAL {options.format} package…", "working")
            converted = convert_package(stage, stage / options.format, options.format)
            check()
        number = 1
        while True:
            folder = output / (stem if number == 1 else f"{stem}-{number}")
            if not folder.exists() and not folder.is_symlink():
                try:
                    stage.rename(folder)
                    return Generation(
                        folder, data, style,
                        folder / converted.path.relative_to(stage) if converted else None,
                        converted.warnings if converted else (),
                    )
                except OSError:
                    if not folder.is_dir():
                        raise
            number += 1


def read_optional(folder: Path, name: str) -> dict:
    try:
        return read_object(local_file(folder, name))
    except (OSError, ValueError):
        return {}


def replace_files(folder: Path, contents: dict[str, bytes]):
    """Swap several files together, keeping a ``.bak`` of each previous version."""
    originals = {name: (folder / name).read_bytes() for name in contents if (folder / name).is_file()}
    with tempfile.TemporaryDirectory(prefix=".mofuchart-edit-", dir=folder) as scratch:
        stage = Path(scratch)
        for name, data in contents.items():
            (stage / name).write_bytes(data)
        for name, data in originals.items():
            if name != SIDECAR:
                backup = stage / (name + ".bak")
                backup.write_bytes(data)
                backup.replace(folder / backup.name)
        replaced = []
        try:
            for name in contents:
                (stage / name).replace(folder / name)
                replaced.append(name)
        except OSError:
            for name in reversed(replaced):
                if name in originals:
                    restore = stage / name
                    restore.write_bytes(originals[name])
                    restore.replace(folder / name)
                else:
                    (folder / name).unlink(missing_ok=True)
            raise


def encode_json(data) -> bytes:
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "data.json"
        write_json(path, data)
        return path.read_bytes()


class Export:
    def __init__(self, folder: Path):
        self.folder = folder
        self.song_path = local_file(folder, "song.json")
        self.song = read_object(self.song_path)
        self.audio = local_file(folder, self.song["audio"])
        self.duration = math.ceil(sf.info(self.audio).duration * 1000)
        self.sidecar = read_optional(folder, SIDECAR)
        edits = self.sidecar.get("charts", {})
        self.charts = {
            name: Chart(local_file(folder, details["file"]), edits.get(name))
            for name, details in self.song["charts"].items()
        }
        if not self.charts:
            raise ValueError("This export has no charts.")
        self.video = local_file(folder, self.song["video"]) if self.song.get("video") else None
        if self.song.get("preview_image"):
            self.cover = local_file(folder, self.song["preview_image"]).read_bytes()
        else:
            self.cover = b""

    @property
    def report(self) -> dict:
        return read_optional(self.folder, "quality.json")

    @property
    def sections(self) -> list[tuple[float, float, str]]:
        try:
            return [
                (part["start"] * 1000, part["end"] * 1000, part["label"])
                for part in self.report.get("sections", [])
            ]
        except (KeyError, TypeError):
            return []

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
        return TimelineData(self.duration, tuple(beats), tuple(downbeats), self.sections, peaks=peaks)

    @property
    def dirty(self):
        return any(chart.dirty for chart in self.charts.values())

    def save(self):
        dirty = {name: chart for name, chart in self.charts.items() if chart.dirty}
        if not dirty:
            return
        song = read_object(self.song_path)
        contents = {}
        for name, chart in dirty.items():
            if song["charts"][name]["file"] != chart.path.name or chart.path.read_bytes() != chart.original:
                raise ValueError(f"{chart.path.name} changed on disk. Reopen the export before editing.")
            for layer in chart.data["layers"]:
                layer["timing_points"].sort(key=lambda point: point["time"])
            contents[chart.path.name] = encoded = encode_json(chart.data)
            song["charts"][name].update(hash=hashlib.sha1(encoded).hexdigest(), **chart_summary(chart.notes))
        contents["song.json"] = encode_json(song)
        sidecar = {"version": 1, **self.sidecar}
        sidecar["charts"] = {**sidecar.get("charts", {}), **{name: chart.edits() for name, chart in dirty.items()}}
        contents[SIDECAR] = encode_json(sidecar)
        replace_files(self.folder, contents)
        for chart in dirty.values():
            chart.original = chart.path.read_bytes()
            chart.dirty = False
        self.song, self.sidecar = song, sidecar

    def current_scores(self) -> dict[str, float]:
        """Re-score the saved files, which may differ from the generation report."""
        try:
            return {name: result["officialness"] for name, result in evaluate_folder(self.folder).items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
            return {}

    @property
    def extreme_style(self) -> str:
        report = self.report
        return report.get("extreme_style", report.get("style", ""))


def apply_candidate(folder: Path, style: str):
    """Make one compared Extreme arrangement the export's Extreme chart.

    Only Extreme changes. The previous chart and song metadata stay as ``.bak``.
    """
    report = read_object(local_file(folder, "quality.json"))
    candidates = report.get("extreme_candidates") or {}
    if style not in candidates:
        raise ValueError(f"This export has no {style} Extreme candidate.")
    song = read_object(local_file(folder, "song.json"))
    if "extreme" not in song.get("charts", {}):
        raise ValueError("This export has no Extreme chart.")
    candidate = candidates[style]
    source = local_file(folder / "candidates", Path(candidate["file"]).name)
    encoded = source.read_bytes()
    chart = json.loads(encoded.decode("utf-8-sig"))
    result = Validation()
    inspect_chart(chart, sf.info(local_file(folder, song["audio"])).duration, "extreme", result)
    if not result.valid:
        raise ValueError("That candidate does not validate: " + "; ".join(result.errors[:3]))
    notes = [
        note for layer in chart["layers"] for raw in layer["timing_points"] if (note := read_note(raw, layer))
    ]
    entry = song["charts"]["extreme"]
    target = local_file(folder, entry["file"])
    entry.update(stars=candidate["stars"], hash=hashlib.sha1(encoded).hexdigest(), **chart_summary(notes))
    previous = report.get("extreme_style", report.get("style"))
    for name, data in candidates.items():
        data["selected"] = name == style
    report["extreme_style"] = style
    report.setdefault("charts", {})["extreme"] = {
        key: value for key, value in candidate.items() if key not in ("selection_score", "selected", "file")
    }
    contents = {
        target.name: encoded, "song.json": encode_json(song), "quality.json": encode_json(report),
    }
    markdown = folder / "quality.md"
    if markdown.is_file():
        text = markdown.read_text(encoding="utf-8")
        text = text.replace(f"| **{previous}** |", f"| {previous} |").replace(f"| {style} |", f"| **{style}** |")
        text = re.sub(r"\nDefault Extreme changed to .*\n", "", text)
        text += f"\nDefault Extreme changed to {style} in MofuChart Studio. Tables above describe generation.\n"
        contents["quality.md"] = text.encode("utf-8")
    sidecar = read_optional(folder, SIDECAR)
    if sidecar:
        sidecar.get("charts", {}).pop("extreme", None)
        contents[SIDECAR] = encode_json(sidecar)
    replace_files(folder, contents)


def vocal_analysis_options(note_source: str, options: dict) -> dict:
    if note_source != "vocals":
        return {}
    return {
        "vocals": True,
        "lyrics": Path(options["lyrics"]).expanduser() if options.get("lyrics") else None,
        "vocal_model": options.get("vocal_model") or None,
        "vocal_language": options.get("vocal_language") or None,
    }


def section_events(document: Export, name: str, source: Path, style: str, seed: int, weights, progress, check):
    """Regenerate a whole chart from the original audio, ready to splice one section."""
    report = document.report
    options = document.sidecar.get("options", {})
    if style not in PROFILES:
        raise ValueError(f"Choose one of the chart styles to regenerate, not {style}.")
    if not source.is_file():
        raise ValueError("Load the original audio in Song studio to regenerate a section.")
    progress(0, "Reading the original analysis…", "thinking")
    separation = "demucs" if str(report.get("separation", "")).startswith("Demucs") else "hpss"
    bpm, offset = options.get("bpm"), options.get("offset_ms")
    note_source = report.get("note_source", options.get("note_source", "auto"))
    vocal_options = vocal_analysis_options(note_source, options)
    analysis = analyze(source, bpm=bpm, offset_ms=offset, separation=separation, **vocal_options)
    check()
    if separation == "demucs" and not analysis.separation.startswith("Demucs"):
        raise ValueError("This export was charted from Demucs stems. Install the demucs extra to regenerate it.")
    if report.get("audio_hash") not in (None, analysis.audio_hash):
        raise ValueError("This audio is not the file the export was generated from.")
    segments = report.get("tempo_segments") or []

    def same_grid(result):
        return not segments or (
            len(result.timing.segments) == len(segments) and all(
                abs(a.start - b["start"]) < 0.002 and abs(a.bpm - b["bpm"]) < 0.002
                for a, b in zip(result.timing.segments, segments)
            )
        )

    if not same_grid(analysis) and len(segments) == 1:
        analysis = analyze(
            source, bpm=segments[0]["bpm"], offset_ms=segments[0]["start"] * 1000, separation=separation,
            **vocal_options,
        )
    if not same_grid(analysis):
        raise ValueError("The tempo grid differs from this export. Generate the song again instead.")
    progress(40, f"Recharting {name.title()}…", "working")
    events = generate_chart(analysis, name, replace(PROFILES[style], **weights, note_source=note_source), seed)
    check()
    return events


def regeneration_defaults(document: Export, name: str) -> tuple[str, int, dict[str, float]]:
    """The style, seed, and weight overrides that produced a chart."""
    report = document.report
    options = document.sidecar.get("options", {})
    style = document.extreme_style if name == "extreme" else report.get("style", "")
    if style not in PROFILES:
        style = "balanced"
    requested = options.get("style", style)
    weights = options.get("weights", {})
    return style, report.get("seed", options.get("seed", 0)), (
        overrides(requested, weights) if requested in STYLE_WEIGHTS else {}
    )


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
