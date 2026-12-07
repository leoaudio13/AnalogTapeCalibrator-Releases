"""Colours and the Qt stylesheet (dark, macOS-like) — shared Clarity look, amber accent."""

BG = "#14161A"
PANEL = "#1C1F24"
PANEL2 = "#23272E"
BORDER = "#2F343C"
TEXT = "#E8EAED"
MUTED = "#9AA0A8"
ACCENT = "#FFA62B"       # Clarity amber
ACCENT_DARK = "#B8730F"
MAXHOLD = "#FFB020"
AVG = "#8E96A3"
LIVE = "#2EA8FF"
CHANNEL = "#3DDC84"
IMD = "#C86BFA"
DANGER = "#FF5C5C"
WARN = "#FFB020"
GRID = "#2A2E35"

def qss(asset_dir: str = "") -> str:
    a = asset_dir.replace("\\", "/")
    return QSS + f"""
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


QSS = f"""
* {{ color: {TEXT}; font-size: 13px; }}
QMainWindow, QWidget#Root {{ background: {BG}; }}
QWidget#Header {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
QLabel#Title {{ font-size: 20px; font-weight: 700; }}
QLabel#Subtitle {{ color: {MUTED}; font-size: 12px; }}
QLabel#Slogan {{ color: {ACCENT}; font-size: 12px; font-style: italic; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Section {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QLabel#Big {{ font-size: 15px; font-weight: 600; }}
QWidget#DeviceBar {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
QListWidget#Nav {{ background: {PANEL}; border: none; border-right: 1px solid {BORDER}; padding-top: 8px; outline: 0; }}
QListWidget#Nav::item {{ padding: 10px 14px; margin: 2px 8px; border-radius: 8px; color: {MUTED}; }}
QListWidget#Nav::item:selected {{ background: {PANEL2}; color: {TEXT}; }}
QListWidget#Nav::item:hover {{ background: {PANEL2}; }}
QFrame#Card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px; }}
QPushButton {{ background: {PANEL2}; border: 1px solid {BORDER}; border-radius: 7px; padding: 6px 12px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: #5E646C; border-color: {PANEL2}; }}
QPushButton#Primary {{ background: {ACCENT}; border-color: {ACCENT}; color: #1A1206; font-weight: 700; }}
QPushButton#Primary:hover {{ background: #FFBA55; }}
QPushButton#Primary:disabled {{ background: #5A4220; color: #A89880; border-color: #5A4220; }}
QPushButton#Danger {{ background: #3A1F22; border-color: #6B2B30; color: #FFB4B4; }}
QPushButton#Danger:disabled {{ background: {PANEL2}; border-color: {PANEL2}; color: #5E646C; }}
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
QProgressBar {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 6px; height: 12px; text-align: center; font-size: 11px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
QTableWidget {{ background: {PANEL}; alternate-background-color: #1F2328; border: 1px solid {BORDER}; border-radius: 8px; gridline-color: {BORDER}; selection-background-color: {ACCENT_DARK}; }}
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
QWidget#LeftPanel {{ background: {BG}; }}
QLabel#Status {{ color: {MUTED}; }}
QPlainTextEdit {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 6px; font-family: Menlo, Consolas, monospace; font-size: 11px; }}
"""


def apply_palette(app) -> None:
    from PySide6.QtGui import QColor, QPalette
    p = QPalette()
    R = QPalette.ColorRole
    for role, col in ((R.Window, PANEL), (R.WindowText, TEXT), (R.Base, BG), (R.AlternateBase, PANEL2),
                      (R.Text, TEXT), (R.Button, PANEL2), (R.ButtonText, TEXT), (R.ToolTipBase, PANEL2),
                      (R.ToolTipText, TEXT), (R.Highlight, ACCENT_DARK), (R.HighlightedText, "#FFFFFF"),
                      (R.PlaceholderText, MUTED), (R.Link, ACCENT), (R.BrightText, "#FFFFFF")):
        p.setColor(role, QColor(col))
    for role in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#5E646C"))
    app.setPalette(p)

LIVE_TRACE = "#FFA62B"
REF_TRACE = "#4DD0E1"
TRACE_COLORS = ["#2EA8FF", "#3DDC84", "#FF5C8A", "#C86BFA", "#FFE14D", "#FF7043", "#90CAF9", "#A5D6A7",
                "#F48FB1", "#BCAAA4"]
PLOT_BG = "#101215"

EXTRA_QSS = f"""
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 8px; top: -1px; background: {PANEL}; }}
QTabBar::tab {{ background: {PANEL2}; color: {MUTED}; padding: 7px 14px; border: 1px solid {BORDER}; border-bottom: none;
               border-top-left-radius: 7px; border-top-right-radius: 7px; margin-right: 2px; }}
QTabBar::tab:selected {{ background: {PANEL}; color: {TEXT}; }}
QPushButton#Big {{ font-size: 15px; font-weight: 700; padding: 10px 14px; }}
QPushButton#Stop {{ background: #3A1F22; border-color: #FF5C5C; color: #FFD0D0; font-size: 15px; font-weight: 700; padding: 10px 14px; }}
QLabel#Readout {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; padding: 8px; }}
QLabel#Hint {{ color: {MUTED}; font-size: 12px; }}
QLabel#Warn {{ color: {WARN}; }}
QListWidget#Traces {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 6px; }}
QListWidget#Traces::item {{ padding: 3px 4px; }}
QListWidget#Traces::item:selected {{ background: {PANEL2}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding: 8px 8px 6px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {MUTED}; font-weight: 600; }}
"""
