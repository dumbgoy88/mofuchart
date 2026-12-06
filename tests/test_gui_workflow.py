"""The studio end to end on a synthetic song, plus chart editing and judging."""

import hashlib
import json
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QImage, QPainter, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QMessageBox, QTabWidget

import mofuchart.analysis as analysis
import mofuchart.export.megamix as megamix
from mofuchart.gui import backend
from mofuchart.gui.chart import Chart
from mofuchart.gui.playtest import Judge, rate
from mofuchart.gui.window import MainWindow
from mofuchart.validate import Validation, inspect_chart
from test_gui import app, wait_for, window  # noqa: F401  (shared fixtures)
from test_pipeline import write_clicks


def finish(window, timeout=240):
    """Let the worker-thread job complete and deliver its signals."""
    wait_for(lambda: window.job is None, timeout)


def render(widget):
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    widget.render(painter)
    painter.end()
    return image


def slots(chart, start=0, end=10**9):
    return sorted((note.time, note.button, note.x, note.y) for note in chart.notes if start <= note.time < end)


def write_chart(path, layers):
    path.write_text(json.dumps({
        "format_version": 2,
        "layers": [{"name": name, "timing_points": points} for name, points in layers.items()],
    }))
    return Chart(path)


def point(time, button, x=500, y=500, **extra):
    return {"type": "Note", "time": time, "note_type": button, "position": f"Vector2({x}, {y})",
            "entry_angle": 270.0, **extra}


@pytest.fixture
def gestures(tmp_path):
    """A tap, an arcade hold, and a slide chain."""
    return write_chart(tmp_path / "chart.json", {
        "UP": [point(1000, 0, 300, 300), point(2000, 0, 420, 300, hold=True), point(3500, 0, 700, 300)],
        "SLIDE_LEFT": [point(5000, 4, 900, 600), point(5040, 6, 860, 600), point(5080, 6, 820, 600),
                       point(7000, 4, 900, 800)],
    })


def test_chain_edits_carry_pieces_and_record_locks(gestures):
    chart = gestures
    head = next(note for note in chart.notes if note.time == 5000)
    pieces = chart.chains[head]
    assert [piece.time for piece in pieces] == [5040, 5080]
    assert chart.hold_ends[next(note for note in chart.notes if note.time == 2000)] == 3500
    chart.move(head, 1000, 620)
    assert [(piece.x, piece.y) for piece in pieces] == [(960, 620), (920, 620)]
    chart.retime(head, 5500, 10000)
    assert head.locked and (5000, 4) in chart.deleted
    assert [piece.time for piece in chart.chains[head]] == [5540, 5580]
    with pytest.raises(ValueError, match="next slide"):
        chart.retime(head, 6980, 10000)
    chart.move(pieces[0], 700, 650)
    assert not pieces[0].locked and head.locked
    chart.delete(head)
    assert [note.time for note in chart.notes if note.button in (4, 5, 6, 7)] == [7000]
    assert (5500, 4) in chart.deleted
    added = chart.add(5, 8000, 400, 400)
    assert added.locked and added.layer["name"] == "SLIDE_RIGHT"
    with pytest.raises(ValueError, match="already has a note"):
        chart.add(5, 8000, 100, 100)
    assert chart.edits()["locked"] == [[8000, 5]]


def test_practice_judging(gestures):
    assert [rate(value) for value in (0, -30, 31, 70, -100, 130, 131)] == [
        "COOL", "COOL", "FINE", "FINE", "SAFE", "SAD", "MISS",
    ]
    judge = Judge(gestures)
    assert judge.press(0, 1012) == ("COOL", 12)
    assert judge.press(3, 2000) is None  # Nothing of that button in range.
    assert judge.press(0, 1940) == ("FINE", -60)
    judge.advance(3700)
    assert judge.tally["MISS"] == 1 and judge.combo == 0 and judge.best_combo == 2
    assert judge.press(4, 5090) == ("SAFE", 90)
    judge.advance(5100, held={4})
    assert (judge.chain_hits, judge.chain_total) == (2, 2)
    assert "COOL 1" in judge.summary()
    judge.reset(6000)
    judge.advance(9000)
    assert judge.tally["MISS"] == 1  # Only the slide after the restart point.


def test_playfield_draws_holds_slides_and_chains(window, gestures):
    field = window.preview.field
    field.set_chart(gestures)
    window.tabs.setCurrentIndex(1)
    field.resize(960, 540)
    field.lead = 2000
    field.position = 4600
    assert [note.time for note in field.visible_notes()] == [5000, 5040, 5080]
    field.position = 5060  # The head has passed; its last piece has not.
    assert [note.time for note in field.visible_notes()] == [5000, 5040, 5080, 7000]
    field.position = 2900  # An arcade hold stays up until the same button returns.
    assert 2000 in [note.time for note in field.visible_notes()]
    for field.position in (1500, 2600, 4600):
        drawn = render(field)
        field.chart = None
        assert render(field) != drawn
        field.chart = gestures
        field.hidden = set(range(9))
        assert render(field) != drawn
        field.hidden = set()


def test_dark_theme_covers_the_application_and_persists(app, window, tmp_path):
    light = app.palette().color(QPalette.ColorRole.Window).lightness()
    window.theme.setChecked(True)
    assert light > 200
    assert app.palette().color(QPalette.ColorRole.Window).lightness() < 70
    assert app.palette().color(QPalette.ColorRole.Base).lightness() < 90
    assert window.grab().toImage().pixelColor(3, window.height() // 2).lightness() < 70
    again = MainWindow(QSettings(str(tmp_path / "gui.ini"), QSettings.Format.IniFormat))
    assert again.theme.isChecked()
    again.close()
    window.theme.setChecked(False)
    assert app.palette().color(QPalette.ColorRole.Window).lightness() > 200


def test_ampersands_are_escaped_in_mnemonic_labels(window):
    texts = [button.text() for button in window.findChildren(QAbstractButton)]
    for tabs in window.findChildren(QTabWidget):
        texts += [tabs.tabText(index) for index in range(tabs.count())]
    assert "Export && report" in texts
    for text in texts:
        assert "&" not in text.replace("&&", ""), text


def test_auto_weights_only_override_what_moved(window):
    assert window.options().style == "auto"
    assert backend.overrides("auto", window.options().weights) == {}
    window.sliders["holds"].setValue(150)
    assert backend.overrides("auto", window.options().weights) == {"holds": 1.5}
    window.profile.setCurrentIndex(window.profile.findData("console"))
    assert window.options().style == "console"
    assert backend.overrides("console", window.options().weights) == {}


def stays_valid(path, duration, name, edits):
    """Whether a list of chart operations leaves a copy of the chart valid."""
    trial = Chart(path)
    try:
        for operation in edits:
            operation(trial)
    except ValueError:
        return False
    result = Validation()
    inspect_chart(trial.data, duration / 1000, name, result)
    return result.valid


def at(chart, slot):
    return next(note for note in chart.notes if note.slot == slot)


def write_song(path):
    """Thirty seconds of clicks and a two-note melody with a quiet break."""
    write_clicks(path, np.arange(.12, 30, .5), 30, melody=True, silence=(13, 14.5))


def test_full_studio_workflow(window, tmp_path, monkeypatch):
    monkeypatch.setattr(megamix, "OFFICIAL_CACHE", tmp_path / "no-official-cache")
    monkeypatch.setattr(megamix, "detect_installs", lambda: {megamix.MEGAMIX_GAME: []})
    monkeypatch.setattr(QMessageBox, "question", lambda *args: pytest.fail("unexpected dialog"))
    source = tmp_path / "星の散歩.wav"
    write_song(source)
    window.load_audio(source)
    finish(window)
    window.fields["composers"].setText("作曲者; Second")
    window.fields["vocals"].setText("歌手")
    window.override_bpm.setChecked(True)
    window.bpm.setValue(120)
    window.override_offset.setChecked(True)
    window.offset.setValue(120)
    window.seed.setText("7")
    window.generate_button.click()
    assert window.job is not None  # Generation runs on a worker thread.
    finish(window)
    document = window.document
    assert document is not None, window.status.text()
    folder = document.folder
    assert set(document.charts) == set(backend.DIFFICULTY_NAMES)
    assert document.song["composers"] == ["作曲者", "Second"]
    assert document.song["vocals"] == ["歌手"]
    assert backend.check_export(folder).valid

    # The report shows every difficulty and the candidate comparison.
    report = document.report
    assert len(report["extreme_candidates"]) == 8
    assert window.score_table.rowCount() == 5
    assert window.score_table.item(0, 7).text() == f"{report['charts']['easy']['evaluation']['officialness']:.1f}"
    assert window.candidate_table.rowCount() == 8
    assert window.candidate_table.item(0, 0).text() == "★ default"
    assert window.candidate_table.item(0, 1).text() == report["style"]
    assert not window.candidate_button.isEnabled()

    # Keyboard playtest: arrows and both letter clusters reach the judge.
    preview = window.preview
    window.tabs.setCurrentIndex(1)
    preview.playtest.setChecked(True)
    chart = document.charts["extra extreme"]
    preview.difficulty.setCurrentIndex(preview.difficulty.findData("extra extreme"))
    keys = {0: (Qt.Key.Key_W, Qt.Key.Key_I), 1: (Qt.Key.Key_A, Qt.Key.Key_J), 2: (Qt.Key.Key_S, Qt.Key.Key_K),
            3: (Qt.Key.Key_D, Qt.Key.Key_L), 4: (Qt.Key.Key_Left,), 5: (Qt.Key.Key_Right,)}
    pressed = 0
    for button, codes in keys.items():
        note = next((n for n in chart.notes if n.button == button and n.raw["type"] == "Note"), None)
        for code in codes if note else ():
            preview.reset_judge()
            preview.judge.reset(note.time - 10)
            preview.playback_position = lambda: note.time + 20
            preview.field.playing = True
            QTest.keyPress(preview.field, code)
            assert button in preview.field.held
            QTest.keyRelease(preview.field, code)
            preview.field.playing = False
            assert preview.judge.tally["COOL"] == 1 and preview.field.feedback.startswith("COOL")
            pressed += 1
    assert pressed >= 9
    del preview.playback_position
    preview.playtest.setChecked(False)
    assert preview.judge is None and not chart.dirty

    # Preview renders, then move, add, delete, and retime through the widgets.
    preview.difficulty.setCurrentIndex(preview.difficulty.findData("hard"))
    chart = document.charts["hard"]
    # Pick edits that leave the chart valid, whatever the engine charted.
    inputs = [note for note in chart.notes if not note.piece and note.button < 4]
    duration = preview.data.duration
    moved, delta = next(
        (note, (dx, dy)) for note in inputs[2:]
        for dx, dy in ((40, 30), (-40, -30), (60, -60), (-60, 60), (0, 90), (90, 0))
        if 100 < note.x + dx < 1800 and 100 < note.y + dy < 950 and stays_valid(
            chart.path, duration, "hard",
            [lambda trial, s=note.slot, x=note.x + dx, y=note.y + dy: trial.move(at(trial, s), x, y)],
        )
    )
    deleted = next(note for note in inputs[8:] if note is not moved)
    grid = preview.subdivisions()
    retimed, direction = next(
        (note, key) for note in inputs[14:] if note not in (moved, deleted)
        for step, key in ((1, Qt.Key.Key_BracketRight), (-1, Qt.Key.Key_BracketLeft))
        for target in [
            next((t for t in grid if t > note.time), None) if step > 0
            else next((t for t in reversed(grid) if t < note.time), None)
        ]
        if target is not None and stays_valid(
            chart.path, duration, "hard",
            [lambda trial, s=note.slot, t=target: trial.retime(at(trial, s), t, duration)],
        )
    )
    generated = slots(chart)
    preview.seek(moved.time)
    assert not render(preview.field).isNull()
    field = preview.field

    start = field.mapFromScene(moved.x, moved.y)
    target = field.mapFromScene(moved.x + delta[0], moved.y + delta[1])
    QTest.mousePress(field.viewport(), Qt.MouseButton.LeftButton, pos=start)
    assert field.selected is moved
    QTest.mouseMove(field.viewport(), target)
    QTest.mouseRelease(field.viewport(), Qt.MouseButton.LeftButton, pos=target)
    assert moved.locked
    position = (moved.x, moved.y)

    preview.seek(deleted.time)
    field.selected = deleted
    deleted_slot = deleted.slot
    QTest.keyClick(field, Qt.Key.Key_Delete)
    assert deleted not in chart.notes

    preview.seek(retimed.time)
    field.selected = retimed
    old_slot = retimed.slot
    QTest.keyClick(field, direction)
    assert retimed.slot != old_slot, window.status.text()

    # Add a slide with the arrow key in a clear spot near the end.
    preview.seek(preview.data.duration - 250)
    count = len(chart.notes)
    field.selected = None
    field.pending = field.mapToScene(field.mapFromScene(160, 900))
    QTest.keyClick(field, Qt.Key.Key_Right)
    assert len(chart.notes) == count + 1, window.status.text()
    added = field.selected
    assert added.button == 5 and added.locked

    assert preview.save_button.isEnabled() and preview.revert_button.isEnabled()
    edited = slots(chart)
    original = chart.path.read_bytes()
    preview.save_button.click()
    assert not preview.save_button.isEnabled(), window.status.text()
    assert (folder / "hard.json.bak").read_bytes() == original

    reopened = backend.Export(folder)
    saved = reopened.charts["hard"]
    assert slots(saved) == edited
    assert any(note.locked and (note.x, note.y) == position for note in saved.notes)
    assert {deleted_slot, old_slot} <= saved.deleted
    assert reopened.song["charts"]["hard"]["hash"] == hashlib.sha1(saved.path.read_bytes()).hexdigest()
    check = backend.check_export(folder)
    assert check.valid, check.errors
    assert not window.score_table.isColumnHidden(8)
    assert window.score_table.item(2, 8).text() != "—"

    # Regenerating the section with the original settings keeps every manual edit.
    document = window.document
    chart = document.charts["hard"]
    sections = preview.data.sections
    assert sections
    index = next(i for i, (a, b, _) in enumerate(sections) if a <= moved.time < b)
    preview.section.setCurrentIndex(index)
    assert preview.timeline.track.selection == sections[index][:2]
    outside_end = sections[index][1] if index < len(sections) - 1 else preview.data.duration
    outside = [s for s in slots(chart) if not sections[index][0] <= s[0] < outside_end]
    locked = {note.slot for note in chart.notes if note.locked}
    preview.regenerate_button.click()
    finish(window)
    assert chart.dirty, window.status.text()
    assert [s for s in slots(chart) if not sections[index][0] <= s[0] < outside_end] == outside
    assert locked <= {note.slot for note in chart.notes if note.locked}
    assert deleted_slot not in {note.slot for note in chart.notes}
    preview.save_button.click()
    check = backend.check_export(folder)
    assert check.valid, check.errors

    # Without locks, the same seed and settings rebuild the generated section exactly.
    preview.keep_edits.setChecked(False)
    section_range = (sections[index][0], outside_end)
    preview.regenerate_button.click()
    finish(window)
    assert slots(chart, *section_range) == [s for s in generated if section_range[0] <= s[0] < section_range[1]], \
        window.status.text()
    preview.revert_button.click()
    assert not window.document.dirty

    # Stacking two targets saves, but says that the chart no longer validates.
    chart = window.document.charts["easy"]
    first, second = [note for note in chart.notes if not note.piece][:2]
    second.raw["time"] = first.time + 300
    chart.sort_notes()
    chart.move(second, first.x, first.y)
    preview.dirty_changed()
    preview.save_button.click()
    assert "validation found" in window.status.text(), window.status.text()
    assert "overlapping targets" in window.validation.toPlainText()
    for name in ("easy.json", "song.json"):
        (folder / f"{name}.bak").replace(folder / name)
    window.reload_document()
    assert backend.check_export(folder).valid

    # Choose another Extreme candidate as the default.
    style = window.candidate_table.item(1, 1).text()
    before = (folder / "extreme.json").read_bytes()
    window.candidate_table.selectRow(1)
    assert window.candidate_button.isEnabled()
    window.candidate_button.click()
    assert window.document.extreme_style == style, window.status.text()
    assert (folder / "extreme.json").read_bytes() == (folder / "candidates" / f"extreme_{style}.json").read_bytes()
    assert (folder / "extreme.json.bak").read_bytes() == before
    assert window.preview.difficulty_name == "extreme"
    assert json.loads((folder / "quality.json").read_text())["extreme_candidates"][style]["selected"]
    assert f"| **{style}** |" in (folder / "quality.md").read_text()
    check = backend.check_export(folder)
    assert check.valid and not check.warnings, check.errors + check.warnings

    # Convert to both experimental formats.
    for key, expected in (("ppd", "*/data.ini"), ("megamix", "mods/*/config.toml")):
        window.convert_format.setCurrentIndex(window.convert_format.findData(key))
        assert "EXPERIMENTAL" in window.format_hint.text()
        window.convert_button.click()
        finish(window)
        assert list((folder / key).glob(expected)), window.status.text()

    # Install into a temporary Project Heartbeat data directory.
    assert window.install_button.isEnabled()
    window.install_button.click()
    finish(window)
    installed = tmp_path / "heartbeat" / "editor_songs" / folder.name
    assert installed.is_dir(), window.status.text()
    assert backend.check_export(installed).valid
    assert not (installed / backend.SIDECAR).exists()
    assert window.installed.item(0).text() == folder.name
    assert backend.uninstall(folder.name, tmp_path / "heartbeat") == []

    # Reopening restores the settings and the original audio from the sidecar.
    window.fields["vocals"].clear()
    window.load_export(folder)
    finish(window)
    assert window.audio_path == source
    assert window.fields["vocals"].text() == "歌手"
    assert window.options().seed == 7 and window.options().style == "auto"


def test_generate_with_experimental_format(window, tmp_path):
    path = tmp_path / "short.wav"
    write_clicks(path, np.arange(.12, 12, .5), 12, melody=True)
    options = backend.Options("短い曲", difficulties=("easy",), style="console", format="ppd")
    result = backend.generate(path, tmp_path / "out", options, lambda *args: None, lambda: None)
    assert result.style == "console"
    assert result.converted == result.folder / "ppd"
    assert list(result.converted.glob("*/data.ini"))
    assert backend.check_export(result.folder).valid
