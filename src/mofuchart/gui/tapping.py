"""Tap tab: play the song (optionally slowed) and tap notes with keys or a controller."""

import hashlib
import os
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from ..analysis import cache_directory
from ..audio import ffmpeg
from ..difficulty import DIFFICULTIES
from ..taps import Press, TapGuide, calibrate, presses_to_taps

SPEEDS = (1., .75, .6, .5)
# Project Heartbeat's default keyboard layout: W A S D and I J K L map to
# triangle, square, cross, circle. Space lets MofuChart choose the button.
KEYS = {
    Qt.Key.Key_W: 0, Qt.Key.Key_A: 1, Qt.Key.Key_S: 2, Qt.Key.Key_D: 3,
    Qt.Key.Key_I: 0, Qt.Key.Key_J: 1, Qt.Key.Key_K: 2, Qt.Key.Key_L: 3,
    Qt.Key.Key_Up: 0, Qt.Key.Key_Left: 1, Qt.Key.Key_Down: 2, Qt.Key.Key_Right: 3,
    Qt.Key.Key_Space: None,
}
FACE_COLORS = ("#3ddc84", "#e86ad5", "#5aa9ff", "#ff6b5e")
AUTO_COLOR = "#f2c14e"
METRONOME_BPM = 100
METRONOME_CLICKS = 16
METRONOME_LEAD = 1.2


def guide_directory() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "mofuchart" / "taps"


def audio_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def guide_file(path: Path, digest: str | None = None) -> Path:
    return guide_directory() / f"{digest or audio_digest(path)}.json"


def playback_file(source: Path, rate: float, digest: str) -> Path:
    """Decode (and time-stretch, keeping pitch) to WAV for sample-accurate playback."""
    target = cache_directory() / f"tap-{digest[:16]}-{round(rate * 100)}.wav"
    if not target.is_file():
        filters = ["-filter:a", f"atempo={rate:g}"] if rate != 1 else []
        temporary = target.with_suffix(".tmp.wav")
        ffmpeg(["-loglevel", "error", "-y", "-i", str(source.resolve()), "-map", "0:a:0", *filters,
                "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(temporary)])
        temporary.replace(target)
    return target


def metronome_file() -> tuple[Path, list[float]]:
    rate = 44100
    period = 60 / METRONOME_BPM
    clicks = [METRONOME_LEAD + i * period for i in range(METRONOME_CLICKS)]
    target = cache_directory() / f"tap-metronome-{METRONOME_BPM}-{METRONOME_CLICKS}.wav"
    if not target.is_file():
        import soundfile as sf

        samples = np.zeros(int((clicks[-1] + 1.) * rate), dtype=np.float32)
        n = np.arange(int(.03 * rate))
        for i, start in enumerate(clicks):
            pitch = 1760 if i % 4 == 0 else 1320
            click = .6 * np.sin(2 * np.pi * pitch * n / rate) * np.exp(-n / (.008 * rate))
            samples[int(start * rate):int(start * rate) + len(n)] += click.astype(np.float32)
        target.parent.mkdir(parents=True, exist_ok=True)
        sf.write(target, samples, rate, subtype="PCM_16")
    return target, clicks


class PlaybackClock:
    """Media time from the wall clock, anchored by the player's position reports.

    Position reports arrive in bursts and quantized; the median offset between
    reported position and the wall clock is a stable estimate of the media
    clock without the reports' jitter.
    """

    def __init__(self, size=48):
        self.offsets = deque(maxlen=size)

    def reset(self):
        self.offsets.clear()

    def report(self, position_ms: int, now: float | None = None):
        now = time.perf_counter() if now is None else now
        self.offsets.append(position_ms / 1000 - now)

    def media_time(self, now: float) -> float | None:
        if not self.offsets:
            return None
        return now + float(np.median(self.offsets))


def controller_faces(pygame):
    """SDL's standard pad layout: north triangle, west square, south cross, east circle."""
    return {
        pygame.CONTROLLER_BUTTON_Y: 0, pygame.CONTROLLER_BUTTON_X: 1,
        pygame.CONTROLLER_BUTTON_A: 2, pygame.CONTROLLER_BUTTON_B: 3,
        pygame.CONTROLLER_BUTTON_DPAD_UP: 0, pygame.CONTROLLER_BUTTON_DPAD_LEFT: 1,
        pygame.CONTROLLER_BUTTON_DPAD_DOWN: 2, pygame.CONTROLLER_BUTTON_DPAD_RIGHT: 3,
        pygame.CONTROLLER_BUTTON_LEFTSHOULDER: None, pygame.CONTROLLER_BUTTON_RIGHTSHOULDER: None,
    }


class ControllerInput(QObject):
    """Poll game controllers through SDL on a background thread (no window)."""

    pressed = Signal(object, bool, float, object)  # face or None, down, time, physical key
    status = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self.run, name="mofuchart-controller", daemon=True)
            self.thread.start()

    def stop(self):
        self.stop_event.set()

    def run(self):
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"
        try:
            import pygame
            from pygame._sdl2 import controller

            pygame.display.init()
            pygame.joystick.init()
            controller.init()
        except Exception as exc:  # noqa: BLE001 - optional input device
            self.status.emit(f"Controller unavailable ({exc})")
            return
        faces = controller_faces(pygame)
        pads = {}
        triggers = {}
        self.status.emit("No controller connected")
        while not self.stop_event.is_set():
            for event in pygame.event.get():
                now = time.perf_counter()
                if event.type == pygame.CONTROLLERDEVICEADDED:
                    try:
                        pad = controller.Controller(event.device_index)
                    except Exception:  # noqa: BLE001
                        continue
                    pads[pad.as_joystick().get_instance_id()] = pad
                    self.status.emit(f"Controller: {pad.name}")
                elif event.type == pygame.CONTROLLERDEVICEREMOVED:
                    pads.pop(event.instance_id, None)
                    self.status.emit(f"Controller: {next(iter(pads.values())).name}" if pads
                                     else "No controller connected")
                elif event.type in (pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP):
                    if event.button in faces:
                        self.pressed.emit(faces[event.button], event.type == pygame.CONTROLLERBUTTONDOWN, now,
                                          ("pad", event.instance_id, event.button))
                elif event.type == pygame.CONTROLLERAXISMOTION and event.axis in (
                        pygame.CONTROLLER_AXIS_TRIGGERLEFT, pygame.CONTROLLER_AXIS_TRIGGERRIGHT):
                    down = event.value > 16000
                    if triggers.get(event.axis, False) != down:
                        triggers[event.axis] = down
                        self.pressed.emit(None, down, now, ("pad", event.instance_id, "axis", event.axis))
            time.sleep(.001)
        for pad in pads.values():
            pad.quit()


class TapLane(QWidget):
    """Scrolling lane around the playhead, with an overview of covered ranges."""

    seek = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.duration = 1.
        self.position = 0.
        self.guide = TapGuide()
        self.live = []
        self.beats = np.array([])
        self.span = 4.
        self.automatic = False

    def set_state(self, duration, position, guide, live, beats=None):
        self.duration, self.position, self.guide, self.live = max(duration, 1e-3), position, guide, live
        if beats is not None:
            self.beats = np.asarray(beats)
        self.update()

    def mousePressEvent(self, event):
        if event.position().y() > self.height() - 34:
            self.seek.emit(max(0., event.position().x() / max(1, self.width()) * self.duration))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        lane = QRectF(0, 6, width, height - 52)
        painter.fillRect(lane, QColor("#1d1b26"))
        left = self.position - self.span * .35

        def x(t):
            return (t - left) / self.span * width

        for start, end in self.guide.covered:
            painter.fillRect(QRectF(x(start), lane.top(), x(end) - x(start), lane.height()), QColor(255, 255, 255, 14))
        painter.setPen(QPen(QColor(255, 255, 255, 40), 1))
        for beat in self.beats[(self.beats >= left) & (self.beats <= left + self.span)]:
            painter.drawLine(QPointF(x(beat), lane.top()), QPointF(x(beat), lane.bottom()))
        rows = lane.height() / 5

        def draw(tap, alpha):
            faces = (None,) if self.automatic or not tap.buttons else tap.buttons
            for face in faces:
                row = 4 if face is None else face
                color = QColor(AUTO_COLOR if face is None else FACE_COLORS[face])
                color.setAlpha(alpha)
                y = lane.top() + rows * (row + .5)
                end = x(tap.release) if tap.release is not None else x(tap.time)
                if end - x(tap.time) > 10:
                    painter.fillRect(QRectF(x(tap.time), y - 4, end - x(tap.time), 8), color)
                painter.setBrush(color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(x(tap.time), y), 7, 7)
                if tap.multi > 1 and len(faces) < tap.multi:
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(color, 2))
                    painter.drawEllipse(QPointF(x(tap.time), y), 11, 11)

        for row, name in enumerate(("△", "□", "✕", "○", "auto")):
            color = QColor(AUTO_COLOR if row == 4 else FACE_COLORS[row])
            color.setAlpha(170)
            painter.setPen(color)
            painter.drawText(QRectF(6, lane.top() + rows * row, 40, rows), Qt.AlignmentFlag.AlignVCenter, name)
        for tap in self.guide.taps:
            if left - 1 <= tap.time <= left + self.span:
                draw(tap, 150)
        for tap in self.live:
            if left - 1 <= tap.time <= left + self.span:
                draw(tap, 255)
        painter.setPen(QPen(QColor("#ffffff"), 2))
        painter.drawLine(QPointF(x(self.position), lane.top()), QPointF(x(self.position), lane.bottom()))
        # Overview: whole song, covered ranges and playhead.
        bar = QRectF(0, height - 30, width, 22)
        painter.fillRect(bar, QColor("#2a2735"))
        for start, end in self.guide.covered:
            painter.fillRect(QRectF(start / self.duration * width, bar.top(), (end - start) / self.duration * width,
                                    bar.height()), QColor("#7f5af0"))
        painter.setPen(QPen(QColor("#ffffff"), 2))
        px = self.position / self.duration * width
        painter.drawLine(QPointF(px, bar.top()), QPointF(px, bar.bottom()))


class TapPage(QWidget):
    """Record taps while the song plays; save them as a tap guide per audio file."""

    generate_requested = Signal()

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.audio_path = None
        self.digest = None
        self.guide = TapGuide()
        self.history = []
        self.beats = []
        self.duration = 1.
        self.rate = 1.
        self.presses = []
        self.held = {}
        self.mode = None  # None, "take" or "calibrate"
        self.take_start = 0.
        self.clicks = []
        self.clock = PlaybackClock()
        self.latency = float(settings.value("tap_latency", 0.)) if settings.value("tap_latency") else None

        self.player = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output)
        self.player.positionChanged.connect(self.position_changed)
        self.player.mediaStatusChanged.connect(self.media_status)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        intro = QLabel(
            "Play the song and tap where notes belong. W A S D, I J K L or the arrow keys pick triangle, square, "
            "cross and circle; Space lets MofuChart choose (Buttons: Automatic makes every key automatic). On a controller, use the face buttons or d-pad, and "
            "the shoulder buttons or triggers for automatic. Press two buttons together for a multi; hold for a "
            "hold note. Each take replaces the taps in the range it covers. Untapped parts stay automatic.")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        layout.addWidget(intro)

        row = QHBoxLayout()
        self.song = QLabel("Choose a song in Song studio first.")
        self.song.setObjectName("heading")
        row.addWidget(self.song, 1)
        row.addWidget(QLabel("Speed"))
        self.speed = QComboBox()
        for rate in SPEEDS:
            self.speed.addItem(f"{round(rate * 100)}%", rate)
        row.addWidget(self.speed)
        row.addWidget(QLabel("Taps are the full chart for"))
        self.target = QComboBox()
        for name in DIFFICULTIES:
            self.target.addItem(name.title(), name)
        self.target.setCurrentIndex(self.target.findData("extreme"))
        self.target.currentIndexChanged.connect(self.options_changed)
        row.addWidget(self.target)
        row.addWidget(QLabel("Buttons"))
        self.use_buttons = QComboBox()
        self.use_buttons.addItem("As pressed", True)
        # Fast streams are played alternating d-pad and face buttons; any key
        # then just means "a note here".
        self.use_buttons.addItem("Automatic (any button)", False)
        self.use_buttons.setToolTip("Automatic: every key and controller button just places a note, so you can "
                                    "alternate d-pad and face buttons on fast notes. MofuChart picks the buttons. "
                                    "Pressing two at once still asks for a multi.")
        self.use_buttons.setCurrentIndex(0 if settings.value("tap_use_buttons", "true") in (True, "true") else 1)
        self.use_buttons.currentIndexChanged.connect(self.options_changed)
        row.addWidget(self.use_buttons)
        layout.addLayout(row)

        self.lane = TapLane()
        self.lane.automatic = not self.use_buttons.currentData()
        self.lane.seek.connect(self.seek_song)
        layout.addWidget(self.lane, 1)

        controls = QHBoxLayout()
        self.calibrate_button = self.make_button("Calibrate…", self.start_calibration)
        self.play_button = self.make_button("▶ Tap from here", self.toggle_take, primary=True)
        self.back_button = self.make_button("⟲ 5 s", lambda: self.seek_song(self.lane.position - 5))
        self.undo_button = self.make_button("Undo take", self.undo)
        self.clear_button = self.make_button("Clear all taps", self.clear_all)
        self.generate_button = self.make_button("Generate with taps", self.generate_requested.emit, primary=True)
        for control in (self.calibrate_button, self.back_button, self.play_button, self.undo_button,
                        self.clear_button):
            controls.addWidget(control)
        controls.addStretch(1)
        self.use_taps = QCheckBox("Use taps when generating")
        self.use_taps.setChecked(True)
        controls.addWidget(self.use_taps)
        controls.addWidget(self.generate_button)
        layout.addLayout(controls)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(line)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.controller_status = "Controller: starting…"

        self.controller = ControllerInput(self)
        self.controller.pressed.connect(self.controller_press)
        self.controller.status.connect(self.set_controller_status)
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.refresh)
        self.update_status()

    @staticmethod
    def make_button(text, callback, primary=False):
        control = QPushButton(text)
        control.clicked.connect(callback)
        control.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space taps instead of clicking.
        if primary:
            control.setObjectName("primary")
        return control

    # Song and guide ---------------------------------------------------------

    def set_song(self, path: Path | None, media=None):
        self.stop()
        self.audio_path, self.digest = path, None
        self.guide, self.history = TapGuide(), []
        if path is None or not path.is_file():
            self.song.setText("Choose a song in Song studio first.")
        else:
            self.song.setText(path.name)
            self.digest = audio_digest(path)
            file = guide_file(path, self.digest)
            if file.is_file():
                try:
                    self.guide = TapGuide.load(file)
                except (OSError, ValueError, KeyError):
                    self.guide = TapGuide()
            self.target.setCurrentIndex(max(0, self.target.findData(self.guide.target)))
            if self.guide.taps:
                self.use_buttons.setCurrentIndex(0 if self.guide.use_buttons else 1)
        self.lane.automatic = not self.use_buttons.currentData()
        if media is not None:
            self.set_media(media)
        self.refresh()

    def set_media(self, media):
        self.duration = media.timeline.duration / 1000
        self.beats = [beat / 1000 for beat in media.timeline.beats]
        self.refresh()

    def guide_path(self) -> Path | None:
        if not self.use_taps.isChecked() or self.digest is None or not self.guide.taps:
            return None
        return guide_file(self.audio_path, self.digest)

    def save(self):
        if self.digest is not None:
            self.guide.target = self.target.currentData()
            self.guide.use_buttons = self.use_buttons.currentData()
            self.guide.save(guide_file(self.audio_path, self.digest))

    def options_changed(self, *_):
        self.settings.setValue("tap_use_buttons", bool(self.use_buttons.currentData()))
        self.lane.automatic = not self.use_buttons.currentData()
        self.lane.update()
        if self.guide.taps:
            self.save()
        self.update_status()

    def undo(self):
        if self.history:
            self.guide = self.history.pop()
            self.save()
            self.refresh()

    def clear_all(self):
        if self.guide.taps:
            self.history.append(TapGuide.from_json(self.guide.to_json()))
            self.guide.clear(0., self.duration + 1)
            self.save()
            self.refresh()

    # Playback ---------------------------------------------------------------

    def start_calibration(self):
        if self.mode:
            self.stop()
            return
        path, self.clicks = metronome_file()
        self.begin("calibrate", path, 1., 0.)

    def toggle_take(self):
        if self.mode:
            self.stop()
            return
        if self.audio_path is None:
            self.status.setText("Choose a song in Song studio first.")
            return
        rate = self.speed.currentData()
        self.status.setText("Preparing audio…")
        QApplication.processEvents()
        try:
            path = playback_file(self.audio_path, rate, self.digest)
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.status.setText(f"Could not prepare audio: {exc}")
            return
        self.begin("take", path, rate, max(0., self.lane.position))

    def begin(self, mode, path, rate, start):
        self.mode, self.rate, self.take_start = mode, rate, start
        self.presses, self.held = [], {}
        self.clock.reset()
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.setPosition(round(start / rate * 1000))
        self.player.play()
        QApplication.instance().installEventFilter(self)
        self.controller.start()
        self.timer.start()
        self.play_button.setText("■ Stop")
        self.calibrate_button.setText("■ Stop" if mode == "calibrate" else "Calibrate…")

    def stop(self):
        if not self.mode:
            return
        now = time.perf_counter()
        media_now = self.clock.media_time(now)
        mode, self.mode = self.mode, None
        self.player.pause()
        QApplication.instance().removeEventFilter(self)
        self.timer.stop()
        self.play_button.setText("▶ Tap from here")
        self.calibrate_button.setText("Calibrate…")
        for key, button in list(self.held.items()):  # Close presses still held at stop.
            self.presses.append(Press(media_now or 0., button, False, key))
        if mode == "calibrate":
            delay = calibrate(self.clicks, [p.time for p in self.presses if p.down])
            if delay is None:
                self.status.setText("Calibration needs at least four taps on the clicks. Try again.")
            else:
                self.latency = delay
                self.settings.setValue("tap_latency", delay)
                self.update_status(f"Calibrated: your taps land {round(delay * 1000)} ms after the click.")
            return
        end = (media_now - (self.latency or 0.)) * self.rate if media_now is not None else self.take_start
        taps = presses_to_taps(self.presses, self.latency or 0., self.rate)
        if end > self.take_start + .2:
            self.history.append(TapGuide.from_json(self.guide.to_json()))
            self.guide.record(self.take_start, end, taps)
            self.save()
        self.lane.position = max(0., end)
        self.refresh()

    def seek_song(self, seconds):
        if self.mode:
            return
        self.lane.position = min(max(0., seconds), self.duration)
        self.refresh()

    def position_changed(self, position):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.clock.report(position)

    def media_status(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self.mode:
            self.stop()

    # Input ------------------------------------------------------------------

    def eventFilter(self, watched, event):
        if self.mode and event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            key = Qt.Key(event.key())
            if key == Qt.Key.Key_Escape and event.type() == QEvent.Type.KeyPress:
                self.stop()
                return True
            if key in KEYS:
                if not event.isAutoRepeat():
                    self.press(KEYS[key], event.type() == QEvent.Type.KeyPress, time.perf_counter(), ("key", int(key)))
                return True
        return super().eventFilter(watched, event)

    def controller_press(self, button, down, now, key):
        if self.mode:
            self.press(button, down, now, key)

    def press(self, button, down, now, key=None):
        media = self.clock.media_time(now)
        if media is None:
            return
        key = button if key is None else key
        if down:
            self.held[key] = button
        else:
            self.held.pop(key, None)
        self.presses.append(Press(media, button, down, key))

    def set_controller_status(self, text):
        self.controller_status = text
        self.update_status()

    # Display ----------------------------------------------------------------

    def refresh(self):
        if self.mode:
            media = self.clock.media_time(time.perf_counter())
            if media is not None:
                if self.mode == "take":
                    self.lane.position = media * self.rate
                live = presses_to_taps(self.presses, self.latency or 0., self.rate) if self.mode == "take" else []
                self.lane.set_state(self.duration, self.lane.position, self.guide, live, self.beats)
                return
        self.lane.set_state(self.duration, self.lane.position, self.guide, [], self.beats)
        self.update_status()

    def update_status(self, prefix=None):
        latency = ("not calibrated (Calibrate… once for accurate taps)" if self.latency is None
                   else f"{round(self.latency * 1000)} ms")
        covered = sum(end - start for start, end in self.guide.covered)
        parts = [prefix] if prefix else []
        parts += [f"{len(self.guide.taps)} taps over {covered:.0f} s", f"Latency {latency}", self.controller_status]
        if self.mode == "calibrate":
            parts.insert(0, "Tap any button on every click.")
        self.status.setText(" · ".join(parts))

    def showEvent(self, event):
        self.controller.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def shutdown(self):
        self.stop()
        self.controller.stop()
