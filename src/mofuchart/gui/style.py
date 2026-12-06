"""Pastel theme and Mofu's original pixel artwork."""

from PySide6.QtCore import QRect, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPalette
from PySide6.QtWidgets import QWidget


PUPPY = (
    "................",
    "....oo...oo.....",
    "...oppo.oppo....",
    "..opppooopppo...",
    "..oppcccccppo...",
    "..ooocccccooo...",
    "...occccccco....",
    "...ocdcccdco....",
    "...ocbcmcbco....",
    "....occucco.....",
    ".....ooooo......",
    "....ocllcco.....",
    "...oocccccoo....",
    "...ococccoco....",
    "....oo...oo.....",
    "................",
)
PIXELS = {
    "o": "#4c315e", "p": "#b692d9", "c": "#fff1df", "d": "#382838",
    "b": "#f2aac4", "m": "#63506c", "u": "#db7eaa", "l": "#82d6de",
}


def paint_puppy(painter, left, top, size, state, frame):
    for y, row in enumerate(PUPPY):
        for x, code in enumerate(row):
            if code == ".":
                continue
            color = PIXELS[code]
            if code == "d" and (state == "happy" or (state == "idle" and frame % 12 == 11)):
                painter.fillRect(left + x * size, top + y * size + size // 2, size, size // 2,
                                 QColor(color))
            else:
                if code == "u" and state == "sad":
                    color = PIXELS["o"]
                painter.fillRect(left + x * size, top + y * size, size, size, QColor(color))
    if state == "sad":
        painter.fillRect(left + 11 * size, top + 9 * size, size, size * 2, QColor("#80cbe5"))
    elif state in ("thinking", "working", "happy"):
        colors = {"thinking": "#b797ec", "working": "#6cccd8", "happy": "#ef82aa"}
        color = QColor(colors[state])
        for index in range(3):
            if state == "happy" or (frame + index) % 3 != 0:
                x = left + (13 + index) * size
                y = top + (2 - index % 2) * size
                painter.fillRect(x, y - size, size, 3 * size, color)
                painter.fillRect(x - size, y, 3 * size, size, color)


class Mascot(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(86, 78)
        self.setAccessibleName("Mofu, the chart studio's puppy")
        self.state = "idle"
        self.frame = 0
        timer = QTimer(self, interval=165)
        timer.timeout.connect(self.advance)
        timer.start()

    def advance(self):
        self.frame += 1
        self.update()

    def set_state(self, state):
        self.state = state
        self.frame = 0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        gradient = QLinearGradient(3, 3, 82, 75)
        gradient.setColorAt(0, QColor("#fbd5e9"))
        gradient.setColorAt(1, QColor("#d8d1fa"))
        painter.setBrush(gradient)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRect(2, 2, 82, 74), 19, 19)
        bob = 3 if self.frame % 4 < 2 and self.state in ("working", "happy") else 0
        paint_puppy(painter, 12, 8 - bob, 4, self.state, self.frame)


class Cover(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(132, 132)
        self.setAccessibleName("Album artwork")
        self.image = None

    def set_image(self, image):
        self.image = image
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.image and not self.image.isNull():
            scaled = self.image.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                       Qt.TransformationMode.SmoothTransformation)
            painter.drawImage((self.width() - scaled.width()) // 2, (self.height() - scaled.height()) // 2, scaled)
            return
        gradient = QLinearGradient(0, 0, 132, 132)
        for position, color in ((0, "#f8c6dd"), (0.54, "#ddd0ff"), (1, "#adf0ed")):
            gradient.setColorAt(position, QColor(color))
        painter.fillRect(self.rect(), gradient)
        painter.setBrush(QColor(255, 255, 255, 94))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRect(13, 13, 106, 106))
        painter.drawEllipse(QRect(39, 39, 54, 54))
        painter.setPen(QColor("#5b417d"))
        painter.setFont(QFont("Noto Sans CJK JP", 33, 700))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "♪")


def apply_theme(widget, dark):
    colors = {
        "bg": "#201a31", "panel": "#2d2540", "field": "#342b4a", "ink": "#f3eafa",
        "muted": "#c1b3d1", "line": "#514565", "accent": "#efaacb", "secondary": "#c5b5ff",
        "highlight": "#564471", "track": "#4c415e",
    } if dark else {
        "bg": "#f7f2fc", "panel": "#fffbff", "field": "#f9f5fd", "ink": "#332748",
        "muted": "#635674", "line": "#e2d7ee", "accent": "#edb6d8", "secondary": "#9b7ed0",
        "highlight": "#f1e3fa", "track": "#eaddf1",
    }
    palette = QPalette()
    for role, name in (
        (QPalette.ColorRole.Window, "bg"), (QPalette.ColorRole.Base, "field"),
        (QPalette.ColorRole.WindowText, "ink"), (QPalette.ColorRole.Text, "ink"),
        (QPalette.ColorRole.ButtonText, "ink"), (QPalette.ColorRole.Highlight, "highlight"),
        (QPalette.ColorRole.HighlightedText, "ink"),
    ):
        palette.setColor(role, QColor(colors[name]))
    widget.setPalette(palette)
    widget.setStyleSheet("""
        QWidget { color: %(ink)s; }
        QMainWindow, QWidget#page { background: %(bg)s; }
        QFrame#card { background: %(panel)s; border: 1px solid %(line)s; border-radius: 16px; }
        QFrame#drop { background: %(field)s; border: 1px dashed %(secondary)s; border-radius: 12px; }
        QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: 0; }
        QLabel#brand { font-size: 31px; font-weight: 800; }
        QLabel#heading { font-size: 16px; font-weight: 700; }
        QLabel#muted { color: %(muted)s; }
        QTabWidget::pane { border: 0; }
        QTabBar::tab { padding: 9px 15px; margin-right: 5px; border-radius: 10px; color: %(muted)s; }
        QTabBar::tab:selected { background: %(highlight)s; color: %(ink)s; font-weight: 700; }
        QTabBar::tab:hover { background: %(highlight)s; }
        QPushButton, QToolButton { background: %(panel)s; border: 1px solid %(line)s;
            border-radius: 9px; padding: 6px 11px; }
        QPushButton:hover, QToolButton:hover { background: %(highlight)s; }
        QPushButton#primary { background: %(accent)s; color: #3d2043; border-color: %(accent)s;
            font-weight: 700; padding: 7px 15px; }
        QPushButton#primary:hover { background: #f8c5e5; }
        QPushButton:disabled, QPushButton#primary:disabled { color: %(muted)s; background: %(field)s;
            border-color: %(line)s; }
        QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget, QTextBrowser, QPlainTextEdit {
            background: %(field)s; border: 1px solid %(line)s; border-radius: 8px; padding: 4px 6px; }
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPushButton:focus {
            border-color: %(secondary)s; }
        QCheckBox { spacing: 5px; }
        QSlider::groove:horizontal { background: %(track)s; height: 5px; border-radius: 2px; }
        QSlider::sub-page:horizontal { background: %(secondary)s; border-radius: 2px; }
        QSlider::handle:horizontal { background: %(accent)s; border: 1px solid %(secondary)s;
            width: 13px; margin: -5px 0; border-radius: 7px; }
        QScrollBar:horizontal { background: %(track)s; height: 9px; border-radius: 4px; }
        QScrollBar:vertical { background: %(track)s; width: 9px; border-radius: 4px; }
        QScrollBar::handle { background: %(secondary)s; min-width: 20px; min-height: 20px; border-radius: 4px; }
        QScrollBar::handle:disabled { background: %(track)s; }
        QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
        QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
        QProgressBar { border: 0; background: %(track)s; border-radius: 4px; }
        QProgressBar::chunk { background: %(secondary)s; border-radius: 4px; }
    """ % colors)
