"""Measurement widgets: per-track delta meters, Lissajous X-Y scope, the split Frequency-response / Phase view,
and a capture helper for long recordings."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSplitter, QVBoxLayout, QWidget

from .. import standards as S
from ..i18n import L
from . import theme
from .common import LiveText
from .plots import PlotView

def track_color(i: int) -> str:
    return theme.TRACKS[i % len(theme.TRACKS)]


def sgn(v: float, dec: int = 2) -> str:
    t = f"{v:+.{dec}f}"
    if float(t) == 0:                      # −0.00 → +0.00 (a value that rounds to zero has no sign)
        t = "+" + t[1:]
    return t.replace("-", "−")


# --------------------------------------------------------------------------- delta meters
class DeltaMeters(QWidget):
    """One horizontal bar per track centred on the target: green inside ±tol, amber within 3×tol, red outside.
    Shows the big delta and the absolute value. `big=True` (the full-screen view) lays many tracks out in columns
    and lets the text grow with the screen."""

    def __init__(self, unit: str = "dB", span: float = 3.0, parent=None, big: bool = False, button: bool = True):
        super().__init__(parent)
        self.unit = unit
        self.span = span
        self.tol = 0.25
        self.big = big
        self.names: list[str] = []
        self.deltas: list[float | None] = []
        self.values: list[str] = []
        self.marks: list[float | None] = []          # optional secondary marker (e.g. peak-hold)
        self.title = ""
        self.mirrors: list[DeltaMeters] = []         # full-screen copies fed by set_data
        self.win = None
        self.setMinimumHeight(90)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.b_full = None
        if button and not big:
            self.b_full = QPushButton("⛶ " + L("Toàn màn hình", "Full screen"), self)
            self.b_full.setObjectName("Small")
            self.b_full.setToolTip(L("Đồng hồ lớn toàn màn hình — đọc được từ xa khi đang chỉnh máy (Esc để đóng)",
                                     "Large meters on the whole screen — readable from the machine (Esc closes)"))
            self.b_full.clicked.connect(self.open_full)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.b_full is not None:
            hint_ = self.b_full.sizeHint()
            try:
                self.b_full.setGeometry(self.width() - int(hint_.width()) - 4, 2, int(hint_.width()), int(hint_.height()))
            except (TypeError, ValueError):
                pass

    def open_full(self):
        if self.win is None:
            self.win = MetersWindow(self)
        self.win.show_full()

    def set_data(self, names, deltas, values=None, tol=None, marks=None):
        self.names = list(names)
        self.deltas = list(deltas)
        self.values = list(values or [""] * len(names))
        self.marks = list(marks or [None] * len(names))
        if tol is not None:
            self.tol = tol
        n = max(1, len(self.names))
        if not self.big:
            self.setMinimumHeight(min(60 * n + 10, 60 * 8 + 10) if n <= 8 else 26 * n + 10)
        self.update()
        for m in self.mirrors:
            m.unit, m.span = self.unit, self.span
            m.set_data(names, deltas, values, self.tol, marks)

    def columns(self, n: int) -> int:
        if not self.big:
            return 1
        return 1 if n <= 8 else (2 if n <= 16 else 3)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect()
        p.fillRect(r, QColor(theme.PANEL))
        n = len(self.names)
        if not n:
            p.setPen(QColor(theme.MUTED))
            f = QFont(self.font())
            if self.big:
                f.setPixelSize(theme.px(32))
            p.setFont(f)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, L("Chưa có tín hiệu", "No signal"))
            return
        cols = self.columns(n)
        rows = -(-n // cols)
        top_pad = 30 if self.b_full is not None else 4
        cw = r.width() / cols
        rh = min(120.0 if not self.big else 1000.0, (r.height() - top_pad - (16 if not self.big else 44)) / rows)
        compact = rh < 44
        big = QFont(self.font())
        big.setPixelSize(int(max(theme.px(12), min(theme.px(26) if not self.big else 90, rh * (0.32 if not self.big else 0.36)))))
        big.setBold(True)
        small = QFont(self.font())
        small.setPixelSize(theme.px(11) if not self.big else int(max(12, min(30, rh * 0.14))))
        gap = 28 if (self.big and cols > 1) else 0          # space between full-screen columns
        cwe = cw - gap
        lw = (70 if not compact else 40) if not self.big else max(40.0, min(cwe * 0.12, rh * 1.0))
        vw = 170 if not compact else 150
        if self.big:
            vw = cwe * 0.30
            try:                                             # the big value fits its column (never into the next)
                fmb = QFontMetrics(big)
                want = fmb.horizontalAdvance("−0.00 " + self.unit) + 14
                room = cwe * 0.36
                if want > room:
                    big.setPixelSize(max(12, int(big.pixelSize() * room / want)))
                    want = room
                vw = want
            except (TypeError, ValueError):
                pass
        if not compact and self.values and any(self.values):    # value column fits its longest text (any language)
            try:
                fm = QFontMetrics(small)
                need = max(fm.horizontalAdvance(v) for v in self.values if v) + 14
                vw = max(vw, min(need, cwe * 0.4))
            except (TypeError, ValueError):
                pass
        for i, nm in enumerate(self.names):
            c0 = r.left() + (i // rows) * cw
            y0 = r.top() + top_pad + (i % rows) * rh
            col = QColor(track_color(i))
            p.setFont(small if compact else big)
            p.setPen(col)
            p.drawText(QRectF(c0 + 10, y0, lw, rh), Qt.AlignmentFlag.AlignVCenter, nm)
            bh = min(rh * 0.5, 30.0 if not self.big else rh * 0.42)
            bar = QRectF(c0 + 10 + lw, y0 + (rh - bh) / 2, max(20.0, cwe - lw - vw - 20), bh)
            p.fillRect(bar, QColor(theme.METER_BG))
            cx = bar.center().x()
            sc = bar.width() / 2 / self.span
            # tolerance zones
            for k, c in ((3, theme.ZONE_WARN), (1, theme.ZONE_OK)):
                w = min(bar.width() / 2, self.tol * k * sc)
                p.fillRect(QRectF(cx - w, bar.top(), 2 * w, bar.height()), QColor(c))
            p.setPen(QPen(QColor(theme.MUTED), 1))
            p.drawLine(QPointF(cx, bar.top() - 3), QPointF(cx, bar.bottom() + 3))
            d = self.deltas[i] if i < len(self.deltas) else None
            if d is not None and math.isfinite(d):
                x = cx + max(-self.span, min(self.span, d)) * sc
                ok = abs(d) <= self.tol
                c = theme.CHANNEL if ok else (theme.WARN if abs(d) <= 3 * self.tol else theme.DANGER)
                p.setPen(QPen(QColor(c), 4 if not self.big else max(4.0, bh * 0.18)))
                p.drawLine(QPointF(cx, bar.center().y()), QPointF(x, bar.center().y()))
                p.setBrush(QColor(c))
                p.setPen(Qt.PenStyle.NoPen)
                rad = min(9.0 if not self.big else 40.0, bh * 0.4 + 2)
                p.drawEllipse(QPointF(x, bar.center().y()), rad, rad)
                if abs(d) > self.span:
                    p.setPen(QColor(c))
                    p.setFont(small)
                    p.drawText(QRectF(bar.left() if d < 0 else bar.right() - 30, bar.top() - 14, 30, 12),
                               Qt.AlignmentFlag.AlignCenter, "◀" if d < 0 else "▶")
                txt = sgn(d, 2 if self.unit in ("dB", "%") else 1) + " " + self.unit
                p.setFont(small if compact else big)
                p.setPen(QColor(c))
                p.drawText(QRectF(bar.right() + 10, bar.top() - (6 if not compact and not self.big else 0), vw,
                                  bar.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, txt)
            m = self.marks[i] if i < len(self.marks) else None
            if m is not None and math.isfinite(m):
                x = cx + max(-self.span, min(self.span, m)) * sc
                p.setPen(QPen(QColor(theme.TEXT), 2))
                p.drawLine(QPointF(x, bar.top() - 4), QPointF(x, bar.bottom() + 4))
            if not compact and i < len(self.values) and self.values[i]:
                p.setFont(small)
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(bar.right() + 10, bar.bottom() - (4 if not self.big else 0), vw,
                                  16 if not self.big else small.pixelSize() * 1.6),
                           Qt.AlignmentFlag.AlignLeft, self.values[i])
        p.setFont(small)
        p.setPen(QColor(theme.MUTED))
        lh = max(14, int(small.pixelSize() * 1.5))
        yb = min(r.bottom() - lh, r.top() + top_pad + rows * rh)
        p.drawText(QRectF(10 + lw, yb, 200, lh), Qt.AlignmentFlag.AlignLeft, sgn(-self.span, 1))
        p.drawText(QRectF(cwe - vw - 210, yb, 200, lh), Qt.AlignmentFlag.AlignRight,
                   sgn(self.span, 1) + " " + self.unit)
        p.end()


class MetersWindow(QWidget):
    """Full-screen copy of a step's meters, fed live by the original; Esc or the button closes it."""

    def __init__(self, src: DeltaMeters):
        super().__init__(None, Qt.WindowType.Window)
        self.src = src
        self.setWindowTitle(L("Đồng hồ", "Meters"))
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 10, 16, 16)
        h = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("Title")
        h.addWidget(self.title, 1)
        b = QPushButton("✕ " + L("Đóng (Esc)", "Close (Esc)"))
        b.clicked.connect(self.close)
        h.addWidget(b)
        v.addLayout(h)
        self.m = DeltaMeters(src.unit, src.span, big=True, button=False)
        v.addWidget(self.m, 1)

    def show_full(self):
        if self.m not in self.src.mirrors:
            self.src.mirrors.append(self.m)
        w = self.src.window()
        try:
            self.title.setText(w.windowTitle() if w is not None and w is not self else "")
            step = self.src.parent()
            while step is not None and not hasattr(step, "h_title"):
                step = step.parent()
            if step is not None:
                self.title.setText(step.h_title.text())
        except Exception:  # noqa: BLE001
            pass
        self.m.unit, self.m.span = self.src.unit, self.src.span
        self.m.set_data(self.src.names, self.src.deltas, self.src.values, self.src.tol, self.src.marks)
        self.showFullScreen()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        if self.m in self.src.mirrors:
            self.src.mirrors.remove(self.m)
        super().closeEvent(e)


# --------------------------------------------------------------------------- Lissajous
class Lissajous(QWidget):
    """X-Y display of two tracks (reference on X): a thin diagonal line = in phase; ellipse = phase error."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.x = np.zeros(0)
        self.y = np.zeros(0)
        self.label = ""
        self.raw = False
        self.setMinimumSize(180, 180)

    MAX_RAW = 480

    def set_data(self, x: np.ndarray, y: np.ndarray, label: str = ""):
        """Raw samples (noise / music): only the last few hundred points, so painting stays cheap."""
        n = min(len(x), len(y), self.MAX_RAW)
        self.x, self.y = np.asarray(x[-n:], float), np.asarray(y[-n:], float)
        self.label = label
        self.raw = True
        self.update()

    def set_tone(self, ax: float, ay: float, phase_deg: float, label: str = ""):
        """A clean tone is drawn as its ideal ellipse (x = A·cos θ, y = B·cos(θ + φ)) — exact at any frequency
        (raw 20 kHz samples would only draw chords) and cheap to paint."""
        th = np.linspace(0, 2 * np.pi, 181)
        self.x = ax * np.cos(th)
        self.y = ay * np.cos(th + np.radians(phase_deg))
        self.label = label
        self.raw = False
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect()
        p.fillRect(r, QColor(theme.PLOT_BG))
        s = min(r.width(), r.height()) - 20
        box = QRectF((r.width() - s) / 2, (r.height() - s) / 2, s, s)
        p.setPen(QPen(QColor(theme.GRID), 1))
        p.drawRect(box)
        c = box.center()
        p.drawLine(QPointF(box.left(), c.y()), QPointF(box.right(), c.y()))
        p.drawLine(QPointF(c.x(), box.top()), QPointF(c.x(), box.bottom()))
        p.setPen(QPen(QColor(theme.GRID_MAJOR), 1, Qt.PenStyle.DashLine))
        p.drawLine(box.bottomLeft(), box.topRight())
        if len(self.x) > 2:
            m = max(np.max(np.abs(self.x)), np.max(np.abs(self.y)), 1e-9)
            k = s / 2 / m * 0.92
            px = (c.x() + self.x * k).tolist()
            py = (c.y() - self.y * k).tolist()
            poly = QPolygonF([QPointF(a, b) for a, b in zip(px, py)])
            if self.raw:
                # noise / music: a dense self-crossing scribble. A thin cosmetic pen is drawn directly instead of
                # being stroked into a filled outline (≈ 80 ms per frame on a large Retina window before)
                pen = QPen(QColor(theme.ACCENT), 1.0)
                pen.setCosmetic(True)
            else:
                pen = QPen(QColor(theme.ACCENT), 1.2)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPolyline(poly)
        f = QFont(self.font())
        f.setPixelSize(theme.px(11))
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(box.left() + 4, box.top() + 2, s, 14), Qt.AlignmentFlag.AlignLeft, self.label)
        p.end()


# --------------------------------------------------------------------------- phase pane: XY or phase response
class PhasePane(QWidget):
    """Phase between tracks, shown either as an XY (Lissajous) scope — simple, the default — or as a
    phase-vs-frequency response. The user switches freely; the choice is remembered (settings key ui/phase_mode)."""
    modeChanged = Signal(str)

    def __init__(self, settings=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        h = QHBoxLayout()
        self.title = QLabel("<b>" + L("Pha", "Phase") + "</b>")
        h.addWidget(self.title)
        h.addStretch(1)
        from PySide6.QtWidgets import QButtonGroup, QComboBox, QPushButton
        self.pair = QComboBox()
        self.pair.setToolTip(L("Cặp track hiển thị trên XY", "Track pair shown on the XY scope"))
        self.pair.setVisible(False)
        h.addWidget(self.pair)
        self.b_xy = QPushButton("XY")
        self.b_resp = QPushButton(L("Phase response", "Phase response"))
        grp = QButtonGroup(self)
        for b in (self.b_xy, self.b_resp):
            b.setCheckable(True)
            grp.addButton(b)
            h.addWidget(b)
        v.addLayout(h)
        from PySide6.QtWidgets import QStackedWidget
        self.stack = QStackedWidget()
        self.xy = Lissajous()
        self.plot = PlotView(True, (20, 20000), (-180, 180), "°")
        self.plot.y_ticks = [-180, -135, -90, -45, 0, 45, 90, 135, 180]
        self.stack.addWidget(self.xy)
        self.stack.addWidget(self.plot)
        v.addWidget(self.stack, 1)
        mode = str(settings.value("ui/phase_mode", "xy")) if settings is not None else "xy"
        self.set_mode(mode, save=False)
        self.b_xy.clicked.connect(lambda: self.set_mode("xy"))
        self.b_resp.clicked.connect(lambda: self.set_mode("resp"))

    @property
    def mode(self) -> str:
        return "resp" if self.stack.currentWidget() is self.plot else "xy"

    def showEvent(self, e):
        """Follow the choice made on another screen (all phase panes share ui/phase_mode)."""
        super().showEvent(e)
        if self.settings is not None:
            m = str(self.settings.value("ui/phase_mode", "xy"))
            if m != self.mode:
                self.set_mode(m, save=False)

    def set_mode(self, mode: str, save: bool = True):
        resp = mode == "resp"
        self.stack.setCurrentWidget(self.plot if resp else self.xy)
        self.b_resp.setChecked(resp)
        self.b_xy.setChecked(not resp)
        self.pair.setVisible(not resp and self.pair.count() > 1)
        self.title.setText("<b>" + L("Pha", "Phase") + "</b> " + (L("theo tần số (so với track tham chiếu)", "vs frequency (re the reference track)")
                                              if resp else L("XY — đường chéo mảnh = cùng phase", "XY — thin diagonal = in phase")))
        if save and self.settings is not None:
            self.settings.setValue("ui/phase_mode", "resp" if resp else "xy")
        self.modeChanged.emit(self.mode)

    def set_tracks(self, names: list[str]):
        """Pairs offered for XY: reference vs every other track (default: reference vs the last track)."""
        cur = self.pair.currentData()
        self.pair.blockSignals(True)
        self.pair.clear()
        for i in range(1, len(names)):
            self.pair.addItem(f"{names[0]} ↔ {names[i]}", i)
        k = self.pair.findData(cur) if cur is not None else -1
        self.pair.setCurrentIndex(k if k >= 0 else self.pair.count() - 1)
        self.pair.blockSignals(False)
        self.pair.setVisible(self.mode == "xy" and self.pair.count() > 1)

    def other_track(self) -> int:
        d = self.pair.currentData()
        return int(d) if d is not None else 1

    def set_xy(self, x, y, label=""):
        self.xy.set_data(x, y, label)

    def set_xy_tone(self, fr, ref: int, other: int, label=""):
        """Ellipse from a ToneFrame (levels + phase of `other` re `ref`)."""
        if fr is None or not fr.valid or max(ref, other) >= len(fr.ch):
            return False
        a = 10 ** (fr.ch[ref].level_dbfs / 20)
        b = 10 ** (fr.ch[other].level_dbfs / 20)
        self.xy.set_tone(a, b, fr.ch[other].phase_deg - fr.ch[ref].phase_deg, label)
        return True


# --------------------------------------------------------------------------- frequency response + phase
class MeasureView(QWidget):
    """Split view used while measuring: frequency response (top, dB) and the phase pane (bottom: XY scope or
    phase response, user's choice). A reference ('before') set can be stored and shown dashed; ±tol lines."""

    def __init__(self, parent=None, resp_range=(-6.0, 6.0), settings=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.split = QSplitter(Qt.Orientation.Vertical)
        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(4)
        hdr = QHBoxLayout()
        self.t_resp = QLabel("<b>" + L("Đáp tuyến tần số", "Frequency response") + "</b>")
        self.t_info = LiveText("", lines=1, muted=True, align=Qt.AlignmentFlag.AlignRight)
        hdr.addWidget(self.t_resp)
        hdr.addWidget(self.t_info, 1)
        tv.addLayout(hdr)
        self.resp = PlotView(True, (20, 20000), resp_range, " dB")
        tv.addWidget(self.resp, 1)
        self.phase_pane = PhasePane(settings)
        self.phase = self.phase_pane.plot
        self.split.addWidget(top)
        self.split.addWidget(self.phase_pane)
        self.split.setSizes([580, 420])
        v.addWidget(self.split, 1)
        self.tol = 1.0
        self.set_tolerance(1.0)

    def set_band(self, fs: float | None):
        """Frequency axis 20 Hz – 20 kHz, or to 40 kHz when the interface runs at 88.2 / 96 kHz (35 kHz measured)."""
        hi = 40000.0 if S.extended(fs) else 20000.0
        if getattr(self, "_band_hi", None) == hi:
            return
        self._band_hi = hi
        for p in (self.resp, self.phase):
            p.set_x_range(20.0, hi, full=True)

    def set_tolerance(self, tol: float):
        self.tol = tol
        self.resp.hlines = [(tol, theme.CHANNEL), (-tol, theme.CHANNEL), (0.0, theme.ZERO)]
        self.resp.update()

    def set_info(self, text: str):
        self.t_info.setText(text)

    def set_tracks(self, names: list[str]):
        self.phase_pane.set_tracks(names)

    def set_track(self, i: int, name: str, f, db, ph=None, points: bool = False):
        col = track_color(i)
        self.resp.set_trace(f"t{i}", f, db, col, 1.8, name=name, dots=points)
        if ph is not None and i > 0:
            self.phase.set_trace(f"t{i}", f, ph, col, 1.6, name=f"{name}", wrap=True, dots=points)
        elif ph is not None and i == 0:
            self.phase.set_trace("t0", f, np.zeros(len(f)), col, 1.0, dash=True, name=f"{name} (ref)")

    def set_xy(self, x, y, label=""):
        self.phase_pane.set_xy(x, y, label)

    def set_xy_tone(self, fr, ref, other, label=""):
        return self.phase_pane.set_xy_tone(fr, ref, other, label)

    def other_track(self) -> int:
        return self.phase_pane.other_track()

    def clear(self, keep_ref: bool = True):
        for v in (self.resp, self.phase):
            for k in list(v.traces):
                if not (keep_ref and k.startswith("ref")):
                    v.remove_trace(k)

    def store_ref(self):
        """Keep the current traces dashed as 'before'."""
        for v in (self.resp, self.phase):
            for k, t in list(v.traces.items()):
                if k.startswith("t"):
                    c = QColor(t.color)
                    c.setAlpha(140)
                    v.set_trace("ref" + k, t.x, t.y, c.name(QColor.NameFormat.HexArgb), 1.0, True,
                                name=(t.name + L(" (trước)", " (before)")), wrap=t.wrap)

    def clear_ref(self):
        for v in (self.resp, self.phase):
            for k in list(v.traces):
                if k.startswith("ref"):
                    v.remove_trace(k)

    def set_message(self, text: str):
        self.resp.message = text
        self.resp.update()


# --------------------------------------------------------------------------- capture (long recordings)
class Capture(QObject):
    """Collects the mapped tracks from the engine ring buffer into one array (for programs longer than the ring)."""
    progress = Signal(float)       # seconds captured
    finished = Signal(object)      # np.ndarray (n, tracks)

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._tick)
        self.parts: list[np.ndarray] = []
        self.pos = 0
        self.limit = 0
        self.active = False

    def start(self, seconds: float, delay_s: float = 0.0):
        eng = self.state.engine
        if eng is None:
            return False
        self.parts = []
        self.pos = eng.total + int(delay_s * eng.fs)
        self.limit = int(seconds * eng.fs)
        self.active = True
        self.timer.start()
        return True

    def captured_s(self) -> float:
        eng = self.state.engine
        return sum(len(p) for p in self.parts) / (eng.fs if eng else 48000.0)

    def stop(self, emit: bool = True):
        if not self.active:
            return
        self.active = False
        self.timer.stop()
        data = np.vstack(self.parts) if self.parts else np.zeros((0, max(1, self.state.setup.tracks)))
        if len(data):
            data = self.state.correct(data)
        if emit:
            self.finished.emit(data)

    def _tick(self):
        eng = self.state.engine
        if eng is None:
            self.stop()
            return
        n = eng.total - self.pos
        if n <= 0:
            return
        n = min(n, int(eng.fs * 5))
        blk = eng.read(self.pos, n)
        if blk is None:            # overrun: skip ahead
            self.pos = eng.total
            return
        chs = self.state.in_channels()
        self.parts.append(blk[:, chs].astype(np.float32))
        self.pos += n
        got = sum(len(p) for p in self.parts)
        self.progress.emit(got / eng.fs)
        if got >= self.limit:
            self.stop()
