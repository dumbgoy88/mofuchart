"""Resolve script-driven Mega Mix+ Edit PVs against a loose Vita ROM."""

import re
import struct
from dataclasses import dataclass, replace
from pathlib import Path

from .diva_f_pv import StockPV
from .ft_dsc import FTChart, STOCK_PV_COMMANDS

DEFAULT_MOTION = "CMN_MRA00_13_01"
DEFAULT_STAGE = "STGNS224"
# DIVA f loads every distinct stage in a PV's field bank when the PV starts. In Vita3K,
# 24.7 MB of Edit stage FARCs played, 32 MB exhausted memory (FORMAT_RESEARCH.md).
STAGE_BUDGET_BYTES = 24 * 1024 * 1024
# Mega Mix+ Edit PV cameras aim at y=6000 for the performer; DIVA f's MOVE_CAMERA is
# absolute. Lowering eye and interest points by 5 m framed PV 401 in Vita3K.
EDIT_CAMERA_Y_OFFSET = -5000
MOTION_ALIASES = {
    "CMN_MCA00_50_51": "CMN_EDT_PSP01_50_41",
    "CMN_MCA00_50_53": "CMN_EDT_PSP01_50_42",
    "CMN_MCA00_50_56_B": "CMN_EDT_PSP01_50_56_A",
}
STAGE_ALIASES = {
    "STGNS002": "STGNS286",
    "STGNS006": "STGNS208",
    "STGNS009": "STGNS209",
    "STGNS013": "STGNS277",
    "STGNS031": "STGNS278",
}
EDIT_MOTION = re.compile(r"CMN_MCA00_((?:50|70)_\d{2}(?:_[A-Z])?)")
MOTION_KEY = re.compile(r"motion\.(\d+)")
FIELD_KEY = re.compile(r"field\.(\d+)\.(stage|spr_set_back)")
LYRIC_KEY = re.compile(r"lyric\.(\d{3})")


def _string(data: bytes, offset: int) -> str:
    if not 0 < offset < len(data):
        raise ValueError("Invalid string offset in Vita asset database")
    return data[offset:data.index(0, offset)].decode("ascii")


def _archive_names(folder: Path) -> set[str]:
    return {path.name.casefold() for path in folder.rglob("*") if path.is_file()}


def _archive_sizes(folder: Path) -> dict[str, int]:
    return {path.name.casefold(): path.stat().st_size for path in folder.rglob("*") if path.is_file()}


def _motions(rom: Path) -> set[str]:
    archive = (rom / "rob/mot_db.farc").read_bytes()
    if not archive.startswith(b"FArc") or archive[12:23] != b"mot_db.bin\0":
        raise ValueError("Expected a classic Vita mot_db.farc")
    start, size = struct.unpack_from(">2I", archive, 23)
    data = archive[start:start + size]
    _, sets_offset, _, count = struct.unpack_from("<4I", data)
    archives = _archive_names(rom / "rob")
    names = set()
    for index in range(count):
        name, clips, clip_count, _ = struct.unpack_from("<4I", data, sets_offset + index * 16)
        if f"mot_{_string(data, name)}.farc".casefold() in archives:
            for clip in range(clip_count):
                offset, = struct.unpack_from("<I", data, clips + clip * 4)
                names.add(_string(data, offset))
    return names


def _stages(rom: Path) -> dict[str, int]:
    """Map each loadable stage name to the byte size of its object archive."""
    obj = (rom / "objset/obj_db.bin").read_bytes()
    count, _, start = struct.unpack_from("<3I", obj)
    archives = _archive_sizes(rom / "objset")
    object_sizes = {}
    for index in range(count):
        _, obj_id, _, _, archive_offset = struct.unpack_from("<5I", obj, start + 36 * index)
        if archive_offset and (name := _string(obj, archive_offset).casefold()) in archives:
            object_sizes[obj_id] = archives[name]
    data = (rom / "stage_data.bin").read_bytes()
    count, start = struct.unpack_from("<2I", data)
    names = {}
    for index in range(count):
        offset, _, obj_id = struct.unpack_from("<3I", data, start + 108 * index)
        if obj_id in object_sizes:
            names[_string(data, offset)] = object_sizes[obj_id]
    return names


def _sprites(rom: Path) -> set[str]:
    data = (rom / "2d/spr_db.bin").read_bytes()
    count, start = struct.unpack_from("<2I", data)
    archives = _archive_names(rom / "2d")
    names = set()
    for index in range(count):
        _, name, file, _ = struct.unpack_from("<4I", data, start + index * 16)
        if file and Path(_string(data, file)).with_suffix(".farc").name.casefold() in archives:
            names.add(_string(data, name))
    return names


@dataclass(frozen=True)
class StockAssets:
    motions: set[str]
    stages: dict[str, int]
    sprites: set[str]

    @classmethod
    def read(cls, rom: Path) -> "StockAssets":
        try:
            return cls(_motions(rom), _stages(rom), _sprites(rom))
        except struct.error as exc:
            raise ValueError(f"Invalid classic stock PV database under {rom}") from exc


def is_stock_edit(fields: dict[str, str]) -> bool:
    return (fields.get("edit", "0") != "0" and fields.get("performer.num") == "1"
            and any(FIELD_KEY.fullmatch(key) for key in fields)
            and not fields.get("movie_file_name"))


def _bank(fields: dict[str, str], prefix: str, namespace: str) -> dict[str, str]:
    scoped = {key.removeprefix(prefix + "."): value for key, value in fields.items()
              if key.startswith(f"{prefix}.{namespace}.")}
    return scoped or {key: value for key, value in fields.items() if key.startswith(namespace + ".")}


def _mapped(source: str, candidate: str, fallback: str, available: set[str]) -> str:
    for name in (source, candidate, fallback):
        if name in available:
            return name
    raise ValueError(f"Could not resolve {source!r} or fallback {fallback!r} in the loose Vita ROM")


def stage_screen_time(reports: list[FTChart], scenes: list[dict[str, str]]) -> dict[str, int]:
    """Sum the ticks each stage is shown across all charts' field switches."""
    usage: dict[str, int] = {}
    for report in reports:
        events = report.chart.pv_commands
        end = max((event.tick for event in events), default=0)
        switches = [(event.tick, event.args[0]) for event in events if event.opcode == 14 and event.args[0] > 0]
        for (tick, field), following in zip(switches, [*switches[1:], (end, 0)]):
            stage = scenes[field - 1].get("stage")
            if stage:
                usage[stage] = usage.get(stage, 0) + max(1, following[0] - tick)
    return usage


def budget_stages(
    scenes: list[dict[str, str]], usage: dict[str, int], sizes: dict[str, int], budget: int,
) -> tuple[list[dict[str, str]], list[str]]:
    """Keep the most-shown stages within the budget and move other fields onto them."""
    order = {}
    for scene in scenes:
        if scene.get("stage"):
            order.setdefault(scene["stage"], len(order))
    ranked = sorted(order, key=lambda name: (-usage.get(name, 0), order[name]))
    kept, total = [], 0
    for name in ranked:
        if not kept or total + sizes.get(name, 0) <= budget:
            kept.append(name)
            total += sizes.get(name, 0)
    warnings = []
    fallback = kept[0] if kept else DEFAULT_STAGE
    result = []
    for scene in scenes:
        scene = dict(scene)
        if scene.get("stage") and scene["stage"] not in kept:
            warnings.append(f"Stage {scene['stage']} → {fallback} (stage memory budget)")
            scene["stage"] = fallback
        elif "spr_set_back" in scene and not scene.get("stage"):
            scene["stage"] = fallback
        result.append(scene)
    if len(kept) < len(ranked):
        warnings.append(f"Kept stages {', '.join(kept)} ({total / 1e6:.1f} MB of {budget / 1e6:.1f} MB)")
    return result, warnings


def build_stock_pv(
    fields: dict[str, str], charts: list[tuple[FTChart, str]], assets: StockAssets,
    *, stage_budget: int = STAGE_BUDGET_BYTES,
) -> tuple[StockPV, list[FTChart], list[str]]:
    """Flatten difficulty-specific banks and translate each script's indices."""
    warnings = set()
    motions: dict[str, int] = {}
    scenes: list[dict[str, str]] = []
    lyrics = {key: value for key, value in fields.items() if LYRIC_KEY.fullmatch(key)}
    lyric_ids = {int(key.split(".")[1]) for key in lyrics}
    reports = []

    for report, prefix in charts:
        motion_indices = {}
        slot_zero = DEFAULT_MOTION
        source_motions = _bank(fields, prefix, "motion")
        source_motions.setdefault("motion.00", DEFAULT_MOTION)
        for key, source in sorted(source_motions.items()):
            match = MOTION_KEY.fullmatch(key)
            if not match:
                continue
            edit = EDIT_MOTION.fullmatch(source)
            equivalent = f"CMN_EDT_PSP01_{edit[1]}" if edit else source
            # Prefer the equivalent when its archive exists, then try a similar stock clip.
            alternate = MOTION_ALIASES.get(source, DEFAULT_MOTION)
            fallback = alternate if alternate in assets.motions else DEFAULT_MOTION
            chosen = _mapped(source, equivalent, fallback, assets.motions)
            if source != chosen:
                warnings.add(f"Motion {source} → {chosen}")
            slot = int(match[1])
            motion_indices[slot] = motions.setdefault(chosen, len(motions))
            if slot == 0:
                slot_zero = chosen

        source_scenes: dict[int, dict[str, str]] = {}
        for key, value in _bank(fields, prefix, "field").items():
            if (match := FIELD_KEY.fullmatch(key)) and int(match[1]) > 0:
                source_scenes.setdefault(int(match[1]), {})[match[2]] = value

        field_indices = {}
        for index, scene in sorted(source_scenes.items()):
            stage, sprite = scene.get("stage"), scene.get("spr_set_back")
            chosen_scene = {}
            if stage:
                chosen_stage = _mapped(stage, STAGE_ALIASES.get(stage, stage), DEFAULT_STAGE, assets.stages)
                chosen_scene["stage"] = chosen_stage
                if stage != chosen_stage:
                    warnings.add(f"Stage {stage} → {chosen_stage}")
            if sprite in assets.sprites:
                chosen_scene["spr_set_back"] = sprite
            elif sprite:
                chosen_stage = chosen_scene.get("stage") or _mapped(sprite, DEFAULT_STAGE, DEFAULT_STAGE, assets.stages)
                chosen_scene["stage"] = chosen_stage
                warnings.add(f"Sprite set {sprite} → stage {chosen_stage}")
            if chosen_scene:
                if chosen_scene not in scenes:
                    scenes.append(chosen_scene)
                field_indices[index] = scenes.index(chosen_scene) + 1

        events = []
        converted, dropped = report.converted.copy(), report.dropped.copy()
        for event in report.chart.pv_commands:
            op, args = event.opcode, event.args
            if op == 14 and args[0] > 0:
                mapped = field_indices.get(args[0])
                if mapped is None:
                    # An empty FT bank slot has no stage or sprite to carry over.
                    converted[STOCK_PV_COMMANDS[op]] -= 1
                    dropped[STOCK_PV_COMMANDS[op]] += 1
                    warnings.add(f"{report.chart.name.title()} field {args[0]} has no stage or sprite set")
                    continue
                args = (mapped,)
            elif op in (7, 8) and args[1] >= 0:
                if args[1] not in motion_indices:
                    warnings.add(f"{report.chart.name.title()} motion slot {args[1]} → {slot_zero}")
                    motion_indices[args[1]] = motion_indices[0]
                args = (args[0], motion_indices[args[1]], *args[2:])
            elif op == 31:
                args = list(args)
                for y in (2, 5, 11, 14):  # eye and interest heights at the start and end of the move
                    args[y] += EDIT_CAMERA_Y_OFFSET
                args = tuple(args)
            elif op == 24 and args[0] > 0 and args[0] not in lyric_ids:
                converted[STOCK_PV_COMMANDS[op]] -= 1
                dropped[STOCK_PV_COMMANDS[op]] += 1
                continue
            events.append(replace(event, args=args))
        if not any(event.opcode == 14 and event.args[0] > 0 for event in events):
            raise ValueError(f"{report.chart.name.title()} has no usable stock PV field switch")
        reports.append(replace(report, chart=replace(report.chart, pv_commands=tuple(events)),
                               converted=+converted, dropped=dropped))

    scenes, budget_warnings = budget_stages(
        scenes, stage_screen_time(reports, scenes), assets.stages, stage_budget)
    warnings.update(budget_warnings)
    return StockPV(tuple(motions), tuple(scenes), lyrics), reports, sorted(warnings)
