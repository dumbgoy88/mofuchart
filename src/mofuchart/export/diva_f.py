"""Build an experimental MMFE21622 override from a local Project Heartbeat song."""

import re
from pathlib import Path

from .diva_f_dsc import write_dsc
from .diva_f_media import write_audio, write_video
from .diva_f_profile import fill_charts
from .ph_reader import Chart, ExportResult, Song, read_song, single_line, staged_output

TITLE_ID = "MMFE21622"
SCRIPT_FORMAT = "0x10120116"
MIN_PV_ID, MAX_PV_ID = 600, 999
PV_KEY = re.compile(r"(?im)^pv_(\d+)\.")
PV_ASSET = re.compile(r"(?i)(?:^|[^a-z0-9])pv_?(\d{3})(?=\D|$)")
SORT_INDEX = re.compile(r"(?m)^pv_\d+\.sort_index=(\d+)\r?$")


def _choose_id(database: str, rom: Path, requested: int | None) -> int:
    ids = {int(value) for value in PV_KEY.findall(database) + PV_ASSET.findall(database)}
    for folder in ("script", "sound", "movie", "2d", "pv_expression"):
        for file in (rom / folder).rglob("*"):
            ids.update(map(int, PV_ASSET.findall(file.name)))
    if requested is not None:
        if not MIN_PV_ID <= requested <= MAX_PV_ID:
            raise ValueError(f"DIVA f PV ID must be between {MIN_PV_ID} and {MAX_PV_ID}")
        if requested in ids:
            raise ValueError(f"DIVA f PV ID {requested} is already used by the base database or ROM")
        return requested
    free = next((value for value in range(MIN_PV_ID, MAX_PV_ID + 1) if value not in ids), None)
    if free is None:
        raise ValueError("No free DIVA f PV ID in the custom song range")
    return free


def _entry(song: Song, charts: tuple[Chart, ...], pv_id: int, sort_index: int) -> bytes:
    stem = f"pv_{pv_id:03}"
    title = single_line(song.title)
    values = {
        "bpm": round(song.bpm),
        "date": 20101125,
        "motion.01": "CMN_POSE_DEFAULT_T",
        "movie_file_name": f"rom/movie/{stem}.avc",
        "performer.0.chara": "LEN",
        "performer.0.pv_costume": 1,
        "performer.0.type": "VOCAL",
        "performer.num": 1,
        "sabi.play_time": f"{min(20, song.duration - song.preview / 1000):.3f}",
        "sabi.start_time": f"{song.preview / 1000:.3f}",
        "scratch_name": "01_scratch1_D3",
        "song_file_name": f"rom/sound/song/{stem}.ogg",
        "song_name": title,
        "song_name_reading": title.casefold(),
        "songinfo.music": single_line(song.artist),
        "sort_index": sort_index,
    }
    for chart in charts:
        key = f"difficulty.{chart.name}"
        values[f"{key}.level"] = max(1, int(chart.stars * 2 + 0.5))
        values[f"{key}.script_file_name"] = f"rom/script/pv{pv_id:03}/{stem}_{chart.name}.dsc"
        values[f"{key}.script_format"] = SCRIPT_FORMAT
        values[f"{key}.version"] = 1
    return "".join(f"{stem}.{key}={value}\r\n" for key, value in sorted(values.items())).encode("utf-8")


def export_song(
    source: Path, output: Path, *, pv_db: Path, pv_id: int | None = None, fill_difficulties: str = "copy",
) -> ExportResult:
    original = pv_db.read_bytes()
    database = original.decode("utf-8-sig")
    if not PV_KEY.search(database):
        raise ValueError(f"No PV entries found in {pv_db}")
    pv_id = _choose_id(database, pv_db.parent, pv_id)
    sort_index = max(map(int, SORT_INDEX.findall(database)), default=-1) + 1
    song = read_song(source)
    charts, warnings = fill_charts(song.charts, fill_difficulties)
    if song.video is None:
        warnings.append("No PH video was found, so the background is black")
    if any(note.hold for chart in song.charts for note in chart.notes):
        warnings.append("PH arcade holds without an authored release were converted to taps")
    stem = f"pv_{pv_id:03}"
    with staged_output(output) as stage:
        rom = stage / TITLE_ID / "rom"
        scripts = rom / "script" / f"pv{pv_id:03}"
        scripts.mkdir(parents=True)
        audio = rom / "sound/song" / f"{stem}.ogg"
        audio.parent.mkdir(parents=True)
        movie = rom / "movie" / f"{stem}.avc"
        movie.parent.mkdir(parents=True)
        separator = b"" if original.endswith(b"\n") else b"\r\n"
        (rom / "pv_db.txt").write_bytes(original + separator + _entry(song, charts, pv_id, sort_index))
        for chart in charts:
            (scripts / f"{stem}_{chart.name}.dsc").write_bytes(write_dsc(song, chart))
        write_audio(song, audio)
        write_video(song, movie)
    return ExportResult(output / TITLE_ID, tuple(warnings), pv_id)
