import hashlib
import struct
import zipfile

import numpy as np
import pytest

from mofuchart.audio import ffmpeg
from mofuchart.export import diva_f_media, vita_build, vita_vpk
from test_megamix import ph_song  # noqa: F401 - pytest fixture


def _playlist(tmp_path, ph_folder, extra=""):
    base = tmp_path / "base/rom/pv_db.txt"
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_bytes(b"pv_600.song_name=Base\r\npv_600.sort_index=58\r\n")
    path = tmp_path / "list/playlist.toml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f'pv_db = "../base/rom/pv_db.txt"\nout = "build"\n{extra}\n'
                    f'[[song]]\nph = "{ph_folder}"\nslot = 600\n', encoding="utf-8")
    return path


def test_playlist_paths_and_validation(tmp_path):
    path = _playlist(tmp_path, "songs/a", 'vita_ftp = "10.0.0.2:1337"')
    playlist = vita_build.load_playlist(path)
    assert playlist.out == tmp_path / "list/build"
    assert playlist.songs[0].ph == tmp_path / "list/songs/a"
    assert (playlist.songs[0].slot, playlist.vita_ftp, playlist.title_id) == (600, "10.0.0.2:1337", "MOFU00001")
    path.write_text('pv_db = "x"\nout = "y"\n[[song]]\nslot = 600\n')
    with pytest.raises(ValueError, match="exactly one of ph or mm_pv_id"):
        vita_build.load_playlist(path)


class FakeVita:
    files: dict[str, bytes] = {}
    corrupt = False

    def __init__(self, address):
        self.address = address

    def exists(self, folder):
        return folder == "ux0:/app/MOFU00001"

    def put(self, local, remote):
        data = local.read_bytes()
        FakeVita.files[remote] = data[:-1] if FakeVita.corrupt else data

    def md5(self, remote):
        return hashlib.md5(FakeVita.files[remote]).hexdigest()

    def close(self):
        pass


def test_build_reuses_unchanged_songs_then_installs_and_pushes(ph_song, tmp_path, monkeypatch):  # noqa: F811
    t = np.arange(8 * 44100, dtype=np.float32) / 44100
    monkeypatch.setattr(diva_f_media, "cached_stereo_vocals",
                        lambda _: np.stack([0.1 * np.sin(2 * np.pi * 410 * t)] * 2, axis=1))
    playlist = vita_build.load_playlist(_playlist(tmp_path, ph_song))
    logs = []
    rom_patch = vita_build.build(playlist, log=logs.append)
    assert logs[0].endswith("exporting")
    db = (rom_patch / "rom/pv_db.txt").read_text()
    assert "pv_600.song_name=無重力で（ね！）" in db and "Base" not in db
    logs.clear()
    vita_build.build(playlist, log=logs.append)
    assert logs[0].endswith("unchanged")

    app = tmp_path / "vita3k/PCSE00326"
    app.mkdir(parents=True)
    (app / "eboot.bin").write_bytes(b"x")
    (app / "rom_patch/rom/stale.txt").parent.mkdir(parents=True)
    (app / "rom_patch/rom/stale.txt").write_text("old")
    vita_build.install_vita3k(rom_patch, app, log=logs.append)
    assert not (app / "rom_patch/rom/stale.txt").exists()
    assert (app / "rom_patch/rom/pv_db.txt").read_bytes() == (rom_patch / "rom/pv_db.txt").read_bytes()
    vita_build.install_vita3k(rom_patch, app, log=logs.append)
    assert logs[-1].startswith("Vita3K: 0 files copied")

    monkeypatch.setattr(vita_build, "VitaFTP", FakeVita)
    FakeVita.files = {}
    manifest = tmp_path / "pushed.json"
    count = len(list(p for p in rom_patch.rglob("*") if p.is_file()))
    assert vita_build.push(rom_patch, "10.0.0.2:1337", "MOFU00001", manifest, log=logs.append) == count
    assert "ux0:/app/MOFU00001/rom_patch/rom/pv_db.txt" in FakeVita.files
    assert vita_build.push(rom_patch, "10.0.0.2:1337", "MOFU00001", manifest, log=logs.append) == 0
    (rom_patch / "rom/pv_db.txt").write_bytes((rom_patch / "rom/pv_db.txt").read_bytes() + b"\r\n")
    FakeVita.corrupt = True
    try:
        with pytest.raises(ValueError, match="did not arrive intact"):
            vita_build.push(rom_patch, "10.0.0.2:1337", "MOFU00001", manifest, log=logs.append)
    finally:
        FakeVita.corrupt = False
    assert vita_build.push(rom_patch, "10.0.0.2:1337", "MOFU00001", manifest, log=logs.append) == 1


def _sfo(values):
    keys = b"".join(key.encode() + b"\0" for key in values)
    entries, data, key_off = b"", b"", 0
    for key, (value, size) in values.items():
        raw = value.encode() + b"\0"
        entries += struct.pack("<HHIII", key_off, 0x0204, len(raw), size, len(data))
        data += raw.ljust(size, b"\0")
        key_off += len(key) + 1
    key_table = 20 + len(entries)
    data_table = key_table + len(keys)
    return struct.pack("<4sIIII", b"\0PSF", 0x101, key_table, data_table, len(values)) + entries + keys + data


def test_vpk_renames_the_bubble_and_carries_the_override(tmp_path):
    app = tmp_path / "mmfe"
    (app / "sce_sys/package").mkdir(parents=True)
    (app / "eboot.bin").write_bytes(b"eboot")
    (app / "sce_sys/package/head.bin").write_bytes(b"old")
    (app / "sce_sys/param.sfo").write_bytes(_sfo({
        "CONTENT_ID": ("UP0177-MMFE21622_00-PJDF393MAJITENSI", 48), "STITLE": ("MMFE", 52),
        "TITLE": ("Mega Mix F", 128), "TITLE_ID": ("MMFE21622", 12)}))
    ffmpeg(["-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=128x128", "-frames:v", "1",
            str(app / "sce_sys/icon0.png")])
    rom_patch = tmp_path / "rom_patch"
    (rom_patch / "rom").mkdir(parents=True)
    (rom_patch / "rom/pv_db.txt").write_text("pv_600.song_name=X\r\n")
    out = tmp_path / "test.vpk"
    assert vita_vpk.build_vpk(app, rom_patch, out) == "UP0177-MOFU00001_00-PJDF393MAJITENSI"
    with zipfile.ZipFile(out) as vpk:
        names = set(vpk.namelist())
        sfo = vpk.read("sce_sys/param.sfo")
    assert {"eboot.bin", "sce_sys/icon0.png", "rom_patch/rom/pv_db.txt"} <= names
    assert not any(name.startswith("sce_sys/package") for name in names)
    assert b"MOFU00001\0" in sfo and b"PD MofuChart Test\0" in sfo
