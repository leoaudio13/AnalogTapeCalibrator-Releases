"""Plot widget (pure QPainter): log-frequency or linear x axis, multiple traces, bars, markers, bands.

Mouse: wheel = zoom x around the cursor · Shift+wheel = zoom y · drag = pan · double-click = reset."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme

ML, MR, MT, MB = 54, 12, 10, 24
# Curves: antialiased on standard screens; on Retina / HiDPI (≥ 2×) they are drawn aliased — the steps are half a
# point and invisible there, while antialiased stroking measured ≈ 6× slower (13 ms vs 2 ms for two live curves on a
# full-screen 4K window). "normal" / "aliased" force one or the other (benchmark).
PEN_MODE = "auto"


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
             8000, 10000, 20000, 30000, 40000]
LOG_LABELS = {10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 40000}


def _ticks(a: float, b: float, st: float) -> list[float]:
    """Tick values a…b every `st`, computed per index (no float drift: zero shows as 0, not 1e-17)."""
    k0, k1 = math.ceil(a / st - 1e-9), math.floor(b / st + 1e-9)
    return [0.0 if k == 0 else round(k * st, 10) for k in range(k0, k1 + 1)]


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
    dots: bool = False      # a dot on every point (measured tones); a single point is always drawn as a dot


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
        self.y_fmt = None                       # optional tick / readout label for a y value (e.g. a log axis)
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
        self._bg: QPixmap | None = None        # grid, ticks, bands, reference lines: redrawn only when they change
        self._bg_key = None

    # ------------------------------------------------------------------ data
    def set_trace(self, key, x, y, color, width=1.4, dash=False, name="", wrap=False, bars=False, fill=False,
                  dots=False):
        self.traces[key] = Trace(np.asarray(x, float), np.asarray(y, float), QColor(color), width, dash, name, wrap,
                                 bars, fill, dots)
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
        ml, mb = theme.px(ML), theme.px(MB)          # margins grow with the text size (Display page)
        return QRectF(ml, MT, max(10, self.width() - ml - MR), max(10, self.height() - MT - mb))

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
    def _background(self) -> QPixmap:
        """Panel, plot area, bands, grid, tick labels and reference lines, cached as a pixmap (at the screen's pixel
        ratio) until the size, the view or one of those inputs changes: each live update then only draws the curves."""
        r = self.plot_rect()
        dpr = self.devicePixelRatioF()
        key = (self.width(), self.height(), dpr, self.x0, self.x1, self.y0, self.y1, self.xlog, self.y_unit, id(self.y_fmt),
               tuple(self.y_ticks) if self.y_ticks is not None else None, tuple(self.hlines), tuple(self.bands))
        if self._bg is not None and key == self._bg_key:
            return self._bg
        pm = QPixmap(max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)))
        pm.setDevicePixelRatio(dpr)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(QRectF(0, 0, self.width(), self.height()), QColor(theme.PANEL))
        p.fillRect(r, QColor(theme.PLOT_BG))
        fs = QFont(self.font())
        fs.setPixelSize(theme.px(11))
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
                    p.setPen(QPen(QColor(theme.GRID_MAJOR if f in LOG_LABELS else theme.GRID), 1))
                    p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                    if f in LOG_LABELS or (self.x1 / self.x0 < 20):
                        p.setPen(QColor(theme.MUTED))
                        p.drawText(QRectF(x - theme.px(24), r.bottom() + 3, theme.px(48), theme.px(16)), Qt.AlignmentFlag.AlignHCenter, f_label(f))
        else:
            st = nice_step(self.x1 - self.x0, max(2, int(r.width() / 80)))
            for v in _ticks(self.x0, self.x1, st):
                x = float(self.fx(v))
                p.setPen(QPen(QColor(theme.GRID if abs(v) > 1e-9 else theme.ZERO), 1))
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(x - theme.px(30), r.bottom() + 3, theme.px(60), theme.px(16)), Qt.AlignmentFlag.AlignHCenter, f"{v:g}")
        # grid y
        ticks = self.y_ticks
        if ticks is None:
            st = nice_step(self.y1 - self.y0, max(2, int(r.height() / 36)))
            ticks = _ticks(self.y0, self.y1, st)
        for v in ticks:
            if not (self.y0 - 1e-9 <= v <= self.y1 + 1e-9):
                continue
            y = float(self.fy(v))
            p.setPen(QPen(QColor(theme.GRID if abs(v) > 1e-9 else theme.ZERO), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y - theme.px(8), theme.px(ML) - 6, theme.px(16)), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       self.y_fmt(v) if self.y_fmt else f"{v:g}{self.y_unit}")
        for yv, col in self.hlines:
            if self.y0 <= yv <= self.y1:
                p.setPen(QPen(QColor(col), 1, Qt.PenStyle.DashLine))
                y = float(self.fy(yv))
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        p.end()
        self._bg, self._bg_key = pm, key
        return pm

    def _polylines(self, t: Trace, r: QRectF) -> list[QPolygonF]:
        """Screen polylines for a trace: split at gaps (NaN) and phase wraps, cut to the visible x range and thinned
        to at most a few points per pixel column (keeping each column's extremes) — numpy, no per-point Python."""
        x = np.asarray(t.x, float)
        y = np.asarray(t.y, float)
        xs = np.asarray(self.fx(x), float)
        ys = np.asarray(self.fy(y), float)
        ok = np.isfinite(y) & np.isfinite(xs)
        brk = ~ok
        if t.wrap and len(y) > 1:
            jump = np.zeros(len(y), bool)
            jump[1:] = np.abs(np.diff(np.where(ok, y, 0.0))) > 180
            brk |= jump
        # visible x range (+ one point either side so lines reach the edge)
        vis = (xs >= r.left() - 1) & (xs <= r.right() + 1)
        vis = vis | np.roll(vis, 1) | np.roll(vis, -1)
        ys = np.clip(ys, r.top() - 2 * r.height(), r.bottom() + 2 * r.height())
        seg = np.cumsum(brk)                       # segment id changes at every break point
        keep = ok & vis
        out: list[QPolygonF] = []
        if not np.any(keep):
            return out
        idx = np.nonzero(keep)[0]
        sid = seg[idx]
        cuts = np.nonzero(np.diff(sid) | (np.diff(idx) > 1))[0] + 1
        above = ys < r.top() - 2
        below = ys > r.bottom() + 2
        for part in np.split(idx, cuts):
            if len(part) < 2:
                continue
            # drop segments lying wholly above or below the plot: stroking long off-screen lines (a response far
            # outside the ±dB range) cost ≈ 10 ms per curve on a large Retina window
            a, b = part[:-1], part[1:]
            vis_seg = ~((above[a] & above[b]) | (below[a] & below[b]))
            if not np.any(vis_seg):
                continue
            edges = np.diff(np.r_[0, vis_seg.astype(np.int8), 0])
            for s0, s1 in zip(np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0]):
                run = part[s0:s1 + 1]               # points of visible segments s0 … s1-1
                px, py = xs[run], ys[run]
                if len(run) > 3 * r.width():
                    col = np.floor(px).astype(np.int64)
                    starts = np.r_[0, np.nonzero(np.diff(col))[0] + 1]
                    mn = np.minimum.reduceat(py, starts)
                    mx = np.maximum.reduceat(py, starts)
                    cx = px[starts]
                    px = np.column_stack([cx, cx]).ravel()
                    py = np.column_stack([mn, mx]).ravel()
                out.append(QPolygonF([QPointF(u, v) for u, v in zip(px.tolist(), py.tolist())]))
        return out

    # ------------------------------------------------------------------ paint
    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(0, 0, self._background())
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.plot_rect()
        fs = QFont(self.font())
        fs.setPixelSize(theme.px(11))
        p.setFont(fs)

        # traces
        aa = PEN_MODE == "normal" or (PEN_MODE == "auto" and self.devicePixelRatioF() < 2)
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
            p.setRenderHint(QPainter.RenderHint.Antialiasing, aa)
            if t.dash:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            for poly in self._polylines(t, r):
                p.drawPolyline(poly)
            if t.dots or len(t.x) < 2:
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(t.color)
                rad = max(2.5, t.width * 1.6)
                for xv, yv in zip(t.x, t.y):
                    if np.isfinite(yv) and self.x0 <= xv <= self.x1:
                        p.drawEllipse(QPointF(float(self.fx(xv)), float(self.fy(yv))), rad, rad)
                p.setBrush(Qt.BrushStyle.NoBrush)
        # markers
        for xv, col, label in self.markers:
            if not (self.x0 <= xv <= self.x1):
                continue
            x = float(self.fx(xv))
            p.setPen(QPen(QColor(col), 1.2, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        p.restore()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # marker labels (stacked so they don't overlap)
        used: list[QRectF] = []
        for xv, col, label in self.markers:
            if not label or not (self.x0 <= xv <= self.x1):
                continue
            x = float(self.fx(xv))
            w = p.fontMetrics().horizontalAdvance(label) + 8
            bh = p.fontMetrics().height() + 3
            box = QRectF(min(x + 3, r.right() - w), r.top() + 4, w, bh)
            while any(box.intersects(u) for u in used):
                box.translate(0, bh + 1)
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
            lh = max(15, fm.height() + 1)
            h = lh * len(names) + 6
            box = QRectF(r.right() - w - 6, r.bottom() - h - 6 if self.title == "time" else r.top() + 6, w, h)
            bg = QColor(theme.PANEL)
            bg.setAlpha(215)
            p.fillRect(box, bg)
            for i, (n, c, dash) in enumerate(names):
                y = box.top() + 4 + lh * i + lh / 2
                pen = QPen(c, 2)
                if dash:
                    pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.drawLine(QPointF(box.left() + 5, y), QPointF(box.left() + 20, y))
                p.setPen(QColor(theme.TEXT))
                p.drawText(QRectF(box.left() + 24, y - lh / 2, w - 26, lh), Qt.AlignmentFlag.AlignVCenter, n)

        # hover readout
        if self.hover is not None and r.contains(self.hover):
            xv = self.px_to_x(self.hover.x())
            p.setPen(QPen(QColor(theme.ZERO), 1, Qt.PenStyle.DotLine))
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
                        parts.append(self.y_fmt(yv) if self.y_fmt else f"{yv:.1f}{self.y_unit}")
                        cols.append(t.color)
            x = r.left() + 6
            for s, c in zip(parts, cols):
                p.setPen(c)
                p.drawText(QPointF(x, r.top() + p.fontMetrics().ascent() + 3), s)
                x += p.fontMetrics().horizontalAdvance(s) + 10

        if self.message:
            f2 = QFont(self.font())
            f2.setPixelSize(theme.px(13))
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
        self.setMinimumHeight(theme.px(18))
        self.setMaximumHeight(theme.px(18))

    def set_level(self, db: float):
        self.db = max(-90.0, db)
        self.hold = max(self.hold - 1.5, self.db)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        r = self.rect().adjusted(0, 2, -1, -2)
        p.fillRect(r, QColor(theme.BG))
        lw = theme.px(54)
        p.setPen(QColor(theme.MUTED))
        f = QFont(self.font())
        f.setPixelSize(theme.px(11))
        p.setFont(f)
        p.drawText(QRectF(r.left(), r.top(), lw, r.height()), Qt.AlignmentFlag.AlignVCenter, self.label)
        bar = QRectF(r.left() + lw, r.top() + 2, r.width() - lw - theme.px(64), r.height() - 4)
        p.fillRect(bar, QColor(theme.PANEL2))
        t = (self.db + 60) / 60.0
        t = max(0.0, min(1.0, t))
        col = theme.DANGER if self.db > -1 else (theme.WARN if self.db > -10 else theme.CHANNEL)
        p.fillRect(QRectF(bar.left(), bar.top(), bar.width() * t, bar.height()), QColor(col))
        th = max(0.0, min(1.0, (self.hold + 60) / 60.0))
        p.setPen(QPen(QColor(theme.TEXT), 1))
        p.drawLine(QPointF(bar.left() + bar.width() * th, bar.top()), QPointF(bar.left() + bar.width() * th, bar.bottom()))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(bar.right() + 6, r.top(), theme.px(58), r.height()), Qt.AlignmentFlag.AlignVCenter,
                   "−∞" if self.db <= -89 else f"{self.db:.1f} dB".replace("-", "−"))
        p.end()
