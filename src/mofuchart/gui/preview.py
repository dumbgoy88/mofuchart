"""Project Heartbeat preview, media transport, and basic chart editing."""

from bisect import bisect_left, bisect_right
from math import cos, hypot, pi, radians, sin

from PySide6.QtCore import QLineF, QPointF, QRectF, QSize, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QGraphicsScene, QGraphicsView, QHBoxLayout,
    QLabel, QPushButton, QVBoxLayout, QWidget,
)

from .timeline import Timeline, timestamp


FIELD = QRectF(0, 0, 1920, 1080)
COLORS = ("#92fac0", "#ff9dc8", "#95caff", "#ff868e", "#ffdc86", "#ffdc86", "#ffdc86", "#ffdc86", "#ff9dc8")
BUTTONS = ("△", "□", "×", "○", "‹", "›", "‹", "›", "♥")
KEYS = {
    Qt.Key.Key_W: 0, Qt.Key.Key_A: 1, Qt.Key.Key_S: 2, Qt.Key.Key_D: 3,
    Qt.Key.Key_I: 0, Qt.Key.Key_J: 1, Qt.Key.Key_K: 2, Qt.Key.Key_L: 3,
    Qt.Key.Key_Up: 0, Qt.Key.Key_Left: 1, Qt.Key.Key_Down: 2, Qt.Key.Key_Right: 3,
}


class Playfield(QGraphicsView):
    changed = Signal()
    message = Signal(str)
    pressed = Signal(int)
    toggle_playback = Signal()
    shift_time = Signal(int)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setSceneRect(FIELD)
        self.setMinimumSize(480, 226)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Chart playfield")
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.video = QGraphicsVideoItem()
        self.video.setSize(FIELD.size())
        self.scene().addItem(self.video)
        self.video.hide()
        self.chart = None
        self.position = 0
        self.lead = 1600
        self.max_lead = 1600
        self.hidden = set()
        self.show_targets = True
        self.show_approach = True
        self.playing = False
        self.playtest = False
        self.selected = None
        self.pending = None
        self.drag_offset = None
        self.played = set()
        self.feedback = ""

    def set_chart(self, chart):
        self.chart = chart
        self.selected = self.pending = self.drag_offset = None
        self.played.clear()
        self.max_lead = max(
            (note.raw.get("time_out", 1400) for note in chart.notes if not note.raw.get("auto_time_out", True)),
            default=0,
        ) if chart else 0
        self.viewport().update()

    def sizeHint(self):
        return QSize(640, 350)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(FIELD, Qt.AspectRatioMode.KeepAspectRatio)

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor("#18152c"))
        gradient = QLinearGradient(0, 0, 1920, 1080)
        gradient.setColorAt(0, QColor("#362650"))
        gradient.setColorAt(0.58, QColor("#292543"))
        gradient.setColorAt(1, QColor("#173848"))
        painter.fillRect(FIELD, gradient)
        painter.setPen(QPen(QColor(210, 192, 247, 24), 2))
        for column in range(120, 1920, 120):
            painter.drawLine(column, 0, column, 1080)
        for row in range(120, 1080, 120):
            painter.drawLine(0, row, 1920, row)

    def visible_notes(self):
        if not self.chart:
            return []
        first = bisect_left(self.chart.times, self.position - 100)
        last = bisect_right(self.chart.times, self.position + max(self.lead, self.max_lead))
        return [
            note for note in self.chart.notes[first:last]
            if 0 <= note.button < len(BUTTONS) and note.button not in self.hidden
            and note.time - self.position <= self.note_lead(note)
        ]

    def note_lead(self, note):
        return max(1, note.raw.get("time_out", 1400)) if not note.raw.get("auto_time_out", True) else self.lead

    def drawForeground(self, painter, rect):
        painter.save()
        painter.setClipRect(FIELD)
        if self.video.isVisible():
            painter.fillRect(FIELD, QColor(22, 16, 37, 80))
        if self.chart is None:
            painter.setPen(QColor("#e0d4f5"))
            painter.setFont(QFont("Noto Sans CJK JP", 33))
            painter.drawText(FIELD, Qt.AlignmentFlag.AlignCenter, "Generate or open an export to preview its chart")
        else:
            for note in reversed(self.visible_notes()):
                self.draw_note(painter, note)
        if self.pending is not None and self.chart and not self.playing:
            painter.setPen(QPen(QColor("#f4ddff"), 4, Qt.PenStyle.DashLine))
            painter.drawEllipse(self.pending, 58, 58)
        if self.feedback:
            painter.setPen(QColor("#fff2ff"))
            painter.setFont(QFont("Noto Sans CJK JP", 46))
            painter.drawText(QRectF(0, 840, 1920, 140), Qt.AlignmentFlag.AlignCenter, self.feedback)
        painter.restore()

    def draw_note(self, painter, note):
        delta = note.time - self.position
        fraction = max(0, delta / self.note_lead(note))
        color = QColor(COLORS[note.button])
        target = QPointF(note.x, note.y)
        if self.show_targets or note is self.selected:
            painter.setBrush(QColor(22, 16, 43, 225))
            painter.setPen(QPen(color, 6))
            painter.drawEllipse(target, 51, 51)
            self.shape(painter, target, note.button, color, 29)
            if delta > 0:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#efdcff"), 3))
                painter.drawEllipse(target, 55 + 33 * fraction, 55 + 33 * fraction)
            if note is self.selected:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#fff3cf"), 5, Qt.PenStyle.DashLine))
                painter.drawEllipse(target, 71, 71)
            kind = {"SustainNote": "HOLD", "DoubleNote": "DOUBLE"}.get(note.raw["type"])
            if kind or note.raw.get("hold"):
                painter.setPen(color)
                painter.setFont(QFont("Inter", 15, 700))
                painter.drawText(QRectF(note.x - 80, note.y + 60, 160, 30),
                                 Qt.AlignmentFlag.AlignCenter, kind or "HOLD")
        if delta > 0 and self.show_approach:
            angle = radians(note.raw.get("entry_angle", 0))
            distance = note.raw.get("distance", 1200) * fraction
            lateral = note.raw.get("oscillation_amplitude", 500) * sin(
                pi * fraction * note.raw.get("oscillation_frequency", 2)
            ) / 12
            flying = target + QPointF(cos(angle) * distance - sin(angle) * lateral,
                                       sin(angle) * distance + cos(angle) * lateral)
            painter.setBrush(color)
            painter.setPen(QPen(QColor("#241b38"), 5))
            painter.drawEllipse(flying, 39, 39)
            self.shape(painter, flying, note.button, QColor("#221a33"), 24)

    @staticmethod
    def shape(painter, point, button, color, size):
        painter.save()
        painter.translate(point)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        match button:
            case 0:
                painter.drawPolygon(QPolygonF([
                    QPointF(0, -size), QPointF(-size, size * 0.8), QPointF(size, size * 0.8),
                ]))
            case 1:
                painter.drawRoundedRect(QRectF(-size * 0.8, -size * 0.8, size * 1.6, size * 1.6), 4, 4)
            case 2:
                painter.drawLine(QLineF(-size, -size, size, size))
                painter.drawLine(QLineF(size, -size, -size, size))
            case 3:
                painter.drawEllipse(QPointF(), size * 0.84, size * 0.84)
            case _:
                painter.setFont(QFont("Noto Sans CJK JP", 36))
                painter.drawText(QRectF(-50, -50, 100, 100), Qt.AlignmentFlag.AlignCenter, BUTTONS[button])
        painter.restore()

    def mousePressEvent(self, event):
        if not self.chart or self.playing or event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        point = self.mapToScene(event.position().toPoint())
        if not FIELD.contains(point):
            return
        self.setFocus()
        candidates = [
            note for note in self.visible_notes() if hypot(point.x() - note.x, point.y() - note.y) <= 65
        ]
        self.selected = min(candidates, key=lambda note: abs(note.time - self.position), default=None)
        if self.selected is not None:
            self.drag_offset = point - QPointF(self.selected.x, self.selected.y)
            self.pending = None
            self.message.emit(f"{BUTTONS[self.selected.button]} selected at {timestamp(self.selected.time)}")
        else:
            self.pending = point
            self.message.emit("Press W, A, S or D to place a note here.")
        self.viewport().update()

    def mouseMoveEvent(self, event):
        if self.selected is not None and self.drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            point = self.mapToScene(event.position().toPoint()) - self.drag_offset
            self.chart.move(self.selected, point.x(), point.y())
            self.changed.emit()
            self.viewport().update()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.drag_offset = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.toggle_playback.emit()
        elif self.chart and event.key() in KEYS:
            if not event.isAutoRepeat():
                self.pressed.emit(KEYS[event.key()])
        elif self.selected is not None and not self.playing and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.chart.delete(self.selected)
            self.selected = None
            self.changed.emit()
            self.viewport().update()
        elif self.selected is not None and not self.playing and event.key() in (
            Qt.Key.Key_BracketLeft, Qt.Key.Key_BracketRight,
        ):
            self.shift_time.emit(-1 if event.key() == Qt.Key.Key_BracketLeft else 1)
        else:
            super().keyPressEvent(event)


class Preview(QWidget):
    message = Signal(str)
    saved = Signal()

    def __init__(self):
        super().__init__()
        self.document = None
        self.data = None
        self.position = 0
        self.a = self.b = None
        self.pending_seek = None
        self.field = Playfield()
        self.timeline = Timeline()
        self.timeline.seek.connect(self.seek)
        self.audio = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.audio.setAudioOutput(self.output)
        self.video = QMediaPlayer(self)
        self.video.setVideoOutput(self.field.video)
        self.audio.playbackStateChanged.connect(self.playback_changed)
        self.audio.mediaStatusChanged.connect(self.media_status_changed)
        self.audio.positionChanged.connect(self.media_position_changed)
        self.audio.seekableChanged.connect(self.apply_pending_seek)
        self.audio.errorOccurred.connect(lambda _error, info: self.message.emit(f"Audio playback · {info}"))
        self.video.errorOccurred.connect(self.video_error)
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.tick)
        self.feedback_timer = QTimer(self, interval=660, singleShot=True)
        self.feedback_timer.timeout.connect(self.clear_feedback)

        self.difficulty = QComboBox()
        self.difficulty.setAccessibleName("Preview difficulty")
        self.difficulty.currentIndexChanged.connect(self.change_difficulty)
        self.play = QPushButton("Play")
        self.play.setObjectName("primary")
        self.play.clicked.connect(self.toggle_playback)
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.5, 1.5)
        self.speed.setSingleStep(0.1)
        self.speed.setValue(1)
        self.speed.setSuffix("×")
        self.speed.setAccessibleName("Playback speed")
        self.speed.valueChanged.connect(self.set_speed)
        self.clock = QLabel("0:00.000")
        self.clock.setMinimumWidth(84)
        self.loop = QCheckBox("Loop")
        self.loop.toggled.connect(self.update_loop)
        self.loop_a = QPushButton("Set A")
        self.loop_b = QPushButton("Set B")
        self.loop_a.clicked.connect(lambda: self.set_loop_point("a"))
        self.loop_b.clicked.connect(lambda: self.set_loop_point("b"))
        self.playtest = QCheckBox("Playtest")
        self.playtest.toggled.connect(self.set_playtest)

        transport = QHBoxLayout()
        for control in (self.play, self.difficulty, self.speed, self.clock):
            transport.addWidget(control)
        transport.addStretch()
        for control in (self.loop_a, self.loop_b, self.loop, self.playtest):
            transport.addWidget(control)

        visibility = QHBoxLayout()
        for index, label in enumerate(("△", "□", "×", "○", "Slides", "Hearts")):
            toggle = QCheckBox(label)
            toggle.setChecked(True)
            toggle.toggled.connect(lambda checked, button=index: self.toggle_type(button, checked))
            visibility.addWidget(toggle)
        for label, attribute in (("Targets", "show_targets"), ("Flying notes", "show_approach")):
            toggle = QCheckBox(label)
            toggle.setChecked(True)
            toggle.toggled.connect(lambda checked, key=attribute: self.toggle_layer(key, checked))
            visibility.addWidget(toggle)
        visibility.addStretch()
        self.grid_step = QComboBox()
        self.grid_step.setAccessibleName("Edit grid step")
        for subdivisions, label in ((1, "Beat"), (2, "½ beat"), (4, "¼ beat"), (8, "⅛ beat")):
            self.grid_step.addItem(label, subdivisions)
        self.grid_step.setCurrentIndex(2)
        visibility.addWidget(self.grid_step)
        self.save_button = QPushButton("Save edits")
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self.save_edits)
        visibility.addWidget(self.save_button)

        self.field.changed.connect(self.dirty_changed)
        self.field.message.connect(self.message)
        self.field.pressed.connect(self.note_key)
        self.field.toggle_playback.connect(self.toggle_playback)
        self.field.shift_time.connect(self.nudge)
        layout = QVBoxLayout(self)
        layout.addWidget(self.field, 1)
        layout.addLayout(transport)
        layout.addWidget(self.timeline)
        layout.addLayout(visibility)
        tips = QLabel("Space plays · Click a target and drag · Click empty space + WASD to add · [ / ] nudge · Delete removes")
        tips.setObjectName("muted")
        tips.setWordWrap(True)
        layout.addWidget(tips)
        self.set_available(False)

    def set_available(self, available):
        for widget in (self.play, self.difficulty, self.speed, self.loop_a, self.loop_b, self.loop, self.playtest):
            widget.setEnabled(available)

    def open(self, document, data, video=None):
        self.pending_seek = None
        self.audio.stop()
        self.video.stop()
        self.document, self.data = document, data
        self.timeline.set_data(data)
        self.a = self.b = None
        self.loop.setChecked(False)
        self.update_loop()
        self.clear_feedback()
        self.difficulty.clear()
        for name in document.charts:
            self.difficulty.addItem(name.title(), name)
        self.set_available(True)
        self.audio.setSource(QUrl.fromLocalFile(str(document.audio.resolve())))
        self.set_video(video or document.video)
        self.seek(0)
        self.dirty_changed()

    def set_video(self, path):
        self.video.stop()
        self.video.setSource(QUrl.fromLocalFile(str(path.resolve())) if path else QUrl())
        self.field.video.setVisible(path is not None)
        if path and self.field.playing:
            self.video.play()
        self.field.viewport().update()

    def video_error(self, _error, message):
        self.field.video.hide()
        self.message.emit(f"Video playback · {message}")

    def change_difficulty(self):
        name = self.difficulty.currentData()
        self.field.set_chart(self.document.charts.get(name) if self.document else None)

    def set_speed(self, speed):
        self.audio.setPlaybackRate(speed)
        self.video.setPlaybackRate(speed)

    def toggle_type(self, index, checked):
        buttons = {index} if index < 4 else ({4, 5, 6, 7} if index == 4 else {8})
        if checked:
            self.field.hidden.difference_update(buttons)
        else:
            self.field.hidden.update(buttons)
        self.field.viewport().update()

    def toggle_layer(self, attribute, checked):
        setattr(self.field, attribute, checked)
        self.field.viewport().update()

    def toggle_playback(self):
        if not self.document:
            return
        if self.field.playing:
            self.audio.pause()
        else:
            if self.loop.isChecked() and self.loop_span and not self.a <= self.position < self.b:
                self.seek(self.a)
            elif self.position >= self.data.duration:
                self.seek(0)
            self.audio.play()
            self.field.setFocus()

    def playback_changed(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.field.playing = playing
        self.play.setText("Pause" if playing else "Play")
        if playing:
            if self.field.video.isVisible():
                self.video.setPosition(self.position)
                self.video.play()
            self.timer.start()
        else:
            self.video.pause()
            self.timer.stop()
        self.field.viewport().update()

    def media_status_changed(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self.loop.isChecked() and self.loop_span:
            self.seek(self.a)
            self.audio.play()

    def apply_pending_seek(self, available):
        if available and self.pending_seek is not None:
            target, self.pending_seek = self.pending_seek, None
            self.audio.setPosition(target)

    def seek(self, position):
        if not self.document:
            return
        position = max(0, min(position, self.data.duration))
        if self.audio.isSeekable():
            self.pending_seek = None
            self.audio.setPosition(position)
        else:
            self.pending_seek = position
        if self.field.video.isVisible() and self.video.isSeekable():
            self.video.setPosition(position)
        self.field.played.clear()
        self.show_position(position)

    def media_position_changed(self, position):
        if self.pending_seek is None and not self.field.playing:
            self.show_position(position)

    def tick(self):
        position = self.audio.position()
        if self.loop.isChecked() and self.loop_span and position >= self.b:
            self.seek(self.a)
            return
        if self.field.video.isVisible() and self.video.isSeekable() and position < self.video.duration():
            if abs(self.video.position() - position) > 140:
                self.video.setPosition(position)
            if self.video.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.video.play()
        self.show_position(position)

    def show_position(self, position):
        if not self.data:
            return
        self.position = self.field.position = position
        changes = self.document.song.get("timing_changes", [])
        bpm = self.document.song.get("bpm", 120)
        for change in changes:
            if change["time"] > position:
                break
            bpm = change["bpm"]
        self.field.lead = round(240000 / bpm)
        self.timeline.set_position(position)
        self.clock.setText(timestamp(position))
        self.field.viewport().update()

    @property
    def loop_span(self):
        if self.a is not None and self.b is not None and self.b - self.a >= 50:
            return self.a, self.b
        return None

    def set_loop_point(self, name):
        setattr(self, name, self.position)
        self.update_loop()
        if self.a is not None and self.b is not None and not self.loop_span:
            self.message.emit("Set B at least 50 ms after A.")
        elif self.loop_span:
            self.loop.setChecked(True)

    def update_loop(self):
        self.loop_a.setText("Set A" if self.a is None else f"A {timestamp(self.a)}")
        self.loop_b.setText("Set B" if self.b is None else f"B {timestamp(self.b)}")
        self.timeline.set_loop(self.loop_span if self.loop.isChecked() else None)

    def subdivisions(self):
        beats = self.data.beats
        count = self.grid_step.currentData()
        return sorted({
            round(a + (b - a) * k / count)
            for a, b in zip(beats, beats[1:])
            for k in range(count)
            if 0 <= a + (b - a) * k / count < self.data.duration
        } | {round(beat) for beat in beats if 0 <= beat < self.data.duration})

    def note_key(self, button):
        if self.field.playing:
            if self.field.playtest:
                self.judge(button)
            return
        if self.field.pending is None:
            return
        grid = self.subdivisions()
        time = min(grid, key=lambda value: abs(value - self.position)) if grid else self.position
        try:
            self.field.selected = self.field.chart.add(
                button, min(self.data.duration - 1, time), self.field.pending.x(), self.field.pending.y()
            )
        except ValueError as exc:
            self.message.emit(str(exc))
        else:
            self.field.pending = None
            self.dirty_changed()
            self.field.viewport().update()

    def nudge(self, direction):
        note = self.field.selected
        if note is None or self.field.playing:
            return
        grid = self.subdivisions()
        index = bisect_left(grid, note.time) - 1 if direction < 0 else bisect_right(grid, note.time)
        if 0 <= index < len(grid):
            try:
                self.field.chart.retime(note, grid[index], self.data.duration)
            except ValueError as exc:
                self.message.emit(str(exc))
            else:
                self.seek(note.time)
                self.dirty_changed()
                self.message.emit(f"Note moved to {timestamp(note.time)}")

    def dirty_changed(self):
        self.save_button.setEnabled(bool(self.document and self.document.dirty))

    def save_edits(self):
        if not self.document:
            return
        try:
            self.document.save()
        except (OSError, ValueError, KeyError) as exc:
            self.message.emit(str(exc))
            return
        self.dirty_changed()
        self.saved.emit()

    def set_playtest(self, checked):
        self.field.playtest = checked
        if checked:
            self.field.setFocus()

    def judge(self, button):
        position = self.audio.position()
        notes = self.field.chart.notes
        times = self.field.chart.times
        matches = [
            note for note in notes[bisect_left(times, position - 105):bisect_right(times, position + 105)]
            if note.button == button and note not in self.field.played
        ]
        if matches:
            note = min(matches, key=lambda candidate: abs(candidate.time - position))
            delta = position - note.time
            self.field.played.add(note)
            rating = "Cool" if abs(delta) <= 35 else "Fine" if abs(delta) <= 70 else "Safe"
            self.field.feedback = f"{rating}  {delta:+d} ms"
        else:
            self.field.feedback = "Miss"
        self.feedback_timer.start()
        self.field.viewport().update()

    def clear_feedback(self):
        self.field.feedback = ""
        self.field.viewport().update()
