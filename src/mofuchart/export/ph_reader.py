"""Read the chart data used by converters from a local Project Heartbeat song."""

import json
import math
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import soundfile as sf

from ..install import data_directory

DIFFICULTY_NAMES = ("easy", "normal", "hard", "extreme", "extra extreme")
MEGAMIX_GAME = "Hatsune Miku: Project DIVA Mega Mix+"
VECTOR = re.compile(r"Vector2\(\s*([^,]+),\s*([^)]+)\)")
NOTE_KINDS = ("Note", "DoubleNote", "SustainNote")


@dataclass(frozen=True)
class Note:
    time: int
    button: int
    x: float
    y: float
    angle: float
    kind: str = "Note"
    hold: bool = False
    end_time: int | None = None
    distance: float = 1200
    amplitude: float = 500
    frequency: float = 2
    flight_ms: int | None = None


@dataclass(frozen=True)
class PVCommand:
    tick: int  # Song-relative 10 µs units.
    opcode: int
    args: tuple[int, ...]
    branch: int = 0


@dataclass(frozen=True)
class Chart:
    name: str
    stars: float
    notes: tuple[Note, ...]
    chains: dict[int, tuple[int, ...]]  # Indices into notes, grouped by head.
    pv_commands: tuple[PVCommand, ...] = ()
    pv_end_tick: int | None = None


@dataclass(frozen=True)
class Tempo:
    time: int
    bpm: float
    numerator: int = 4
    denominator: int = 4

    @property
    def flight_ms(self) -> int:
        return max(1, int((60_000 / self.bpm) * self.numerator * 4 / self.denominator))


@dataclass(frozen=True)
class Song:
    title: str
    artist: str
    creator: str
    bpm: float
    audio: Path
    duration: float
    preview: int
    tempos: tuple[Tempo, ...]
    charts: tuple[Chart, ...]
    video: Path | None = None
    audio_offset_ms: int = 0
    video_offset_ms: int = 0
    vocals: tuple[str, ...] = ()
    romanized_title: str = ""  # PH romanized_title / Mega Mix+ song_name_ro, when given


@dataclass(frozen=True)
class ExportResult:
    path: Path
    warnings: tuple[str, ...] = ()
    pv_id: int | None = None


def _local_file(folder: Path, name: object) -> Path:
    if not isinstance(name, str) or name in ("", ".", "..") or any(c in name for c in "/\\\0"):
        raise ValueError(f"Invalid PH filename {name!r}")
    path = folder / name
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Missing local file {path}")
    return path


def _read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return data


def _number(value: object, field: str) -> float:
    if type(value) not in (int, float) or abs(value) > 2**31 - 1 or not math.isfinite(value):
        raise ValueError(f"Invalid {field} {value!r}")
    return float(value)


def _integer(value: object, field: str) -> int:
    if type(value) is not int or not -(2**31) <= value < 2**31:
        raise ValueError(f"Invalid {field} {value!r}")
    return value


def _read_note(point: dict, duration_ms: float) -> Note:
    kind = point.get("type")
    if kind not in NOTE_KINDS:
        raise ValueError(f"Unsupported PH note type {kind!r}")
    time = _integer(point.get("time", 0), "note time")
    button = _integer(point.get("note_type", 3), "note button")
    hold = point.get("hold", False)
    end = point.get("end_time", 1000) if kind == "SustainNote" else None
    if not 0 <= time < duration_ms or not 0 <= button <= 8:
        raise ValueError(f"Invalid PH note at {time} ms with button {button}")
    if button > 3 and kind != "Note":
        raise ValueError(f"Invalid PH {kind} for button {button} at {time} ms")
    if type(hold) is not bool or (hold and (kind != "Note" or button > 3)):
        raise ValueError(f"Invalid PH arcade hold at {time} ms")
    if kind == "SustainNote" and not time < _integer(end, "end_time") < duration_ms:
        raise ValueError(f"Invalid PH sustain at {time} ms")
    position = point.get("position", "Vector2(960, 540)")
    match = VECTOR.fullmatch(position) if isinstance(position, str) else None
    if not match:
        raise ValueError(f"Invalid PH position at {time} ms")
    x, y = map(float, match.groups())
    if not (0 <= x <= 1920 and 0 <= y <= 1080):
        raise ValueError(f"Position out of bounds at {time} ms")
    auto = point.get("auto_time_out", True)
    if type(auto) is not bool:
        raise ValueError(f"Invalid auto_time_out at {time} ms")
    flight = None if auto else _integer(point.get("time_out", 1400), "time_out")
    if flight is not None and flight <= 0:
        raise ValueError(f"Invalid flight time at {time} ms")
    return Note(
        time, button, x, y, _number(point.get("entry_angle", 0), "entry angle"),
        kind, hold, end, _number(point.get("distance", 1200), "distance"),
        _number(point.get("oscillation_amplitude", 500), "amplitude"),
        _number(point.get("oscillation_frequency", 2), "frequency"), flight,
    )


def _read_chart(folder: Path, name: str, metadata: dict, duration_ms: float) -> tuple[Chart, dict | None]:
    path = _local_file(folder, metadata.get("file", f"{name.replace(' ', '_')}.json"))
    data = _read_json(path)
    version = data.get("format_version", 1)
    if version not in (1, 2) or not isinstance(data.get("layers"), list):
        raise ValueError(f"{path.name} must contain a format version 1 or 2 chart")
    settings = data.get("editor_settings", {}) if version == 1 else None
    if settings is not None and not isinstance(settings, dict):
        raise ValueError(f"Invalid editor settings in {path.name}")
    stars = _number(metadata.get("stars", 0), "stars")
    if not 0 <= stars <= 10:
        raise ValueError(f"{path.name} has a rating outside 0–10")
    notes = []
    chains = {}
    for layer in data["layers"]:
        if not isinstance(layer, dict) or not isinstance(layer.get("name"), str):
            raise ValueError(f"Invalid layer in {path.name}")
        if layer["name"] == "Events":
            continue
        points = layer.get("timing_points")
        if not isinstance(points, list) or any(not isinstance(point, dict) for point in points):
            raise ValueError(f"Invalid timing points in {path.name}")
        heads = {}
        layer_notes = sorted((_read_note(point, duration_ms) for point in points), key=lambda note: note.time)
        for note in layer_notes:
            index = len(notes)
            notes.append(note)
            if note.button in (4, 5):
                heads[note.button] = index
            if note.button in (6, 7):
                head = heads.get(note.button - 2)
                if head is None or notes[head].time == note.time:
                    raise ValueError(f"Slide chain piece without an earlier head at {note.time} ms")
                chains.setdefault(head, []).append(index)
    if not notes:
        raise ValueError(f"{path.name} has no notes")
    order = sorted(range(len(notes)), key=lambda index: notes[index].time)
    indexes = {old: new for new, old in enumerate(order)}
    chart = Chart(name, stars, tuple(notes[index] for index in order), {
        indexes[head]: tuple(indexes[piece] for piece in pieces) for head, pieces in chains.items()
    })
    return chart, settings


def _read_tempo(point: dict) -> Tempo:
    signature = point.get("time_signature", {})
    if not isinstance(signature, dict):
        raise ValueError("Invalid PH time signature")
    tempo = Tempo(
        _integer(point.get("time", 0), "tempo time"),
        _number(point.get("bpm", 100), "tempo BPM"),
        _integer(signature.get("numerator", 4), "meter numerator"),
        _integer(signature.get("denominator", 4), "meter denominator"),
    )
    if not 1 <= tempo.bpm <= 10_000 or not 1 <= tempo.numerator <= 32 or tempo.denominator not in (1, 2, 4, 8, 16, 32):
        raise ValueError(f"Invalid PH tempo at {tempo.time} ms")
    return tempo


def _youtube_id(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    if re.fullmatch(r"[\w-]{11}", value, flags=re.ASCII):
        return value
    try:
        url = urlsplit(value)
        host = url.hostname or ""
    except ValueError:
        return None
    if host == "youtu.be":
        key = url.path.strip("/")
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "www.youtube-nocookie.com"):
        key = parse_qs(url.query).get("v", [""])[0] if url.path == "/watch" else url.path.rsplit("/", 1)[-1]
    else:
        return None
    return key if re.fullmatch(r"[\w-]{11}", key, flags=re.ASCII) else None


def _video_cache_file(cache: Path, key: str | None) -> Path | None:
    if key:
        try:
            metadata = json.loads((cache / "yt_cache.json").read_text(encoding="utf-8"))
            extension = metadata["cache"][key]["video_ext"]
        except (OSError, ValueError, KeyError, TypeError):
            extension = None
        extensions = ("mp4", "webm", "mkv")
        if isinstance(extension, str) and re.fullmatch(r"[A-Za-z0-9]+", extension):
            extensions = (extension, *extensions) if extension != "ogg" else extensions
        for suffix in extensions:
            candidate = cache / f"{key}.{suffix}"
            if candidate.is_file():
                return candidate
    return None


def _resolve_media(folder: Path, data: dict, cache: Path) -> tuple[Path, Path | None, int, int]:
    default_key = _youtube_id(data.get("youtube_url"))
    audio = _local_file(folder, data["audio"]) if data.get("audio") else None
    video = _local_file(folder, data["video"]) if data.get("video") else _video_cache_file(cache, default_key)
    video_offset = _integer(data.get("video_offset", 0), "video_offset")
    if audio is None and default_key:
        cached_audio = cache / f"{default_key}.ogg"
        if cached_audio.is_file():
            audio = cached_audio
    if audio is not None:
        return audio, video, 0, video_offset

    variants = data.get("song_variants", [])
    if not isinstance(variants, list) or any(not isinstance(variant, dict) for variant in variants):
        raise ValueError("Invalid PH song_variants")
    for variant in variants:
        key = _youtube_id(variant.get("variant_url"))
        if key is None or not (audio := cache / f"{key}.ogg").is_file():
            continue
        offset = _integer(variant.get("variant_offset", 0), "variant_offset")
        if variant.get("variant_video") or (not data.get("video") and not variant.get("audio_only", False)):
            video = (_local_file(folder, variant["variant_video"]) if variant.get("variant_video")
                     else _video_cache_file(cache, key))
        if not variant.get("audio_only", False):
            video_offset = offset + _integer(variant.get("video_offset", 0), "variant video_offset")
        return audio, video, offset, video_offset
    raise ValueError(f"No local PH audio or cached YouTube audio found in {cache}")


def audio_offset_filter(offset_ms: int) -> list[str]:
    if offset_ms > 0:
        return ["-af", f"adelay={offset_ms}:all=1"]
    if offset_ms < 0:
        return ["-af", f"atrim=start={-offset_ms / 1000:.3f},asetpts=PTS-STARTPTS"]
    return []


def read_song(folder: Path, *, youtube_cache: Path | None = None) -> Song:
    """Validate the input format without enforcing MofuChart's generation heuristics."""
    data = _read_json(_local_file(folder, "song.json"))
    title, artist = data.get("title"), data.get("artist", "")
    creator = data.get("creator", "")
    if data.get("type") != "Song" or any(not isinstance(value, str) for value in (title, artist, creator)):
        raise ValueError("Invalid PH song type, title or credits")
    if not title.strip():
        raise ValueError("Missing PH song title")
    cache = youtube_cache if youtube_cache is not None else data_directory() / "youtube_dl/cache"
    audio, video, audio_offset, video_offset = _resolve_media(folder, data, cache)
    try:
        duration = sf.info(audio).duration + audio_offset / 1000
    except RuntimeError as exc:
        raise ValueError(f"Invalid PH audio {audio.name}: {exc}") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("PH audio must be nonempty")
    preview = _integer(data.get("preview_start", 0), "preview_start")
    if not 0 <= preview < duration * 1000:
        raise ValueError("Invalid PH preview_start")
    changes = data.get("timing_changes", [])
    if not isinstance(changes, list) or any(not isinstance(change, dict) for change in changes):
        raise ValueError("Invalid PH timing_changes")
    tempos = tuple(sorted((_read_tempo(change) for change in changes), key=lambda tempo: tempo.time))
    if any(a.time == b.time for a, b in zip(tempos, tempos[1:])):
        raise ValueError("Duplicate PH tempo timestamps")
    bpm = _number(data.get("bpm", tempos[0].bpm if tempos else 100), "song BPM")
    if not 1 <= bpm <= 10_000:
        raise ValueError("Invalid PH song BPM")
    charts = data.get("charts")
    if not isinstance(charts, dict) or not charts:
        raise ValueError("Missing PH charts")
    by_name = {}
    for name, meta in charts.items():
        normalized = " ".join(re.split(r"[\s_-]+", name.strip().lower()))
        if normalized not in DIFFICULTY_NAMES or normalized in by_name or not isinstance(meta, dict):
            raise ValueError(f"Unsupported or duplicate PH difficulty {name!r}")
        by_name[normalized] = _read_chart(folder, normalized, meta, duration * 1000)
    ordered = [by_name[name] for name in DIFFICULTY_NAMES if name in by_name]
    if not tempos:
        legacy = next((settings for _, settings in ordered if settings is not None), None)
        if legacy is not None:
            meter = legacy.get("beats_per_bar", 4)
            offset = round(_number(legacy.get("offset", 0), "editor offset") * 1000)
            tempos = (_read_tempo({
                "time": offset, "bpm": bpm,
                "time_signature": {"numerator": meter, "denominator": 1 if meter == 1 else 4},
            }),)
    vocals = data.get("vocals", [])
    if not isinstance(vocals, list) or any(not isinstance(name, str) for name in vocals):
        vocals = []
    romanized = data.get("romanized_title", "")
    return Song(title, artist, creator, bpm, audio, duration, preview, tempos,
                tuple(chart for chart, _ in ordered), video, audio_offset, video_offset, tuple(vocals),
                romanized if isinstance(romanized, str) else "")


def require_local_output(path: Path, game_dir: Path | None = None) -> None:
    destination = path.resolve()
    if ((game_dir is not None and destination.is_relative_to(game_dir.resolve()))
            or any((parent / "DivaMegaMix.exe").is_file() for parent in (destination, *destination.parents))):
        raise ValueError("Choose an export destination outside the Mega Mix+ installation")


@contextmanager
def staged_output(path: Path):
    """Publish a complete export and refuse to replace any existing output."""
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"{path} already exists")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mofuchart-", dir=path.parent) as scratch:
        stage = Path(scratch) / "export"
        stage.mkdir()
        yield stage
        # Claim the destination exclusively before replacing our own empty directory.
        path.mkdir()
        try:
            stage.rename(path)
        except OSError:
            path.rmdir()
            raise


def single_line(value: str) -> str:
    line = " ".join(value.splitlines())
    return "".join(char if char >= " " and char != "\x7f" else " " for char in line).strip()
