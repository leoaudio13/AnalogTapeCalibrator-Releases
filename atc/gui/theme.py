"""Colours and the Qt stylesheet — shared Clarity look, amber accent.

The look is set once at start-up by `configure()` (Display page: theme, own text / background colours, text size);
every widget reads these module values when it paints, and `qss()` / `extra_qss()` build the stylesheet from them.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------- presets
_DARK = dict(
    BG="#14161A", PANEL="#1C1F24", PANEL2="#23272E", BORDER="#2F343C", TEXT="#E8EAED", MUTED="#9AA0A8",
    GRID="#2A2E35", GRID_MAJOR="#30353D", ZERO="#4A505A", ZONE_OK="#173A26", ZONE_WARN="#3A2E14", PLOT_BG="#101215",
    ALT_ROW="#1F2328", DISABLED="#5E646C", ACCENT_TEXT="#FFA62B", CHANNEL="#3DDC84", WARN="#FFB020", DANGER="#FF5C5C",
    LIVE="#2EA8FF", TL_CUR="#2B3442", TL_USE="#1F242C", TL_CUR_TEXT="#0E1116", HINT_PX=12, METER_BG="#14161A",
    TRACKS=["#2EA8FF", "#FF5C8A", "#3DDC84", "#C86BFA", "#FFE14D", "#4DD0E1", "#FF7043", "#90CAF9",
            "#A5D6A7", "#F48FB1", "#BCAAA4", "#FFD180"])
_DARK_HC = dict(_DARK, BG="#000000", PANEL="#0A0A0A", PANEL2="#1C1C1C", BORDER="#7A7A7A", TEXT="#FFFFFF",
                MUTED="#E4E4E4", GRID="#3A3A3A", GRID_MAJOR="#5C5C5C", ZERO="#9A9A9A", ZONE_OK="#0F4A26",
                ZONE_WARN="#4E3A0C", PLOT_BG="#000000", METER_BG="#1A1A1A", ALT_ROW="#141414", DISABLED="#9A9A9A", CHANNEL="#4DFF95",
                WARN="#FFC233", DANGER="#FF6B6B", TL_CUR="#3A4A60", TL_USE="#262626", HINT_PX=13)
_LIGHT = dict(
    BG="#F3F4F6", PANEL="#FFFFFF", PANEL2="#E7EAEE", BORDER="#C3C9D1", TEXT="#14171C", MUTED="#4B525C",
    GRID="#E3E6EA", GRID_MAJOR="#C9CED5", ZERO="#7C848F", ZONE_OK="#D2F2DE", ZONE_WARN="#FBE7C4", PLOT_BG="#FFFFFF",
    ALT_ROW="#F6F7F9", DISABLED="#A0A6AE", ACCENT_TEXT="#A65A00", CHANNEL="#15803D", WARN="#B45309", DANGER="#C62828",
    LIVE="#1565C0", TL_CUR="#FFD9A0", TL_USE="#E9EDF2", TL_CUR_TEXT="#14171C", HINT_PX=12, METER_BG="#E3E6EA",
    TRACKS=["#1565C0", "#C2185B", "#2E7D32", "#7B1FA2", "#B8860B", "#00838F", "#D84315", "#3949AB",
            "#558B2F", "#AD1457", "#6D4C41", "#EF6C00"])
_LIGHT_HC = dict(_LIGHT, BG="#FFFFFF", PANEL="#FFFFFF", PANEL2="#E6E6E6", BORDER="#5C5C5C", TEXT="#000000",
                 MUTED="#262626", GRID="#D4D4D4", GRID_MAJOR="#9E9E9E", ZERO="#555555", ZONE_OK="#BDEBCB",
                 ZONE_WARN="#F8D9A0", ALT_ROW="#F2F2F2", DISABLED="#7A7A7A", CHANNEL="#0B6B2E", WARN="#8A4100",
                 DANGER="#B00020", HINT_PX=13, METER_BG="#DADADA")
PRESETS = {"dark": _DARK, "dark_hc": _DARK_HC, "light": _LIGHT, "light_hc": _LIGHT_HC}
SCALES = [100, 115, 130, 150, 175, 200]

# fixed brand colours
ACCENT = "#FFA62B"       # Clarity amber
ACCENT_DARK = "#B8730F"
MAXHOLD = "#FFB020"
AVG = "#8E96A3"
IMD = "#C86BFA"
LIVE_TRACE = "#FFA62B"
REF_TRACE = "#4DD0E1"
PRIMARY_TEXT = "#1A1206"

# current values (set by configure; dark by default so tests and tools need nothing)
BG = PANEL = PANEL2 = BORDER = TEXT = MUTED = GRID = GRID_MAJOR = ZERO = ZONE_OK = ZONE_WARN = PLOT_BG = ""
METER_BG = ""
ALT_ROW = DISABLED = ACCENT_TEXT = CHANNEL = WARN = DANGER = LIVE = TL_CUR = TL_USE = TL_CUR_TEXT = ""
HINT_PX = 12
TRACKS: list[str] = []
TRACE_COLORS: list[str] = []
SCALE = 1.0
IS_LIGHT = False


# ---------------------------------------------------------------------------- colour helpers
def _rgb(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _hex(r: float, g: float, b: float) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in (r, g, b))


def mix(a: str, b: str, t: float) -> str:
    """a → b by t (0 = a, 1 = b)."""
    (r1, g1, b1), (r2, g2, b2) = _rgb(a), _rgb(b)
    return _hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def luminance(c: str) -> float:
    """WCAG relative luminance 0…1."""
    def lin(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(c)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio (1…21); 4.5 is the usual minimum for body text, 7 for easy reading."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def valid_color(c: str) -> bool:
    return bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", c or ""))


def resolve(preset: str = "dark", text: str = "", bg: str = "") -> dict:
    """The colour set for a preset plus the user's own text / background colours."""
    base = dict(PRESETS.get(preset, _DARK))
    if valid_color(bg):
        light = luminance(bg) > 0.4
        sem = _LIGHT if light else _DARK          # status / trace colours that read on that background
        toward = "#000000" if light else "#FFFFFF"
        base.update({k: sem[k] for k in ("CHANNEL", "WARN", "DANGER", "LIVE", "TRACKS", "ACCENT_TEXT", "ZONE_OK",
                                          "ZONE_WARN", "TL_CUR_TEXT")})
        base.update(BG=bg.upper(), PLOT_BG=mix(bg, toward, 0.02), PANEL=mix(bg, toward, 0.05),
                    PANEL2=mix(bg, toward, 0.10), BORDER=mix(bg, toward, 0.24), GRID=mix(bg, toward, 0.10),
                    GRID_MAJOR=mix(bg, toward, 0.18), ZERO=mix(bg, toward, 0.40), ALT_ROW=mix(bg, toward, 0.07),
                    TL_CUR=mix(bg, ACCENT, 0.45), TL_USE=mix(bg, toward, 0.08), METER_BG=mix(bg, toward, 0.12))
        if not valid_color(text):
            base["TEXT"] = "#000000" if light else "#FFFFFF"
            base["MUTED"] = mix(base["TEXT"], bg, 0.28)
            base["DISABLED"] = mix(base["TEXT"], bg, 0.55)
    if valid_color(text):
        base["TEXT"] = text.upper()
        base["MUTED"] = mix(text, base["BG"], 0.25)
        base["DISABLED"] = mix(text, base["BG"], 0.55)
    return base


def configure(preset: str = "dark", text: str = "", bg: str = "", scale: float = 1.0) -> None:
    g = globals()
    vals = resolve(preset, text, bg)
    for k, v in vals.items():
        g[k] = v
    g["TRACKS"] = list(vals["TRACKS"])
    g["TRACE_COLORS"] = list(vals["TRACKS"])
    g["SCALE"] = max(0.8, min(2.5, float(scale or 1.0)))
    g["IS_LIGHT"] = luminance(vals["BG"]) > 0.4


def px(n: float) -> int:
    """A pixel size at the chosen text size."""
    return int(round(n * SCALE))


_FS = re.compile(r"font-size:\s*(\d+(?:\.\d+)?)px")


def sz(html: str) -> str:
    """Scale the font sizes written into a rich-text string (the text itself, e.g. a translation, is unchanged)."""
    if SCALE == 1.0 or "font-size" not in html:
        return html
    return _FS.sub(lambda m: f"font-size:{px(float(m.group(1)))}px", html)


configure()


# ---------------------------------------------------------------------------- stylesheet
def qss(asset_dir: str = "") -> str:
    a = asset_dir.replace("\\", "/")
    return main_qss() + f"""
QAbstractSpinBox {{ padding-left: 8px; padding-right: 22px; }}
QCheckBox::indicator:checked {{ image: url({a}/check.png); }}
QTableView::indicator:checked {{ image: url({a}/check.png); }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 18px; border: none; background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {PANEL2}; }}
QAbstractSpinBox::up-arrow {{ image: url({a}/arrow_up.png); width: 9px; height: 9px; }}
QAbstractSpinBox::down-arrow {{ image: url({a}/arrow_down.png); width: 9px; height: 9px; }}
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::down-arrow:disabled {{ image: none; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox::down-arrow {{ image: url({a}/arrow_down.png); width: 9px; height: 9px; }}
"""


def main_qss() -> str:
    return f"""
* {{ color: {TEXT}; font-size: {px(13)}px; }}
QMainWindow, QWidget#Root {{ background: {BG}; }}
QWidget#Header {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
QLabel#Title {{ font-size: {px(20)}px; font-weight: 700; }}
QLabel#Subtitle {{ color: {MUTED}; font-size: {px(12)}px; }}
QLabel#Slogan {{ color: {ACCENT_TEXT}; font-size: {px(12)}px; font-style: italic; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Section {{ color: {MUTED}; font-size: {px(11)}px; font-weight: 600; letter-spacing: 1px; }}
QLabel#Big {{ font-size: {px(15)}px; font-weight: 600; }}
QWidget#DeviceBar {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
QListWidget#Nav {{ background: {PANEL}; border: none; border-right: 1px solid {BORDER}; padding-top: 8px; outline: 0; }}
QListWidget#Nav::item {{ padding: 10px 14px; margin: 2px 8px; border-radius: 8px; color: {MUTED}; }}
QListWidget#Nav::item:selected {{ background: {PANEL2}; color: {TEXT}; }}
QListWidget#Nav::item:hover {{ background: {PANEL2}; }}
QFrame#Card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px; }}
QPushButton {{ background: {PANEL2}; border: 1px solid {BORDER}; border-radius: 7px; padding: 6px 12px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {DISABLED}; border-color: {PANEL2}; }}
QPushButton#Primary {{ background: {ACCENT}; border-color: {ACCENT}; color: {PRIMARY_TEXT}; font-weight: 700; }}
QPushButton#Primary:hover {{ background: #FFBA55; }}
QPushButton#Primary:disabled {{ background: {mix(ACCENT, BG, 0.65)}; color: {mix(PRIMARY_TEXT, BG, 0.45)}; border-color: {mix(ACCENT, BG, 0.65)}; }}
QPushButton#Danger {{ background: {mix(DANGER, BG, 0.80)}; border-color: {mix(DANGER, BG, 0.45)}; color: {DANGER if IS_LIGHT else "#FFB4B4"}; }}
QPushButton#Danger:disabled {{ background: {PANEL2}; border-color: {PANEL2}; color: {DISABLED}; }}
QPushButton#Small {{ padding: 2px 8px; font-size: {px(11)}px; }}
QPushButton:checked {{ background: {ACCENT_DARK}; border-color: {ACCENT}; color: white; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 6px; padding: 4px 6px; min-height: 20px; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {PANEL2}; border: 1px solid {BORDER}; selection-background-color: {ACCENT_DARK}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {BORDER}; background: {BG}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QRadioButton {{ spacing: 8px; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid {MUTED}; background: {BG}; }}
QRadioButton::indicator:checked {{ border: 1px solid {ACCENT}; background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 {ACCENT}, stop:0.5 {ACCENT}, stop:0.62 {BG}, stop:1 {BG}); }}
QRadioButton::indicator:hover {{ border-color: {ACCENT}; }}
QTableView::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {MUTED}; background: {BG}; }}
QTableView::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QProgressBar {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 6px; height: 12px; text-align: center; font-size: {px(11)}px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
QTableWidget {{ background: {PANEL}; alternate-background-color: {ALT_ROW}; border: 1px solid {BORDER}; border-radius: 8px; gridline-color: {BORDER}; selection-background-color: {ACCENT_DARK}; }}
QHeaderView::section {{ background: {PANEL2}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER}; padding: 5px; font-weight: 600; }}
QTableCornerButton::section {{ background: {PANEL2}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 5px; min-width: 24px; }}
QStatusBar {{ background: {PANEL}; border-top: 1px solid {BORDER}; color: {MUTED}; }}
QDialog, QMessageBox, QInputDialog {{ background-color: {PANEL}; }}
QMessageBox QLabel, QInputDialog QLabel, QDialog QLabel {{ color: {TEXT}; background: transparent; }}
QMessageBox QPushButton, QInputDialog QPushButton, QDialogButtonBox QPushButton {{ min-width: 72px; }}
QToolTip {{ background: {PANEL2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 14px; margin: -6px 0; border-radius: 7px; }}
QSplitter::handle {{ background: {BG}; }}
QScrollArea#LeftScroll {{ background: {BG}; border: none; }}
QScrollArea#StepScroll, QScrollArea#StepScroll > QWidget > QWidget {{ background: transparent; border: none; }}
QWidget#LeftPanel {{ background: {BG}; }}
QLabel#Status {{ color: {MUTED}; }}
QPlainTextEdit {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 6px; font-family: Menlo, Consolas, monospace; font-size: {px(11)}px; }}
"""


def apply_palette(app) -> None:
    from PySide6.QtGui import QColor, QPalette
    p = QPalette()
    R = QPalette.ColorRole
    for role, col in ((R.Window, PANEL), (R.WindowText, TEXT), (R.Base, BG), (R.AlternateBase, PANEL2),
                      (R.Text, TEXT), (R.Button, PANEL2), (R.ButtonText, TEXT), (R.ToolTipBase, PANEL2),
                      (R.ToolTipText, TEXT), (R.Highlight, ACCENT_DARK), (R.HighlightedText, "#FFFFFF"),
                      (R.PlaceholderText, MUTED), (R.Link, ACCENT_TEXT), (R.BrightText, "#FFFFFF")):
        p.setColor(role, QColor(col))
    for role in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED))
    app.setPalette(p)


def extra_qss() -> str:
    return f"""
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 8px; top: -1px; background: {PANEL}; }}
QTabBar::tab {{ background: {PANEL2}; color: {MUTED}; padding: 7px 14px; border: 1px solid {BORDER}; border-bottom: none;
               border-top-left-radius: 7px; border-top-right-radius: 7px; margin-right: 2px; }}
QTabBar::tab:selected {{ background: {PANEL}; color: {TEXT}; }}
QPushButton#Big {{ font-size: {px(15)}px; font-weight: 700; padding: 10px 14px; }}
QPushButton#Stop {{ background: {mix(DANGER, BG, 0.80)}; border-color: {DANGER}; color: {DANGER if IS_LIGHT else "#FFD0D0"}; font-size: {px(15)}px; font-weight: 700; padding: 10px 14px; }}
QLabel#Readout {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; padding: 8px; }}
QLabel#Hint {{ color: {MUTED}; font-size: {px(HINT_PX)}px; }}
QLabel#Warn {{ color: {WARN}; }}
QListWidget#Traces {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 6px; }}
QListWidget#Traces::item {{ padding: 3px 4px; }}
QListWidget#Traces::item:selected {{ background: {PANEL2}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding: 8px 8px 6px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {MUTED}; font-weight: 600; }}
"""


# kept for code that still reads the old names
QSS = main_qss()
EXTRA_QSS = extra_qss()
