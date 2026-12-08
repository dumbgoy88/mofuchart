import json

import numpy as np
import pytest
import soundfile as sf

from mofuchart.export import megamix, ppd
from mofuchart.export.ph_reader import read_song
from test_megamix import ph_song

DEFAULT_ID = "AAAAAAAAAAA"
VARIANT_ID = "BBBBBBBBBBB"


def cached_song(ph_song, cache, offset):
    meta = ph_song / "song.json"
    data = json.loads(meta.read_text())
    data.pop("audio")
    data.pop("timing_changes")
    data["youtube_url"] = f"https://www.youtube.com/watch?v={DEFAULT_ID}"
    data["song_variants"] = [{
        "variant_url": f"https://youtu.be/{VARIANT_ID}", "variant_offset": offset, "video_offset": 20,
    }]
    meta.write_text(json.dumps(data))
    chart = ph_song / "edited.json"
    legacy = json.loads(chart.read_text())
    del legacy["format_version"]
    legacy["editor_settings"] = {"beats_per_bar": 3, "offset": -0.24}
    chart.write_text(json.dumps(legacy))
    cache.mkdir(parents=True)
    (cache / f"{VARIANT_ID}.ogg").write_bytes((ph_song / "audio.ogg").read_bytes())
    (cache / f"{VARIANT_ID}.mkv").touch()
    (cache / "yt_cache.json").write_text(json.dumps({"cache": {VARIANT_ID: {"video_ext": "mkv"}}}))


def test_cache_priority_and_legacy_chart(ph_song, tmp_path):
    cache = tmp_path / "cache"
    cached_song(ph_song, cache, 166)
    song = read_song(ph_song, youtube_cache=cache)
    assert (song.audio.name, song.video.name) == (f"{VARIANT_ID}.ogg", f"{VARIANT_ID}.mkv")
    assert (song.audio_offset_ms, song.video_offset_ms) == (166, 186)
    assert song.duration == pytest.approx(8.166)
    assert song.charts[0].notes[0].time == 200
    assert [(t.time, t.bpm, t.numerator) for t in song.tempos] == [(-240, 120, 3)]
    (cache / f"{DEFAULT_ID}.ogg").write_bytes(song.audio.read_bytes())
    (cache / f"{DEFAULT_ID}.webm").touch()
    song = read_song(ph_song, youtube_cache=cache)
    assert (song.audio.name, song.video.name) == (f"{DEFAULT_ID}.ogg", f"{DEFAULT_ID}.webm")
    assert (song.audio_offset_ms, song.video_offset_ms, song.duration) == (0, 0, 8)


@pytest.mark.parametrize(("offset", "exporter"), [(166, ppd), (-166, megamix)])
def test_export_bakes_variant_offset(ph_song, tmp_path, monkeypatch, offset, exporter):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    cache = tmp_path / "Project Heartbeat/youtube_dl/cache"
    cached_song(ph_song, cache, offset)
    result = exporter.export_song(ph_song, tmp_path / "export")
    audio = next(result.path.rglob("*.ogg"))
    assert sf.info(audio).duration == pytest.approx(8 + offset / 1000, abs=0.001)
    if offset > 0:
        waveform, rate = sf.read(audio)
        assert np.max(np.abs(waveform[:round(rate * 0.13)])) < 0.001
        assert np.max(np.abs(waveform[round(rate * 0.18):round(rate * 0.20)])) > 0.1
