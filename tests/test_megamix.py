import json
import struct
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from mofuchart.cli import main
from mofuchart.export import megamix
from mofuchart.export.ph_reader import read_song

MODS = Path("/mnt/G/SteamLibrary/steamapps/common/Hatsune Miku Project DIVA Mega Mix Plus/mods")


@pytest.fixture
def ph_song(tmp_path):
    source = tmp_path / "ph"
    source.mkdir()
    sf.write(source / "audio.ogg", np.sin(np.arange(8000 * 8) * 0.2), 8000, format="OGG", subtype="VORBIS")
    info = {
        "type": "Song", "title": "無重力で（ね！）", "artist": "惑世いと", "audio": "audio.ogg",
        "bpm": 120, "preview_start": 1000, "creator": "譜面製作者",
        "timing_changes": [{"time": -1400, "bpm": 120}, {"time": 2000, "bpm": 100}],
        "charts": {name: {"file": "edited.json", "stars": 8.7} for name in ("extreme", "extra extreme")},
    }
    (source / "song.json").write_text(json.dumps(info), encoding="utf-8")

    def note(time, button=3, kind="Note", **changes):
        return {"type": kind, "time": time, "note_type": button, "position": "Vector2(345.25, 280)",
                "entry_angle": -45, "distance": 1000, "oscillation_amplitude": 400,
                "oscillation_frequency": 1, **changes}

    layers = [
        {"name": "UP", "timing_points": [note(200, 0, hold=True), note(1950, 0)]},
        {"name": "RIGHT", "timing_points": [
            note(700, kind="SustainNote", end_time=1100), note(1950), note(2000, kind="DoubleNote"),
        ]},
        {"name": "SLIDE_LEFT", "timing_points": [note(2400, 4), note(2450, 6), note(2500, 6), note(3000, 4)]},
        {"name": "SLIDE_RIGHT", "timing_points": [note(3210, 5, auto_time_out=False, time_out=825)]},
        {"name": "DOWN", "timing_points": [note(3450, 2)]},
        {"name": "LEFT", "timing_points": [note(3450, 1), {"type": "Note", "time": 4000}]},
        {"name": "Events", "timing_points": [{"type": "BPMChange", "time": 1200}]},
    ]
    (source / "edited.json").write_text(json.dumps({"format_version": 2, "layers": layers}), encoding="utf-8")
    return source


def interpreted(commands):
    """Independent reconstruction of appearance times and audio-relative hits."""
    time = 0
    flight = None
    music = None
    targets = []
    for op, args in commands:
        if op == 1:
            assert args[0] >= time
            time = args[0]
        elif op == 25:
            assert music is None
            music = time
        elif op == 28:
            flight = (60000 * (args[1] + 1) // args[0]) * 100
        elif op == 58:
            flight = args[0] * 100
        elif op == 6:
            assert flight is not None
            targets.append((time, time + flight, args))
    assert music is not None
    return music, [(spawn, (hit - music) / 100, args) for spawn, hit, args in targets]


def test_megamix_ph_round_trip(ph_song, tmp_path, capsys):
    output = tmp_path / "megamix"
    assert main(["export", str(ph_song), "--format", "megamix", "--out", str(output), "--pv-id", "9591"]) == 0
    captured = capsys.readouterr()
    assert "EXPERIMENTAL Mega Mix+ (PV ID 9591)" in captured.out
    assert "console doubles" in captured.err and "timed sustains" in captured.err
    mod = output / "mods/MofuChart-PV9591"
    assert 'include = ["."]' in (mod / "config.toml").read_text()
    db = (mod / "rom/mod_pv_db.txt").read_bytes()
    assert "pv_9591.song_name=無重力で（ね！）".encode() + b"\r\n" in db
    assert "pv_9591.songinfo.music=惑世いと".encode() + b"\r\n" in db
    assert b"difficulty.extreme.length=2\r\n" in db
    assert b"difficulty.extreme.1.level=PV_LV_08_5\r\n" in db
    assert b"difficulty.extreme.1.edition=1\r\n" in db
    assert b"difficulty.extreme.1.script_file_name=rom/script/pv_9591_extreme_1.dsc\r\n" in db
    audio = sf.info(mod / "rom/sound/song/pv_9591.ogg")
    assert (audio.samplerate, audio.channels, audio.subtype) == (44100, 2, "VORBIS")
    assert audio.duration == pytest.approx(8, abs=0.001)
    script = (mod / "rom/script/pv_9591_extreme.dsc").read_bytes()
    assert script[:4] == bytes.fromhex("21090514")
    commands = megamix.read_dsc(script)
    assert commands[-2:] == [(32, ()), (0, ())]
    assert (1, (980000,)) in commands[-4:]
    music, hits = interpreted(commands)
    source = read_song(ph_song)
    assert music == 180000
    assert [hit for _, hit, _ in hits] == [note.time for note in source.charts[0].notes]
    assert [args[0] for _, _, args in hits] == [4, 5, 0, 1, 1, 15, 15, 15, 12, 13, 2, 3, 1]
    assert hits[2][0] == hits[3][0]
    assert hits[5][2][1:3] == (round(365.25 * 250), 70000)
    assert hits[6][2][1:3] == (round(345.25 * 250), 70000)
    assert hits[0][2][3:] == (45000, 250000, 400, 1)
    assert (58, (825,)) in commands


@pytest.mark.parametrize(("name", "command_count", "target_count"), [
    ("Doatz Song Pack/rom/script/pv_3284_extreme.dsc", 2663, 1269),
    ("Doatz Song Pack/rom/script/pv_3319_extreme.dsc", 1758, 892),
    ("F2nd Song Pack/rom/script/pv_702_extreme.dsc", 3198, 465),
    ("Mr. Triple and Baka/rom/script/pv_913_extreme.dsc", 2387, 1272),
    ("F2nd Song Pack/rom/script/pv_699_easy.dsc", 262, 42),
])
def test_installed_reference(name, command_count, target_count):
    file = MODS / name
    if not file.is_file():
        pytest.skip("local Mega Mix+ reference chart unavailable")
    commands = megamix.read_dsc(file.read_bytes())
    assert len(commands) == command_count
    assert sum(op == 6 for op, _ in commands) == target_count
    assert commands[-2:] == [(32, ()), (0, ())]
    if "3284" in name:
        _, targets = interpreted(commands)
        assert targets[0] == (1272724, 14382.24, (0, 60000, 72000, -45000, 220000, 500, 0))


def test_official_extra_extreme():
    file = next(megamix.OFFICIAL_CACHE.rglob("pv_003_extreme_1.dsc"), None)
    if file is None:
        pytest.skip("extracted official Mega Mix+ reference unavailable")
    commands = megamix.read_dsc(file.read_bytes())
    assert commands[-2:] == [(32, ()), (0, ())]
    _, hits = interpreted(commands)
    assert len(hits) > 100
    assert {args[0] for _, _, args in hits} >= {0, 1, 2, 3, 12, 13}


def test_invalid_dsc():
    with pytest.raises(ValueError, match="Truncated"):
        megamix.read_dsc(struct.pack("<3i", megamix.VERSION, 6, 1))
    with pytest.raises(ValueError, match="Trailing"):
        megamix.read_dsc(struct.pack("<3i", megamix.VERSION, 0, 0))


def test_install_refuses_collision_and_keeps_edits(ph_song, tmp_path):
    game = tmp_path / "game"
    installed = game / "user-mods"
    installed.mkdir(parents=True)
    (game / "DivaMegaMix.exe").touch()
    (game / "dinput8.dll").touch()
    (game / "config.toml").write_text('mods = "user-mods"\n')
    (installed / "other-mod").mkdir()
    db = installed / "other-mod/mod_pv_db.txt"
    db.write_text("pv_9500.song_name=Other\n")
    assert megamix.choose_pv_id(None, game, tmp_path) == 9501
    with pytest.raises(ValueError, match="already in use"):
        megamix.choose_pv_id(9500, game, tmp_path)
    with pytest.raises(ValueError, match="outside"):
        megamix.export_song(ph_song, installed / "unsafe", game_dir=game)
    assert not (installed / "unsafe").exists()

    result = megamix.export_song(ph_song, tmp_path / "package", game_dir=game)
    with pytest.raises(ValueError, match="--yes"):
        megamix.install_mod(result.path, game)
    db.write_text("pv_9501.song_name=Other\n")
    with pytest.raises(ValueError, match="already in use"):
        megamix.install_mod(result.path, game, confirmed=True)
    db.write_text("pv_9500.song_name=Other\n")
    target = megamix.install_mod(result.path.parent.parent, game, confirmed=True)
    assert target == installed / "MofuChart-PV9501"
    with pytest.raises(FileExistsError):
        megamix.install_mod(result.path, game, confirmed=True)
    media = target / "rom/sound/song/pv_9501.ogg"
    media.write_bytes(b"locally edited")
    (target / "notes.txt").touch()
    assert megamix.uninstall_mod(target.name, game, confirmed=True) == ["rom/sound/song/pv_9501.ogg"]
    assert media.read_bytes() == b"locally edited" and (target / "notes.txt").is_file()
    assert not (target / "config.toml").exists()
    assert not (target / "rom/script").exists()
    assert db.exists()
