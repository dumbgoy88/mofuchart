import pytest

from mofuchart.cli import main
from mofuchart.export.diva_f_merge import merge_packages
from mofuchart.export.diva_f_unlock import UNLOCK_PATH, UnlockTable
from test_diva_f import unlock_fixture


def write(folder, path, data):
    target = folder / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def package(root, pv_id, name, *, original, table, extras=(), sort_index=None):
    rom = root / "PCSE00326/rom_patch/rom"
    stem = f"pv_{pv_id:03}"
    files = {
        "difficulty.extreme.script_file_name": f"script/pv{pv_id:03}/{stem}_extreme.dsc",
        "song_file_name": f"sound/song/{stem}.ogg",
        "movie_file_name": f"movie/{stem}.avc",
    }
    db = original + f"{stem}.song_name={name}\r\n".encode()
    if sort_index is not None:
        db += f"{stem}.sort_index={sort_index}\r\n".encode()
    for key, value in files.items():
        write(rom, value, name.encode())
        db += f"{stem}.{key}=rom/{value}\r\n".encode()
    write(rom, "pv_db.txt", db)
    write(rom, UNLOCK_PATH, table.clone_unconditional(pv_id).serialize())
    for path, data in extras:
        write(rom, path, data)
    return root


def test_merge_renumbers_packages_and_unlocks(tmp_path, capsys):
    original = b"pv_600.song_name=Base\r\npv_600.sort_index=99\r\n"
    table = unlock_fixture()
    base = write(tmp_path / "base/rom", "pv_db.txt", original)
    write(base.parent, UNLOCK_PATH, table.serialize())
    field_base = b"# Base fields\r\npv_600.field.01.stage=STGNS_BASE\r\n"
    write(base.parent, "pv_field.txt", field_base)
    a = package(tmp_path / "a", 601, "A", original=original, table=table, sort_index=100,
                extras=[("pv_field.txt", field_base + b"pv_601.field.01.stage=STGNS_A\r\n")])
    b = package(tmp_path / "b", 601, "B", original=original, table=table, sort_index=100,
                extras=[("pv_field.txt", b"pv_601.field.01.stage=STGNS_B\r\n")])
    c = package(tmp_path / "c", 602, "C", original=original, table=table, sort_index=101)
    asset = tmp_path / "asset/rom_patch"
    write(asset, "rom/2d/example.bin", b"simple")
    out = tmp_path / "merged"
    argv = ["merge-diva-f", str(a), str(b), str(c), str(asset), "--out", str(out), "--pv-db", str(base)]
    assert main(argv) == 1
    assert "PV ID collision 601" in capsys.readouterr().err
    assert not out.exists()
    assert main([*argv, "--renumber"]) == 0
    assert "PV 601 → 603" in capsys.readouterr().out
    merged = out / "rom_patch/rom"
    db = (merged / "pv_db.txt").read_bytes()
    assert db.startswith(original) and db.count(original) == 1
    assert b"pv_601.sort_index=100\r\n" in db
    assert b"pv_602.sort_index=101\r\n" in db
    assert b"pv_603.sort_index=102\r\n" in db
    assert b"pv_603.difficulty.extreme.script_file_name=rom/script/pv603/pv_603_extreme.dsc" in db
    assert b"pv_603.movie_file_name=rom/movie/pv_603.avc" in db
    assert b"pv_603.song_file_name=rom/sound/song/pv_603.ogg" in db
    for path in ("script/pv603/pv_603_extreme.dsc", "sound/song/pv_603.ogg", "movie/pv_603.avc"):
        assert (merged / path).read_bytes() == b"B"
    assert (merged / "script/pv601/pv_601_extreme.dsc").read_bytes() == b"A"
    assert (merged / "2d/example.bin").read_bytes() == b"simple"
    assert (merged / "pv_field.txt").read_bytes() == (
        field_base + b"pv_601.field.01.stage=STGNS_A\r\npv_603.field.01.stage=STGNS_B\r\n"
    )
    assert list(UnlockTable.read((merged / UNLOCK_PATH).read_bytes()).pv_records) == [600, 601, 603, 602]


@pytest.mark.parametrize(("path", "payload"), [
    ("2d/a.bin", b"conflict"),
    ("2D/a.bin", b"same"),
    ("2d/A.bin", b"same"),
    ("2d", b"file-directory conflict"),
    ("2d/a.bin/child", b"directory-file conflict"),
])
def test_merge_refuses_conflicting_files(tmp_path, path, payload):
    base = write(tmp_path, "base/pv_db.txt", b"pv_600.song_name=Base\r\n")
    first, second = tmp_path / "first/rom", tmp_path / "second/rom"
    write(first, "2d/a.bin", b"same")
    write(second, path, payload)
    with pytest.raises(ValueError, match="collision|Conflicting"):
        merge_packages([first, second], tmp_path / "out", pv_db=base)
    assert not (tmp_path / "out").exists()


def test_merge_refuses_unlock_side_table_changes(tmp_path):
    original = b"pv_600.song_name=Base\r\n"
    table = unlock_fixture()
    base = write(tmp_path / "base", "pv_db.txt", original)
    write(base.parent, UNLOCK_PATH, table.serialize())
    mod = package(tmp_path / "mod", 601, "Mod", original=original, table=table)
    unlock = mod / "PCSE00326/rom_patch/rom" / UNLOCK_PATH
    data = bytearray(unlock.read_bytes())
    data[128] = 1
    unlock.write_bytes(data)
    with pytest.raises(ValueError, match="non-PV sections"):
        merge_packages([mod], tmp_path / "out", pv_db=base)


def test_merge_refuses_changes_to_base_fields(tmp_path):
    original = b"pv_600.song_name=Base\r\n"
    table = unlock_fixture()
    base = write(tmp_path / "base", "pv_db.txt", original)
    write(base.parent, UNLOCK_PATH, table.serialize())
    write(base.parent, "pv_field.txt", b"pv_600.field.01.stage=STGNS_BASE\r\n")
    mod = package(tmp_path / "mod", 601, "Mod", original=original, table=table,
                  extras=[("pv_field.txt", b"pv_600.field.01.stage=STGNS_OTHER\r\n")])
    with pytest.raises(ValueError, match="changes a base PV field"):
        merge_packages([mod], tmp_path / "out", pv_db=base)
    assert not (tmp_path / "out").exists()


def test_merge_replaces_a_base_song_in_place(tmp_path, capsys):
    original = (b"pv_600.disp2d.set_name=227\r\npv_600.song_name=Base\r\npv_600.sort_index=0\r\n"
                b"pv_607.song_name=Kept\r\npv_607.sort_index=1\r\n")
    table = unlock_fixture()
    base = write(tmp_path / "base/rom", "pv_db.txt", original)
    write(base.parent, UNLOCK_PATH, table.serialize())
    field_base = b"pv_600.field.01.stage=STGPV_BASE\r\npv_607.field.01.stage=STGPV_KEPT\r\n"
    write(base.parent, "pv_field.txt", field_base)
    a = package(tmp_path / "a", 695, "New", original=original, table=table, sort_index=100,
                extras=[("pv_field.txt", field_base + b"pv_695.field.01.stage=STGNS_NEW\r\n")])
    out = tmp_path / "merged"
    argv = ["merge-diva-f", str(a), "--out", str(out), "--pv-db", str(base), "--replace", f"{a}=600"]
    assert main(argv) == 0
    assert "PV 695 → 600" in capsys.readouterr().out
    merged = out / "rom_patch/rom"
    db = (merged / "pv_db.txt").read_bytes()
    assert b"pv_600.song_name=New\r\n" in db and b"Base" not in db
    assert b"pv_600.sort_index=0\r\n" in db and b"pv_600.disp2d.set_name=227\r\n" in db
    assert b"pv_600.song_file_name=rom/sound/song/pv_695.ogg\r\n" in db
    assert b"\npv_695." not in db and not db.startswith(b"pv_695.") and b"pv_607.song_name=Kept\r\n" in db
    assert (merged / "sound/song/pv_695.ogg").read_bytes() == b"New"
    fields = (merged / "pv_field.txt").read_bytes()
    assert fields == b"pv_600.field.01.stage=STGNS_NEW\r\npv_607.field.01.stage=STGPV_KEPT\r\n"
    # The base song's own unlock record stays; no record is added for the package's old ID.
    assert list(UnlockTable.read((merged / UNLOCK_PATH).read_bytes()).pv_records) == [600]


def test_merge_replace_requires_a_known_base_song(tmp_path):
    original = b"pv_600.song_name=Base\r\n"
    table = unlock_fixture()
    base = write(tmp_path / "base/rom", "pv_db.txt", original)
    write(base.parent, UNLOCK_PATH, table.serialize())
    a = package(tmp_path / "a", 695, "New", original=original, table=table)
    with pytest.raises(ValueError, match="not in the base"):
        merge_packages([a], tmp_path / "out", pv_db=base, replace={a: 650})


def test_merge_replacements_with_the_same_source_id_get_separate_assets(tmp_path):
    original = b"pv_600.song_name=One\r\npv_607.song_name=Two\r\n"
    table = unlock_fixture()
    base = write(tmp_path / "base/rom", "pv_db.txt", original)
    write(base.parent, UNLOCK_PATH, table.serialize())
    a = package(tmp_path / "a", 695, "A", original=original, table=table)
    b = package(tmp_path / "b", 695, "B", original=original, table=table)
    changes = merge_packages([a, b], tmp_path / "out", pv_db=base, renumber=True, replace={a: 607, b: 600})
    assert [(old, new) for _, old, new in changes] == [(695, 607), (695, 601), (601, 600)]
    db = (tmp_path / "out/rom_patch/rom/pv_db.txt").read_bytes()
    assert b"pv_607.song_file_name=rom/sound/song/pv_695.ogg\r\n" in db
    assert b"pv_600.song_file_name=rom/sound/song/pv_601.ogg\r\n" in db
