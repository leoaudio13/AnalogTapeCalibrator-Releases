"""Small shared GUI helpers."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from ..i18n import L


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
    s = f"{v:.{dec}f}"
    return s.replace("-", "−")
