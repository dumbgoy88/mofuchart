import json
import os
import struct
import subprocess
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from mofuchart.audio import ffmpeg
from mofuchart.cli import main
from mofuchart.export import diva_f, diva_f_media
from mofuchart.export.diva_f_dsc import write_dsc
from mofuchart.export.diva_f_profile import fill_charts, target_type
from mofuchart.export.diva_f_pv import write_pv_database
from mofuchart.export.ph_reader import Note, read_song
from test_megamix import ph_song

# DSC Studio db.js info_f, revision 517c05fcddb567f26304219b4482f9b618d33089.
REFERENCE_ARITIES = (
    0, 1, 4, 2, 2, 2, 11, 4, 2, 6, 2, 1, 6, 2, 1, 1,
    3, 2, 3, 5, 5, 4, 4, 5, 2, 0, 2, 4, 2, 2, 1, 21,
    0, 3, 2, 5, 1, 1, 7, 1, 1, 2, 1, 2, 1, 2, 3, 3,
    1, 2, 2, 3, 6, 6, 1, 1, 2, 3, 1, 2, 2, 4, 4, 1,
    2, 1, 2, 1, 1, 3, 3, 3, 2, 1, 9, 3, 2, 4, 2, 3,
    2, 24, 1, 2,
)


def decode_dsc(data, *, fragment=False):
    """Read every command and argument without using the production writer."""
    stream = BytesIO(data)
    header, = struct.unpack("<I", stream.read(4))
    assert header in (0x12020220, 0x10120116)
    commands = []
    while (word := stream.read(4)):
        opcode, = struct.unpack("<I", word)
        count = REFERENCE_ARITIES[opcode]
        args = struct.unpack(f"<{count}i", stream.read(count * 4))
        commands.append((opcode, args))
        if opcode == 0:
            assert not stream.read(1), "Trailing data after END"
            return commands
    assert fragment, "Missing END"
    return commands


def inspect_dsc(data):
    commands = decode_dsc(data)
    assert commands[-2:] == [(32, ()), (0, ())]
    time, music, movie, bar_flight = 0, None, None, None
    targets = []
    for op, args in commands:
        if op == 1:
            assert args[0] >= time
            time = args[0]
        elif op == 25:
            assert music is None
            music = time
        elif op == 67 and args == (1,):
            movie = time
        elif op == 28:
            bar_flight = 60_000 * (args[1] + 1) // args[0]
        elif op == 58:
            bar_flight = args[0]
        elif op == 6:
            targets.append((time + (args[9] or bar_flight) * 100, args))
    assert music == movie and music is not None
    return [(round((hit - music) / 100), args) for hit, args in targets]


def test_dsc_corpus():
    default = Path(__file__).resolve().parents[1] / "dumps/mmfe_ref/rom"
    rom = Path(os.environ.get("MOFUCHART_MMFE_ROM", default))
    scripts = sorted((rom / "script").rglob("*.dsc"))
    if not scripts:
        if "MOFUCHART_MMFE_ROM" in os.environ:
            pytest.fail(f"No MMFE scripts under {rom}")
        pytest.skip("local MMFE DSC corpus unavailable")
    for path in scripts:
        try:
            assert decode_dsc(path.read_bytes(), fragment=path.relative_to(rom).as_posix() == "script/pv270/movie.dsc")
        except (AssertionError, IndexError, struct.error) as exc:
            pytest.fail(f"Could not decode {path}: {exc}")


def test_pv_database_sorts_inserted_keys_and_preserves_repeated_keys():
    original = (b"\xef\xbb\xbf# base\npv_600.field.01.frame.10=ten\r\n"
                b"pv_600.field.01.frame.2=first\npv_900.field.length=1\n"
                b"pv_600.field.01.frame.2=last")
    assert write_pv_database(original, {695: {"field.length": "1", "field.01.stage": "STGNS209"}}) == (
        b"\xef\xbb\xbf# base\r\npv_600.field.01.frame.2=first\r\n"
        b"pv_600.field.01.frame.2=last\r\npv_600.field.01.frame.10=ten\r\n"
        b"pv_695.field.01.stage=STGNS209\r\npv_695.field.length=1\r\n"
        b"pv_900.field.length=1\r\n"
    )


def test_mapping_and_difficulty_policies(ph_song):
    assert [target_type(Note(0, i, 0, 0, 0)) for i in range(9)] == [0, 3, 2, 1, 12, 12, 12, 12, 12]
    assert target_type(Note(0, 3, 0, 0, 0, kind="DoubleNote")) == 5
    assert target_type(Note(0, 3, 0, 0, 0, kind="SustainNote", end_time=400)) == 9
    assert target_type(Note(0, 3, 0, 0, 0, hold=True)) == 1
    song = read_song(ph_song)
    extreme = song.charts[:1]
    copied, _ = fill_charts(extreme, "copy")
    assert [chart.name for chart in copied] == ["easy", "normal", "hard", "extreme"]
    assert all(chart.notes == extreme[0].notes for chart in copied)
    empty, _ = fill_charts(extreme, "empty")
    assert all(not inspect_dsc(write_dsc(song, chart)) for chart in empty[:3])
    assert fill_charts(extreme, "none")[0] == extreme
    assert fill_charts(song.charts[1:], "none")[0] == (replace(song.charts[1], name="extreme"),)


def test_cli_package_round_trip(ph_song, tmp_path, monkeypatch, capsys):
    ffmpeg(["-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25",
            "-t", "2", "-c:v", "libx264", str(ph_song / "test.mp4")])
    metadata = ph_song / "song.json"
    data = json.loads(metadata.read_text())
    data.update(video="test.mp4", video_offset=167, vocals=["Unknown", "Kagamine Rin"])
    metadata.write_text(json.dumps(data))

    t = np.arange(8 * 44100, dtype=np.float32) / 44100
    vocals = np.stack([0.1 * np.sin(2 * np.pi * 410 * t), 0.1 * np.sin(2 * np.pi * 550 * t)], axis=1)
    monkeypatch.setattr(diva_f_media, "cached_stereo_vocals", lambda _: vocals)
    base = tmp_path / "base/rom/pv_db.txt"
    base.parent.mkdir(parents=True)
    original = b"pv_600.song_name=Base\r\npv_600.sort_index=58\r\n"
    base.write_bytes(original)
    (base.parent / "script/pv601").mkdir(parents=True)
    out = tmp_path / "package"
    assert main(["export", str(ph_song), "--format", "diva-f", "--pv-db", str(base), "--out", str(out)]) == 0
    assert "EXPERIMENTAL Project DIVA f (PS Vita) (PV ID 602)" in capsys.readouterr().out
    rom = out / "PCSE00326/rom_patch/rom"
    assert base.read_bytes() == original
    db = (rom / "pv_db.txt").read_bytes()
    assert b"pv_602.performer.0.chara=RIN" in db
    assert db.startswith(original) and b"pv_602.sort_index=59\r\n" in db
    assert b"pv_602.difficulty.extreme.script_format=0x10120116\r\n" in db
    assert b"pv_602.difficulty.extreme.level=17\r\n" in db
    assert b"pv_602.movie_file_name=rom/movie/pv_602.avc\r\n" in db
    assert b"\n" not in db.replace(b"\r\n", b"")
    script = rom / "script/pv602/pv_602_extreme.dsc"
    assert script.read_bytes()[:4] == bytes.fromhex("20020212")
    assert (script.parent / "pv_602_easy.dsc").read_bytes() == script.read_bytes()
    notes = read_song(ph_song).charts[0].notes
    targets = inspect_dsc(script.read_bytes())
    hits = [(hit, args) for hit, args in targets if args[2] == -1]
    # Chords fold to one target, and the star 50 ms after another star is dropped.
    assert sorted(time for time, _ in hits) == sorted({note.time for note in notes} - {2450})
    assert [args[0] for _, args in hits] == [0, 9, 4, 5, 12, 12, 12, 12, 6, 1]
    assert hits[0][1][3:9] == (86312, 70000, 45000, 1, 250000, 400)
    assert hits[1][1][1:3] == (40000, -1)
    assert [(hit, args[0:3]) for hit, args in targets if args[2] == 1] == [(1100, (9, -1, 1))]
    audio = rom / "sound/song/pv_602.ogg"
    info = sf.info(audio)
    assert (info.format, info.subtype, info.samplerate, info.channels) == ("OGG", "VORBIS", 48000, 4)
    quad, _ = sf.read(audio)
    assert len(quad) == 8 * 48000
    assert np.allclose(quad[:, 2:].std(axis=0), 0.1 / np.sqrt(2), atol=0.01)
    assert abs(np.corrcoef(quad[:, 2], quad[:, 3])[0, 1]) < 0.1
    assert np.corrcoef(*(quad[:, :2] + quad[:, 2:]).T)[0, 1] > 0.99
    video = rom / "movie/pv_602.avc"
    with video.open("rb") as stream:
        stream.seek(-5, 2)
        assert stream.read() == bytes.fromhex("000000010a")
    probe = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video),
    ])
    movie = json.loads(probe)
    stream, = movie["streams"]
    assert movie["format"]["format_name"] == "h264"
    assert (stream["profile"], stream["level"], stream["width"], stream["height"]) == ("Main", 30, 640, 352)
    frames = np.frombuffer(ffmpeg([
        "-loglevel", "error", "-i", str(video), "-frames:v", "7", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
    ]).stdout, dtype=np.uint8).reshape(-1, 352, 640)
    assert not frames[0].any()
    assert frames[-1, :, 90:550].max() > 100
    assert not frames[-1, :, :80].any()


def test_stereo_voice_cache(ph_song, tmp_path, monkeypatch):
    import mofuchart.analysis as analysis

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    voice = np.full((100, 2), 0.25, dtype=np.float32)
    calls = []

    def separate(path):
        calls.append(path)
        return voice

    monkeypatch.setattr(analysis, "stereo_vocals", separate)
    audio = ph_song / "audio.ogg"
    assert np.array_equal(analysis.cached_stereo_vocals(audio), voice)
    copy = ph_song / "same-content.ogg"
    copy.write_bytes(audio.read_bytes())
    assert np.array_equal(analysis.cached_stereo_vocals(copy), voice)
    assert calls == [audio]
    assert len(analysis.cache_entries()) == 1


def unlock_fixture():
    from mofuchart.export.diva_f_unlock import UnlockTable

    entry = struct.pack("<18i", 600, 0, -100, -1, -1, -1, -1, 4, 6, 0, -1, -1, -1, -1, -1, 4, 6, 0)
    sections = ((bytes(48),), (entry,), (bytes(48),), (), (bytes(56),)) + ((),) * 11
    return UnlockTable(sections, tuple(bool(rows) for rows in sections))


def test_unlock_offsets_and_local_reference():
    from mofuchart.export.diva_f_unlock import UNLOCK_PATH, UnlockTable

    base = unlock_fixture()
    original = base.serialize()
    new = base.clone_unconditional(700).serialize()
    assert UnlockTable.read(original) == base
    assert len(new) == len(original) + 72
    assert struct.unpack_from("<10I", new) == (1, 128, 2, 176, 1, 320, 0, 0, 1, 368)
    table = UnlockTable.read(new)
    assert table.pv_records[700][4:] == base.pv_records[600][4:]
    assert table.sections[2:] == base.sections[2:]
    reference = Path("dumps/mmfe_ref/rom") / UNLOCK_PATH
    if reference.is_file():
        data = reference.read_bytes()
        assert UnlockTable.read(data).serialize() == data


def test_repatch_unlock_and_install(ph_song, tmp_path, monkeypatch, capsys):
    from mofuchart.export.diva_f_unlock import UNLOCK_PATH, UnlockTable

    monkeypatch.setattr("mofuchart.export.diva_f.write_audio", lambda song, path: path.write_bytes(b"audio"))
    monkeypatch.setattr("mofuchart.export.diva_f.write_video", lambda song, path: path.write_bytes(b"video"))
    app = tmp_path / "PCSE00326"
    base = app / "rom/pv_db.txt"
    base.parent.mkdir(parents=True)
    original = b"pv_600.song_name=Base\r\n"
    base.write_bytes(original)
    unlock = base.parent / UNLOCK_PATH
    unlock.parent.mkdir()
    unlock.write_bytes(unlock_fixture().serialize())
    out = tmp_path / "package"
    assert main(["export", str(ph_song), "--format", "diva-f", "--pv-db", str(base), "--out", str(out),
                 "--layout", "repatch", "--title-id", "PCSB00450", "--unlock-record"]) == 0
    rom = out / "PCSB00450/rom"
    assert set(UnlockTable.read((rom / UNLOCK_PATH).read_bytes()).pv_records) == {600, 601}
    assert b"pv_601.performer.0.chara=LEN" in (rom / "pv_db.txt").read_bytes()
    target = app / "rom_patch/rom"
    target.mkdir(parents=True)
    unrelated = target / "other.bin"
    unrelated.write_bytes(b"preserve")
    args = ["install", str(out), "--format", "diva-f", "--app-dir", str(app)]
    assert main(args) == 1
    assert main([*args, "--yes"]) == 0
    assert main([*args, "--yes"]) == 1
    assert (target / UNLOCK_PATH).read_bytes() == (rom / UNLOCK_PATH).read_bytes()
    assert base.read_bytes() == original
    edited = target / "movie/pv_601.avc"
    edited.write_bytes(b"edited")
    assert main(["uninstall", app.name, "--format", "diva-f", "--app-dir", str(app), "--yes"]) == 0
    assert "Preserved modified file: movie/pv_601.avc" in capsys.readouterr().out
    assert edited.read_bytes() == b"edited"
    assert unrelated.read_bytes() == b"preserve"
    assert not (target / UNLOCK_PATH).exists()


def test_vita_song_list_prefers_romanized_title(ph_song):
    info = json.loads((ph_song / "song.json").read_text(encoding="utf-8"))
    info |= {"title": "Become Empty", "romanized_title": "Kuu ni Naru", "original_title": "くうになる"}
    (ph_song / "song.json").write_text(json.dumps(info), encoding="utf-8")
    song = read_song(ph_song)
    assert song.romanized_title == "Kuu ni Naru"
    entry = diva_f._entry(song, song.charts[:1], 700, 0, None)
    assert (entry["song_name"], entry["song_name_reading"]) == ("Kuu ni Naru", "kuu ni naru")
    plain = diva_f._entry(replace(song, romanized_title=""), song.charts[:1], 700, 0, None)
    assert plain["song_name"] == "Become Empty"
