"""Experimental PPD V1 score packages."""

import math
import re
import shutil
import struct
import uuid
from itertools import groupby
from pathlib import Path

import soundfile as sf

from ..audio import write_ogg
from .ph_reader import (
    Chart, ExportResult, Song, audio_offset_filter, read_song, require_local_output, single_line, staged_output,
)

FACE = (3, 0, 1, 2)
DIRECTION = (7, 4, 5, 6)
SLIDE = {4: 9, 5: 8}
NORMAL, AC, ACFT = range(3)
MARK = struct.Struct("<ffffB")
EVENT = struct.Struct("<fB")


def _pack(files: dict[str, bytes]) -> bytes:
    names = [name.encode("utf-8") for name in files]
    lengths = bytes(map(len, names))
    header = b"".join(name + struct.pack("<I", len(data)) for name, data in zip(names, files.values(), strict=True))
    return b"PPDPACKV1" + lengths + b"\0" + header + b"".join(files.values())


def write_score(song: Song, chart: Chart) -> tuple[bytes, tuple[str, ...]]:
    marks = bytearray(b"PPD")
    events = []
    warnings = []
    bpm_at_zero = next((tempo.bpm for tempo in reversed(song.tempos) if tempo.time <= 0), song.bpm)
    events.append((0, 1, struct.pack("<f", bpm_at_zero)))
    events.extend((tempo.time, 1, struct.pack("<f", tempo.bpm)) for tempo in song.tempos if tempo.time > 0)

    def mark(note, button: int, end_ms: float | None = None, *, x: float | None = None):
        if x is None:
            x = note.x / 2.4
        encoded = button if end_ms is None else button + 20
        marks.extend(MARK.pack(note.time / 1000, x, note.y / 2.4, math.radians(-note.angle % 360), encoded))
        if end_ms is not None:
            marks.extend(struct.pack("<f", end_ms / 1000))

    pieces = {piece for chain in chart.chains.values() for piece in chain}
    notes = ((index, note) for index, note in enumerate(chart.notes) if index not in pieces)
    mode = NORMAL
    for time, group in groupby(notes, key=lambda item: item[1].time):
        members = list(group)
        slides = any(note.button in SLIDE for _, note in members)
        holds = any(note.hold for _, note in members)
        active = ACFT if slides else AC if holds else NORMAL
        if active != mode:
            events.append((time, 7, bytes([active])))
            mode = active
        if active != NORMAL and any(note.kind == "SustainNote" for _, note in members):
            warnings.append(f"{chart.name}: timed sustain at {time} ms shares an arcade group")
        for index, note in members:
            if note.button in SLIDE:
                chain = chart.chains.get(index)
                # The sample uses short extended scratch marks for discrete slide inputs.
                end_ms = chart.notes[chain[-1]].time if chain else min(time + 10, song.duration * 1000)
                mark(note, SLIDE[note.button], end_ms)
            elif note.button == 8:
                if mode != NORMAL:
                    raise ValueError(f"{chart.name}: heart at {time} ms conflicts with arcade marks")
                mark(note, 8)
            else:
                button = FACE[note.button]
                if note.kind == "DoubleNote":
                    x = note.x / 2.4
                    mark(note, DIRECTION[note.button], x=x + (36 if x < 400 else -36))
                # AC HoldExMark uses the release input. The extended encoding still needs an end value.
                end_ms = min(time + 10, song.duration * 1000) if note.hold else note.end_time
                mark(note, button, end_ms)
    evd = b"".join(EVENT.pack(time / 1000, event) + payload for time, event, payload in sorted(events))
    return _pack({"ppd": bytes(marks), "evd": evd}), tuple(warnings)


def _metadata(song: Song, charts: dict[str, Chart], title: str) -> str:
    preview = song.preview / 1000
    values = {
        "thumbtimestart": f"{preview:.6f}",
        "thumbtimeend": f"{min(preview + 20, song.duration):.6f}",
        "start": "0",
        "end": f"{song.duration:.6f}",
        "bpm": f"{song.bpm:g}",
        "bpmstring": "",
        "authorname": single_line(song.creator),
        "guid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"mofuchart:ppd:{song.title}:{song.artist}:{title}:{song.duration}")),
        "latency": "0",
        "moviecutleft": "0",
        "moviecutright": "0",
        "moviecuttop": "0",
        "moviecutbottom": "0",
    }
    values.update({f"difficulty {name}": f"☆{charts[name].stars:g}" if name in charts else ""
                   for name in ("easy", "normal", "hard", "extreme")})
    return "[formattype]\nisini=1\n[setting]\n" + "".join(f"{key}={value}\n" for key, value in values.items())


def export_song(source: Path, output: Path) -> ExportResult:
    require_local_output(output)
    song = read_song(source)
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", single_line(song.title)).strip(" .")[:80].rstrip(" .") or "Song"
    if title.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                                     *(f"LPT{i}" for i in range(1, 10))}:
        title = f"_{title}"
    charts = {chart.name: chart for chart in song.charts}
    extra = charts.pop("extra extreme", None)
    scores = {title: charts}
    if extra is not None:
        if "extreme" in charts:
            scores[f"{title} - Extra Extreme"] = {"extreme": extra}
        else:
            charts["extreme"] = extra
    warnings = []
    with staged_output(output) as stage:
        first_audio = None
        audio_info = sf.info(song.audio)
        for name, difficulties in scores.items():
            folder = stage / name
            folder.mkdir()
            for difficulty, chart in difficulties.items():
                data, messages = write_score(song, chart)
                (folder / f"{difficulty.capitalize()}.ppd").write_bytes(data)
                warnings.extend(messages)
            (folder / "data.ini").write_text(_metadata(song, difficulties, name), encoding="utf-8", newline="\r\n")
            audio = folder / "movie.ogg"
            if first_audio is not None:
                shutil.copyfile(first_audio, audio)
            elif not song.audio_offset_ms and (audio_info.format, audio_info.subtype) == ("OGG", "VORBIS"):
                shutil.copyfile(song.audio, audio)
            else:
                write_ogg(song.audio, audio, filters=audio_offset_filter(song.audio_offset_ms))
            first_audio = audio
    return ExportResult(output, tuple(warnings))
