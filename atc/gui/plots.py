"""Plot widget (pure QPainter): log-frequency or linear x axis, multiple traces, bars, markers, bands.

Mouse: wheel = zoom x around the cursor · Shift+wheel = zoom y · drag = pan · double-click = reset."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme

ML, MR, MT, MB = 54, 12, 10, 24


def nice_step(span: float, target: int) -> float:
    raw = span / max(1, target)
    if raw <= 0:
        return 1.0
    p = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * p:
            return m * p
    return 10 * p


LOG_TICKS = [10, 20, 30, 40, 50, 60, 80, 100, 200, 300, 400, 500, 600, 800, 1000, 2000, 3000, 4000, 5000, 6000,
             8000, 10000, 20000, 40000]
LOG_LABELS = {10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000}


def f_label(f: float) -> str:
    return f"{f / 1000:g}k" if f >= 1000 else f"{f:g}"


@dataclass
class Trace:
    x: np.ndarray
    y: np.ndarray
    color: QColor
    width: float = 1.4
    dash: bool = False
    name: str = ""
    wrap: bool = False      # phase: break the line on ±180° jumps
    bars: bool = False      # 1/3-octave bars (x = centre frequencies)
    fill: bool = False


class PlotView(QWidget):
    def __init__(self, xlog: bool = True, x_range=(20.0, 20000.0), y_range=(-180.0, 180.0), y_unit: str = "°",
                 x_unit: str = "Hz", title: str = "", parent=None):
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.xlog = xlog
        self.full_x = tuple(x_range)
        self.full_y = tuple(y_range)
        self.x0, self.x1 = x_range
        self.y0, self.y1 = y_range
        self.y_unit, self.x_unit, self.title = y_unit, x_unit, title
        self.y_ticks: list[float] | None = None
        self.traces: dict[str, Trace] = {}
        self.order: list[str] = []
        self.markers: list[tuple[float, str, str]] = []     # (x, color, label)
        self.bands: list[tuple[float, float, str]] = []     # (x0, x1, color)
        self.hlines: list[tuple[float, str]] = []
        self.message = ""
        self.hover: QPointF | None = None
        self._drag: QPointF | None = None
        self._drag_view = None
        self.user_zoomed = False

    # ------------------------------------------------------------------ data
    def set_trace(self, key, x, y, color, width=1.4, dash=False, name="", wrap=False, bars=False, fill=False):
        self.traces[key] = Trace(np.asarray(x, float), np.asarray(y, float), QColor(color), width, dash, name, wrap,
                                 bars, fill)
        if key not in self.order:
            self.order.append(key)
        self.update()

    def remove_trace(self, key):
        self.traces.pop(key, None)
        if key in self.order:
            self.order.remove(key)
        self.update()

    def keep_only(self, keys):
        for k in list(self.traces):
            if k not in keys:
                self.remove_trace(k)

    def clear(self):
        self.traces.clear()
        self.order.clear()
        self.update()

    def set_x_range(self, lo, hi, full: bool = False):
        if hi <= lo:
            return
        self.x0, self.x1 = lo, hi
        if full:
            self.full_x = (lo, hi)
        self.update()

    def set_y_range(self, lo, hi, full: bool = False):
        if hi <= lo:
            return
        self.y0, self.y1 = lo, hi
        if full:
            self.full_y = (lo, hi)
        self.update()

    def reset_view(self):
        self.x0, self.x1 = self.full_x
        self.y0, self.y1 = self.full_y
        self.user_zoomed = False
        self.update()

    # ------------------------------------------------------------------ geometry
    def plot_rect(self) -> QRectF:
        return QRectF(ML, MT, max(10, self.width() - ML - MR), max(10, self.height() - MT - MB))

    def _xn(self, x):
        if self.xlog:
            return (np.log10(np.maximum(x, 1e-9)) - math.log10(self.x0)) / (math.log10(self.x1) - math.log10(self.x0))
        return (x - self.x0) / (self.x1 - self.x0)

    def fx(self, x):
        r = self.plot_rect()
        return r.left() + self._xn(x) * r.width()

    def fy(self, y):
        r = self.plot_rect()
        return r.bottom() - (y - self.y0) / (self.y1 - self.y0) * r.height()

    def px_to_x(self, px: float) -> float:
        r = self.plot_rect()
        t = (px - r.left()) / r.width()
        if self.xlog:
            return 10 ** (math.log10(self.x0) + t * (math.log10(self.x1) - math.log10(self.x0)))
        return self.x0 + t * (self.x1 - self.x0)

    def px_to_y(self, py: float) -> float:
        r = self.plot_rect()
        return self.y0 + (r.bottom() - py) / r.height() * (self.y1 - self.y0)

    # ------------------------------------------------------------------ paint
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(theme.PANEL))
        r = self.plot_rect()
        p.fillRect(r, QColor(theme.PLOT_BG))
        fs = QFont(self.font())
        fs.setPixelSize(11)
        p.setFont(fs)

        # bands
        for a, b, col in self.bands:
            xa, xb = float(self.fx(a)), float(self.fx(b))
            xa, xb = max(r.left(), xa), min(r.right(), xb)
            if xb > xa:
                c = QColor(col)
                c.setAlpha(38)
                p.fillRect(QRectF(xa, r.top(), xb - xa, r.height()), c)

        # grid x
        grid = QPen(QColor(theme.GRID), 1)
        p.setPen(grid)
        if self.xlog:
            for f in LOG_TICKS:
                if self.x0 <= f <= self.x1:
                    x = float(self.fx(f))
                    p.setPen(QPen(QColor("#30353D" if f in LOG_LABELS else theme.GRID), 1))
                    p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                    if f in LOG_LABELS or (self.x1 / self.x0 < 20):
                        p.setPen(QColor(theme.MUTED))
                        p.drawText(QRectF(x - 24, r.bottom() + 3, 48, 16), Qt.AlignmentFlag.AlignHCenter, f_label(f))
        else:
            st = nice_step(self.x1 - self.x0, max(2, int(r.width() / 80)))
            v = math.ceil(self.x0 / st) * st
            while v <= self.x1 + 1e-9:
                x = float(self.fx(v))
                p.setPen(QPen(QColor(theme.GRID if abs(v) > 1e-9 else "#4A505A"), 1))
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(x - 30, r.bottom() + 3, 60, 16), Qt.AlignmentFlag.AlignHCenter, f"{v:g}")
                v += st
        # grid y
        ticks = self.y_ticks
        if ticks is None:
            st = nice_step(self.y1 - self.y0, max(2, int(r.height() / 36)))
            ticks = []
            v = math.ceil(self.y0 / st) * st
            while v <= self.y1 + 1e-9:
                ticks.append(v)
                v += st
        for v in ticks:
            if not (self.y0 - 1e-9 <= v <= self.y1 + 1e-9):
                continue
            y = float(self.fy(v))
            p.setPen(QPen(QColor(theme.GRID if abs(v) > 1e-9 else "#4A505A"), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y - 8, ML - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{v:g}{self.y_unit}")
        for yv, col in self.hlines:
            if self.y0 <= yv <= self.y1:
                p.setPen(QPen(QColor(col), 1, Qt.PenStyle.DashLine))
                y = float(self.fy(yv))
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

        # traces
        p.save()
        p.setClipRect(r)
        for key in self.order:
            t = self.traces.get(key)
            if t is None or len(t.x) == 0:
                continue
            if t.bars:
                self._draw_bars(p, t, r)
                continue
            pen = QPen(t.color, t.width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            if t.dash:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            xs = self.fx(t.x)
            ys = self.fy(t.y)
            path = QPainterPath()
            started = False
            prev = None
            # light decimation: skip points closer than 0.5 px horizontally
            lastx = -1e9
            for i in range(len(xs)):
                yv = t.y[i]
                if not np.isfinite(yv) or not np.isfinite(xs[i]):
                    started = False
                    prev = None
                    continue
                if t.wrap and prev is not None and abs(yv - prev) > 180:
                    started = False
                x, y = float(xs[i]), float(ys[i])
                if started and x - lastx < 0.5 and i < len(xs) - 1:
                    prev = yv
                    continue
                if not started:
                    path.moveTo(x, y)
                    started = True
                else:
                    path.lineTo(x, y)
                lastx = x
                prev = yv
            p.drawPath(path)
        # markers
        for xv, col, label in self.markers:
            if not (self.x0 <= xv <= self.x1):
                continue
            x = float(self.fx(xv))
            p.setPen(QPen(QColor(col), 1.2, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        p.restore()
        # marker labels (stacked so they don't overlap)
        used: list[QRectF] = []
        for xv, col, label in self.markers:
            if not label or not (self.x0 <= xv <= self.x1):
                continue
            x = float(self.fx(xv))
            w = p.fontMetrics().horizontalAdvance(label) + 8
            box = QRectF(min(x + 3, r.right() - w), r.top() + 4, w, 16)
            while any(box.intersects(u) for u in used):
                box.translate(0, 17)
            used.append(box)
            bg = QColor(theme.PLOT_BG)
            bg.setAlpha(210)
            p.fillRect(box, bg)
            p.setPen(QColor(col))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)

        # legend
        names = [(self.traces[k].name, self.traces[k].color, self.traces[k].dash) for k in self.order
                 if k in self.traces and self.traces[k].name]
        if names:
            fm = p.fontMetrics()
            w = max(fm.horizontalAdvance(n) for n, _, _ in names) + 30
            h = 15 * len(names) + 6
            box = QRectF(r.right() - w - 6, r.bottom() - h - 6 if self.title == "time" else r.top() + 6, w, h)
            bg = QColor(theme.PANEL)
            bg.setAlpha(215)
            p.fillRect(box, bg)
            for i, (n, c, dash) in enumerate(names):
                y = box.top() + 4 + 15 * i + 7
                pen = QPen(c, 2)
                if dash:
                    pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.drawLine(QPointF(box.left() + 5, y), QPointF(box.left() + 20, y))
                p.setPen(QColor(theme.TEXT))
                p.drawText(QRectF(box.left() + 24, y - 8, w - 26, 16), Qt.AlignmentFlag.AlignVCenter, n)

        # hover readout
        if self.hover is not None and r.contains(self.hover):
            xv = self.px_to_x(self.hover.x())
            p.setPen(QPen(QColor("#5A616B"), 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(self.hover.x(), r.top()), QPointF(self.hover.x(), r.bottom()))
            parts = [(f"{xv:,.0f} Hz" if xv >= 100 else f"{xv:.1f} Hz") if self.xlog else f"{xv:.2f} {self.x_unit}"]
            cols = [QColor(theme.TEXT)]
            for k in self.order[:6]:
                t = self.traces.get(k)
                if t is None or len(t.x) < 2 or t.bars:
                    continue
                if t.x[0] <= xv <= t.x[-1]:
                    yv = float(np.interp(xv, t.x, t.y))
                    if np.isfinite(yv):
                        parts.append(f"{yv:.1f}{self.y_unit}")
                        cols.append(t.color)
            x = r.left() + 6
            for s, c in zip(parts, cols):
                p.setPen(c)
                p.drawText(QPointF(x, r.top() + 14), s)
                x += p.fontMetrics().horizontalAdvance(s) + 10

        if self.message:
            f2 = QFont(self.font())
            f2.setPixelSize(13)
            p.setFont(f2)
            p.setPen(QColor(theme.MUTED))
            # AlignmentFlag and TextFlag are different enum types: combine their integer values
            p.drawText(r, Qt.AlignmentFlag.AlignCenter.value | Qt.TextFlag.TextWordWrap.value, self.message)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRect(r)
        p.end()

    def _draw_bars(self, p: QPainter, t: Trace, r: QRectF):
        c = QColor(t.color)
        c.setAlpha(170)
        edge = QColor(t.color)
        for xv, yv in zip(t.x, t.y):
            if not np.isfinite(yv):
                continue
            xa = float(self.fx(xv * 2 ** (-1 / 6))) + 1
            xb = float(self.fx(xv * 2 ** (1 / 6))) - 1
            y = float(self.fy(yv))
            yb = r.bottom()
            if xb <= xa:
                continue
            p.fillRect(QRectF(xa, min(y, yb), xb - xa, abs(yb - y)), c)
            p.setPen(QPen(edge, 1.5))
            p.drawLine(QPointF(xa, y), QPointF(xb, y))

    # ------------------------------------------------------------------ mouse
    def mouseMoveEvent(self, e):
        self.hover = e.position()
        if self._drag is not None:
            dx = e.position().x() - self._drag.x()
            r = self.plot_rect()
            x0, x1 = self._drag_view
            if self.xlog:
                lx0, lx1 = math.log10(x0), math.log10(x1)
                d = -dx / r.width() * (lx1 - lx0)
                self.x0, self.x1 = 10 ** (lx0 + d), 10 ** (lx1 + d)
            else:
                d = -dx / r.width() * (x1 - x0)
                self.x0, self.x1 = x0 + d, x1 + d
            self.user_zoomed = True
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.position()
            self._drag_view = (self.x0, self.x1)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def mouseDoubleClickEvent(self, _):
        self.reset_view()

    def wheelEvent(self, e):
        r = self.plot_rect()
        k = 0.85 if e.angleDelta().y() > 0 else 1 / 0.85
        if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            yc = self.px_to_y(e.position().y())
            self.y0 = yc - (yc - self.y0) * k
            self.y1 = yc + (self.y1 - yc) * k
        else:
            xc = self.px_to_x(e.position().x())
            if self.xlog:
                lc = math.log10(xc)
                lo = lc - (lc - math.log10(self.x0)) * k
                hi = lc + (math.log10(self.x1) - lc) * k
                lo = max(lo, math.log10(5.0))
                hi = min(hi, math.log10(48000.0))
                if hi - lo > 0.05:
                    self.x0, self.x1 = 10 ** lo, 10 ** hi
            else:
                lo = xc - (xc - self.x0) * k
                hi = xc + (self.x1 - xc) * k
                if hi - lo > 0.05:
                    self.x0, self.x1 = lo, hi
        self.user_zoomed = True
        self.update()
        e.accept()
        _ = r


class LevelMeter(QWidget):
    """Horizontal peak meter (dBFS)."""

    def __init__(self, label: str = "", parent=None):
        super().__init__(parent)
        self.label = label
        self.db = -120.0
        self.hold = -120.0
        self.setMinimumHeight(18)
        self.setMaximumHeight(18)

    def set_level(self, db: float):
        self.db = max(-90.0, db)
        self.hold = max(self.hold - 1.5, self.db)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        r = self.rect().adjusted(0, 2, -1, -2)
        p.fillRect(r, QColor(theme.BG))
        lw = 54
        p.setPen(QColor(theme.MUTED))
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        p.drawText(QRectF(r.left(), r.top(), lw, r.height()), Qt.AlignmentFlag.AlignVCenter, self.label)
        bar = QRectF(r.left() + lw, r.top() + 2, r.width() - lw - 64, r.height() - 4)
        p.fillRect(bar, QColor(theme.PANEL2))
        t = (self.db + 60) / 60.0
        t = max(0.0, min(1.0, t))
        col = theme.DANGER if self.db > -1 else (theme.WARN if self.db > -10 else "#3DDC84")
        p.fillRect(QRectF(bar.left(), bar.top(), bar.width() * t, bar.height()), QColor(col))
        th = max(0.0, min(1.0, (self.hold + 60) / 60.0))
        p.setPen(QPen(QColor(theme.TEXT), 1))
        p.drawLine(QPointF(bar.left() + bar.width() * th, bar.top()), QPointF(bar.left() + bar.width() * th, bar.bottom()))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(bar.right() + 6, r.top(), 58, r.height()), Qt.AlignmentFlag.AlignVCenter,
                   "−∞" if self.db <= -89 else f"{self.db:.1f} dB".replace("-", "−"))
        p.end()
