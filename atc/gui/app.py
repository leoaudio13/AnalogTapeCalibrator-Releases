"""Main window."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QLocale, QProcess, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDockWidget, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMainWindow, QMessageBox, QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_NAME, AUTHOR, COMPANY, SLOGAN, VERSION, i18n
from ..i18n import LANGUAGES, L
from . import theme
from .common import ask, resource_path
from .demo_panel import DemoPanel
from .page_wizard import WizardPage
from .pages import AudioPage, GeneratorPage, LibraryPage, LogPage, MetersPage, flutter_page, measure_page
from .state import AppState
from .update_ui import UpdateController

FACEBOOK = "https://www.facebook.com/ClarityProductionsVietnam"


class _Logo(QLabel):
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            QDesktopServices.openUrl(QUrl(FACEBOOK))


def logo_widget(height: int = 40) -> QWidget:
    """Clarity Productions logo with the slogan right underneath it."""
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(2)
    img = _Logo()
    p = resource_path("assets/clarity_logo.png")
    pm = QPixmap(str(p)) if p.exists() else QPixmap()
    if not pm.isNull():
        app = QApplication.instance()
        dpr = app.devicePixelRatio() if app else 1.0
        pm = pm.scaledToHeight(int(height * dpr), Qt.TransformationMode.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        img.setPixmap(pm)
        if theme.IS_LIGHT:                  # the logo is light artwork: give it a dark plate on light themes
            img.setStyleSheet("background: #14161A; border-radius: 8px; padding: 4px 10px;")
    else:
        img.setText("<b>CLARITY</b> PRODUCTIONS")
    img.setCursor(Qt.CursorShape.PointingHandCursor)
    img.setToolTip(f"{COMPANY} on Facebook — {SLOGAN}")
    v.addWidget(img, 0, Qt.AlignmentFlag.AlignRight)
    sl = QLabel(SLOGAN)
    sl.setObjectName("Slogan")
    v.addWidget(sl, 0, Qt.AlignmentFlag.AlignRight)
    return w


class MainWindow(QMainWindow):
    def __init__(self, start_engine: bool = True):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {VERSION} — {COMPANY}")
        scr = QApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self.resize(min(1680, int(g.width() * 0.92)), min(1050, int(g.height() * 0.92)))
        else:
            self.resize(1440, 900)
        self.setMinimumSize(1100, 700)
        self.state = AppState()

        rootw = QWidget()
        rootw.setObjectName("Root")
        root = QVBoxLayout(rootw)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        hdr = QWidget()
        hdr.setObjectName("Header")
        hh = QHBoxLayout(hdr)
        hh.setContentsMargins(18, 10, 18, 10)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        t = QLabel(f"{APP_NAME} <span style='font-size:12px; font-weight:600; color:{theme.MUTED};'>v{VERSION}</span>")
        t.setText(theme.sz(t.text()))
        t.setObjectName("Title")
        t.setTextFormat(Qt.TextFormat.RichText)
        st = QLabel(L("Cân chỉnh máy băng cối analog từng bước · băng hiệu chuẩn NAB / CCIR · by Clarity Productions",
                      "Step-by-step analog tape machine alignment · calibration tapes NAB / CCIR · by Clarity Productions"))
        st.setObjectName("Subtitle")
        st.setWordWrap(True)                      # long translations wrap instead of being cut off
        st.setMinimumWidth(120)
        tv.addWidget(t)
        tv.addWidget(st)
        hh.addLayout(tv, 1)
        self.engine_lbl = QLabel()
        self.engine_lbl.setObjectName("Muted")
        hh.addWidget(self.engine_lbl)
        hh.addSpacing(10)
        self._upd_slot = QHBoxLayout()
        hh.addLayout(self._upd_slot)
        hh.addSpacing(10)
        self.lang = QComboBox()
        for code, name in LANGUAGES.items():
            self.lang.addItem(f"🌐  {name}", code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(i18n.LANG)))
        self.lang.currentIndexChanged.connect(self._change_lang)
        hh.addWidget(self.lang)
        hh.addSpacing(14)
        hh.addWidget(logo_widget())
        root.addWidget(hdr)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("Nav")
        self.nav.setFixedWidth(int(200 * min(1.6, max(1.0, theme.SCALE))))
        self.nav.setIconSize(QSize(18, 18))
        self.stack = QStackedWidget()
        self.p_wizard = WizardPage(self.state)
        self.p_meters = MetersPage(self.state)
        self.p_measure = measure_page(self.state)
        self.p_flutter = flutter_page(self.state)
        self.p_gen = GeneratorPage(self.state)
        self.p_lib = LibraryPage(self.state)
        self.p_audio = AudioPage(self.state)
        self.p_log = LogPage(self.state)
        from .display_page import DisplayPage
        self.p_display = DisplayPage(self.state, self.restart_with)
        self.pages = [("🧭", L("Wizard cân chỉnh", "Alignment wizard"), self.p_wizard),
                      ("🎚", L("Đồng hồ · XY", "Meters · XY"), self.p_meters),
                      ("📈", L("Đáp tuyến & phase", "Response & phase"), self.p_measure),
                      ("〰", L("Tốc độ & flutter", "Speed & flutter"), self.p_flutter),
                      ("🔊", L("Máy phát tín hiệu", "Generator"), self.p_gen),
                      ("📚", L("Thư viện máy & băng", "Machines & tapes"), self.p_lib),
                      ("🔌", L("Audio · Driver", "Audio · Driver"), self.p_audio),
                      ("🎨", L("Hiển thị", "Display"), self.p_display),
                      ("📝", L("Nhật ký · Cập nhật", "Log · Updates"), self.p_log)]
        for icon, name, page in self.pages:
            self.nav.addItem(QListWidgetItem(f"{icon}   {name}"))
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        body.addWidget(self.nav)
        body.addWidget(self.stack, 1)
        bw = QWidget()
        bw.setLayout(body)
        root.addWidget(bw, 1)
        self.setCentralWidget(rootw)
        self.demo = DemoPanel(self.state, self.p_wizard)
        self.dock = QDockWidget(L("Máy Demo", "Demo machine"), self)
        self.dock.setObjectName("DemoDock")
        self.dock.setWidget(self.demo)
        self.dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable |
                              QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.state.engineChanged.connect(lambda: self.dock.setVisible(self.state.is_demo))

        self.updates = UpdateController(self.state, self)
        self._upd_slot.addWidget(self.updates.button)
        self.p_log.attach_updates(self.updates)
        if sys.platform == "darwin":
            # macOS: "Check for Updates…" in the application menu, like other Mac apps
            act = QAction(L("Kiểm tra cập nhật…", "Check for Updates…"), self)
            act.setMenuRole(QAction.MenuRole.ApplicationSpecificRole)
            act.triggered.connect(self.updates.button_clicked)
            self.menuBar().addMenu(L("Trợ giúp", "Help")).addAction(act)

        self.state.log.connect(lambda s: self.statusBar().showMessage(s, 7000))
        self.state.engineChanged.connect(self._engine_label)
        self.statusBar().showMessage(f"{APP_NAME} {VERSION} · {AUTHOR} · {COMPANY} — {SLOGAN}")
        if start_engine:
            ok, _ = self.state.start_engine()
            if not ok:
                from .. import audio as _audio
                self.state.cfg.api = _audio.DEMO_API
                self.state.cfg.in_name = self.state.cfg.out_name = _audio.DEMO_DEVICE
                self.state.start_engine()
        self._engine_label()
        step = self.state.settings.value("ui/restart_step", "") or ""
        if step:
            self.state.settings.remove("ui/restart_step")
        if self.state.restore_restart_session():
            self.p_wizard.update_list()
            if step in self.p_wizard.steps and step != self.p_wizard.cur:     # back on the step that was open
                QTimer.singleShot(300, lambda: self.p_wizard._select(step))
        # open on the Wizard when a device works, otherwise on the Audio page
        self.nav.setCurrentRow(0 if self.state.engine is not None else self.stack.indexOf(self.p_audio))
        self.p_audio.populate()
        self.dock.setVisible(self.state.is_demo)

    def _engine_label(self):
        from .. import audio as _audio
        eng = self.state.engine
        if eng is None:
            self.engine_lbl.setText(L("● Chưa mở soundcard", "● No audio device"))
        else:
            demo = " · DEMO" if self.state.is_demo else ""
            self.engine_lbl.setText(f"<span style='color:{theme.CHANNEL}'>●</span> {_audio.shown(self.state.cfg.api)} · {int(eng.fs / 1000)}k"
                                    f"{demo}")

    def _change_lang(self, _i):
        code = self.lang.currentData()
        if code == i18n.LANG:
            return
        self.state.settings.setValue("ui/lang", code)
        self.state.settings.sync()
        name = LANGUAGES.get(code, code)
        msg = L(f"Khởi động lại {APP_NAME} để chuyển sang {name}?", f"Restart {APP_NAME} to switch to {name}?")
        if not self.restart_with(msg):
            QMessageBox.information(self, APP_NAME, L("Ngôn ngữ mới sẽ được dùng ở lần mở app sau.",
                                                       "The new language will be used next time the app starts."))

    def restart_with(self, msg: str) -> bool:
        """Ask, then restart the app keeping the open session and wizard step. False if the user says no."""
        if not ask(self, APP_NAME, msg):
            return False
        self._restart = True
        self.state.save_restart_session()          # the measurements so far come back after the restart
        self.state.settings.setValue("ui/restart_step", self.p_wizard.cur or "")
        self.state.settings.sync()
        self.close()
        return True

    def closeEvent(self, e):
        for p in (self.p_wizard, self.p_measure, self.p_flutter, self.p_gen):
            try:
                p.shutdown()
            except Exception:  # noqa: BLE001
                pass
        self.state.shutdown()
        super().closeEvent(e)
        if getattr(self, "_restart", False):
            relaunch()


def relaunch():
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        bundle = next((p for p in exe.parents if p.suffix == ".app"), None)
        if sys.platform == "darwin" and bundle is not None:
            QProcess.startDetached("/usr/bin/open", ["-n", str(bundle)])
        else:
            QProcess.startDetached(str(exe), sys.argv[1:])
    else:
        QProcess.startDetached(sys.executable, sys.argv)
    QApplication.quit()


def setup_app(argv=None) -> QApplication:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ClarityProductions.AnalogTapeCalibrator")
        except Exception:  # noqa: BLE001
            pass
    QLocale.setDefault(QLocale.c())     # always '.' as the decimal point
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(COMPANY)
    app.setApplicationVersion(VERSION)
    app.setApplicationDisplayName(f"{APP_NAME} {VERSION}")
    app.setStyle("Fusion")
    from .display_page import configure_from
    from .state import make_settings
    configure_from(make_settings())               # theme, own colours, text size (Display page)
    theme.apply_palette(app)
    f = QFont()
    from .. import i18n as _i18n
    cjk = {"zh": ["PingFang SC", "Microsoft YaHei UI", "Noto Sans CJK SC"],          # right glyph style per language
           "ja": ["Hiragino Sans", "Yu Gothic UI", "Meiryo UI", "Noto Sans CJK JP"],
           "ko": ["Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans CJK KR"]}.get(_i18n.LANG, [])
    f.setFamilies(["SF Pro Text", "Helvetica Neue", "Segoe UI", "Arial"] + cjk)
    f.setPointSize(round((13 if sys.platform == "darwin" else 10) * theme.SCALE))
    app.setFont(f)
    app.setStyleSheet(theme.qss(str(resource_path("assets"))) + theme.extra_qss())
    ico = resource_path("assets/icon.png")
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    return app


def main():
    app = setup_app()
    w = MainWindow()
    w.show()
    QTimer.singleShot(0, w.raise_)
    return app.exec()
