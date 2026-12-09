"""Demo machine panel (shown only with the simulated machine): tape, transport and virtual trim pots."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QRadioButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

from ..i18n import L
from ..tapesim import HEAD_POTS, POT_NAMES
from . import theme
from .common import hint, section

POT_LABEL = {
    "rep_level": ("Repro level", "Repro level"), "rep_hf": ("Repro HF EQ", "Repro HF EQ"),
    "rep_lf": ("Repro LF EQ", "Repro LF EQ"), "rec_level": ("Record level", "Record level"), "bias": ("Bias", "Bias"),
    "rec_hf": ("Record HF EQ", "Record HF EQ"), "rep_az": ("Vít azimuth Repro", "Repro azimuth screw"),
    "rec_az": ("Vít azimuth Record", "Record azimuth screw"), "speed": ("Speed trim", "Speed trim"),
}


def _wrap_check(text: str):
    """A checkbox whose text wraps (QCheckBox can't): the box plus a label that toggles it when clicked."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    cb = QCheckBox()
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.mousePressEvent = lambda _e: cb.toggle()
    h.addWidget(cb, 0, Qt.AlignmentFlag.AlignTop)
    h.addWidget(lb, 1)
    return cb, w


class DemoPanel(QWidget):
    def __init__(self, state, wizard, parent=None):
        super().__init__(parent)
        self.state = state
        self.wizard = wizard
        self.setMinimumWidth(300)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        t = QLabel("<b>" + L("Máy Demo (giả lập)", "Demo machine (simulated)") + "</b>")
        outer.addWidget(t)
        outer.addWidget(hint(L("Vặn các chiết áp ảo như trên máy thật và xem đồng hồ của wizard. Vị trí đúng bị ẩn.",
                               "Turn the virtual pots as on a real machine and watch the wizard's meters. The correct "
                               "positions are hidden.")))
        self.follow, w = _wrap_check(L("Máy demo theo wizard (tự đổi băng / đoạn)", "Demo follows the wizard (tape / section)"))
        self.follow.setChecked(True)
        self.follow.toggled.connect(lambda on: setattr(self.wizard, "follow_demo", on))
        outer.addWidget(w)
        outer.addWidget(section(L("Băng", "Tape")))
        h = QHBoxLayout()
        self.grp = QButtonGroup(self)
        self.r_mrl = QRadioButton(L("Băng chuẩn", "Cal tape"))
        self.r_flut = QRadioButton("Flutter 3150")
        self.r_blank = QRadioButton(L("Băng trắng", "Blank"))
        radios = (self.r_mrl, self.r_flut, self.r_blank)
        for b in radios:
            self.grp.addButton(b)
        try:
            wide = sum(int(b.sizeHint().width()) for b in radios) + 12 > 280     # long translations: two rows
        except (TypeError, ValueError):
            wide = False
        if wide:
            g = QGridLayout()
            g.setContentsMargins(0, 0, 0, 0)
            for k, b in enumerate(radios):
                g.addWidget(b, k // 2, k % 2)
            outer.addLayout(g)
        else:
            for b in radios:
                h.addWidget(b)
            outer.addLayout(h)
        h2 = QHBoxLayout()
        self.rec = QCheckBox("Record")
        self.b_rew = QPushButton(L("Tua && Play", "Rewind && Play"))
        self.section = QComboBox()
        self.section.addItem(L("Cả băng (lặp)", "Whole tape (loop)"), None)
        self.section.addItem("1 kHz ref", 0)
        self.section.addItem("10 kHz az", 1)
        self.section.addItem("16 kHz az", 2)
        h2.addWidget(self.rec)
        h2.addWidget(self.b_rew)
        outer.addLayout(h2)
        outer.addWidget(self.section)
        outer.addWidget(section(L("Chiết áp", "Trim pots")))
        self.trk = QComboBox()
        outer.addWidget(self.trk)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.Shape.NoFrame)
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(0, 0, 0, 0)
        sc.setWidget(self.body)
        outer.addWidget(sc, 1)
        self.b_reset = QPushButton(L("Làm lệch lại (máy chưa cân)", "Mis-align again"))
        outer.addWidget(self.b_reset)
        self.mismatch, mw = _wrap_check(L("Interface lệch kênh (+0,4 dB, 1 mẫu trễ)", "Interface channel mismatch (+0.4 dB, 1 sample late)"))
        self.mismatch.setToolTip(L("Mô phỏng interface có ngõ vào thứ 2 nóng hơn 0,4 dB và trễ 1 mẫu — đo lại bằng 'Khớp kênh'.",
                                   "Simulates an interface whose 2nd input is 0.4 dB hot and 1 sample late — fix it with "
                                   "'Channel match'."))
        self.mismatch.toggled.connect(self._mismatch)
        mw.setToolTip(self.mismatch.toolTip())
        outer.addWidget(mw)
        self.sliders: dict[tuple[str, int], QSlider] = {}
        self.grp.buttonClicked.connect(self._tape)
        self.rec.toggled.connect(self._rec)
        self.b_rew.clicked.connect(self._rew)
        self.section.currentIndexChanged.connect(self._section)
        self.trk.currentIndexChanged.connect(self._build)
        self.b_reset.clicked.connect(self._reset)
        state.engineChanged.connect(self.refresh)
        state.setupChanged.connect(self.refresh)
        from PySide6.QtCore import QTimer
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self._sync)
        self.timer.start()
        self.refresh()

    def refresh(self):
        sim = self.state.sim
        self.setEnabled(sim is not None)
        if sim is None:
            return
        cur = self.trk.currentData()
        self.trk.blockSignals(True)
        self.trk.clear()
        names = self.state.setup.track_names()
        if sim.tracks <= 4:
            self.trk.addItem(L("Mọi track", "All tracks"), -1)
        for i in range(sim.tracks):
            self.trk.addItem(f"Track {names[i] if i < len(names) else i + 1}", i)
        k = self.trk.findData(cur)
        self.trk.setCurrentIndex(k if k >= 0 else 0)
        self.trk.blockSignals(False)
        self._build()

    def _build(self, *_):
        sim = self.state.sim
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
        self.sliders.clear()
        if sim is None:
            return
        for i in range(self.grid.rowCount()):
            self.grid.setRowStretch(i, 0)         # a stretch left from a build with fewer rows opened a gap mid-list
        sel = self.trk.currentData()
        tracks = list(range(sim.tracks)) if sel in (None, -1) else [sel]
        names = self.state.setup.track_names()
        missing = set(self.state.setup.no_adjust)
        r = 0
        for nm in POT_NAMES + HEAD_POTS:
            if nm in missing:
                continue                           # the machine has no such control (e.g. a Studer C37's repro LF)
            ks = [0] if nm in HEAD_POTS else tracks
            for k in ks:
                lb = QLabel(L(*POT_LABEL[nm]) + ("" if nm in HEAD_POTS or len(ks) == 1 and sim.tracks == 1 else
                                                 f" · {names[k] if k < len(names) else k + 1}"))
                lb.setObjectName("Hint")
                sl = QSlider(Qt.Orientation.Horizontal)
                sl.setRange(0, 1000)
                sl.setValue(int(sim.pots[nm][k] * 10))
                sl.setPageStep(10)
                sl.setSingleStep(1)
                sl.valueChanged.connect(lambda v, n=nm, kk=k: self._pot(n, kk, v))
                self.grid.addWidget(lb, r, 0)
                r += 1
                self.grid.addWidget(sl, r, 0)
                r += 1
                self.sliders[(nm, k)] = sl
        self.grid.setRowStretch(r, 1)

    def _pot(self, name, k, v):
        sim = self.state.sim
        if sim is not None:
            sim.set_pot(name, k, v / 10.0)

    def _tape(self, b):
        sim = self.state.sim
        if sim is None:
            return
        sim.tape = "mrl" if b is self.r_mrl else ("flutter" if b is self.r_flut else "blank")
        if sim.tape != "blank":
            sim.recording = False
        sim.playing = True

    def _rec(self, on):
        sim = self.state.sim
        if sim is not None:
            if on:
                sim.tape = "blank"
                if sim.heads == "2":
                    sim.erase()
            sim.recording = on

    def _rew(self):
        sim = self.state.sim
        if sim is not None:
            sim.recording = False
            sim.rewind()
            sim.playing = True

    def _section(self, *_):
        sim = self.state.sim
        if sim is not None:
            sim.hold = self.section.currentData()
            sim.tape = "mrl"
            sim.recording = False

    def _reset(self):
        sim = self.state.sim
        if sim is not None:
            sim._make_pots()
            for k in self.state.setup.no_adjust:
                if k in sim.pots and k in sim.ok:
                    sim.pots[k] = list(sim.ok[k])
            self._build()

    def _sync(self):
        """Reflect changes made by the wizard (tape / record / pots moved by programs)."""
        sim = self.state.sim
        if sim is None or not self.isVisible():
            return
        for b, k in ((self.r_mrl, "mrl"), (self.r_flut, "flutter"), (self.r_blank, "blank")):
            if b.isChecked() != (sim.tape == k):
                b.setChecked(sim.tape == k)
        if self.rec.isChecked() != sim.recording:
            self.rec.blockSignals(True)
            self.rec.setChecked(sim.recording)
            self.rec.blockSignals(False)
        for (nm, k), sl in self.sliders.items():
            v = int(round(sim.pots[nm][k] * 10))
            if abs(sl.value() - v) > 1 and not sl.isSliderDown():
                sl.blockSignals(True)
                sl.setValue(v)
                sl.blockSignals(False)
        _ = theme

    def _mismatch(self, on: bool):
        eng = self.state.engine
        if eng is None or not hasattr(eng, "set_mismatch"):
            return
        n = eng.sim.tracks
        if on:
            eng.set_mismatch([0.0] + [0.4] * (n - 1), [0.0] + [1.0] * (n - 1))
        else:
            eng.set_mismatch([], [])
        self.state.tracker.reset()
