"""Offscreen checks using a synthetic local track and exported chart."""

import hashlib
import os
from time import monotonic, sleep

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import mofuchart.analysis as analysis
from mofuchart.gui import backend
from mofuchart.gui.window import MainWindow
from test_pipeline import write_clicks


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(analysis, "available", lambda: False)
    settings = QSettings(str(tmp_path / "gui.ini"), QSettings.Format.IniFormat)
    settings.setValue("heartbeat", str(tmp_path / "heartbeat"))
    settings.setValue("output", str(tmp_path / "output"))
    widget = MainWindow(settings)
    widget.show()
    app.processEvents()
    yield widget
    if widget.job:
        widget.job.requestInterruption()
        widget.job.wait(30000)
        app.processEvents()
    widget.close()


def wait_for(predicate, timeout=30):
    deadline = monotonic() + timeout
    while not predicate() and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.01)
    assert predicate()


def test_constructs_and_switches_theme(window):
    assert window.tabs.count() == 6
    assert not window.generate_button.isEnabled()
    window.theme.click()
    assert window.theme.text() == "Light mode"
    assert window.settings.value("dark", type=bool)


def test_gui_generate_render_and_edit_round_trip(window, tmp_path):
    path = tmp_path / "合成メロディー.wav"
    write_clicks(path, np.arange(.12, 16, .5), 16, melody=True, silence=(6, 8))
    window.load_audio(path)
    assert window.job is not None
    wait_for(lambda: window.job is None)
    assert window.media is not None, window.status.text()
    assert len(window.media.timeline.peaks) > 100
    assert window.media.timeline.sections
    window.fields["creator"].setText("作る人")
    window.fields["vocals"].setText("歌手")
    window.override_bpm.setChecked(True)
    window.bpm.setValue(120)
    window.override_offset.setChecked(True)
    window.offset.setValue(120)
    for name, option in window.difficulties.items():
        option.setChecked(name in ("easy", "hard"))
    window.generate_button.click()
    wait_for(lambda: window.job is None)
    assert window.document is not None, window.status.text()
    document = window.document
    assert document.song["title"] == path.stem
    assert document.song["creator"] == "作る人"
    assert document.song["vocals"] == ["歌手"]
    assert window.history[0]["options"]["bpm"] == 120
    assert backend.check_export(document.folder).valid

    preview = window.preview
    note = document.charts["easy"].notes[0]
    preview.seek(note.time)
    image = QImage(preview.field.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    preview.field.render(painter)
    painter.end()
    assert not image.isNull()
    assert image.pixelColor(image.width() // 2, image.height() // 2).alpha() == 255

    original = document.charts["easy"].path.read_bytes()
    point = preview.field.mapFromScene(note.x, note.y)
    moved = preview.field.mapFromScene(note.x + 28, note.y + 22)
    QTest.mousePress(preview.field.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert preview.field.selected is note
    QTest.mouseMove(preview.field.viewport(), moved)
    QTest.mouseRelease(preview.field.viewport(), Qt.MouseButton.LeftButton, pos=moved)
    assert preview.save_button.isEnabled()
    new_x, new_y = note.x, note.y
    preview.save_button.click()
    reopened = backend.Export(document.folder)
    saved = reopened.charts["easy"].notes[0]
    assert (saved.x, saved.y) == (new_x, new_y)
    assert saved.raw["position"] == note.raw["position"]
    assert (reopened.folder / "easy.json.bak").read_bytes() == original
    assert (reopened.folder / "song.json.bak").is_file()
    assert reopened.song["charts"]["easy"]["hash"] == hashlib.sha1(reopened.charts["easy"].path.read_bytes()).hexdigest()
    assert not preview.save_button.isEnabled()
    window.history_list.setCurrentRow(0)
    window.reopen_history()
    wait_for(lambda: window.job is None)
    assert window.document.folder == reopened.folder
    assert window.audio_path == path
    assert window.fields["creator"].text() == "作る人"
