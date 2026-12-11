"""Convert a local Mega Mix+ PV to a Vita override."""

import math
import re
import tempfile
import tomllib
from dataclasses import replace
from pathlib import Path

import soundfile as sf

from . import diva_f
from .diva_f_layout import relative_path
from .diva_f_merge import pv_entries
from .ft_dsc import read_chart
from .megamix import game_directory
from .megamix_cpk import ARCHIVES, Member, read_index, rom_name
from .megamix_pv import StockAssets, build_stock_pv, is_stock_edit
from .ph_reader import DIFFICULTY_NAMES, ExportResult, Song, require_local_output

CHART_KEY = re.compile(r"difficulty\.(easy|normal|hard|extreme)(?:\.(\d+))?\.script_file_name\Z")
LEVEL = re.compile(r"PV_LV_(\d+)_([05])\Z")
VOCALS = {code: name for name, code in diva_f.CHARACTERS.items() if name.isascii() and " " not in name}


def _official(game: Path) -> tuple[dict[int, dict[str, str]], dict[str, Member]]:
    files = {}
    entries = {}
    for name in ARCHIVES:
        source = game / name
        if not source.is_file():
            if name == ARCHIVES[0]:
                raise ValueError(f"Missing Mega Mix+ archive {source}")
            continue
        index = read_index(source)
        files.update(index)
        for db in ("pv_db.txt", "mdata_pv_db.txt"):
            member = index.get("rom/" + db)
            if member is not None:
                for pv_id, fields in pv_entries(member.read()).items():
                    entries.setdefault(pv_id, {}).update(fields)
    return entries, files


def _mod(folder: Path) -> tuple[dict[int, dict[str, str]], dict[str, Path]]:
    if not folder.is_dir():
        raise ValueError(f"Missing Mega Mix+ mod folder {folder}")
    config = folder / "config.toml"
    options = tomllib.loads(config.read_text(encoding="utf-8-sig")) if config.is_file() else {}
    includes = options.get("include", ["."])
    if not isinstance(includes, list) or any(not isinstance(name, str) for name in includes):
        raise ValueError(f"Invalid include list in {config}")
    roots = [(folder / name).resolve() for name in includes]
    if any(not root.is_relative_to(folder.resolve()) for root in roots):
        raise ValueError("Mega Mix+ mod includes must stay inside the mod folder")
    entries, files = {}, {}
    for root in reversed(roots):
        for sub in ("rom", "mdata"):
            rom = root / sub
            for path in sorted(rom.rglob("*")):
                if not path.is_file():
                    continue
                if not path.resolve().is_relative_to(folder.resolve()):
                    raise ValueError(f"Mod file escapes the selected folder: {path}")
                if path.parent == rom and "pv_db" in path.name.casefold() and path.suffix.casefold() == ".txt":
                    for pv_id, fields in pv_entries(path.read_bytes()).items():
                        entries.setdefault(pv_id, {}).update(fields)
                files[path.relative_to(root).as_posix().casefold()] = path
    return entries, files


def _asset(files: dict[str, Path | Member], value: str) -> Path | Member:
    canonical = rom_name(relative_path(value.replace("\\", "/")).as_posix())
    found = files.get(canonical)
    if found is None:
        raise ValueError(f"Mega Mix+ asset was not found: {value}")
    return found


def _read(asset: Path | Member) -> bytes:
    return asset.read_bytes() if isinstance(asset, Path) else asset.read()


def _chart_refs(fields: dict[str, str]) -> dict[str, tuple[float, str, str]]:
    available = {}
    for key, asset in sorted(fields.items()):
        match = CHART_KEY.fullmatch(key)
        if not match:
            continue
        name, _ = match.groups()
        prefix = key.rsplit(".", 1)[0]
        edition = fields.get(prefix + ".edition", "0")
        if name == "extreme" and (edition == "1" or asset.casefold().endswith("_extreme_1.dsc")):
            name = "extra extreme"
        elif edition != "0":
            continue
        level = fields.get(prefix + ".level", "PV_LV_01_0")
        match = LEVEL.fullmatch(level)
        stars = float(".".join(match.groups())) if match else float(level)
        if not math.isfinite(stars) or not 0 < stars <= 10:
            raise ValueError(f"Invalid Mega Mix+ difficulty rating {level!r}")
        available.setdefault(name, (stars, asset, prefix))
    if not available:
        raise ValueError("No supported Mega Mix+ difficulty chart paths")
    return available


def _counts(counts) -> str:
    return ", ".join(f"{name}={count}" for name, count in sorted(counts.items())) or "none"


def convert(
    output: Path, *, mm_pv_id: int | None, mod_dir: Path | None = None, game_dir: Path | None = None,
    song_name: str | None = None, **vita_options,
) -> ExportResult:
    pv_id = mm_pv_id
    game = game_directory(game_dir) if game_dir is not None or mod_dir is None else None
    require_local_output(output, game)
    if mod_dir is not None and output.resolve().is_relative_to(mod_dir.resolve()):
        raise ValueError("Choose an output outside the source mod")
    files, entries = {}, {}
    if game is not None:
        entries, files = _official(game)
    elif mod_dir is None:
        raise ValueError("Select a local Steam installation with --game-dir")
    if mod_dir is not None:
        mod_entries, mod_files = _mod(mod_dir)
        if pv_id is None and len(mod_entries) == 1:
            pv_id = next(iter(mod_entries))
        if pv_id not in mod_entries:
            raise ValueError("Use --mm-pv-id to select a PV listed by the mod folder")
        entries.setdefault(pv_id, {}).update(mod_entries[pv_id])
        files.update(mod_files)
    if pv_id not in entries:
        raise ValueError(f"Mega Mix+ PV {pv_id} was not found")

    fields = entries[pv_id]
    audio = _asset(files, fields.get("song_file_name", f"rom/sound/song/pv_{pv_id:03}.ogg"))
    refs = _chart_refs(fields)
    stock_edit = is_stock_edit(fields)
    charts = [
        (read_chart(_read(_asset(files, asset)), name, stars, stock_pv=stock_edit), prefix)
        for name in DIFFICULTY_NAMES if name in refs
        for stars, asset, prefix in (refs[name],)
    ]
    bpm = float(fields.get("bpm", "120"))
    if not math.isfinite(bpm) or not 1 <= bpm <= 10_000:
        raise ValueError("Invalid Mega Mix+ song BPM")
    warnings = []
    stock_pv = None
    reports = [report for report, _ in charts]
    if stock_edit:
        stock_pv, reports, warnings = build_stock_pv(fields, charts, StockAssets.read(vita_options["pv_db"].parent))
        if any(re.fullmatch(r"(?:.*\.)?performer\.0\.pv_costume", key) and value != "1"
               for key, value in fields.items()):
            warnings.append("The PV uses the Vita default costume. Mega Mix+ costume IDs differ")
    for report in reports:
        warnings.append(
            f"{report.chart.name.title()} source has {len(report.hit_ticks)} mapped targets. "
            f"PV commands converted: {_counts(report.converted)}. Dropped: {_counts(report.dropped)}."
        )
    vocals = tuple(VOCALS[code] for key, code in sorted(fields.items())
                   if re.fullmatch(r"performer\.\d+\.chara", key) and code in VOCALS)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mofuchart-mm-", dir=output.parent) as scratch:
        if isinstance(audio, Member):
            source = Path(scratch) / f"pv_{pv_id:03}.ogg"
            source.write_bytes(audio.read())
        else:
            source = audio
        try:
            audio_duration = sf.info(source).duration
        except RuntimeError as exc:
            raise ValueError(f"Could not read Mega Mix+ audio {source.name}") from exc
        if not math.isfinite(audio_duration) or audio_duration <= 0:
            raise ValueError("Mega Mix+ audio is empty")
        duration = max(audio_duration, max(report.end_ticks for report in reports) / 100_000)
        preview = float(fields.get("sabi.start_time", "0"))
        if not math.isfinite(preview) or not 0 <= preview < audio_duration:
            preview = 0
        song = Song(fields.get("song_name", f"PV {pv_id}"), fields.get("songinfo.music", ""), "", bpm,
                    source, duration, min(round(preview * 1000), math.ceil(duration * 1000) - 1), (),
                    tuple(report.chart for report in reports), vocals=vocals,
                    romanized_title=song_name or fields.get("song_name_ro", ""))
        result = diva_f.export_model(song, output, stock_pv=stock_pv, **vita_options)
    return replace(result, warnings=(*warnings, *result.warnings))
