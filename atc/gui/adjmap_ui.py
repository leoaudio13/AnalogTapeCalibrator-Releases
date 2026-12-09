"""'Where to adjust': the machine's photo with the control for the current step highlighted, and the map editor."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)

from .. import adjmap as AM, machines
from ..i18n import L
from . import theme
from .common import hint, info


def adj_names() -> dict[str, str]:
    d = {k: L(vi, en) for k, (en, vi) in machines.ADJUSTMENTS}
    d.update({k: L(vi, en) for k, (en, vi) in AM.EXTRA_ADJ})
    return d


def store_for(state) -> AM.Store:
    return AM.Store(state.docs_dir() / "Machine maps")


class MapView(QWidget):
    """The photo, scaled to fit; markers; highlighted keys pulse. In edit mode a click reports the position."""
    clicked = Signal(float, float)

    def __init__(self, parent=None, edit: bool = False):
        super().__init__(parent)
        self.pm: QPixmap | None = None
        self.map: AM.AdjMap | None = None
        self.hi: list[str] = []
        self.track: int | None = None
        self.edit = edit
        self.sel: tuple[str, int] | None = None
        self.setMinimumSize(120, 90)
        self.setCursor(Qt.CursorShape.CrossCursor if edit else Qt.CursorShape.PointingHandCursor)
        self._t = QTimer(self)
        self._t.setInterval(80)
        self._t.timeout.connect(self.update)

    def set_map(self, m: AM.AdjMap | None, pm: QPixmap | None):
        self.map, self.pm = m, pm
        self.update()

    def set_highlight(self, keys: list[str], track: int | None = None):
        self.hi, self.track = list(keys), track
        if keys and not self._t.isActive():
            self._t.start()
        elif not keys:
            self._t.stop()
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(260, 170)

    def _img_rect(self) -> QRectF:
        if self.pm is None or self.pm.isNull():
            return QRectF(self.rect())
        w, h = self.width(), self.height()
        iw, ih = self.pm.width() / self.pm.devicePixelRatio(), self.pm.height() / self.pm.devicePixelRatio()
        k = min(w / iw, h / ih)
        return QRectF((w - iw * k) / 2, (h - ih * k) / 2, iw * k, ih * k)

    def mousePressEvent(self, e):
        r = self._img_rect()
        p = e.position()
        if r.contains(p):
            self.clicked.emit((p.x() - r.left()) / r.width(), (p.y() - r.top()) / r.height())

    def hideEvent(self, e):
        self._t.stop()
        super().hideEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        if self.hi:
            self._t.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.fillRect(self.rect(), QColor(theme.PLOT_BG))
        if self.pm is None or self.pm.isNull():
            p.end()
            return
        r = self._img_rect()
        p.drawPixmap(r, self.pm, QRectF(self.pm.rect()))
        if self.map is None:
            p.end()
            return
        names = adj_names()
        f = QFont(self.font())
        f.setPixelSize(theme.px(11 if self.width() > 300 else 10))
        f.setBold(True)
        p.setFont(f)
        pulse = 0.5 + 0.5 * math.sin(time.monotonic() * 6.0)
        hi_markers = self.map.for_keys(self.hi, self.track) if self.hi else []
        for m in self.map.markers:
            c = QPointF(r.left() + m.x * r.width(), r.top() + m.y * r.height())
            lit = m in hi_markers or (self.sel is not None and (m.key, m.track) == self.sel)
            if self.hi and not lit and not self.edit:
                p.setPen(QPen(QColor(255, 255, 255, 90), 1))
                p.setBrush(QColor(0, 0, 0, 60))
                p.drawEllipse(c, 4, 4)
                continue
            rad = 9 + 5 * pulse if lit else 7
            col = QColor(theme.ACCENT if lit else "#FFFFFF")
            p.setPen(QPen(QColor(0, 0, 0, 160), 4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, rad, rad)
            p.setPen(QPen(col, 2.2))
            p.drawEllipse(c, rad, rad)
            if lit or self.edit:
                txt = m.label or names.get(m.key, m.key)
                if m.track >= 0:
                    txt += f" · {m.track + 1}"
                fm = p.fontMetrics()
                tw = fm.horizontalAdvance(txt) + 10
                box = QRectF(c.x() + rad + 3, c.y() - 9, tw, 18)
                if box.right() > self.width():
                    box.moveRight(c.x() - rad - 3)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 190))
                p.drawRoundedRect(box, 4, 4)
                p.setPen(col)
                p.drawText(box, Qt.AlignmentFlag.AlignCenter, txt)
        p.end()


class AdjMapBox(QWidget):
    """Small panel in a wizard step: the photo with this step's control(s) highlighted, or how to add one."""

    def __init__(self, page, step: str):
        super().__init__()
        self.page = page
        self.state = page.state
        self.step = step
        self.setFixedWidth(270)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.title = QLabel()
        self.title.setObjectName("Muted")
        v.addWidget(self.title)
        self.view = MapView()
        self.view.setFixedHeight(160)
        self.view.clicked.connect(lambda *_: self._open_big())
        v.addWidget(self.view)
        self.empty = hint(L("Chưa có ảnh vị trí chiết áp cho máy này. Thêm ảnh của bạn (hoặc nhập file map) để app chỉ đúng "
                            "nút cần vặn ở mỗi bước.",
                            "No adjustment photo for this machine yet. Add your own photo (or import a map file) and the "
                            "app points at the control to turn in every step."))
        v.addWidget(self.empty)
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        self.b_edit = QPushButton()
        self.b_edit.clicked.connect(self._edit)
        h.addWidget(self.b_edit)
        h.addStretch(1)
        v.addLayout(h)
        self.state.setupChanged.connect(self.reload)
        self.state.mapsChanged.connect(self.reload)       # a map saved from any step shows in every step
        self._key = None
        self.reload()

    def keys(self) -> list[str]:
        s = self.state.setup
        return [k for k in AM.STEP_ADJ.get(self.step, []) if k == "speed" or s.has(k)]

    def reload(self):
        s = self.state.setup
        st = store_for(self.state)
        m = st.load(s.machine_key)
        self._key = s.machine_key
        pm = QPixmap(str(st.image_path(m))) if m is not None else None
        have = m is not None and pm is not None and not pm.isNull()
        self.view.set_map(m if have else None, pm if have else None)
        keys = self.keys()
        names = adj_names()
        marked = have and bool(m.for_keys(keys))
        self.view.set_highlight(keys if have else [])
        self.view.setVisible(have)
        self.empty.setVisible(not have)
        self.title.setText(("📍 " + L("Vặn ở đây: ", "Turn here: ") + " / ".join(names.get(k, k) for k in keys))
                           if marked else ("📍 " + L("Vị trí chỉnh", "Where to adjust")))
        self.b_edit.setText(L("Sửa ảnh / điểm…", "Edit photo / markers…") if have else
                            L("📷 Thêm ảnh máy…", "📷 Add a machine photo…"))

    def _edit(self):
        d = AdjMapDialog(self.state, self)
        d.exec()
        self.reload()

    def _open_big(self):
        d = QDialog(self)
        d.setWindowTitle(self.title.text())
        d.resize(1000, 700)
        v = QVBoxLayout(d)
        big = MapView()
        big.set_map(self.view.map, self.view.pm)
        big.set_highlight(self.view.hi)
        v.addWidget(big, 1)
        d.exec()


class AdjMapDialog(QDialog):
    """Map editor: load a photo, pick an adjustment, click where it is on the photo. Export / import .atcmap."""

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        s = state.setup
        self.store = store_for(state)
        self.setWindowTitle(L("Vị trí chỉnh — ", "Where to adjust — ") + (s.machine_name or s.machine_key))
        self.resize(1100, 720)
        self.map = self.store.load(s.machine_key) or AM.AdjMap(s.machine_key, s.machine_name)
        self.map.machine_name = s.machine_name or self.map.machine_name
        self._new_image = None
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(hint(L("1. Thêm ảnh rõ của tấm chỉnh / card kênh. 2. Chọn một mục bên dưới. 3. Bấm vào đúng chiết áp "
                              "trên ảnh. Có thể ghi tên in trên máy (vd. “R12 HF”).",
                              "1. Add a clear photo of the alignment panel / channel cards. 2. Pick an item below. 3. Click "
                              "the control on the photo. Optionally type the name printed on the machine (e.g. “R12 HF”).")))
        b_img = QPushButton(L("📷 Chọn ảnh…", "📷 Choose photo…"))
        b_img.clicked.connect(self._pick_image)
        left.addWidget(b_img)
        self.list = QListWidget()
        left.addWidget(self.list, 1)
        self.label = QLineEdit()
        self.label.setPlaceholderText(L("tên in trên máy (tuỳ chọn)", "name printed on the machine (optional)"))
        self.label.editingFinished.connect(self._label_changed)
        left.addWidget(self.label)
        b_rm = QPushButton(L("Xoá điểm này", "Remove this marker"))
        b_rm.clicked.connect(self._remove)
        left.addWidget(b_rm)
        hb = QHBoxLayout()
        b_imp = QPushButton(L("Nhập…", "Import…"))
        b_exp = QPushButton(L("Xuất…", "Export…"))
        b_imp.clicked.connect(self._import)
        b_exp.clicked.connect(self._export)
        hb.addWidget(b_imp)
        hb.addWidget(b_exp)
        left.addLayout(hb)
        hs = QHBoxLayout()
        b_save = QPushButton(L("Lưu", "Save"))
        b_save.setObjectName("Primary")
        b_close = QPushButton(L("Đóng", "Close"))
        b_save.clicked.connect(self._save)
        b_close.clicked.connect(self.reject)
        hs.addStretch(1)
        hs.addWidget(b_close)
        hs.addWidget(b_save)
        left.addLayout(hs)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(300)
        root.addWidget(lw)
        self.view = MapView(edit=True)
        self.view.clicked.connect(self._place)
        root.addWidget(self.view, 1)
        self.list.currentRowChanged.connect(self._row)
        self._fill_list()
        pm = QPixmap(str(self.store.image_path(self.map))) if self.map.image else None
        self.view.set_map(self.map, pm)

    def _items(self) -> list[tuple[str, int]]:
        s = self.state.setup
        keys = [k for k, _ in machines.ADJUSTMENTS if s.has(k)] + [k for k, _ in AM.EXTRA_ADJ]
        per_track = {"rep_level", "rep_hf", "rep_lf", "bias", "rec_level", "rec_hf", "rec_lf"}
        out = []
        for k in keys:
            if k in per_track and 1 < s.tracks <= 2:
                out += [(k, t) for t in range(s.tracks)]
            else:
                out.append((k, -1))
        return out

    def _fill_list(self):
        names = adj_names()
        tn = self.state.setup.track_names()
        cur = self.list.currentRow()
        self.list.clear()
        for k, t in self._items():
            have = any(m.key == k and m.track == t for m in self.map.markers)
            txt = names.get(k, k) + (f" — {tn[t]}" if t >= 0 and t < len(tn) else "")
            it = QListWidgetItem(("✓ " if have else "○ ") + txt)
            it.setData(Qt.ItemDataRole.UserRole, (k, t))
            self.list.addItem(it)
        self.list.setCurrentRow(max(0, cur))
        self._row(self.list.currentRow())

    def _cur(self):
        it = self.list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it is not None else None

    def _row(self, _r):
        c = self._cur()
        self.view.sel = tuple(c) if c else None
        m = next((m for m in self.map.markers if c and (m.key, m.track) == tuple(c)), None)
        self.label.setText(m.label if m else "")
        self.view.update()

    def _place(self, x, y):
        c = self._cur()
        if c is None or self.view.pm is None:
            return
        self.map.set_marker(c[0], x, y, c[1], self.label.text().strip())
        r = self.list.currentRow()
        self.list.blockSignals(True)
        self._fill_list()
        self.list.blockSignals(False)
        if r + 1 < self.list.count():
            self.list.setCurrentRow(r + 1)           # next control
        self.view.update()

    def _label_changed(self):
        c = self._cur()
        for m in self.map.markers:
            if c and (m.key, m.track) == tuple(c):
                m.label = self.label.text().strip()
        self.view.update()

    def _remove(self):
        c = self._cur()
        if c:
            self.map.remove(c[0], c[1])
            self._fill_list()
            self.view.update()

    def _pick_image(self):
        fn, _ = QFileDialog.getOpenFileName(self, L("Ảnh máy", "Machine photo"), "",
                                            "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not fn:
            return
        pm = QPixmap(fn)
        if pm.isNull():
            info(self, "AnalogTapeCalibrator", L("Không mở được ảnh này.", "This photo can't be opened."))
            return
        self._new_image = fn
        self.view.set_map(self.map, pm)

    def _save(self):
        if self._new_image is None and not self.map.image:
            info(self, "AnalogTapeCalibrator", L("Hãy chọn ảnh trước.", "Choose a photo first."))
            return
        try:
            self.store.save(self.map, self._new_image)
        except (OSError, ValueError) as e:
            info(self, "AnalogTapeCalibrator", str(e))
            return
        self.state.mapsChanged.emit()
        self.state.log.emit(L(f"Đã lưu vị trí chỉnh cho {self.map.machine_name} ({len(self.map.markers)} điểm)",
                              f"Adjustment map saved for {self.map.machine_name} ({len(self.map.markers)} markers)"))
        self.accept()

    def _export(self):
        if not self.map.image:
            info(self, "AnalogTapeCalibrator", L("Lưu ảnh + điểm trước khi xuất.", "Save a photo and markers first."))
            return
        self.store.save(self.map, self._new_image)
        self._new_image = None
        self.state.mapsChanged.emit()
        fn, _ = QFileDialog.getSaveFileName(self, L("Xuất map", "Export map"),
                                            f"{AM._safe(self.map.machine_key)}.atcmap", "AnalogTapeCalibrator map (*.atcmap)")
        if fn:
            self.store.export(self.map, fn)
            self.state.log.emit(L(f"Đã xuất {fn}", f"Exported {fn}"))

    def _import(self):
        fn, _ = QFileDialog.getOpenFileName(self, L("Nhập map", "Import map"), "", "AnalogTapeCalibrator map (*.atcmap)")
        if not fn:
            return
        try:
            m = self.store.import_file(fn, self.state.setup.machine_key)
        except (OSError, ValueError, KeyError) as e:
            info(self, "AnalogTapeCalibrator", str(e))
            return
        self.map = m
        self._new_image = None
        self._fill_list()
        self.view.set_map(m, QPixmap(str(self.store.image_path(m))))
        self.state.mapsChanged.emit()
