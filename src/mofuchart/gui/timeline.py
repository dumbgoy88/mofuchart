"""The shared waveform and beat-grid timeline."""

from math import ceil, floor

from PySide6.QtCore import QLineF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollBar, QSlider, QVBoxLayout, QWidget


def timestamp(ms: int) -> str:
    seconds, fraction = divmod(max(0, ms), 1000)
    return f"{seconds // 60}:{seconds % 60:02d}.{fraction:03d}"


class Track(QWidget):
    seek = Signal(int)
    section = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(126)
        self.setAccessibleName("Waveform and timing grid")
        self.data = None
        self.position = 0
        self.zoom = 1
        self.scroll = 0.0
        self.loop = None
        self.selection = None
        self.setCursor(Qt.CursorShape.CrossCursor)

    def interval(self):
        duration = self.data.duration if self.data else 1
        length = duration / self.zoom
        return (duration - length) * self.scroll, length

    def seek_event(self, event):
        if self.data:
            start, length = self.interval()
            fraction = max(0.0, min(1.0, event.position().x() / self.width()))
            self.seek.emit(round(start + length * fraction))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.data and event.position().y() <= 21:
                start, length = self.interval()
                time = start + length * event.position().x() / max(1, self.width())
                for index, (begin, end, _) in enumerate(self.data.sections):
                    if begin <= time < end:
                        self.section.emit(index)
            self.seek_event(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.seek_event(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        palette = self.palette()
        ink = palette.color(QPalette.ColorRole.Text)
        dark = palette.color(QPalette.ColorRole.Base).lightness() < 110
        painter.fillRect(self.rect(), palette.color(QPalette.ColorRole.Base))
        if self.data is None:
            painter.setPen(ink)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Load audio to see its waveform and timing")
            return

        start, length = self.interval()
        stop = start + length
        width, height = self.width(), self.height()

        def x(time):
            return (time - start) * width / length

        bands = ("#a78ce9", "#51c4cf", "#ed92b4", "#e0b263")
        for index, (begin, end, label) in enumerate(self.data.sections):
            if begin >= stop or end <= start:
                continue
            left, right = max(0, x(begin)), min(width, x(end))
            tint = QColor(bands[index % len(bands)])
            tint.setAlpha(75)
            painter.fillRect(QRectF(left, 0, right - left, height - 19), tint)
            tint.setAlpha(155)
            painter.fillRect(QRectF(left, 0, right - left, 21), tint)
            if right - left > 54:
                painter.setPen(ink if dark else QColor("#1d1830"))
                painter.drawText(QRectF(left + 5, 0, right - left - 5, 21),
                                 Qt.AlignmentFlag.AlignVCenter, label.title())

        if self.loop:
            painter.fillRect(QRectF(x(self.loop[0]), 21, x(self.loop[1]) - x(self.loop[0]), height - 40),
                             QColor(96, 189, 211, 60))
        painter.setPen(QColor("#52526e" if dark else "#ded8ea"))
        beats = [QLineF(x(beat), 22, x(beat), height - 19) for beat in self.data.beats if start <= beat <= stop]
        if beats:
            painter.drawLines(beats)
        painter.setPen(QColor("#777092" if dark else "#a096b4"))
        downbeats = [
            QLineF(x(beat), 21, x(beat), height - 16)
            for beat in self.data.downbeats if start <= beat <= stop
        ]
        if downbeats:
            painter.drawLines(downbeats)

        if self.selection:
            left, right = x(self.selection[0]), x(self.selection[1])
            painter.setPen(QPen(QColor("#ffcce6" if dark else "#b42965"), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(left + 1, 1, max(2, right - left - 2), height - 21))

        peaks = self.data.peaks
        if peaks is not None and len(peaks):
            middle = (height + 2) / 2
            amplitude = (height - 47) / 2
            first = max(0, floor(start * len(peaks) / self.data.duration))
            last = min(len(peaks), ceil(stop * len(peaks) / self.data.duration))
            times = self.data.duration / len(peaks)
            painter.setPen(QColor("#b4a6ff" if dark else "#6551ad"))
            lines = [
                QLineF(x(index * times), middle - high * amplitude, x(index * times),
                       middle - low * amplitude + 1)
                for index, (low, high) in enumerate(peaks[first:last], first)
            ]
            if lines:
                painter.drawLines(lines)

        painter.setPen(QColor("#ff9bc0" if dark else "#b42965"))
        vocal_ticks = [
            QLineF(x(time), height - 26, x(time), height - 19)
            for time in self.data.vocals if start <= time <= stop
        ]
        if vocal_ticks:
            painter.drawLines(vocal_ticks)
        painter.setPen(QPen(QColor("#ef5f9a"), 2))
        painter.drawLine(QLineF(x(self.position), 0, x(self.position), height - 18))
        painter.setPen(ink)
        for index in range(5):
            time = start + length * index / 4
            label = timestamp(round(time))
            left = min(max(3, x(time) - 22), width - painter.fontMetrics().horizontalAdvance(label) - 4)
            painter.drawText(round(left), height - 4, label)


class Timeline(QWidget):
    seek = Signal(int)
    section = Signal(int)

    def __init__(self):
        super().__init__()
        self.track = Track()
        self.track.seek.connect(self.seek)
        self.track.section.connect(self.section)
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(1, 24)
        self.zoom.setFixedWidth(130)
        self.zoom.setAccessibleName("Timeline zoom")
        self.scroll = QScrollBar(Qt.Orientation.Horizontal)
        self.scroll.setRange(0, 1000)
        self.scroll.setAccessibleName("Timeline scroll")
        self.scroll.setEnabled(False)
        self.zoom.valueChanged.connect(self.set_zoom)
        self.scroll.valueChanged.connect(self.set_scroll)
        row = QHBoxLayout()
        row.addWidget(QLabel("Zoom"))
        row.addWidget(self.zoom)
        row.addSpacing(12)
        row.addWidget(self.scroll, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.track)
        layout.addLayout(row)

    def set_data(self, data, reset=True):
        self.track.data = data
        if reset:
            self.track.position = 0
            self.track.loop = None
            self.track.selection = None
            self.scroll.setValue(0)
            self.zoom.setValue(1)
        self.track.update()

    def set_position(self, position):
        self.track.position = position
        self.track.update()

    def set_loop(self, loop):
        self.track.loop = loop
        self.track.update()

    def set_selection(self, selection):
        self.track.selection = selection
        self.track.update()

    def set_zoom(self, value):
        self.track.zoom = value
        self.scroll.setEnabled(value > 1)
        if value > 1 and self.track.data:
            duration = self.track.data.duration
            length = duration / value
            center = self.track.position - length / 2
            self.scroll.setValue(round(1000 * max(0, min(1, center / (duration - length)))))
        self.track.update()

    def set_scroll(self, value):
        self.track.scroll = value / 1000
        self.track.update()
