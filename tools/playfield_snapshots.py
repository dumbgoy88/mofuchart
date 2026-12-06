"""Render playfield snapshots: every target on screen within a 4-beat window.

Usage (needs the gui extra for Qt's offscreen painter):
  uv run --locked --extra gui python tools/playfield_snapshots.py ph <song folder> <difficulty> OUT.png [t1,t2,...]
  uv run --locked --extra gui python tools/playfield_snapshots.py official <pv_XXX> <difficulty> OUT.png [t1,...]

Each panel shows the targets hit in [t, t + 4 beats], numbered in hit order,
with face symbols and colors, a thin line along the hit order and the
96-1824 x 144-912 style bounds. The official mode reads the local corpus
(~/.cache/mofuchart-research/official); write its images under output/ only.
"""

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen  # noqa: E402

SYMBOL = {0: "△", 1: "□", 2: "×", 3: "○"}
COLOR = {0: "#3fbf5f", 1: "#e070c0", 2: "#4a90e0", 3: "#e04848", "slide": "#e0b020"}
SCALE = .5
PANEL_W, PANEL_H = int(1920 * SCALE), int(1080 * SCALE)


def ph_onsets(folder: Path, difficulty: str):
    from mofuchart.evaluate import load_events
    from mofuchart.playfield import onsets_from_events
    from mofuchart.validate import local_file, read_object

    song = read_object(local_file(folder, "song.json"))
    chart = read_object(local_file(folder, song["charts"][difficulty]["file"]))
    events, _ = load_events(chart, song)
    onsets = onsets_from_events(events)
    for o, e in zip(onsets, events):
        o.slide_dirs = tuple(b for b in e.buttons if b >= 4)
    return onsets, events[0].period / 1000 if events else .5


def official_onsets(pv: str, difficulty: str):
    from official_layout_stats import load

    corpus = Path.home() / ".cache/mofuchart-research/official"
    for chart, onsets in load(corpus, (pv, difficulty)):
        return onsets, 60 / (chart.bpm or 120)
    raise SystemExit(f"no official chart {pv} {difficulty}")


def draw_panel(p: QPainter, ox: float, oy: float, onsets, start: float, period: float, title: str):
    p.save()
    p.translate(ox, oy)
    p.fillRect(QRectF(0, 0, PANEL_W, PANEL_H), QColor("#15151c"))
    p.setPen(QPen(QColor("#44445a"), 1, Qt.DashLine))
    p.drawRect(QRectF(96 * SCALE, 144 * SCALE, (1824 - 96) * SCALE, (912 - 144) * SCALE))
    shown = [o for o in onsets if start <= o.time < start + 4 * period]
    centers = [QPointF(o.center[0] * SCALE, o.center[1] * SCALE) for o in shown]
    p.setPen(QPen(QColor(255, 255, 255, 60), 2))
    for a, b in zip(centers, centers[1:]):
        p.drawLine(a, b)
    font = QFont("DejaVu Sans", 13)
    font.setBold(True)
    small = QFont("DejaVu Sans", 9)
    for number, o in enumerate(shown, 1):
        faces = list(o.faces) or ["slide"] * len(o.points)
        for k, (x, y) in enumerate(o.points):
            face = faces[min(k, len(faces) - 1)]
            c = QPointF(x * SCALE, y * SCALE)
            color = QColor(COLOR[face])
            p.setPen(QPen(color, 3))
            p.setBrush(QColor(color.red(), color.green(), color.blue(), 70))
            p.drawEllipse(c, 22, 22)
            p.setFont(font)
            p.setPen(QColor("white"))
            dirs = getattr(o, "slide_dirs", ()) or (4,)
            label = SYMBOL.get(face, "←" if dirs[0] == 4 else "→")
            p.drawText(QRectF(c.x() - 22, c.y() - 22, 44, 44), Qt.AlignCenter, label)
            p.setFont(small)
            p.setPen(QColor("#d8d8d8"))
            p.drawText(QPointF(c.x() + 18, c.y() - 18), str(number))
    p.setFont(QFont("DejaVu Sans", 11))
    p.setPen(QColor("#bbbbbb"))
    p.drawText(QPointF(8, 18), f"{title}  t={start:.1f}s  {len(shown)} notes / 4 beats")
    p.restore()


def render(onsets, period, out: Path, times, title):
    QGuiApplication.instance() or QGuiApplication([])
    cols = 2
    rows = (len(times) + cols - 1) // cols
    image = QImage(cols * PANEL_W + (cols - 1) * 6, rows * PANEL_H + (rows - 1) * 6, QImage.Format_RGB32)
    image.fill(QColor("#000000"))
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    for i, t in enumerate(times):
        draw_panel(p, (i % cols) * (PANEL_W + 6), (i // cols) * (PANEL_H + 6), onsets, t, period, title)
    p.end()
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(str(out))


def default_times(onsets, count=6):
    if not onsets:
        return [0.]
    a, b = onsets[0].time, onsets[-1].time
    return [round(a + (b - a) * (.12 + .76 * i / (count - 1)), 2) for i in range(count)]


def main():
    mode, source, difficulty, out = sys.argv[1:5]
    if mode == "ph":
        onsets, period = ph_onsets(Path(source), difficulty)
        title = f"ours {difficulty}"
    else:
        onsets, period = official_onsets(source, difficulty)
        title = f"{source} {difficulty}"
    times = [float(t) for t in sys.argv[5].split(",")] if len(sys.argv) > 5 else default_times(onsets)
    render(onsets, period, Path(out), times, title)
    print(json.dumps({"out": out, "times": times}))


if __name__ == "__main__":
    main()
