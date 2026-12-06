"""Read the chart data used by converters from a local Project Heartbeat song."""

import json
import math
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import soundfile as sf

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
class Chart:
    name: str
    stars: float
    notes: tuple[Note, ...]
    chains: dict[int, tuple[int, ...]]  # Indices into notes, grouped by head.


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


def _read_chart(folder: Path, name: str, metadata: dict, duration_ms: float) -> Chart:
    path = _local_file(folder, metadata.get("file", f"{name.replace(' ', '_')}.json"))
    data = _read_json(path)
    if data.get("format_version") != 2 or not isinstance(data.get("layers"), list):
        raise ValueError(f"{path.name} must contain a format version 2 chart")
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
    return Chart(name, stars, tuple(notes[index] for index in order), {
        indexes[head]: tuple(indexes[piece] for piece in pieces) for head, pieces in chains.items()
    })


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


def read_song(folder: Path) -> Song:
    """Validate the input format without enforcing MofuChart's generation heuristics."""
    data = _read_json(_local_file(folder, "song.json"))
    title, artist = data.get("title"), data.get("artist", "")
    creator = data.get("creator", "")
    if data.get("type") != "Song" or any(not isinstance(value, str) for value in (title, artist, creator)):
        raise ValueError("Invalid PH song type, title or credits")
    if not title.strip():
        raise ValueError("Missing PH song title")
    audio = _local_file(folder, data.get("audio"))
    try:
        duration = sf.info(audio).duration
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
    return Song(title, artist, creator, bpm, audio, duration, preview, tempos,
                tuple(by_name[name] for name in DIFFICULTY_NAMES if name in by_name))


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
