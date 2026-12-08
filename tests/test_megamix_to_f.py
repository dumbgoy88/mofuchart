import struct

import numpy as np
import soundfile as sf

from mofuchart.cli import main
from mofuchart.export.diva_f_dsc import write_dsc
from mofuchart.export.ft_dsc import read_chart
from mofuchart.export.ph_reader import Song
from test_diva_f import decode_dsc, inspect_dsc


def ft_dsc():
    def target(kind, x=240000):
        return (6, kind, x, 135000, 45000, 250000, 200, 1)

    words = [
        0x14012316, 1, 0, 22, 0, 2, 3, 4, 58, 1000,
        1, 50123, *target(0), *target(5, x=160000), *target(12),
        1, 90000, *target(15), 19, 0, 1, 2, 3, 4,
        1, 100000, 25, *target(15),
        1, 115000, *target(11),
        1, 135050, 13, 0, 1, 7, 0, 1, 0, 1000, 27, 0, 1, 2, 3, 81, *([0] * 24), 84, 0,
        1, 200000, 65, 2, 18, 0, 1, 0, 20, 0, 1, 2, 3, 4, 65, 0,
        1, 300000, 32, 0,
    ]
    return struct.pack(f"<{len(words)}i", *words)


def test_ft_chart_geometry_commands_and_clock(tmp_path):
    report = read_chart(ft_dsc(), "extreme", 8.5)
    assert report.hit_ticks == (50123, 50123, 50123, 90000, 100000, 115000)
    assert report.end_ticks == 200000
    assert report.converted == {"EXPRESSION": 1, "MOUTH_ANIM": 1, "DATA_CAMERA": 1, "SET_MOTION": 1,
                                "EYE_ANIM": 1, "HAND_ANIM": 1, "EDIT_MOTION": 1, "EDIT_CAMERA": 1}
    assert report.dropped == {"opcode 84": 1}
    song = Song("Test", "", "", 120, tmp_path / "audio.ogg", 2, 0, (), (report.chart,))
    script = write_dsc(song, report.chart)
    hits = inspect_dsc(script)
    assert [(time, args[0]) for time, args in hits] == [
        (501, 0), (501, 1), (501, 12), (900, 12), (1000, 12), (1150, 12),
    ]
    assert hits[0][1][3:9] == (240000, 120000, 45000, 1, 250000, 200)

    clock, music, branch = 0, None, 0
    converted = []
    for op, args in decode_dsc(script):
        if op == 1:
            clock = args[0]
        if op == 25:
            music = clock
        if op == 65:
            branch = args[0]
        if op in (13, 7, 18, 19, 20, 22, 27, 81):
            converted.append((clock, op, args, branch))
    assert [(tick - music, op, args, branch) for tick, op, args, branch in converted] == [
        (event.tick, event.opcode, event.args, event.branch) for event in report.chart.pv_commands
    ]


def test_ft_preserves_compatible_commands_after_pv_end(tmp_path):
    data = ft_dsc()[:-4] + struct.pack("<7i", 1, 305000, 18, 0, 1, 0, 0)
    report = read_chart(data, "hard", 7)
    song = Song("Test", "", "", 120, tmp_path / "audio.ogg", 2, 0, (), (report.chart,))
    commands = decode_dsc(write_dsc(song, report.chart))
    assert commands[-4][0] == 32
    assert commands[-3][0] == 1
    assert commands[-2] == (18, (0, 1, 0))
    assert commands[-1] == (0, ())


def test_cli_converts_included_mod(tmp_path, monkeypatch, capsys):
    base = tmp_path / "pv_db.txt"
    base.write_text("pv_600.song_name=Base\n")
    mod = tmp_path / "mm-mod"
    rom = mod / "data/rom"
    (rom / "script").mkdir(parents=True)
    (rom / "sound/song").mkdir(parents=True)
    (mod / "config.toml").write_text('include = ["data"]\n')
    (rom / "mod_pv_db.txt").write_text(
        "pv_9500.song_name=Synthetic\n"
        "pv_9500.bpm=120\n"
        "pv_9500.performer.0.chara=LUK\n"
        "pv_9500.song_file_name=rom/sound/song/test.ogg\n"
        "pv_9500.difficulty.extreme.0.level=PV_LV_08_5\n"
        "pv_9500.difficulty.extreme.0.script_file_name=rom/script/test.dsc\n"
    )
    (rom / "script/test.dsc").write_bytes(ft_dsc())
    audio = rom / "sound/song/test.ogg"
    samples = np.sin(np.arange(2 * 44100, dtype=np.float32) * (440 * 2 * np.pi / 44100)) * 0.25
    sf.write(audio, samples, 44100, subtype="VORBIS")
    monkeypatch.setattr("mofuchart.export.diva_f_media.cached_stereo_vocals",
                        lambda path: np.zeros((len(samples), 2), dtype=np.float32))
    out = tmp_path / "output" / "test"
    assert main(["convert-megamix-to-f", "--mod-dir", str(mod), "--pv-id", "710", "--pv-db", str(base),
                 "--out", str(out), "--fill-difficulties", "none"]) == 0
    result = out / "PCSE00326/rom_patch/rom"
    db = (result / "pv_db.txt").read_text()
    assert "pv_710.performer.0.chara=LUK" in db
    assert "pv_710.difficulty.extreme.level=17" in db
    assert len(inspect_dsc((result / "script/pv710/pv_710_extreme.dsc").read_bytes())) == 6
    info = sf.info(result / "sound/song/pv_710.ogg")
    assert (info.channels, info.samplerate, info.subtype) == (4, 48000, "VORBIS")
    assert "Dropped: opcode 84=1" in capsys.readouterr().err
