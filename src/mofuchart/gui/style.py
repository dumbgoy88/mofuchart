"""Pastel light and dark themes, and Mofu's original pixel artwork."""

from pathlib import Path

from PySide6.QtCore import QRect, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication, QWidget


ASSETS = Path(__file__).resolve().parent / "assets"

# Left half of a front-facing, sitting puppy. The right half is its mirror.
PUPPY_HALF = (
    "............",
    ".......ooooo",
    ".....oocccww",
    "...ooocccccw",
    "..oeeeocccww",
    ".oeeeeoccccw",
    ".oeeeeocdhcc",
    "oeeeeeocddcc",
    "oeeeeeocddcw",
    "oeeeeobcccww",
    "oeeeeobcwwnn",
    ".oeeeoccwwwn",
    "..oooocwwmwm",
    ".....oocwwuu",
    "......oollll",
    ".....occcwgg",
    "....occcwwww",
    "....ococwwww",
    "...occoccwoc",
    "...owwoowwoc",
    "....oooooooo",
)
PUPPY = tuple(row + row[::-1] for row in PUPPY_HALF)
# The tail sits behind the right side of the body; two raised frames wag it.
TAILS = {
    "up": ((20, 12, ("..oo.", ".owwo", ".occo", "occo.", "occo.", "occo.", "occo.", ".oo.."))),
    "out": ((20, 14, ("..ooo.", ".occwo", "occcwo", "occoo.", "occo..", ".oo..."))),
    "down": ((20, 17, ("oooo..", "occco.", ".occwo", "..oooo"))),
}
PIXELS = {
    "o": "#4c315e", "e": "#c98a62", "c": "#f6d3a6", "w": "#fff6ea", "d": "#33233a", "h": "#ffffff",
    "n": "#33233a", "m": "#7a4a62", "u": "#ff7fa8", "b": "#f6a9bd", "l": "#59c3d6", "g": "#ffd45e",
}
EYES = (8, 14)  # Left column of each two-pixel eye.
STATES = ("idle", "thinking", "working", "happy", "sad")


def paint_puppy(painter, left, top, size, state, frame):
    def block(x, y, color, width=1, height=1):
        painter.fillRect(left + x * size, top + y * size, width * size, height * size, QColor(color))

    def sprite(x0, y0, rows):
        for y, row in enumerate(rows):
            for x, code in enumerate(row):
                if code != ".":
                    block(x0 + x, y0 + y, PIXELS[code])

    wag = {"idle": frame // 5 % 2, "working": frame % 2, "happy": frame % 2, "thinking": 0, "sad": 0}[state]
    sprite(*TAILS["down" if state == "sad" else ("out" if wag else "up")])
    sprite(0, 0, PUPPY)

    blinking = state == "idle" and frame % 24 >= 22
    for x in EYES:
        if state == "happy" or blinking:
            block(x, 6, PIXELS["c"], 2, 3)
            if blinking:
                block(x, 7, PIXELS["d"], 2)
            else:  # Closed, smiling eyes.
                block(x, 7, PIXELS["d"], 2)
                block(x - 1, 8, PIXELS["d"])
                block(x + 2, 8, PIXELS["d"])
        elif state == "sad":
            block(x, 6, PIXELS["c"], 2)
            block(x + (0 if x > 12 else 1), 5, PIXELS["o"])
        elif state == "thinking":
            block(x, 6, PIXELS["c"], 2, 3)
            block(x, 6, PIXELS["d"], 2, 2)
            block(x + 1, 6, PIXELS["h"])
    if state == "sad":
        block(10, 13, PIXELS["w"], 4)  # No tongue.
        block(8, 9, "#6fc4ea", 1, 2)
    elif state == "happy":
        block(11, 14, PIXELS["u"], 2)

    if state == "thinking":
        for index, (x, y, side) in enumerate(((20, 4, 1), (22, 2, 2), (24, -1, 3))):
            if frame // 3 % 4 > index:
                block(x, y, "#a98be0", side, side)
    elif state in ("working", "happy"):
        color = "#4fc0d0" if state == "working" else "#ef6f9f"
        for index, (x, y) in enumerate(((23, 1), (1, 1), (25, 7))):
            if state == "happy" or (frame + index) % 3 != 0:
                block(x, y - 1, color, 1, 3)
                block(x - 1, y, color, 3, 1)


def puppy_icon() -> QIcon:
    pixmap = QPixmap(112, 112)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    paint_puppy(painter, 4, 14, 4, "idle", 0)
    painter.end()
    return QIcon(pixmap)


class Mascot(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(96, 80)
        self.setAccessibleName("Mofu, the chart studio's puppy")
        self.state = "idle"
        self.frame = 0
        self.dark = False
        timer = QTimer(self, interval=165)
        timer.timeout.connect(self.advance)
        timer.start()

    def advance(self):
        self.frame += 1
        self.update()

    def set_state(self, state):
        self.state = state
        self.frame = 0
        self.setToolTip(f"Mofu is {state}")
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        gradient = QLinearGradient(3, 3, 92, 77)
        gradient.setColorAt(0, QColor("#6a4a78" if self.dark else "#fbd5e9"))
        gradient.setColorAt(1, QColor("#3d4a7a" if self.dark else "#d8d1fa"))
        painter.setBrush(gradient)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRect(2, 2, 92, 76), 20, 20)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        bob = 2 if self.frame % 4 < 2 and self.state in ("working", "happy") else 0
        paint_puppy(painter, 9, 10 - bob, 3, self.state, self.frame)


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


THEMES = {
    False: {
        "bg": "#f7f2fc", "panel": "#fffbff", "field": "#f9f5fd", "ink": "#332748",
        "muted": "#635674", "line": "#e2d7ee", "accent": "#edb6d8", "secondary": "#9b7ed0",
        "highlight": "#f1e3fa", "track": "#eaddf1", "hover": "#f8c5e5",
    },
    True: {  # Dark lavender over navy, with the same pastel accents.
        "bg": "#19182d", "panel": "#242140", "field": "#2d2a4d", "ink": "#f1eafc",
        "muted": "#b9aed4", "line": "#46406b", "accent": "#f0aed0", "secondary": "#b7a4fb",
        "highlight": "#443a6c", "track": "#39345c", "hover": "#f8c5e5",
    },
}


def palette(colors) -> QPalette:
    result = QPalette()
    roles = QPalette.ColorRole
    for role, name in (
        (roles.Window, "bg"), (roles.WindowText, "ink"), (roles.Base, "field"), (roles.AlternateBase, "panel"),
        (roles.Text, "ink"), (roles.Button, "panel"), (roles.ButtonText, "ink"), (roles.Highlight, "highlight"),
        (roles.HighlightedText, "ink"), (roles.ToolTipBase, "panel"), (roles.ToolTipText, "ink"),
        (roles.PlaceholderText, "muted"), (roles.Link, "secondary"), (roles.Light, "highlight"),
        (roles.Midlight, "track"), (roles.Mid, "line"), (roles.Dark, "line"), (roles.Shadow, "bg"),
    ):
        result.setColor(role, QColor(colors[name]))
    for role in (roles.WindowText, roles.Text, roles.ButtonText):
        result.setColor(QPalette.ColorGroup.Disabled, role, QColor(colors["muted"]))
    return result


def apply_theme(dark: bool):
    """Theme the whole application, including dialogs, popups, and tooltips."""
    app = QApplication.instance()
    variant = "dark" if dark else "light"
    colors = {
        **THEMES[bool(dark)],
        "up": (ASSETS / f"up-{variant}.svg").as_posix(),
        "down": (ASSETS / f"down-{variant}.svg").as_posix(),
        "check": (ASSETS / f"check-{variant}.svg").as_posix(),
    }
    app.setPalette(palette(colors))
    app.setStyleSheet("""
        QWidget { color: %(ink)s; }
        QMainWindow, QWidget#page, QDialog, QMessageBox { background: %(bg)s; }
        QFrame#card { background: %(panel)s; border: 1px solid %(line)s; border-radius: 16px; }
        QFrame#drop { background: %(field)s; border: 1px dashed %(secondary)s; border-radius: 12px; }
        QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: 0; }
        QLabel#brand { font-size: 31px; font-weight: 800; }
        QLabel#heading { font-size: 16px; font-weight: 700; }
        QLabel#muted { color: %(muted)s; }
        QToolTip { background: %(panel)s; color: %(ink)s; border: 1px solid %(secondary)s; padding: 4px; }
        QTabWidget::pane { border: 0; background: transparent; }
        QTabWidget > QStackedWidget, QTabWidget > QStackedWidget > QWidget { background: transparent; }
        QTabBar { background: transparent; }
        QTabBar::tab { background: transparent; border: 0; padding: 9px 15px; margin-right: 5px;
            border-radius: 10px; color: %(muted)s; }
        QTabBar::tab:selected { background: %(highlight)s; color: %(ink)s; font-weight: 700; }
        QTabBar::tab:hover { background: %(highlight)s; }
        QPushButton, QToolButton { background: %(panel)s; border: 1px solid %(line)s;
            border-radius: 9px; padding: 6px 11px; }
        QPushButton:hover, QToolButton:hover { background: %(highlight)s; }
        QPushButton:checked { background: %(highlight)s; }
        QPushButton#primary { background: %(accent)s; color: #3d2043; border-color: %(accent)s;
            font-weight: 700; padding: 7px 15px; }
        QPushButton#primary:hover { background: %(hover)s; }
        QPushButton:disabled, QPushButton#primary:disabled { color: %(muted)s; background: %(field)s;
            border-color: %(line)s; }
        QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget, QTextBrowser, QPlainTextEdit,
        QTableWidget { background: %(field)s; border: 1px solid %(line)s; border-radius: 8px; padding: 4px 6px;
            selection-background-color: %(highlight)s; selection-color: %(ink)s; }
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPushButton:focus {
            border-color: %(secondary)s; }
        QComboBox { padding-right: 22px; }
        QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: center right; width: 20px;
            border: 0; }
        QComboBox::down-arrow { image: url("%(down)s"); width: 10px; height: 10px; }
        QComboBox QAbstractItemView { background: %(panel)s; border: 1px solid %(line)s;
            selection-background-color: %(highlight)s; selection-color: %(ink)s; outline: 0; }
        QSpinBox, QDoubleSpinBox { padding-right: 20px; }
        QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border;
            subcontrol-position: top right; width: 18px; border: 0; }
        QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border;
            subcontrol-position: bottom right; width: 18px; border: 0; }
        QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url("%(up)s"); width: 9px; height: 9px; }
        QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url("%(down)s"); width: 9px; height: 9px; }
        QTableWidget { alternate-background-color: %(panel)s; }
        QTableWidget::item:selected { background: %(highlight)s; color: %(ink)s; }
        QHeaderView { background: transparent; }
        QHeaderView::section { background: %(highlight)s; color: %(ink)s; border: 0; padding: 5px 3px;
            font-weight: 700; }
        QCheckBox { spacing: 5px; }
        QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid %(secondary)s; border-radius: 4px;
            background: %(field)s; }
        QCheckBox::indicator:checked { background: %(secondary)s; image: url("%(check)s"); }
        QCheckBox::indicator:disabled { border-color: %(line)s; }
        QCheckBox::indicator:checked:disabled { background: %(line)s; }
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
