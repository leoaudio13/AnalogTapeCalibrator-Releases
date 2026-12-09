"""Calibration wizard: step list on the left (✓ / ● / ○), the active step in the middle, Back / Next at the bottom."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea,
                               QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import tapeprog as TP, wizard as W
from ..i18n import L
from . import theme
from .common import ask
from .state import AppState
from .tape_timeline import TAPE_STEPS
from .wizard_panels import (AzimuthPanel, BiasPanel, BlankPanel, FlutterPanel, InterfacePanel, LevelCalPanel, LevelPanel,
                            MachinePanel, PerfPanel, PreparePanel, ProgramPanel, RecHfPanel, ReportPanel, ResponsePanel)

GROUP = {"machine": "setup", "interface": "setup", "levelcal": "setup", "prepare": "setup",
         "rep_level": "repro", "rep_az": "repro", "rep_hf": "repro", "rep_resp": "repro", "flutter": "repro",
         "blank": "record", "bias": "record", "rec_level": "record", "rec_az": "record", "rec_hf": "record",
         "rec_resp": "record", "perf": "record", "report": "report"}


class WizardPage(QWidget):
    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.follow_demo = True          # the demo machine follows the wizard (tape / section / record)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        left = QWidget()
        left.setObjectName("LeftPanel")
        left.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        left.setFixedWidth(int(250 * min(1.6, max(1.0, theme.SCALE))))
        lv = QVBoxLayout(left)
        lv.setContentsMargins(10, 12, 10, 12)
        self.list = QListWidget()
        self.list.setObjectName("Nav")
        lv.addWidget(self.list, 1)
        self.mode_lbl = QLabel()
        self.mode_lbl.setObjectName("Hint")
        self.mode_lbl.setWordWrap(True)
        lv.addWidget(self.mode_lbl)
        root.addWidget(left)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        nav = QHBoxLayout()
        nav.setContentsMargins(18, 8, 18, 12)
        self.b_back = QPushButton(L("◀ Quay lại", "◀ Back"))
        self.b_next = QPushButton(L("Tiếp ▶", "Next ▶"))
        self.b_next.setObjectName("Primary")
        self.step_lbl = QLabel()
        self.step_lbl.setObjectName("Muted")
        nav.addWidget(self.b_back)
        nav.addStretch(1)
        nav.addWidget(self.step_lbl)
        nav.addStretch(1)
        nav.addWidget(self.b_next)
        right.addLayout(nav)
        rw = QWidget()
        rw.setLayout(right)
        root.addWidget(rw, 1)

        self.panels: dict[str, QWidget] = {}
        self._make_panels()
        self.steps: list[str] = []
        self.cur = ""
        self._auto = False
        self._manual_t = 0.0
        self.list.currentRowChanged.connect(self._row)
        self.b_back.clicked.connect(lambda: self._go(-1))
        self.b_next.clicked.connect(lambda: self._go(+1))
        state.frame.connect(self._frame)
        state.setupChanged.connect(self._setup_changed)
        state.tapeSection.connect(self._tape_section)
        self.rebuild()
        self.list.setCurrentRow(0)

    def _make_panels(self):
        P = {
            "machine": MachinePanel, "interface": InterfacePanel, "levelcal": LevelCalPanel, "prepare": PreparePanel,
            "rep_level": LevelPanel, "rep_az": AzimuthPanel, "rep_hf": LevelPanel, "rep_resp": ResponsePanel,
            "flutter": FlutterPanel, "blank": BlankPanel, "bias": BiasPanel, "rec_level": LevelPanel,
            "rec_az": AzimuthPanel, "rec_hf": RecHfPanel, "rec_resp": ResponsePanel, "perf": PerfPanel, "report": ReportPanel,
        }
        for k, cls in P.items():
            p = cls(self, k)
            self.panels[k] = self._wrap(p)
            self.stack.addWidget(self._host(p))
        # 2-head versions
        self.panels["bias_2h"] = self._wrap(ProgramPanel(self, "bias", "bias"))
        self.panels["rec_resp_2h"] = self._wrap(ProgramPanel(self, "rec_resp", "full"))
        for k in ("bias_2h", "rec_resp_2h"):
            self.stack.addWidget(self._host(self.panels[k]))

    def _host(self, p):
        """Each step in a scroll area: with large text (Display page) a step that no longer fits scrolls instead of
        being cut off; when it fits, the scroll area is invisible."""
        sa = QScrollArea()
        sa.setObjectName("StepScroll")
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # width follows the window as before (labels wrap); only the height may exceed it and scroll
        p.setSizePolicy(QSizePolicy.Policy.Ignored, p.sizePolicy().verticalPolicy())
        sa.setWidget(p)
        p._host = sa
        return sa

    @staticmethod
    def _wrap(p):
        p._inner = p
        return p

    def panel(self, key: str):
        s = self.state.setup
        if s.two_head and key in ("bias", "rec_resp"):
            return self.panels[key + "_2h"]
        return self.panels[key]

    # ------------------------------------------------------------------ list
    def rebuild(self):
        self.steps = W.steps_for(self.state.setup)
        cur = self.cur
        self.list.blockSignals(True)
        self.list.clear()
        last_group = ""
        for k in self.steps:
            g = GROUP[k]
            if g != last_group:
                hdr = QListWidgetItem({"setup": L("CHUẨN BỊ", "SET-UP"), "repro": "REPRO · " + L("băng hiệu chuẩn", "calibration tape"),
                                       "record": "RECORD · " + L("băng trắng", "blank tape"),
                                       "report": L("KẾT QUẢ", "RESULT")}[g])
                hdr.setFlags(Qt.ItemFlag.NoItemFlags)
                hdr.setForeground(QColor(theme.MUTED))
                hdr.setData(Qt.ItemDataRole.UserRole, None)
                self.list.addItem(hdr)
                last_group = g
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, k)
            self.list.addItem(it)
        self.list.blockSignals(False)
        s = self.state.setup
        self.mode_lbl.setText({"3": L("Máy 3 đầu: record đo trực tiếp qua đầu Repro.", "3-head: record steps are measured "
                                      "live off the repro head."),
                               "2": L("Máy 2 đầu: các bước record dùng chương trình ghi rồi phát lại.", "2-head: record steps "
                                      "use a record-then-play program."),
                               "play": L("Máy chỉ phát: chỉ các bước Repro.", "Playback-only: Repro steps only.")}[s.heads])
        self.update_list()
        if cur in self.steps:
            self._select(cur)

    def update_list(self):
        for i in range(self.list.count()):
            it = self.list.item(i)
            k = it.data(Qt.ItemDataRole.UserRole)
            if not k:
                continue
            p = self.panel(k)
            mark = "✓" if p.done() else ("●" if k == self.cur else "○")
            title = W.step_title(k)
            if k == "rec_resp" and self.state.setup.two_head:
                title = L("Ghi → phát lại (level, HF, đáp tuyến, MOL)", "Record → play (level, HF, response, MOL)")
            it.setText(f"  {mark}   {title}")
            it.setToolTip(title)
        if self.cur in self.steps:
            n = self.steps.index(self.cur)
            self.step_lbl.setText(f"{n + 1} / {len(self.steps)} · {W.step_title(self.cur)}")
            self.b_back.setEnabled(n > 0)
            self.b_next.setEnabled(n < len(self.steps) - 1)

    def _select(self, key):
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) == key:
                self.list.setCurrentRow(i)
                return

    def _row(self, r):
        it = self.list.item(r)
        if it is None:
            return
        k = it.data(Qt.ItemDataRole.UserRole)
        if not k:
            # header row: jump to the next real step
            if r + 1 < self.list.count():
                self.list.setCurrentRow(r + 1)
            return
        self.show_step(k)

    def show_step(self, key):
        if key == self.cur:
            return
        s = self.state.setup
        if GROUP.get(key) == "record" and key != "blank" and not self.panels["blank"].done():
            if not ask(self, "AnalogTapeCalibrator",
                       L("Chưa xác nhận đã tháo băng hiệu chuẩn và lắp băng trắng. Các bước Record sẽ GHI lên băng. Vẫn tiếp tục?",
                         "You have not confirmed that the calibration tape is out and a blank tape is loaded. Record steps WRITE "
                         "to the tape. Continue anyway?")):
                self._select(self.cur)
                return
        old = self.panels.get(self.cur) if self.cur else None
        if old is not None:
            try:
                self.panel(self.cur).leave()
            except Exception:  # noqa: BLE001
                pass
        self.cur = key
        if not self._auto:
            self._manual_t = time.monotonic()        # chosen by hand: following waits a moment
        self.state.follow_active = key in TAPE_STEPS
        p = self.panel(key)
        self.stack.setCurrentWidget(getattr(p, "_host", p))
        try:
            p.enter()
        except Exception as e:  # noqa: BLE001
            self.state.log.emit(f"{key}: {e}")
        self.state.tracker.reset()
        _ = s
        self.update_list()

    def _go(self, d):
        if self.cur not in self.steps:
            return
        n = self.steps.index(self.cur) + d
        if 0 <= n < len(self.steps):
            self._select(self.steps[n])

    def _frame(self, fr):
        if not self.isVisible() or not self.cur:
            return
        try:
            self.panel(self.cur).on_frame(fr)
        except Exception as e:  # noqa: BLE001
            self.state.log.emit(f"{self.cur}: {e}")

    def _tape_section(self, i: int):
        """Follow the tape: the calibration tape moved on to section i — show the step that uses it."""
        s = self.state.setup
        fo = self.state.follower
        if not s.follow_tape or fo is None or self.cur not in TAPE_STEPS or not self.isVisible():
            return
        sec = fo.prog[i]
        want = TP.ROLE_STEP.get(sec.role)
        if want is None or want == self.cur or want not in self.steps:
            return
        if self.cur == "rep_hf" and sec.role in TP.AZ_ROLES + ("az_gain", "az_gain2"):
            return                      # the azimuth-section tones are also the HF EQ tones: stay
        if self.cur == "rep_hf" and sec.role == "resp" and sec.hf:
            return
        if time.monotonic() - self._manual_t < 3.0:
            return                      # the user just chose this step: don't pull them away on a passing section
        self.state.log.emit(L(f"Băng: {sec.label()} ({sec.role_name()}) → {W.step_title(want)}",
                              f"Tape: {sec.label()} ({sec.role_name()}) → {W.step_title(want)}"))
        try:
            getattr(self.panel(self.cur), "leave_by_tape", lambda: None)()
        except Exception as e:  # noqa: BLE001
            self.state.log.emit(f"{self.cur}: {e}")
        self._auto = True
        try:
            self._select(want)
        finally:
            self._auto = False

    def _setup_changed(self):
        steps = W.steps_for(self.state.setup)
        if steps != self.steps:
            self.rebuild()
        else:
            self.update_list()

    def reload(self):
        self.panels["machine"].load()
        self.rebuild()

    def hideEvent(self, e):
        self.state.follow_active = False
        if self.cur:
            try:
                self.panel(self.cur).leave()
            except Exception:  # noqa: BLE001
                pass
        super().hideEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        self.state.follow_active = self.cur in TAPE_STEPS
        if self.cur:
            try:
                self.panel(self.cur).enter()
            except Exception:  # noqa: BLE001
                pass

    def shutdown(self):
        if self.cur:
            try:
                self.panel(self.cur).leave()
            except Exception:  # noqa: BLE001
                pass
