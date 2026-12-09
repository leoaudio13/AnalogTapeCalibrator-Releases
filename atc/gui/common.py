"""Small shared GUI helpers."""
from __future__ import annotations

import sys
from pathlib import Path

import math

from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import (QAbstractTextDocumentLayout, QColor, QDesktopServices, QFont, QFontMetrics, QPainter, QPalette,
                           QPen, QTextDocument, QTextOption)
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QScrollArea,
                               QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from ..i18n import L
from ..numfmt import nz


def resource_path(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / rel


def open_folder(path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def int_spin(value: int, lo: int, hi: int, suffix: str = "", step: int = 1) -> QSpinBox:
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(value)
    s.setSingleStep(step)
    s.setKeyboardTracking(False)
    if suffix:
        s.setSuffix(suffix)
    return s


def dbl_spin(value: float, lo: float, hi: float, suffix: str = "", dec: int = 1, step: float = 1.0) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setDecimals(dec)
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setValue(value)
    s.setKeyboardTracking(False)
    if suffix:
        s.setSuffix(suffix)
    return s


def combo(items, current=None) -> QComboBox:
    """items: list of (label, data) or plain strings."""
    c = QComboBox()
    for it in items:
        if isinstance(it, tuple):
            c.addItem(it[0], it[1])
        else:
            c.addItem(str(it), it)
    if current is not None:
        i = c.findData(current)
        if i >= 0:
            c.setCurrentIndex(i)
    return c


def row(label: str, widget: QWidget, tip: str = "", width: int = 118) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    lb = QLabel(label)
    lb.setMinimumWidth(width)
    lb.setMaximumWidth(width + 40)
    lb.setWordWrap(True)
    h.addWidget(lb)
    h.addWidget(widget, 1)
    if tip:
        lb.setToolTip(tip)
        widget.setToolTip(tip)
    return w


def section(text: str) -> QLabel:
    lb = QLabel(text.upper())
    lb.setObjectName("Section")
    return lb


def hint(text: str) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("Hint")
    lb.setWordWrap(True)
    lb.setTextFormat(Qt.TextFormat.RichText)
    return lb


class LiveText(QWidget):
    """Rich-text readout for values that change many times per second.

    A QLabel asks the whole window to lay itself out again on every setText; with live numbers that meant a full
    window repaint 20× a second (≈ 90 ms each on a large Retina screen). LiveText only repaints itself. Its height
    is reserved for `lines` lines and grows (never shrinks) when a longer text needs more room."""

    def __init__(self, text: str = "", lines: int = 1, boxed: bool = False, muted: bool = False, px: int = 13,
                 align=Qt.AlignmentFlag.AlignLeft, parent=None):
        super().__init__(parent)
        from . import theme
        self._theme = theme
        self._doc = QTextDocument(self)
        self._doc.setDocumentMargin(0)
        f = QFont(self.font())
        f.setPixelSize(theme.px(px))
        self._doc.setDefaultFont(f)
        opt = QTextOption(align)
        opt.setWrapMode(QTextOption.WrapMode.WordWrap)
        self._doc.setDefaultTextOption(opt)
        self._color = QColor(theme.MUTED if muted else theme.TEXT)
        self._boxed = boxed
        self._pad = 8 if boxed else 0
        self._html: str | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(lines * QFontMetrics(f).lineSpacing() + 2 * self._pad + (2 if boxed else 0))
        self.setText(text)

    def text(self) -> str:
        return self._html or ""

    def setText(self, html: str):
        html = html or ""
        if html == self._html:
            return
        self._html = html
        self._doc.setHtml(self._theme.sz(html))
        self._fit()
        self.update()

    def _fit(self):
        w = self.width() - 2 * self._pad - (2 if self._boxed else 0)
        if w <= 20:
            return
        self._doc.setTextWidth(w)
        need = math.ceil(self._doc.size().height()) + 2 * self._pad + (2 if self._boxed else 0)
        if need > self.height():
            self.setFixedHeight(need)         # rare (a warning line appears); never shrinks back → no jumping

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def sizeHint(self) -> QSize:
        return QSize(240, self.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(60, self.height())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._boxed:
            p.setPen(QPen(QColor(self._theme.BORDER), 1))
            p.setBrush(QColor(self._theme.PANEL))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        b = 1 if self._boxed else 0
        p.translate(self._pad + b, self._pad + b)
        ctx = QAbstractTextDocumentLayout.PaintContext()
        ctx.palette.setColor(QPalette.ColorRole.Text, self._color)
        ctx.clip = QRectF(0, 0, self.width() - 2 * (self._pad + b), self.height() - 2 * (self._pad + b))
        p.setClipRect(ctx.clip)
        self._doc.documentLayout().draw(p, ctx)
        p.end()


def card() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("Card")
    v = QVBoxLayout(f)
    v.setContentsMargins(12, 10, 12, 10)
    v.setSpacing(6)
    return f, v


def side_scroll(panel: QWidget, width: int = 340) -> QScrollArea:
    """Fixed-width, vertically scrolling control column."""
    panel.setObjectName("LeftPanel")
    for cb in panel.findChildren(QComboBox):
        cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(8)
    sc = QScrollArea()
    sc.setObjectName("LeftScroll")
    sc.setWidget(panel)
    sc.setWidgetResizable(True)
    sc.setFixedWidth(width)
    sc.setFrameShape(QScrollArea.Shape.NoFrame)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    sc.viewport().setObjectName("LeftPanel")
    for w in (panel, sc.viewport()):
        w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    return sc


def ask(parent, title: str, text: str) -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.NoIcon)
    box.setWindowTitle(title)
    box.setText(text)
    yes = box.addButton(L("Có", "Yes"), QMessageBox.ButtonRole.YesRole)
    no = box.addButton(L("Không", "No"), QMessageBox.ButtonRole.NoRole)
    box.setDefaultButton(yes)
    box.setEscapeButton(no)
    box.exec()
    return box.clickedButton() is yes


def info(parent, title: str, text: str) -> None:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.NoIcon)
    box.setWindowTitle(title)
    box.setText(text)
    box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
    box.exec()


def repolish(w: QWidget) -> None:
    """Re-apply the stylesheet after changing a widget's objectName."""
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def fmt(v: float, dec: int = 2) -> str:
    """Number with '.' decimals and a proper minus sign."""
    s = f"{nz(v, dec):.{dec}f}"
    return s.replace("-", "−")
