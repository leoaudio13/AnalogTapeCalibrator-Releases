"""Auto-update UI: background check, header badge, update window with notes and download progress.
Clarity Productions — Engineered for Clarity."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
                               QPushButton, QTextBrowser, QVBoxLayout)

from .. import APP_NAME, VERSION, updater
from ..i18n import L
from . import theme

CHECK_EVERY_H = 12          # automatic check at most twice a day
FIRST_CHECK_DELAY_MS = 6000


def auto_check_allowed() -> bool:
    """Tests and the build self-test set ATC_UPDATE_CHECK=0 so they never go online."""
    return os.environ.get("ATC_UPDATE_CHECK", "1") not in ("0", "false", "no")


class _Sig(QObject):
    checked = Signal(object, object, bool)      # release|None, error|None, manual
    progress = Signal(int, int)
    downloaded = Signal(object, object)         # path|None, error|None
    status = Signal(str)                        # one-line status for the About page
    busy = Signal(bool)


class UpdateDialog(QDialog):
    def __init__(self, ctl: "UpdateController", rel: updater.Release, parent=None):
        super().__init__(parent)
        self.ctl, self.rel = ctl, rel
        self.setWindowTitle(L(f"Cập nhật {APP_NAME}", f"Update {APP_NAME}"))
        self.setMinimumSize(580, 480)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        head = QLabel(L(f"<b style='font-size:16px;'>Có bản mới: {APP_NAME} {rel.version}</b>",
                        f"<b style='font-size:16px;'>New version: {APP_NAME} {rel.version}</b>")
                      + f"<br><span style='color:{theme.MUTED};'>"
                      + L(f"Bạn đang dùng {VERSION}", f"You have {VERSION}")
                      + (f" · {rel.published}" if rel.published else "") + "</span>")
        head.setText(theme.sz(head.text()))
        head.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(head)
        v.addWidget(QLabel(L("Có gì mới:", "What's new:")))
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(rel.notes.strip() or L("(không có ghi chú)", "(no release notes)"))
        v.addWidget(notes, 1)
        ok, why = updater.can_self_install()
        n = ctl.open_steps()
        keep = (L(" Phiên cân chỉnh đang mở được tự lưu (.atcal) vào thư mục Sessions trước khi cập nhật.",
                  " The open alignment session is saved (.atcal) to the Sessions folder first.") if n else "")
        self.note = QLabel(L("App sẽ tải bản mới, kiểm tra checksum, tự đóng, cài đặt rồi mở lại. "
                             "Cài đặt, máy, băng và hiệu chuẩn mức được giữ nguyên.",
                             "The app downloads the new version, verifies its checksum, closes, installs it and "
                             "opens again. Your settings, machine, tapes and level calibration are kept.") + keep if ok else
                           L(f"Không tự cài được ({why}). Bấm Tải về để tải file cài đặt.",
                             f"Can't install automatically ({why}). Press Download to get the installer."))
        self.note.setWordWrap(True)
        self.note.setObjectName("Muted")
        v.addWidget(self.note)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.auto = QCheckBox(L("Tự kiểm tra bản mới khi mở app", "Check for updates automatically"))
        self.auto.setChecked(ctl.auto_enabled())
        self.auto.toggled.connect(ctl.set_auto)
        v.addWidget(self.auto)
        h = QHBoxLayout()
        self.btn_skip = QPushButton(L("Bỏ qua bản này", "Skip this version"))
        self.btn_later = QPushButton(L("Để sau", "Later"))
        self.btn_page = QPushButton(L("Trang phát hành", "Release page"))
        self.btn_go = QPushButton(L("⬆  Cập nhật ngay", "⬆  Update now") if ok else L("Tải về", "Download"))
        self.btn_go.setObjectName("Primary")
        self.btn_go.setDefault(True)
        h.addWidget(self.btn_skip)
        h.addWidget(self.btn_page)
        h.addStretch(1)
        h.addWidget(self.btn_later)
        h.addWidget(self.btn_go)
        v.addLayout(h)
        self.can_install = ok
        self.btn_skip.clicked.connect(self._skip)
        self.btn_later.clicked.connect(self.reject)
        self.btn_page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(rel.page)))
        self.btn_go.clicked.connect(self._go)
        ctl.sig.progress.connect(self._progress)
        ctl.sig.downloaded.connect(self._downloaded)

    def _skip(self):
        self.ctl.state.settings.setValue("update/skip", self.rel.version)
        self.reject()

    def _go(self):
        if not self.can_install:
            a = self.rel.manual_asset()
            QDesktopServices.openUrl(QUrl(a.url if a else self.rel.page))
            self.accept()
            return
        for b in (self.btn_go, self.btn_skip, self.btn_later):
            b.setEnabled(False)
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self.note.setText(L("Đang tải…", "Downloading…"))
        self.ctl.start_download(self.rel)

    def _progress(self, done, total):
        if total > 0:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(done * 1000 / total))
            self.note.setText(L("Đang tải… ", "Downloading… ") + f"{done / 1e6:.1f} / {total / 1e6:.1f} MB")

    def _downloaded(self, path, err):
        if err is not None:
            self.bar.setVisible(False)
            self.note.setText(L(f"Không cập nhật được: {err}", f"Update failed: {err}"))
            self.note.setStyleSheet(f"color:{theme.DANGER};")
            for b in (self.btn_go, self.btn_skip, self.btn_later):
                b.setEnabled(True)
            return
        saved = self.ctl.save_open_measurements(self.rel.version)
        self.note.setText(L(f"Đã tải và kiểm tra xong. {APP_NAME} sẽ đóng để cài bản mới rồi tự mở lại…",
                            f"Downloaded and verified. {APP_NAME} will close, install the new version and reopen…")
                          + (L(f"\nĐã lưu phiên: {saved.name}", f"\nSession saved: {saved.name}") if saved else ""))
        QApplication.processEvents()
        try:
            updater.install(Path(path))
        except updater.UpdateError as e:
            self._downloaded(None, e)
            return
        self.ctl.state.log.emit(L(f"Đang cài {APP_NAME} {self.rel.version}…", f"Installing {APP_NAME} {self.rel.version}…"))
        QTimer.singleShot(600, self.ctl.quit_for_update)


class UpdateController(QObject):
    """Owns the update state. The main window shows `button` in its header (check / update badge); the
    Log · Updates page has the manual check and the automatic-check switch; macOS also has Help → Check for Updates…"""

    def __init__(self, state, window, auto: bool | None = None):
        super().__init__(window)
        self.state = state
        self.window = window
        self.sig = _Sig()
        self.sig.checked.connect(self._checked)
        self.release: updater.Release | None = None
        self._busy = False
        self._cancel = False
        # header button: always visible so the check is easy to find; turns into "⬆ Update X.Y.Z" when one exists
        self.button = QPushButton(L("⟳  Kiểm tra cập nhật", "⟳  Check for updates"))
        self.button.setToolTip(L(f"Bạn đang dùng {APP_NAME} {VERSION}", f"You have {APP_NAME} {VERSION}"))
        self.button.clicked.connect(self.button_clicked)
        self.sig.busy.connect(lambda b: self.button.setEnabled(not b))
        updater.cleanup_old_downloads()
        allowed = auto_check_allowed() if auto is None else auto
        if allowed and self.auto_enabled():
            QTimer.singleShot(FIRST_CHECK_DELAY_MS, lambda: self.check(manual=False))
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_EVERY_H * 3600 * 1000)
        self._timer.timeout.connect(lambda: allowed and self.auto_enabled() and self.check(manual=False))
        self._timer.start()

    # settings
    def auto_enabled(self) -> bool:
        v = self.state.settings.value("update/auto", True)
        return v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes")

    def set_auto(self, on: bool):
        self.state.settings.setValue("update/auto", bool(on))

    def last_check_text(self) -> str:
        last = float(self.state.settings.value("update/last_check", 0) or 0)
        if not last:
            return L("Chưa kiểm tra bản mới", "Not checked yet")
        return L("Kiểm tra lần cuối: ", "Last checked: ") + time.strftime("%Y-%m-%d %H:%M", time.localtime(last))

    # check
    def check(self, manual: bool):
        if self._busy:
            return
        if not manual:
            last = float(self.state.settings.value("update/last_check", 0) or 0)
            if time.time() - last < CHECK_EVERY_H * 3600 * 0.9:
                return
        self._busy = True
        self.sig.busy.emit(True)
        self.sig.status.emit(L("Đang kiểm tra bản mới…", "Checking for updates…"))

        def work():
            try:
                rel, err = updater.check(), None
            except Exception as e:  # noqa: BLE001
                rel, err = None, e
            self.sig.checked.emit(rel, err, manual)
        threading.Thread(target=work, daemon=True, name="update-check").start()

    def _checked(self, rel, err, manual):
        self._busy = False
        self.sig.busy.emit(False)
        if err is None:
            self.state.settings.setValue("update/last_check", time.time())
        if err is not None:
            self.sig.status.emit(L(f"Không kiểm tra được: {err}", f"Could not check: {err}"))
            self.state.log.emit(L(f"Kiểm tra cập nhật: {err}", f"Update check: {err}"))
            if manual:
                QMessageBox.warning(self.window, APP_NAME, L(f"Không kiểm tra được bản mới:\n{err}",
                                                              f"Could not check for updates:\n{err}"))
            return
        if rel is None:
            self.sig.status.emit(L(f"Bạn đang dùng bản mới nhất ({VERSION}). ", f"You have the latest version ({VERSION}). ")
                                 + self.last_check_text())
            if manual:
                QMessageBox.information(self.window, APP_NAME, L(f"Bạn đang dùng bản mới nhất ({VERSION}).",
                                                                  f"You have the latest version ({VERSION})."))
            return
        self.release = rel
        self.button.setText(L(f"⬆  Cập nhật {rel.version}", f"⬆  Update {rel.version}"))
        self.button.setToolTip(L(f"Có {APP_NAME} {rel.version} — bạn đang dùng {VERSION}",
                                 f"{APP_NAME} {rel.version} is available — you have {VERSION}"))
        self.button.setObjectName("Primary")
        self.button.style().unpolish(self.button)
        self.button.style().polish(self.button)
        self.sig.status.emit(L(f"Có bản mới {rel.version}", f"Version {rel.version} is available"))
        self.state.log.emit(L(f"Có bản mới {APP_NAME} {rel.version}", f"{APP_NAME} {rel.version} is available"))
        skipped = str(self.state.settings.value("update/skip", ""))
        if manual or skipped != rel.version:
            self.show_dialog()

    def button_clicked(self):
        if self.release is not None:
            self.show_dialog()
        else:
            self.check(manual=True)

    def show_dialog(self):
        if self.release is not None:
            UpdateDialog(self, self.release, self.window).exec()

    # download / install
    def start_download(self, rel):
        self._cancel = False

        def work():
            try:
                p = updater.download(rel, progress=lambda d, t: self.sig.progress.emit(d, t),
                                     cancel=lambda: self._cancel)
                self.sig.downloaded.emit(str(p), None)
            except Exception as e:  # noqa: BLE001
                self.sig.downloaded.emit(None, e)
        threading.Thread(target=work, daemon=True, name="update-download").start()

    def open_steps(self) -> int:
        try:
            return len(self.state.session.records)
        except Exception:  # noqa: BLE001
            return 0

    def save_open_measurements(self, new_version: str) -> Path | None:
        """The alignment session lives in memory: keep it in an .atcal file before the app closes for the update."""
        if not self.open_steps():
            return None
        try:
            d = self.state.docs_dir() / "Sessions"
            d.mkdir(parents=True, exist_ok=True)
            p = d / time.strftime(f"Session %Y-%m-%d %H%M before update {new_version}.atcal")
            self.state.session.save(p)
            self.state.log.emit(L(f"Đã lưu phiên trước khi cập nhật: {p}", f"Session saved before the update: {p}"))
            return p
        except Exception as e:  # noqa: BLE001
            self.state.log.emit(L(f"Không lưu được phiên: {e}", f"Could not save the session: {e}"))
            return None

    def quit_for_update(self):
        self.window._updating = True
        self.window.close()
        QApplication.quit()
