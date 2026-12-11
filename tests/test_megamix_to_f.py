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
        (501, 12), (900, 12), (1000, 12), (1150, 12),  # f draws no chords; a star wins
    ]
    assert hits[0][1][3:9] == (240000, 135000, 45000, 1, 250000, 200)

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
                 "--out", str(out), "--fill-difficulties", "none", "--song-name", "Kataomoi Samba"]) == 0
    result = out / "PCSE00326/rom_patch/rom"
    db = (result / "pv_db.txt").read_text()
    assert "pv_710.performer.0.chara=LUK" in db
    assert "pv_710.song_name=Kataomoi Samba" in db
    assert "pv_710.difficulty.extreme.level=17" in db
    assert len(inspect_dsc((result / "script/pv710/pv_710_extreme.dsc").read_bytes())) == 4
    info = sf.info(result / "sound/song/pv_710.ogg")
    assert (info.channels, info.samplerate, info.subtype) == (4, 48000, "VORBIS")
    assert "Dropped: opcode 84=1" in capsys.readouterr().err


def _stock_rom(rom):
    """Build the classic table headers and string offsets used by the Vita reader."""
    def binary(table, names):
        payload = bytearray(table)
        for offset, text in names.items():
            struct.pack_into("<I", payload, offset, len(payload))
            payload.extend(text.encode("ascii") + b"\0")
        return bytes(payload)

    def save(name, data=b""):
        path = rom / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    motion_db = binary(
        struct.pack("<14I", 1, 16, 0, 2, 0, 48, 1, 0, 0, 52, 1, 0, 0, 0),
        {16: "CMN", 32: "EDT", 48: "CMN_MRA00_13_01", 52: "CMN_EDT_PSP01_50_42"},
    )
    save("rob/mot_db.farc",
         struct.pack(">4sII11sII", b"FArc", 23, 16, b"mot_db.bin\0", 32, len(motion_db)) + b"\0" + motion_db)
    save("rob/mot_CMN.farc")
    save("rob/mot_EDT.farc")
    save("objset/obj_db.bin", binary(struct.pack("<23I", 2, 2, 20, 0, 0, 0, 1, *([0] * 7),
                                                  0, 2, *([0] * 7)),
                                     {36: "stgns286.farc", 72: "stgns224.farc"}))
    save("objset/stgns/stgns286.farc")
    save("objset/stgns/stgns224.farc")
    stages = bytearray(8 + 216)
    struct.pack_into("<2I", stages, 0, 2, 8)
    struct.pack_into("<I", stages, 16, 1)
    struct.pack_into("<I", stages, 124, 2)
    save("stage_data.bin", binary(stages, {8: "STGNS286", 116: "STGNS224"}))
    save("2d/spr_db.bin", binary(struct.pack("<6I", 1, 8, 0, 0, 0, 0),
                                 {12: "SPR_EDIT_PVBACK101", 16: "spr_edit_pvback101.bin"}))
    save("2d/spr_edit_pvback101.farc")


def test_cli_converts_stock_edit_pv(tmp_path, monkeypatch, capsys):
    from mofuchart.export.diva_f_merge import pv_entries

    base = tmp_path / "base/pv_db.txt"
    base.parent.mkdir()
    base.write_text("pv_600.song_name=Base\n")
    base_fields = b"# Base fields\r\npv_600.field.01.stage=STGNS286\r\n"
    (base.parent / "pv_field.txt").write_bytes(base_fields)
    _stock_rom(base.parent)

    mod = tmp_path / "mod"
    rom = mod / "rom"
    rom.mkdir(parents=True)
    fields = {
        "song_name": "Synthetic Edit",
        "edit": "3",
        "performer.num": "1",
        "performer.0.chara": "MIK",
        "song_file_name": "rom/audio.ogg",
        "field.01.stage": "STGNS002",
        "field.02.spr_set_back": "SPR_EDIT_PVBACK156",
        "motion.01": "CMN_MCA00_50_42",
        "motion.02": "CMN_MCA00_50_53",
        "lyric.001": "Synthetic lyric",
        "difficulty.extreme.0.script_file_name": "rom/script.dsc",
        "difficulty.normal.0.script_file_name": "rom/script.dsc",
        "difficulty.normal.0.motion.01": "CMN_MRA00_13_01",
        "difficulty.normal.0.field.01.spr_set_back": "SPR_EDIT_PVBACK101",
        "difficulty.normal.0.field.02.stage": "STGNS224",
    }
    (rom / "mod_pv_db.txt").write_text("".join(f"pv_1000.{key}={value}\n" for key, value in fields.items()))
    words = (
        0x14012316, 1, 0, 25, 58, 1000, 14, 1, 4, 0, 1, 8, 0, 1, 7, 0, 1, -1, 0,
        31, *([0] * 21), 24, 1, -1, 24, 2, -1, 84, 2, 26, 31, 1,
        6, 0, 240000, 135000, 45000, 250000, 200, 1, 1, 170000, 14, 2, 26, 31, 3, 32, 0,
    )
    (rom / "script.dsc").write_bytes(struct.pack(f"<{len(words)}i", *words))
    audio = np.sin(np.arange(2 * 44100, dtype=np.float32) * (440 * 2 * np.pi / 44100)) * 0.25
    sf.write(rom / "audio.ogg", audio, 44100, subtype="VORBIS")
    monkeypatch.setattr("mofuchart.export.diva_f_media.cached_stereo_vocals",
                        lambda path: np.zeros((len(audio), 2), dtype=np.float32))

    out = tmp_path / "port"
    assert main(["convert-megamix-to-f", "--mod-dir", str(mod), "--pv-db", str(base), "--out", str(out)]) == 0
    result = out / "PCSE00326/rom_patch/rom"
    entry = pv_entries((result / "pv_db.txt").read_bytes())[601]
    assert "movie_file_name" not in entry and not (result / "movie").exists()
    assert entry["lyric.001"] == "Synthetic lyric"
    field_data = (result / "pv_field.txt").read_bytes()
    assert field_data.startswith(base_fields)
    field = pv_entries(field_data)[601]

    scripts = {}
    for slot, scene, motion in (
        ("normal", ("spr_set_back", "SPR_EDIT_PVBACK101"), "CMN_MRA00_13_01"),
        ("extreme", ("stage", "STGNS286"), "CMN_EDT_PSP01_50_42"),
        ("easy", ("stage", "STGNS286"), "CMN_EDT_PSP01_50_42"),
        ("hard", ("stage", "STGNS286"), "CMN_EDT_PSP01_50_42"),
    ):
        script = (result / f"script/pv601/pv_601_{slot}.dsc").read_bytes()
        scripts[slot] = script
        commands = decode_dsc(script)
        field_switches = [args[0] for op, args in commands if op == 14]
        assert len(field_switches) == 2
        assert field[f"field.{field_switches[0]:02}.{scene[0]}"] == scene[1]
        assert field[f"field.{field_switches[1]:02}.stage"] == "STGNS224"
        indices = [args[1] for op, args in commands if op in (7, 8)]
        assert len(indices) == 2 and all(entry[f"motion.{index:02}"] == motion for index in indices)
        assert [args for op, args in commands if op == 4] == [(0, 1)]
        assert [args for op, args in commands if op == 24] == [(1, -1)]
        assert [args for op, args in commands if op == 26] == [(31, 1), (31, 3)]
        assert [args for op, args in commands if op == 31] == [(0, 0, -5000, 0, 0, -5000, *([0] * 5), -5000, 0, 0, -5000, *([0] * 6))]
        assert not any(op in (67, 68, 84) for op, _ in commands)
    assert scripts["easy"] == scripts["extreme"] == scripts["hard"]
    warnings = capsys.readouterr().err
    assert "Stage STGNS002 → STGNS286" in warnings
    assert "Motion CMN_MCA00_50_42 → CMN_EDT_PSP01_50_42" in warnings
    assert "Motion CMN_MCA00_50_53 → CMN_EDT_PSP01_50_42" in warnings
    assert "Sprite set SPR_EDIT_PVBACK156 → stage STGNS224" in warnings
    assert "Dropped: LYRIC=1, TARGET_FLAG=1" in warnings


def test_stage_budget_keeps_most_shown_stages():
    from mofuchart.export.megamix_pv import budget_stages

    scenes = [{"stage": "A"}, {"stage": "B"}, {"spr_set_back": "SPR"}, {"stage": "C"}]
    usage = {"A": 100, "B": 500, "C": 300}
    sizes = {"A": 10, "B": 15, "C": 9}
    result, warnings = budget_stages(scenes, usage, sizes, budget=25)
    # B (most shown) and C fit in 25; A is moved onto B, the sprite field gets B as its stage.
    assert [scene["stage"] for scene in result] == ["B", "B", "B", "C"]
    assert result[2]["spr_set_back"] == "SPR"
    assert "Stage A → B (stage memory budget)" in warnings
    assert any(warning.startswith("Kept stages B, C") for warning in warnings)


def test_stage_budget_always_keeps_one_stage_and_leaves_fitting_banks_alone():
    from mofuchart.export.megamix_pv import budget_stages

    scenes = [{"stage": "A"}, {"stage": "B"}]
    result, warnings = budget_stages(scenes, {"A": 1, "B": 1}, {"A": 50, "B": 50}, budget=10)
    assert [scene["stage"] for scene in result] == ["A", "A"]
    same, none = budget_stages(scenes, {}, {"A": 1, "B": 1}, budget=10)
    assert same == scenes and none == []


def test_stage_screen_time_follows_field_switches():
    from types import SimpleNamespace as NS

    from mofuchart.export.megamix_pv import stage_screen_time

    events = (NS(tick=0, opcode=14, args=(1,)), NS(tick=100, opcode=14, args=(2,)),
              NS(tick=400, opcode=14, args=(1,)), NS(tick=450, opcode=32, args=()))
    report = NS(chart=NS(pv_commands=events))
    assert stage_screen_time([report], [{"stage": "A"}, {"stage": "B"}]) == {"A": 150, "B": 300}


def test_f_chords_fold_into_targets_f_can_draw(tmp_path):
    def target(kind, x, at=100000):
        return (1, at, 6, kind, x, 135000, 0, 250000, 200, 1)

    words = [0x14012316, 1, 0, 58, 1000, 25,
             *target(0, 100000), *target(3, 300000),           # triangle + square
             *target(1, 100000, 150000), *target(2, 300000, 150000), *target(0, 200000, 150000)]
    words += [1, 300000, 32, 0]
    report = read_chart(struct.pack(f"<{len(words)}i", *words), "extreme", 5)
    song = Song("Test", "", "", 120, tmp_path / "audio.ogg", 3, 0, (), (report.chart,))
    hits = inspect_dsc(write_dsc(song, report.chart))
    assert [args[0] for _, args in hits] == [4, 5]
    assert [args[3] for _, args in hits] == [100000, 100000]


def test_f_star_runs_keep_stock_spacing(tmp_path):
    words = [0x14012316, 1, 0, 58, 1000, 25]
    for i in range(6):  # stars every 40 ms
        words += [1, 100000 + 4000 * i, 6, 12, 100000 + 10000 * i, 135000, 0, 250000, 200, 1]
    words += [1, 300000, 32, 0]
    report = read_chart(struct.pack(f"<{len(words)}i", *words), "extreme", 5)
    song = Song("Test", "", "", 120, tmp_path / "audio.ogg", 3, 0, (), (report.chart,))
    hits = inspect_dsc(write_dsc(song, report.chart))
    # Every fourth star stays, so the run keeps an even 160 ms rhythm.
    assert [args[3] for _, args in hits] == [100000, 140000]
    assert hits[1][0] - hits[0][0] == 160


def test_f_star_inside_a_button_stream_becomes_that_button(tmp_path):
    words = [0x14012316, 1, 0, 58, 1000, 25]
    for i, kind in enumerate((2, 2, 2, 12, 3, 3)):  # x x x * [] [] with the star 167 ms after x
        words += [1, 100000 + (16700 * i if i < 4 else 16700 * 3 + 25000 * (i - 3)), 6, kind,
                  100000 + 10000 * i, 135000, 0, 250000, 200, 1]
    words += [1, 400000, 32, 0]
    report = read_chart(struct.pack(f"<{len(words)}i", *words), "extreme", 5)
    song = Song("Test", "", "", 120, tmp_path / "audio.ogg", 5, 0, (), (report.chart,))
    assert [args[0] for _, args in inspect_dsc(write_dsc(song, report.chart))] == [2, 2, 2, 2, 3, 3]
