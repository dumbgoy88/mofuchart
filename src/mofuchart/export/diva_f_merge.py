"""Merge local Vita override packages against a shared loose ROM."""

import filecmp
import re
import shutil
from pathlib import Path

from .diva_f import PV_ASSET, SORT_INDEX, _choose_id
from .diva_f_layout import OVERRIDE, package_rom, relative_path, rom_files
from .diva_f_pv import PV_FIELD_PATH, write_pv_database
from .diva_f_unlock import PV_SECTION, UNLOCK_PATH, UnlockTable, with_id
from .ph_reader import staged_output

PV_LINE = re.compile(r"pv_(\d+)\.([^=]+)=(.*)", re.I)
DB = Path("pv_db.txt")
FIELD = Path(PV_FIELD_PATH)
UNLOCK = Path(UNLOCK_PATH)
PATH_KEYS = {"script_file_name", "song_file_name", "movie_file_name"}


def pv_entries(data: bytes) -> dict[int, dict[str, str]]:
    entries: dict[int, dict[str, str]] = {}
    for line in data.decode("utf-8-sig").splitlines():
        match = PV_LINE.fullmatch(line.strip())
        if match:
            pv_id, key, value = match.groups()
            entries.setdefault(int(pv_id), {})[key] = value
    return entries


def _id_path(path: str, old_id: int, new_id: int) -> str:
    def replace(match: re.Match) -> str:
        return match[0][:-3] + f"{new_id:03}" if int(match[1]) == old_id else match[0]

    return PV_ASSET.sub(replace, path)


def _renumber(
    entry: dict[str, str], files: dict[Path, Path], old_id: int, new_id: int, shared: set[str],
) -> tuple[dict[str, str], dict[Path, Path]]:
    rewritten, moves = dict(entry), {}
    for key, value in entry.items():
        if key.rsplit(".", 1)[-1] not in PATH_KEYS:
            continue
        if not value.startswith("rom/"):
            raise ValueError(f"Cannot renumber PV {old_id} with a non-ROM path: {value}")
        source = relative_path(value[4:])
        if source not in files:
            raise ValueError(f"Cannot renumber PV {old_id}; package lacks {value}")
        target = _id_path(source.as_posix(), old_id, new_id)
        if target == source.as_posix():
            raise ValueError(f"Cannot renumber unrecognized PV asset path {value}")
        moves[source] = relative_path(target)
        rewritten[key] = "rom/" + target
    if not moves:
        raise ValueError(f"Cannot renumber PV {old_id} without local script, song or movie assets")
    for path in files.keys() - moves.keys():
        if _id_path(path.as_posix(), old_id, new_id) != path.as_posix():
            raise ValueError(f"Cannot safely move unreferenced PV {old_id} asset {path}")
    result = {}
    for path, source in files.items():
        if path in moves and f"rom/{path.as_posix()}" in shared:
            raise ValueError(f"Cannot renumber shared PV asset {path}")
        target = moves.get(path, path)
        if target in result:
            raise ValueError(f"Renumbering produced a file collision at {target}")
        result[target] = source
    return rewritten, result


def _merge_unlock(base: UnlockTable, incoming: UnlockTable) -> dict[int, bytes]:
    if (any(left != right for i, (left, right) in enumerate(zip(base.sections, incoming.sections)) if i != PV_SECTION)
            or any(left != right for i, (left, right) in enumerate(zip(base.present, incoming.present)) if i != PV_SECTION)):
        raise ValueError("Conflicting non-PV sections in unlock_list.bin")
    previous, current = base.pv_records, incoming.pv_records
    if any(current.get(pv_id) != row for pv_id, row in previous.items()):
        raise ValueError("Override changes a base PV unlock record")
    return {pv_id: row for pv_id, row in current.items() if pv_id not in previous}


def _assign_sort_indexes(base_text: str, entries: dict[int, dict[str, str]]) -> None:
    occupied = set(map(int, SORT_INDEX.findall(base_text)))
    pending = []
    for fields in entries.values():
        requested = fields.get("sort_index", "").strip()
        if re.fullmatch(r"[0-9]+", requested) and int(requested) not in occupied:
            occupied.add(int(requested))
        else:
            pending.append(fields)

    # Keep input ordering for conflicts, without taking any other entry's preferred index.
    next_index = max(occupied, default=-1) + 1
    for index, fields in enumerate(pending, next_index):
        fields["sort_index"] = str(index)


def _without_pvs(data: bytes, pv_ids: set[int]) -> bytes:
    """Drop every line of the given PVs, keeping everything else byte for byte."""
    if not pv_ids:
        return data
    keep = []
    for line in data.splitlines(keepends=True):
        match = PV_LINE.fullmatch(line.decode("utf-8-sig").strip())
        if not (match and int(match[1]) in pv_ids):
            keep.append(line)
    return b"".join(keep)


# Song-select keys a replacement inherits from the base song so it stays listed with its art.
INHERITED_KEYS = ("sort_index", "disp2d.set_name")


def merge_packages(
    packages: list[Path], output: Path, *, pv_db: Path, renumber: bool = False,
    replace: dict[Path, int] | None = None,
) -> list[tuple[Path, int, int]]:
    """Merge packages; `replace` maps a single-PV package to the base PV it takes over."""
    original = pv_db.read_bytes()
    base = pv_entries(original)
    if not base:
        raise ValueError(f"No PV entries found in {pv_db}")
    replace = {Path(package).resolve(): pv_id for package, pv_id in (replace or {}).items()}
    if unknown := replace.keys() - {Path(package).resolve() for package in packages}:
        raise ValueError(f"--replace names a package that is not being merged: {sorted(map(str, unknown))[0]}")
    for pv_id in replace.values():
        if pv_id not in base:
            raise ValueError(f"Cannot replace PV {pv_id}; it is not in the base pv_db.txt")
    if len(set(replace.values())) != len(replace):
        raise ValueError("Each base PV can be replaced by only one package")
    if output.resolve().is_relative_to(pv_db.parent.resolve()):
        raise ValueError("Choose an output outside the base ROM")

    inputs, reserved = [], set()
    for package in packages:
        rom = package_rom(package)
        if output.resolve().is_relative_to(rom.resolve()):
            raise ValueError("Choose an output outside the input ROMs")
        files = rom_files(rom)
        mod_db = files.pop(DB, None)
        entries = pv_entries(mod_db.read_bytes()) if mod_db else {}
        entries = {pv_id: fields for pv_id, fields in entries.items() if base.get(pv_id) != fields}
        inputs.append((package, entries, files))
        reserved.update(entries)
        reserved.update(int(pv_id) for path in files for pv_id in PV_ASSET.findall(path.as_posix()))

    base_text = original.decode("utf-8-sig")
    occupied = set(base) | set(map(int, PV_ASSET.findall(base_text)))
    for folder in ("script", "sound", "movie", "2d", "pv_expression"):
        for path in (pv_db.parent / folder).rglob("*"):
            occupied.update(map(int, PV_ASSET.findall(path.name)))
    base_unlock = None
    if any(UNLOCK in files for _, _, files in inputs):
        base_unlock = UnlockTable.read((pv_db.parent / UNLOCK).read_bytes())
        occupied.update(base_unlock.pv_records)

    base_field_data = None
    base_fields = {}
    if any(FIELD in files for _, _, files in inputs):
        base_field_data = (pv_db.parent / FIELD).read_bytes()
        base_fields = pv_entries(base_field_data)
        occupied.update(base_fields)

    merged_fields = {}
    replaced: set[int] = set()
    merged_entries, merged_files, unlock_additions = {}, {}, []
    allocated, directories, changes = {}, {}, []
    for package, entries, files in inputs:
        unlock = files.pop(UNLOCK, None)
        rows = _merge_unlock(base_unlock, UnlockTable.read(unlock.read_bytes())) if unlock else {}
        field_db = files.pop(FIELD, None)
        fields_by_id = pv_entries(field_db.read_bytes()) if field_db is not None else {}
        field_additions = {pv_id: fields for pv_id, fields in fields_by_id.items()
                           if fields != base_fields.get(pv_id)}
        if field_additions.keys() & base_fields.keys():
            raise ValueError(f"Override changes a base PV field record: {package}")
        if field_additions.keys() - entries.keys():
            raise ValueError(f"PV field records must belong to the corresponding package: {package}")
        if rows.keys() - entries.keys():
            raise ValueError(f"Unlock PV IDs must belong to the corresponding package: {package}")

        target = replace.get(Path(package).resolve())
        if target is not None and len(entries) != 1:
            raise ValueError(f"--replace needs a package with exactly one PV: {package}")
        for pv_id, fields in entries.items():
            destination = pv_id
            if pv_id in occupied:
                if not renumber:
                    raise ValueError(f"PV ID collision {pv_id} in {package}; use --renumber to allocate a new ID")
                destination = _choose_id(base_text, pv_db.parent, None, reserved | occupied)
                shared = {value for other_id, other in entries.items() if other_id != pv_id
                          for key, value in other.items() if key.rsplit(".", 1)[-1] in PATH_KEYS}
                fields, files = _renumber(fields, files, pv_id, destination, shared)
                changes.append((package, pv_id, destination))
            if target is not None:
                # The package's assets keep their own ID paths; only the database entry moves.
                fields = dict(fields)
                for key in INHERITED_KEYS:
                    fields.pop(key, None)
                    if key in base[target]:
                        fields[key] = base[target][key]
                changes.append((package, destination, target))
                occupied.add(destination)  # its asset paths still use this ID
                destination = target
                replaced.add(target)
            if pv_id in rows and target is None:
                # MMFE's cloned unconditional record has no PV prerequisite to rewrite.
                row = rows[pv_id]
                if destination != pv_id and row[4:] != base_unlock.clone_unconditional(destination).pv_records[destination][4:]:
                    raise ValueError(f"Cannot renumber conditional unlock record for PV {pv_id}")
                unlock_additions.append(with_id(row, destination))
            if pv_id in field_additions:
                merged_fields[destination] = field_additions[pv_id]
            merged_entries[destination] = fields
            occupied.add(destination)

        for relative, source in files.items():
            canonical = relative.as_posix().casefold()
            if canonical in {"pv_db.txt", PV_FIELD_PATH, UNLOCK_PATH.casefold()}:
                raise ValueError(f"Unsupported spelling for shared database {relative}")
            old = allocated.get(canonical)
            if old is not None:
                if old != relative or not filecmp.cmp(merged_files[old], source, shallow=False):
                    raise ValueError(f"File path collision: {relative}")
                continue
            if canonical in directories:
                raise ValueError(f"File and directory collision: {relative}")
            for parent in relative.parents:
                key = parent.as_posix().casefold()
                if key in allocated or (key in directories and directories[key] != parent):
                    raise ValueError(f"Conflicting ROM directory: {parent}")
                directories[key] = parent
            allocated[canonical] = relative
            merged_files[relative] = source

    _assign_sort_indexes(base_text, {pv_id: fields for pv_id, fields in merged_entries.items()
                                     if pv_id not in replaced})
    if replaced and base_field_data is None and (pv_db.parent / FIELD).exists():
        base_field_data = (pv_db.parent / FIELD).read_bytes()  # drop the replaced songs' stage banks
    with staged_output(output) as stage:
        rom = stage / OVERRIDE
        rom.mkdir(parents=True)
        (rom / DB).write_bytes(write_pv_database(_without_pvs(original, replaced), merged_entries))
        if base_field_data is not None:
            (rom / FIELD).write_bytes(write_pv_database(_without_pvs(base_field_data, replaced), merged_fields))
        if base_unlock is not None:
            (rom / UNLOCK).parent.mkdir()
            (rom / UNLOCK).write_bytes(base_unlock.add(tuple(unlock_additions)).serialize())
        for relative, source in merged_files.items():
            path = rom / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, path)
    return changes
