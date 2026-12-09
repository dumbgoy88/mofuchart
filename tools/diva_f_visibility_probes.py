"""Generate small offline probes for the MMFE #1 Vita song selector."""

import argparse
from dataclasses import replace
from pathlib import Path

from mofuchart.export.diva_f_merge import pv_entries
from mofuchart.export.diva_f_pv import pv_lines, pv_sort_key
from mofuchart.export.diva_f_unlock import PV_SECTION, UNLOCK_PATH, UnlockTable, record_id, with_id
from mofuchart.export.ph_reader import staged_output

DB = "pv_db.txt"
FIELD = "pv_field.txt"


def edit_records(data: bytes, edits: dict[int, dict[str, str]]) -> bytes:
    """Update exact keys in place and append any new keys."""
    prefixes = {f"pv_{pv_id:03}.".encode(): fields.copy() for pv_id, fields in edits.items()}
    output = []
    for line in data.splitlines(keepends=True):
        prefix, _, tail = line.partition(b".")
        fields = prefixes.get(prefix + b".")
        if fields:
            key = tail.partition(b"=")[0].decode("utf-8")
            if key in fields:
                line = prefix + b"." + key.encode() + b"=" + fields.pop(key).encode() + b"\r\n"
        output.append(line)
    return b"".join(output) + b"".join(line + b"\r\n" for line in pv_lines({
        int(prefix[3:-1]): fields for prefix, fields in prefixes.items() if fields
    }))


def ordered(data: bytes) -> bytes:
    return b"".join(sorted(data.splitlines(keepends=True), key=pv_sort_key))


def crlf(data: bytes) -> bytes:
    return b"\r\n".join(data.splitlines()) + b"\r\n"


def replace_pv(data: bytes, pv_id: int, entry: dict[str, str]) -> bytes:
    prefix = f"pv_{pv_id:03}.".encode()
    lines = data.splitlines(keepends=True)
    start = next(index for index, line in enumerate(lines) if line.startswith(prefix))
    before = b"".join(lines[:start])
    records = b"".join(line + b"\r\n" for line in sorted(pv_lines({pv_id: entry}), key=pv_sort_key))
    return before + records + b"".join(
        line for line in lines[start:] if not line.startswith(prefix)
    )


def unlock_with_rows(table: UnlockTable, rows: tuple[bytes, ...]) -> bytes:
    sections = table.sections[:PV_SECTION] + (rows,) + table.sections[PV_SECTION + 1:]
    return replace(table, sections=sections).serialize()


def playback_probes(rom: Path, database: bytes, fields: bytes, samba: dict[str, str],
                    samba_fields: dict[str, str]) -> dict[str, dict[str, bytes]]:
    from struct import pack

    # The test decoder is independent of the writer and uses the reference F arities.
    from test_diva_f import decode_dsc

    path = samba["difficulty.normal.script_file_name"].removeprefix("rom/")
    data = (rom / path).read_bytes()
    normal = decode_dsc(data)

    def encode(commands):
        return data[:4] + b"".join(pack(f"<{len(args) + 1}i", op, *args) for op, args in commands)

    playdata = 8
    first = next(i for i, (op, _) in enumerate(normal) if op == playdata)
    init_only = [(op, args) for i, (op, args) in enumerate(normal) if op != playdata or i == first]
    bpm150 = [(op, (150, args[1]) if op == 28 else args) for op, args in normal]
    used_slots = {args[1] for op, args in normal if op in (7, 8)} | {0}
    small_bank = {key: value for key, value in samba.items()
                  if not key.startswith("motion.") or int(key.split(".")[1]) in used_slots}
    stage_keys = {key.rsplit(".", 1)[0] + ".stage" for key in samba_fields if key.endswith(".spr_set_back")}
    sprite_stages = {**samba_fields, **dict.fromkeys(stage_keys, "STGNS209")}
    one_stage = {key: "STGNS209" if key.endswith(".stage") else value for key, value in sprite_stages.items()}
    return {
        "normal-playdata-init": {path: encode(init_only)},
        "normal-bpm150": {DB: replace_pv(database, 600, {**samba, "bpm": "150"}), path: encode(bpm150)},
        "normal-motion-bank": {DB: replace_pv(database, 600, small_bank)},
        "normal-sprite-stages": {FIELD: replace_pv(fields, 600, sprite_stages)},
        "normal-one-stage": {FIELD: replace_pv(fields, 600, one_stage)},
    }


def generate(rom: Path, output: Path, *, playback: bool) -> None:
    database = (rom / DB).read_bytes()
    fields = (rom / FIELD).read_bytes()
    entries = pv_entries(database)
    field_entries = pv_entries(fields)
    table = UnlockTable.read((rom / UNLOCK_PATH).read_bytes())
    ids = (600, 601, 638, 695, 696, 697)
    removed = (900, 901, 903)
    if not set(ids + removed) <= entries.keys() & table.pv_records.keys() or not {600, 697} <= field_entries.keys():
        raise ValueError("Expected the merged MMFE #1 acceptance ROM with PVs 695–697")
    if output.resolve().is_relative_to(rom.resolve()):
        raise ValueError("Choose an output outside the input ROM")

    sorted_db, sorted_fields = ordered(crlf(database)), ordered(crlf(fields))
    # Keep the original MMFE base slots for the visibility and metadata controls.
    samba = {**entries[697], "sort_index": "0", "disp2d.set_name": "227"}
    samba_easy = {**samba, "difficulty.easy.level": "6"}
    samba_fields = ordered(replace_pv(sorted_fields, 600, field_entries[697]))
    distinct = edit_records(sorted_db, {696: {"sort_index": "101"}, 697: {"sort_index": "102"}})
    unlock_rows = table.sections[PV_SECTION]
    sorted_rows = tuple(sorted(unlock_rows, key=record_id))
    starter = with_id(table.pv_records[600], 601)
    limited_rows = tuple(row for row in sorted_rows if record_id(row) not in removed)
    removed_prefixes = tuple(f"pv_{pv_id:03}.".encode() for pv_id in removed)

    probes = {
        "ordered": {DB: ordered(database), FIELD: ordered(fields)},
        "crlf": {DB: crlf(database), FIELD: crlf(fields)},
        "ordered-crlf": {DB: sorted_db, FIELD: sorted_fields},
        "distinct-sort": {DB: distinct},
        "stock-sort-103": {DB: edit_records(distinct, {600: {"sort_index": "103"}})},
        "swap-starter-sort": {DB: edit_records(sorted_db, {600: {"sort_index": "5"}, 638: {"sort_index": "0"}})},
        "free-base-sort": {DB: edit_records(sorted_db, {695: {"sort_index": "82"},
                                                       696: {"sort_index": "24"},
                                                       697: {"sort_index": "100"}})},
        "samba-at-600": {DB: replace_pv(sorted_db, 600, samba), FIELD: samba_fields},
        "samba-at-600-easy6": {
            DB: replace_pv(sorted_db, 600, samba_easy), FIELD: samba_fields,
        },
        "samba-at-600-ascii": {
            DB: replace_pv(sorted_db, 600, {**samba_easy, "song_name": "One-Sided Love Samba",
                                           "song_name_reading": "one-sided love samba"}),
            FIELD: samba_fields,
        },
        "disp2d-638": {DB: ordered(edit_records(sorted_db, {638: {"disp2d.set_name": "227"}}))},
        "section1-601": {UNLOCK_PATH: unlock_with_rows(
            table, tuple(starter if record_id(row) == 601 else row for row in unlock_rows)
        )},
        "section1-order": {UNLOCK_PATH: unlock_with_rows(table, sorted_rows)},
        "base-count": {
            DB: b"".join(line for line in distinct.splitlines(keepends=True) if not line.startswith(removed_prefixes)),
            UNLOCK_PATH: unlock_with_rows(table, limited_rows),
        },
    }
    if playback:
        probes.update(playback_probes(rom, sorted_db, sorted_fields, samba, field_entries[697]))
    with staged_output(output) as stage:
        for name, files in probes.items():
            for path, data in files.items():
                target = stage / name / "rom_patch" / "rom" / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path, help="Merged acceptance package's rom_patch/rom directory")
    parser.add_argument("out", type=Path, help="New output directory for experimental override files")
    parser.add_argument("--playback", action="store_true", help="Include Normal gameplay probes (requires PYTHONPATH=tests)")
    args = parser.parse_args()
    generate(args.rom, args.out, playback=args.playback)


if __name__ == "__main__":
    main()
