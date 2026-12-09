"""Display page: theme (dark / light, high contrast), own text and background colours, text size.

The choice is stored in the settings and applied when the app starts (a restart keeps the open session and step).
The preview on this page shows the result before restarting, with the text / background contrast ratio."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..i18n import L
from . import theme
from .common import card, combo, hint, row, section


def presets() -> list[tuple[str, str]]:
    return [(L("Tối", "Dark"), "dark"), (L("Tối — tương phản cao", "Dark — high contrast"), "dark_hc"),
            (L("Sáng", "Light"), "light"), (L("Sáng — tương phản cao", "Light — high contrast"), "light_hc")]


class DisplayPage(QWidget):
    def __init__(self, state, restart, parent=None):
        super().__init__(parent)
        self.state = state
        self.restart = restart                       # callable(message) → asks, then restarts the app
        st = state.settings
        self.text_col = str(st.value("ui/text_color", "") or "")
        self.bg_col = str(st.value("ui/bg_color", "") or "")
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        left, lv = card()
        lv.addWidget(section(L("Hiển thị", "Display")))
        self.preset = combo(presets(), str(st.value("ui/theme", "dark") or "dark"))
        lv.addWidget(row(L("Giao diện", "Theme"), self.preset))
        self.b_text, self.b_text_def = QPushButton(), QPushButton(L("Mặc định", "Default"))
        self.b_bg, self.b_bg_def = QPushButton(), QPushButton(L("Mặc định", "Default"))
        for lab, b, d in ((L("Màu chữ", "Text colour"), self.b_text, self.b_text_def),
                          (L("Màu nền", "Background colour"), self.b_bg, self.b_bg_def)):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(b, 1)
            h.addWidget(d)
            lv.addWidget(row(lab, w))
        try:
            cur = int(st.value("ui/scale", 100) or 100)
        except (TypeError, ValueError):
            cur = 100
        self.scale = combo([(f"{s} %", s) for s in theme.SCALES], cur if cur in theme.SCALES else 100)
        lv.addWidget(row(L("Cỡ chữ", "Text size"), self.scale))
        lv.addWidget(hint(L(
            "Đọc từ xa khi đang chỉnh máy: chọn giao diện tương phản cao, chữ lớn hơn, và dùng nút ⛶ Toàn màn hình trên "
            "đồng hồ của từng bước.",
            "Reading from the machine: choose a high-contrast theme and larger text, and use ⛶ Full screen on each "
            "step's meters.")))
        h = QHBoxLayout()
        self.b_apply = QPushButton(L("Áp dụng (khởi động lại app)", "Apply (restarts the app)"))
        self.b_apply.setObjectName("Primary")
        self.b_reset = QPushButton(L("Về mặc định", "Back to defaults"))
        h.addWidget(self.b_apply)
        h.addWidget(self.b_reset)
        h.addStretch(1)
        lv.addLayout(h)
        lv.addStretch(1)
        right, rv = card()
        rv.addWidget(section(L("Xem trước", "Preview")))
        self.preview = QFrame()
        self.preview.setObjectName("Preview")
        pv = QVBoxLayout(self.preview)
        pv.setContentsMargins(16, 14, 16, 14)
        self.pv_title = QLabel(L("Repro level", "Repro level"))
        self.pv_text = QLabel(L("Phát phần <b>1 kHz</b> của băng hiệu chuẩn và chỉnh Repro level.",
                                "Play the <b>1 kHz</b> section of the calibration tape and adjust Repro level."))
        self.pv_muted = QLabel(L("Chữ phụ: gợi ý và chú thích", "Secondary text: hints and notes"))
        self.pv_vals = QLabel()
        for wdg in (self.pv_title, self.pv_text, self.pv_muted, self.pv_vals):
            wdg.setTextFormat(Qt.TextFormat.RichText)
            wdg.setWordWrap(True)
            pv.addWidget(wdg)
        rv.addWidget(self.preview)
        self.contrast = QLabel()
        self.contrast.setWordWrap(True)
        self.contrast.setTextFormat(Qt.TextFormat.RichText)
        rv.addWidget(self.contrast)
        rv.addStretch(1)
        root.addWidget(left, 1)
        root.addWidget(right, 1)
        self.preset.currentIndexChanged.connect(self._preview)
        self.scale.currentIndexChanged.connect(self._preview)
        self.b_text.clicked.connect(lambda: self._pick("text"))
        self.b_bg.clicked.connect(lambda: self._pick("bg"))
        self.b_text_def.clicked.connect(lambda: self._set("text", ""))
        self.b_bg_def.clicked.connect(lambda: self._set("bg", ""))
        self.b_apply.clicked.connect(self.apply)
        self.b_reset.clicked.connect(self.reset)
        self._preview()

    # ------------------------------------------------------------------ choices
    def colors(self) -> dict:
        return theme.resolve(self.preset.currentData(), self.text_col, self.bg_col)

    def _pick(self, which: str):
        cur = self.colors()["TEXT" if which == "text" else "BG"]
        c = QColorDialog.getColor(QColor(cur), self, L("Chọn màu", "Choose a colour"))
        try:
            ok = c.isValid()
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            self._set(which, c.name().upper())

    def _set(self, which: str, value: str):
        if which == "text":
            self.text_col = value
        else:
            self.bg_col = value
        self._preview()

    def _swatch(self, b: QPushButton, col: str, own: bool):
        b.setText(("■  " + col) if own else L("Theo giao diện", "From the theme") + f"  ({col})")
        b.setStyleSheet(f"QPushButton {{ color: {col}; }}" if own else "")

    def _preview(self, *_):
        c = self.colors()
        sc = (self.scale.currentData() or 100) / 100.0
        p = lambda n: int(round(n * sc))  # noqa: E731
        self._swatch(self.b_text, c["TEXT"], bool(self.text_col))
        self._swatch(self.b_bg, c["BG"], bool(self.bg_col))
        self.preview.setStyleSheet(
            f"QFrame#Preview {{ background: {c['PANEL']}; border: 1px solid {c['BORDER']}; border-radius: 10px; }}"
            f"QFrame#Preview QLabel {{ background: transparent; color: {c['TEXT']}; font-size: {p(13)}px; }}")
        self.pv_title.setText(f"<span style='font-size:{p(20)}px; font-weight:700'>"
                              f"{L('Repro level', 'Repro level')}</span>")
        self.pv_muted.setText(f"<span style='color:{c['MUTED']}; font-size:{p(12)}px'>"
                              f"{L('Chữ phụ: gợi ý và chú thích', 'Secondary text: hints and notes')}</span>")
        self.pv_vals.setText(f"<span style='font-size:{p(26)}px; font-weight:700; color:{c['CHANNEL']}'>L +0.05 dB</span>"
                             f"&nbsp;&nbsp;<span style='font-size:{p(26)}px; font-weight:700; color:{c['WARN']}'>R −0.42 dB</span>"
                             f"&nbsp;&nbsp;<span style='font-size:{p(26)}px; font-weight:700; color:{c['DANGER']}'>−1.80 dB</span>")
        r1 = theme.contrast(c["TEXT"], c["PANEL"])
        r2 = theme.contrast(c["MUTED"], c["PANEL"])
        good = r1 >= 7 and r2 >= 4.5
        # shown on this page (current look), so in the current theme's colours — not the preview's
        col = theme.CHANNEL if good else (theme.WARN if r1 >= 4.5 else theme.DANGER)
        self.contrast.setText(
            f"<span style='color:{col}'>" + L("Tương phản chữ / nền", "Contrast text / background") +
            f": <b>{r1:.1f} : 1</b> · " + L("chữ phụ", "secondary text") + f" <b>{r2:.1f} : 1</b></span><br>" +
            L("Dễ đọc từ xa: từ 7 : 1 (chữ phụ từ 4,5 : 1).", "Easy to read from a distance: 7 : 1 or more (secondary "
              "text 4.5 : 1)."))

    # ------------------------------------------------------------------ apply
    def save(self):
        st = self.state.settings
        st.setValue("ui/theme", self.preset.currentData())
        st.setValue("ui/text_color", self.text_col)
        st.setValue("ui/bg_color", self.bg_col)
        st.setValue("ui/scale", int(self.scale.currentData() or 100))
        st.sync()

    def apply(self):
        self.save()
        self.restart(L("Khởi động lại app để dùng cách hiển thị mới?", "Restart the app to use the new display settings?"))

    def reset(self):
        self.text_col = self.bg_col = ""
        self.preset.setCurrentIndex(max(0, self.preset.findData("dark")))
        self.scale.setCurrentIndex(max(0, self.scale.findData(100)))
        self._preview()


def configure_from(settings) -> None:
    """Start-up: set the theme module from the saved display settings."""
    try:
        sc = int(settings.value("ui/scale", 100) or 100)
    except (TypeError, ValueError):
        sc = 100
    theme.configure(str(settings.value("ui/theme", "dark") or "dark"), str(settings.value("ui/text_color", "") or ""),
                    str(settings.value("ui/bg_color", "") or ""), sc / 100.0)
