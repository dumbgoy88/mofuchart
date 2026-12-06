"""Project Heartbeat preview, media transport, practice mode, and chart editing."""

from bisect import bisect_left, bisect_right
from math import cos, hypot, radians, sin
from time import monotonic

from PySide6.QtCore import QLineF, QPointF, QRectF, QSize, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QGraphicsScene, QGraphicsView, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from ..layout import APPROACH_AMPLITUDE, APPROACH_DISTANCE, APPROACH_FREQUENCY, moving_position
from . import backend
from .chart import PIECES, SLIDES
from .playtest import Judge
from .timeline import Timeline, timestamp


FIELD = QRectF(0, 0, 1920, 1080)
COLORS = ("#92fac0", "#ff9dc8", "#95caff", "#ff868e", "#ffdc86", "#ffdc86", "#ffdc86", "#ffdc86", "#ff9dc8")
BUTTONS = ("△", "□", "×", "○", "← slide", "slide →", "← chain", "chain →", "♥")
KEYS = {
    Qt.Key.Key_W: 0, Qt.Key.Key_A: 1, Qt.Key.Key_S: 2, Qt.Key.Key_D: 3,
    Qt.Key.Key_I: 0, Qt.Key.Key_J: 1, Qt.Key.Key_K: 2, Qt.Key.Key_L: 3,
    Qt.Key.Key_Left: 4, Qt.Key.Key_Right: 5,
}
PRESS_COLORS = {"COOL": "#ffe38a", "FINE": "#9ee7ff", "SAFE": "#a9f5b5", "SAD": "#c8b8ff", "MISS": "#ff93a8"}


def approach_point(note, remaining: float, lead: float) -> QPointF:
    """Where the incoming note is ``remaining`` milliseconds before its hit."""
    raw = note.raw
    return QPointF(*moving_position(
        note.x, note.y, raw.get("entry_angle", 0), remaining, lead,
        raw.get("distance", APPROACH_DISTANCE), raw.get("oscillation_amplitude", APPROACH_AMPLITUDE),
        raw.get("oscillation_frequency", APPROACH_FREQUENCY),
    ))


def approach_path(note, near: float, far: float, lead: float, steps=28) -> QPainterPath:
    path = QPainterPath(approach_point(note, near, lead))
    for step in range(1, steps + 1):
        path.lineTo(approach_point(note, near + (far - near) * step / steps, lead))
    return path


def slide_arrow(direction: int, size: float) -> QPolygonF:
    """A broad arrow pointing left (-1) or right (+1)."""
    return QPolygonF([
        QPointF(direction * size, 0), QPointF(0, -size * 0.82), QPointF(0, -size * 0.38),
        QPointF(-direction * size * 0.92, -size * 0.38), QPointF(-direction * size * 0.92, size * 0.38),
        QPointF(0, size * 0.38), QPointF(0, size * 0.82),
    ])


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
        self.held = set()
        self.feedback = ""
        self.feedback_color = "#fff2ff"
        self.tally = ""

    def set_chart(self, chart):
        self.chart = chart
        self.selected = self.pending = self.drag_offset = None
        self.held.clear()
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

    def note_lead(self, note):
        return max(1, note.raw.get("time_out", 1400)) if not note.raw.get("auto_time_out", True) else self.lead

    def visible_notes(self):
        """Targets on screen now: inputs, held inputs, and remaining chain pieces."""
        chart = self.chart
        if not chart:
            return []
        first = bisect_left(chart.times, self.position - chart.longest_tail - 100)
        last = bisect_right(chart.times, self.position + max(self.lead, self.max_lead))
        visible = []
        for note in chart.notes[first:last]:
            if note in chart.heads or note.button in self.hidden or not 0 <= note.button < len(BUTTONS):
                continue
            if note.time - self.position > self.note_lead(note):
                continue
            if self.position <= max(note.time, chart.hold_ends.get(note, 0)) + 100:
                visible.append(note)
            visible.extend(
                piece for piece in chart.chains.get(note, ())
                if self.position - 60 <= piece.time <= self.position + self.note_lead(piece)
            )
        return visible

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
            notes = self.visible_notes()
            self.draw_chains(painter, notes)
            for note in reversed(notes):
                if note.piece:
                    self.draw_piece(painter, note)
                else:
                    self.draw_note(painter, note)
        if self.pending is not None and self.chart and not self.playing:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#f4ddff"), 4, Qt.PenStyle.DashLine))
            painter.drawEllipse(self.pending, 58, 58)
        if self.feedback:
            painter.setPen(QColor(self.feedback_color))
            painter.setFont(QFont("Noto Sans CJK JP", 46, 800))
            painter.drawText(QRectF(0, 840, 1920, 140), Qt.AlignmentFlag.AlignCenter, self.feedback)
        if self.playtest and self.tally:
            painter.setPen(QColor("#efe4ff"))
            painter.setFont(QFont("Inter", 24, 700))
            painter.drawText(QRectF(24, 14, 1872, 60), Qt.AlignmentFlag.AlignLeft, self.tally)
        painter.restore()

    def draw_chains(self, painter, notes):
        """A ribbon from each slide head through the chain pieces still on screen."""
        shown = set(notes)
        heads = {self.chart.heads[note] for note in notes if note.piece and note in self.chart.heads}
        for head in heads:
            points = [note for note in (head, *self.chart.chains[head]) if note in shown]
            if len(points) < 2:
                continue
            path = QPainterPath(QPointF(points[0].x, points[0].y))
            for note in points[1:]:
                path.lineTo(note.x, note.y)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 220, 134, 75), 28, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(path)

    def draw_piece(self, painter, note):
        delta = note.time - self.position
        color = QColor(COLORS[note.button])
        direction = -1 if note.button == 6 else 1
        if self.show_targets or note is self.selected:
            painter.setBrush(QColor(22, 16, 43, 215))
            painter.setPen(QPen(color, 3))
            painter.drawEllipse(QPointF(note.x, note.y), 22, 22)
            self.chevron(painter, QPointF(note.x, note.y), direction, color, 9)
            if note is self.selected:
                self.draw_selection(painter, note, 34)
        if delta > 0 and self.show_approach:
            flying = approach_point(note, delta, self.note_lead(note))
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(flying, 15, 15)
            self.chevron(painter, flying, direction, QColor("#2a2038"), 7)

    @staticmethod
    def chevron(painter, point, direction, color, size):
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPolyline(QPolygonF([
            point + QPointF(-direction * size / 2, -size), point + QPointF(direction * size / 2, 0),
            point + QPointF(-direction * size / 2, size),
        ]))

    @staticmethod
    def draw_selection(painter, note, radius):
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#fff3cf"), 5, Qt.PenStyle.DashLine))
        painter.drawEllipse(QPointF(note.x, note.y), radius, radius)

    def draw_note(self, painter, note):
        delta = note.time - self.position
        lead = self.note_lead(note)
        color = QColor(COLORS[note.button])
        target = QPointF(note.x, note.y)
        hold_end = self.chart.hold_ends.get(note)
        holding = hold_end is not None and delta <= 0 and self.position <= hold_end
        if delta > 0 and self.show_approach:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            faint = QColor(color)
            faint.setAlpha(105)
            painter.setPen(QPen(faint, 4, Qt.PenStyle.DotLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(approach_path(note, 0, delta, lead))
            if hold_end is not None:
                trail = QColor(color)
                trail.setAlpha(120)
                painter.setPen(QPen(trail, 34, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                    Qt.PenJoinStyle.RoundJoin))
                painter.drawPath(approach_path(note, delta, delta + min(hold_end - note.time, lead * 0.75), lead))
        if self.show_targets or note is self.selected:
            painter.setBrush(QColor(22, 16, 43, 225))
            painter.setPen(QPen(color, 6))
            painter.drawEllipse(target, 51, 51)
            self.shape(painter, target, note.button, color, 29)
            if 0 < delta <= lead:
                self.judgement_ring(painter, target, 1 - delta / lead)
            if abs(delta) <= 30:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#ffffff"), 9))
                painter.drawEllipse(target, 66, 66)
            if holding:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                glow = QColor(color)
                glow.setAlpha(90)
                painter.setPen(QPen(glow, 22))
                painter.drawEllipse(target, 66, 66)
                remaining = (hold_end - self.position) / max(1, hold_end - note.time)
                painter.setPen(QPen(color, 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawArc(QRectF(note.x - 66, note.y - 66, 132, 132), 90 * 16, round(-360 * 16 * remaining))
            if note is self.selected:
                self.draw_selection(painter, note, 80)
            if note.locked and not self.playing:
                painter.setBrush(QColor("#fff3cf"))
                painter.setPen(QPen(QColor("#3b2a4e"), 3))
                painter.drawEllipse(QPointF(note.x + 44, note.y - 44), 12, 12)
            kind = {"SustainNote": "HOLD", "DoubleNote": "DOUBLE"}.get(note.raw["type"])
            if kind or hold_end is not None:
                painter.setPen(color)
                painter.setFont(QFont("Inter", 17, 800))
                painter.drawText(QRectF(note.x - 80, note.y + 70, 160, 32),
                                 Qt.AlignmentFlag.AlignCenter, kind or "HOLD")
        if delta > 0 and self.show_approach:
            flying = approach_point(note, delta, lead)
            painter.setPen(QPen(QColor("#241b38"), 5))
            painter.setBrush(color)
            if note.button in SLIDES:
                painter.save()
                painter.translate(flying)
                painter.drawPolygon(slide_arrow(-1 if note.button == 4 else 1, 48))
                painter.restore()
            else:
                painter.drawEllipse(flying, 39, 39)
                self.shape(painter, flying, note.button, QColor("#221a33"), 24)

    @staticmethod
    def judgement_ring(painter, target, progress):
        """A clock around the target whose hand reaches the top at the hit time."""
        painter.setBrush(Qt.BrushStyle.NoBrush)
        bounds = QRectF(target.x() - 66, target.y() - 66, 132, 132)
        painter.setPen(QPen(QColor(239, 220, 255, 60), 5))
        painter.drawEllipse(bounds)
        painter.setPen(QPen(QColor("#efdcff"), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(bounds, 90 * 16, round(-360 * 16 * progress))
        angle = radians(360 * progress - 90)
        direction = QPointF(cos(angle), sin(angle))
        painter.drawLine(QLineF(target + direction * 52, target + direction * 74))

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
            case 4 | 5:
                painter.setBrush(color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPolygon(slide_arrow(-1 if button == 4 else 1, size * 1.15))
            case _:
                painter.setFont(QFont("Noto Sans CJK JP", 36))
                painter.drawText(QRectF(-50, -50, 100, 100), Qt.AlignmentFlag.AlignCenter, "♥")
        painter.restore()

    def mousePressEvent(self, event):
        if not self.chart or self.playing or event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        point = self.mapToScene(event.position().toPoint())
        if not FIELD.contains(point):
            return
        self.setFocus()
        candidates = [
            note for note in self.visible_notes()
            if hypot(point.x() - note.x, point.y() - note.y) <= (30 if note.button in PIECES else 65)
        ]
        self.selected = min(
            candidates, key=lambda note: (note.piece, abs(note.time - self.position)), default=None,
        )
        if self.selected is not None:
            self.drag_offset = point - QPointF(self.selected.x, self.selected.y)
            self.pending = None
            self.message.emit(f"{BUTTONS[self.selected.button]} selected at {timestamp(self.selected.time)}")
        else:
            self.pending = point
            self.message.emit("Press W, A, S, D for a button, or ← / → for a slide, to place a note here.")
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
                self.held.add(KEYS[event.key()])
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

    def keyReleaseEvent(self, event):
        if event.key() in KEYS and not event.isAutoRepeat():
            self.held.discard(KEYS[event.key()])
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self.held.clear()
        super().focusOutEvent(event)


class Preview(QWidget):
    message = Signal(str)
    saved = Signal()
    regenerate = Signal(object)
    revert = Signal()

    def __init__(self):
        super().__init__()
        self.document = None
        self.data = None
        self.position = 0
        self.a = self.b = None
        self.pending_seek = None
        self.judge = None
        self.anchor = (0, 0.0)
        self.weights = {}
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
        visibility.setSpacing(11)
        for index, name in enumerate(("△", "□", "×", "○", "Slides", "Hearts")):
            toggle = QCheckBox(name)
            toggle.setChecked(True)
            toggle.toggled.connect(lambda checked, button=index: self.toggle_type(button, checked))
            visibility.addWidget(toggle)
        for name, attribute in (("Targets", "show_targets"), ("Flying notes", "show_approach")):
            toggle = QCheckBox(name)
            toggle.setChecked(True)
            toggle.toggled.connect(lambda checked, key=attribute: self.toggle_layer(key, checked))
            visibility.addWidget(toggle)
        visibility.addStretch()
        self.grid_step = QComboBox()
        self.grid_step.setAccessibleName("Edit grid step")
        for subdivisions, name in ((1, "Beat"), (2, "½ beat"), (4, "¼ beat"), (8, "⅛ beat")):
            self.grid_step.addItem(name, subdivisions)
        self.grid_step.setCurrentIndex(2)
        visibility.addWidget(self.grid_step)
        self.revert_button = QPushButton("Revert")
        self.revert_button.setToolTip("Discard unsaved edits and reload the saved charts")
        self.revert_button.setEnabled(False)
        self.revert_button.clicked.connect(self.revert)
        visibility.addWidget(self.revert_button)
        self.save_button = QPushButton("Save edits")
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self.save_edits)
        visibility.addWidget(self.save_button)

        self.section = QComboBox()
        self.section.setAccessibleName("Song section")
        self.section.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.section.currentIndexChanged.connect(self.show_section)
        self.section.activated.connect(self.jump_to_section)
        self.timeline.section.connect(self.section.setCurrentIndex)
        self.style = QComboBox()
        self.style.addItems(list(backend.PROFILE_WEIGHTS))
        self.style.setAccessibleName("Section chart style")
        self.style.activated.connect(self.style_chosen)
        self.seed = QLineEdit("0")
        self.seed.setAccessibleName("Section random seed")
        self.seed.setMaximumWidth(90)
        self.density = QDoubleSpinBox()
        self.density.setRange(0, 3)
        self.density.setSingleStep(0.05)
        self.density.setAccessibleName("Section density")
        self.keep_edits = QCheckBox("Keep my edits")
        self.keep_edits.setChecked(True)
        self.keep_edits.setToolTip("Notes you added, moved, retimed or deleted stay as you left them")
        self.regenerate_button = QPushButton("Regenerate section")
        self.regenerate_button.clicked.connect(self.request_regeneration)
        regeneration = QHBoxLayout()
        for text, control in (("Section", self.section), ("Style", self.style), ("Seed", self.seed),
                              ("Density", self.density)):
            regeneration.addWidget(QLabel(text))
            regeneration.addWidget(control)
        regeneration.addWidget(self.keep_edits)
        regeneration.addStretch()
        regeneration.addWidget(self.regenerate_button)

        self.field.changed.connect(self.dirty_changed)
        self.field.message.connect(self.message)
        self.field.pressed.connect(self.note_key)
        self.field.toggle_playback.connect(self.toggle_playback)
        self.field.shift_time.connect(self.nudge)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(self.field, 1)
        layout.addLayout(transport)
        layout.addWidget(self.timeline)
        layout.addLayout(visibility)
        layout.addLayout(regeneration)
        tips = QLabel(
            "Space plays · Drag a target · Click empty space, then W A S D or ← → to add · [ / ] nudge · "
            "Delete removes · Playtest: W A S D or I J K L, arrows for slides · ● marks your edits"
        )
        tips.setObjectName("muted")
        tips.setWordWrap(True)
        layout.addWidget(tips)
        self.set_available(False)

    def set_available(self, available):
        for widget in (self.play, self.difficulty, self.speed, self.loop_a, self.loop_b, self.loop, self.playtest,
                       self.section, self.style, self.seed, self.density, self.keep_edits, self.regenerate_button):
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
        self.set_available(True)
        self.section.blockSignals(True)
        self.section.clear()
        for index, (start, end, name) in enumerate(data.sections, 1):
            self.section.addItem(f"{index} · {name.title()} · {timestamp(round(start))[:-4]}–{timestamp(round(end))[:-4]}")
        self.section.blockSignals(False)
        self.timeline.set_selection(data.sections[0][:2] if data.sections else None)
        for widget in (self.section, self.regenerate_button):
            widget.setEnabled(bool(data.sections))
        self.difficulty.clear()
        for name in document.charts:
            self.difficulty.addItem(name.title(), name)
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

    @property
    def difficulty_name(self):
        return self.difficulty.currentData()

    def change_difficulty(self):
        name = self.difficulty_name
        self.field.set_chart(self.document.charts.get(name) if self.document and name else None)
        self.reset_judge()
        if self.document and name:
            style, seed, self.weights = backend.regeneration_defaults(self.document, name)
            self.style.setCurrentText(style)
            self.seed.setText(str(seed))
            self.density.setValue(self.weights.get("density", backend.PROFILE_WEIGHTS[style]["density"]))

    def style_chosen(self):
        style = self.style.currentText()
        self.density.setValue(self.weights.get("density", backend.PROFILE_WEIGHTS[style]["density"]))

    def show_section(self, index):
        sections = self.data.sections if self.data else []
        self.timeline.set_selection(sections[index][:2] if 0 <= index < len(sections) else None)

    def jump_to_section(self, index):
        if self.data and 0 <= index < len(self.data.sections):
            self.seek(round(self.data.sections[index][0]))

    def request_regeneration(self):
        index = self.section.currentIndex()
        if not self.document or not 0 <= index < len(self.data.sections):
            return
        try:
            seed = int(self.seed.text())
        except ValueError:
            self.message.emit("Enter a whole number for the section seed.")
            return
        start, end, _ = self.data.sections[index]
        self.audio.pause()
        self.regenerate.emit({
            "name": self.difficulty_name, "start": start,
            # The last section owns everything through the end of the audio.
            "end": self.data.duration if index == len(self.data.sections) - 1 else end,
            "style": self.style.currentText(), "seed": seed,
            "weights": {**self.weights, "density": round(self.density.value(), 2)},
            "keep": self.keep_edits.isChecked(),
        })

    def apply_section(self, request, events):
        chart = self.document.charts[request["name"]]
        result = chart.splice(
            events, request["start"], request["end"], request["name"], self.data.duration, request["keep"],
        )
        if chart is self.field.chart:
            self.field.set_chart(chart)
        self.dirty_changed()
        return result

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
            self.reset_judge()
            self.audio.play()
            self.field.setFocus()

    def playback_changed(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.field.playing = playing
        self.play.setText("Pause" if playing else "Play")
        self.anchor = (self.audio.position(), monotonic())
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
        position = round(max(0, min(position, self.data.duration)))
        if self.audio.isSeekable():
            self.pending_seek = None
            self.audio.setPosition(position)
        else:
            self.pending_seek = position
        if self.field.video.isVisible() and self.video.isSeekable():
            self.video.setPosition(position)
        self.anchor = (position, monotonic())
        self.show_position(position)
        self.reset_judge()

    def media_position_changed(self, position):
        if self.pending_seek is None and not self.field.playing:
            self.show_position(position)

    def playback_position(self):
        """The audio clock, smoothed between the backend's coarse updates."""
        position = self.audio.position()
        if not self.field.playing:
            return self.position
        if position != self.anchor[0]:
            self.anchor = (position, monotonic())
        return position + round(min(120, (monotonic() - self.anchor[1]) * 1000 * self.speed.value()))

    def tick(self):
        position = self.playback_position()
        if self.loop.isChecked() and self.loop_span and position >= self.b:
            self.seek(self.a)
            return
        if self.field.video.isVisible() and self.video.isSeekable() and position < self.video.duration():
            if abs(self.video.position() - position) > 140:
                self.video.setPosition(position)
            if self.video.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.video.play()
        if self.judge:
            self.advance_judge(position)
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
            if self.judge:
                self.press(button, self.playback_position())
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
        dirty = bool(self.document and self.document.dirty)
        self.save_button.setEnabled(dirty)
        self.revert_button.setEnabled(dirty)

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
        self.reset_judge()
        if checked:
            self.field.setFocus()
            self.message.emit("Playtest on · Press Play, then W A S D or I J K L, and ← → for slides.")

    def reset_judge(self):
        """Start a fresh practice run from the playhead."""
        self.judge = Judge(self.field.chart, self.position) if self.field.playtest and self.field.chart else None
        self.field.tally = self.judge.summary() if self.judge else ""
        self.field.viewport().update()

    def press(self, button, position):
        result = self.judge.press(button, position)
        if result:
            rating, delta = result
            self.show_feedback(rating, f"{rating}  {delta:+d} ms")
        self.field.tally = self.judge.summary()

    def advance_judge(self, position):
        if self.judge.advance(position, self.field.held):
            self.show_feedback("MISS", "MISS")
        self.field.tally = self.judge.summary()

    def show_feedback(self, rating, text):
        self.field.feedback = text
        self.field.feedback_color = PRESS_COLORS.get(rating, "#fff2ff")
        self.feedback_timer.start()
        self.field.viewport().update()

    def clear_feedback(self):
        self.field.feedback = ""
        self.field.viewport().update()
