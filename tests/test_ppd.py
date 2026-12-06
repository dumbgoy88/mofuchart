import configparser
import math
import struct
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
import soundfile as sf

from mofuchart.cli import main
from test_megamix import ph_song


def _read(stream, fmt):
    return struct.unpack(fmt, stream.read(struct.calcsize(fmt)))


def _unpack(data):
    stream = BytesIO(data)
    assert stream.read(9) == b"PPDPACKV1"
    sizes = []
    while (size := _read(stream, "<B")[0]):
        sizes.append(size)
    index = [(stream.read(size).decode(), _read(stream, "<I")[0]) for size in sizes]
    files = {label: stream.read(size) for label, size in index}
    assert len(files) == len(index)
    assert [len(files[label]) for label, _ in index] == [size for _, size in index]
    assert stream.tell() == len(data)
    return files


def _marks(data):
    marks = []
    parameters = {}
    records = BytesIO(data)
    assert records.read(3) == b"PPD"
    while records.tell() < len(data):
        time, = _read(records, "<f")
        if math.isnan(time):
            count, = _read(records, "<i")
            for _ in range(count):
                mark_id, size = _read(records, "<Ii")
                xml = ElementTree.fromstring(records.read(size))
                parameters[mark_id] = {item.attrib["Key"]: item.attrib["Value"] for item in xml}
            break
        x, y, angle = _read(records, "<fff")
        encoded, = _read(records, "<B")
        has_id = encoded >= 40
        kind = encoded - 40 if has_id else encoded
        extended = kind >= 20
        button = kind - 20 if extended else kind
        end = _read(records, "<f")[0] if extended else None
        mark_id = _read(records, "<I")[0] if has_id else None
        marks.append((time, x, y, angle, button, end, mark_id))
    assert records.tell() == len(data)
    return marks, parameters


def _events(data):
    stream = BytesIO(data)
    payloads = ("<BB", "<f", "<fB", "<BB", "<B", "<B", "<BB", "<B", "<10B", "<f")
    events = []
    while stream.tell() < len(data):
        time, event = _read(stream, "<fB")
        events.append((time, event, _read(stream, payloads[event])))
    return events


def test_ppd_ph_round_trip(ph_song, tmp_path, capsys):
    output = tmp_path / "ppd"
    assert main(["export", str(ph_song), "--format", "ppd", "--out", str(output)]) == 0
    assert "EXPERIMENTAL PPD" in capsys.readouterr().out
    normal = output / "無重力で（ね！）"
    extra = output / "無重力で（ね！） - Extra Extreme"
    assert {p.name for p in normal.iterdir()} == {"data.ini", "Extreme.ppd", "movie.ogg"}
    assert sf.info(normal / "movie.ogg").duration == pytest.approx(8, abs=0.001)
    assert (extra / "movie.ogg").read_bytes() == (normal / "movie.ogg").read_bytes()
    ini = configparser.ConfigParser()
    ini.read(normal / "data.ini", encoding="utf-8")
    assert ini["formattype"]["isini"] == "1"
    assert ini["setting"]["difficulty extreme"] == "☆8.7"
    assert ini["setting"]["authorname"] == "譜面製作者"
    main_guid = ini["setting"]["guid"]
    ini.read(extra / "data.ini", encoding="utf-8")
    assert ini["setting"]["guid"] != main_guid

    pack = _unpack((normal / "Extreme.ppd").read_bytes())
    assert set(pack) == {"ppd", "evd"}
    marks, params = _marks(pack["ppd"])
    assert not params
    assert [mark[0] for mark in marks] == pytest.approx([
        .2, .7, 1.95, 1.95, 2, 2, 2.4, 3, 3.21, 3.45, 3.45, 4,
    ])
    assert [mark[4] for mark in marks] == [3, 2, 3, 2, 6, 2, 9, 9, 8, 1, 0, 2]
    assert marks[0][1:4] == pytest.approx((345.25 / 2.4, 280 / 2.4, math.pi / 4))
    assert marks[0][5] == pytest.approx(.21)
    assert marks[1][5] == pytest.approx(1.1)
    assert marks[6][5] == pytest.approx(2.5)
    assert marks[7][5] == pytest.approx(3.01)
    events = _events(pack["evd"])
    assert events[0] == (0, 1, (120,))
    assert (2, 1, (100,)) in events
    modes = [(time, values[0]) for time, event, values in events if event == 7]
    assert [time for time, _ in modes] == pytest.approx([.2, .7, 2.4, 3.45])
    assert [mode for _, mode in modes] == [1, 0, 2, 0]
    assert main(["export", str(ph_song), "--format", "ppd", "--out", str(output)]) == 1


def test_public_melodiniq_score():
    source = Path.home() / ".cache/mofuchart-research/mofuchart_ppd_sample.zip"
    if not source.is_file():
        pytest.skip("local copy of public PPD reference score unavailable")
    with ZipFile(source) as archive:
        files = _unpack(archive.read("Melodiniq/Extreme.ppd"))
    assert sum(label.startswith("Scripts") for label in files) == 13
    assert len(files["ppd"]) == 296046
    assert len(files["evd"]) == 1110
    marks, parameters = _marks(files["ppd"])
    assert len(marks) == len(parameters) == 1302
    assert sum(mark[5] is not None for mark in marks) == 286
    assert marks[0][:5] == pytest.approx((7.74913, 400, 140, 0, 3))
    assert set(parameters[marks[0][6]]) == {"Amplitude", "Distance", "FlyingTime", "Frequency"}
    assert _events(files["evd"])[0] == (0, 7, (2,))
