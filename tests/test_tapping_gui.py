"""Tap tab logic, offscreen, without playing audio."""

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from mofuchart.gui import tapping
from mofuchart.taps import TapGuide


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def page(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    song = tmp_path / "song.wav"
    song.write_bytes(b"RIFF fake audio for hashing")
    widget = tapping.TapPage(QSettings(str(tmp_path / "gui.ini"), QSettings.Format.IniFormat))
    widget.set_song(song)
    widget.duration = 60.
    yield widget
    widget.shutdown()


def test_automatic_mode_is_remembered(page):
    page.use_buttons.setCurrentIndex(1)
    assert page.lane.automatic and page.settings.value("tap_use_buttons") in (False, "false")


def test_clock_ignores_report_jitter():
    clock = tapping.PlaybackClock()
    for i, jitter in enumerate((0, 12, -3, 25, 1, 0, -8)):
        clock.report(1000 + 20 * i + jitter, now=100 + .02 * i)
    assert clock.media_time(101.) == pytest.approx(2., abs=.004)


def test_a_take_records_corrected_taps_and_saves_per_song(page, monkeypatch):
    page.latency = .05
    page.mode, page.rate, page.take_start = "take", .5, 10.
    page.clock.report(20_000, now=0.)  # media 20 s = song 10 s at half speed
    page.press(2, True, .40)
    page.press(2, False, .50)
    page.press(None, True, 1.00)
    page.press(3, True, 1.01)
    page.clock.offsets.clear()
    page.clock.report(22_000, now=2.)
    monkeypatch.setattr(tapping.time, "perf_counter", lambda: 2.)
    page.stop()
    assert [(round(tap.time, 3), tap.buttons) for tap in page.guide.taps] == [(10.175, (2,)), (10.477, (3,))]
    assert page.guide.covered == [(10., 10.975)]
    saved = TapGuide.load(tapping.guide_file(page.audio_path, page.digest))
    assert saved == page.guide and page.guide_path() is not None
    page.undo()
    assert not page.guide.taps


def test_calibration_sets_latency(page, monkeypatch):
    page.mode, page.clicks = "calibrate", [1., 1.6, 2.2, 2.8, 3.4]
    page.clock.report(0, now=0.)
    for click in page.clicks:
        page.press(0, True, click + .08)
        page.press(0, False, click + .15)
    monkeypatch.setattr(tapping.time, "perf_counter", lambda: 4.)
    page.stop()
    assert page.latency == pytest.approx(.08)


def test_lane_paints_offscreen(page):
    page.guide.record(0., 5., [])
    page.lane.resize(600, 200)
    page.lane.set_state(60., 2., page.guide, [], np.arange(0, 60, .5))
    page.lane.grab()
