"""Build an experimental DIVA f Vita override."""

import re
from pathlib import Path

from .diva_f_dsc import write_dsc
from .diva_f_layout import TITLE_IDS
from .diva_f_media import write_audio, write_video
from .diva_f_profile import fill_charts
from .diva_f_pv import PV_FIELD_PATH, StockPV
from .diva_f_unlock import UNLOCK_PATH, UnlockTable
from .ph_reader import Chart, ExportResult, Song, read_song, single_line, staged_output

CHARACTERS = {
    "rin": "RIN", "kagamine rin": "RIN", "鏡音リン": "RIN",
    "len": "LEN", "kagamine len": "LEN", "鏡音レン": "LEN",
    "miku": "MIK", "hatsune miku": "MIK", "初音ミク": "MIK",
    "luka": "LUK", "megurine luka": "LUK", "巡音ルカ": "LUK",
    "meiko": "MEI", "kaito": "KAI",
}
SCRIPT_FORMAT = "0x10120116"
MIN_PV_ID, MAX_PV_ID = 600, 999
PV_KEY = re.compile(r"(?im)^pv_(\d+)\.")
PV_ASSET = re.compile(r"(?i)(?:^|[^a-z0-9])pv_?(\d{3})(?=\D|$)")
SORT_INDEX = re.compile(r"(?im)^[ \t]*pv_\d+\.sort_index=[ \t]*([0-9]+)[ \t]*\r?$")


def _choose_id(database: str, rom: Path, requested: int | None, reserved=()) -> int:
    ids = {int(value) for value in PV_KEY.findall(database) + PV_ASSET.findall(database)}
    ids.update(reserved)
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


def append_pv_entries(original: bytes, entries: dict[int, dict[str, str]]) -> bytes:
    payload = b"".join(f"pv_{pv_id:03}.{key}={value}\r\n".encode("utf-8")
                       for pv_id, fields in entries.items() for key, value in fields.items())
    separator = b"\r\n" if payload and original and not original.endswith(b"\n") else b""
    return original + separator + payload


def _entry(
    song: Song, charts: tuple[Chart, ...], pv_id: int, sort_index: int, stock_pv: StockPV | None,
) -> dict[str, str]:
    stem = f"pv_{pv_id:03}"
    title = single_line(song.title)
    vocals = (" ".join(name.casefold().split()) for name in song.vocals)
    chara = next((CHARACTERS[name] for name in vocals if name in CHARACTERS), "LEN")
    values = {
        "bpm": round(song.bpm),
        "date": 20101125,
        "motion.01": "CMN_POSE_DEFAULT_T",
        "movie_file_name": f"rom/movie/{stem}.avc",
        "performer.0.chara": chara,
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
    if stock_pv is not None:
        del values["movie_file_name"]
        del values["motion.01"]
        values.update({f"motion.{index:02}": name for index, name in enumerate(stock_pv.motions)})
        values.update({key: single_line(value) for key, value in stock_pv.lyrics.items()})
    for chart in charts:
        key = f"difficulty.{chart.name}"
        values[f"{key}.level"] = max(1, int(chart.stars * 2 + 0.5))
        values[f"{key}.script_file_name"] = f"rom/script/pv{pv_id:03}/{stem}_{chart.name}.dsc"
        values[f"{key}.script_format"] = SCRIPT_FORMAT
        values[f"{key}.version"] = 1
    return {key: str(value) for key, value in sorted(values.items())}


def export_song(source: Path, output: Path, **options) -> ExportResult:
    return export_model(read_song(source), output, **options)


def export_model(
    song: Song, output: Path, *, pv_db: Path, pv_id: int | None = None, fill_difficulties: str = "copy",
    layout: str = "rom-patch", title_id: str | None = None, unlock_record: bool = False,
    stock_pv: StockPV | None = None,
) -> ExportResult:
    if layout not in TITLE_IDS:
        raise ValueError(f"Unsupported DIVA f install layout {layout!r}")
    title_id = TITLE_IDS[layout] if title_id is None else title_id
    if not re.fullmatch(r"[A-Z]{4}[0-9]{5}", title_id):
        raise ValueError("Expected a Vita title ID such as PCSE00326")
    table = UnlockTable.read((pv_db.parent / UNLOCK_PATH).read_bytes()) if unlock_record else None
    original = pv_db.read_bytes()
    database = original.decode("utf-8-sig")
    if not PV_KEY.search(database):
        raise ValueError(f"No PV entries found in {pv_db}")
    base_fields = (pv_db.parent / PV_FIELD_PATH).read_bytes() if stock_pv is not None else None
    reserved = set(table.pv_records) if table else set()
    if base_fields is not None:
        reserved.update(map(int, PV_KEY.findall(base_fields.decode("utf-8-sig"))))
    pv_id = _choose_id(database, pv_db.parent, pv_id, reserved)
    sort_index = max(map(int, SORT_INDEX.findall(database)), default=-1) + 1
    charts, warnings = fill_charts(song.charts, fill_difficulties, stock_pv=stock_pv is not None)
    if song.video is None and stock_pv is None:
        warnings.append("No source video was found, so the background is black")
    if any(note.hold for chart in song.charts for note in chart.notes):
        warnings.append("Arcade holds without an authored release were converted to taps")
    stem = f"pv_{pv_id:03}"
    with staged_output(output) as stage:
        app = stage / title_id
        rom = (app / "rom_patch" if layout == "rom-patch" else app) / "rom"
        scripts = rom / "script" / f"pv{pv_id:03}"
        scripts.mkdir(parents=True)
        audio = rom / "sound/song" / f"{stem}.ogg"
        audio.parent.mkdir(parents=True)
        entry = _entry(song, charts, pv_id, sort_index, stock_pv)
        (rom / "pv_db.txt").write_bytes(append_pv_entries(original, {pv_id: entry}))
        if stock_pv is not None:
            (rom / PV_FIELD_PATH).write_bytes(append_pv_entries(base_fields, {pv_id: stock_pv.field_entries()}))
        if table is not None:
            unlock = rom / UNLOCK_PATH
            unlock.parent.mkdir()
            unlock.write_bytes(table.clone_unconditional(pv_id).serialize())
        for chart in charts:
            (scripts / f"{stem}_{chart.name}.dsc").write_bytes(write_dsc(song, chart, stock_pv=stock_pv is not None))
        write_audio(song, audio)
        if stock_pv is None:
            movie = rom / "movie" / f"{stem}.avc"
            movie.parent.mkdir(parents=True)
            write_video(song, movie)
    return ExportResult(output / title_id, tuple(warnings), pv_id)
