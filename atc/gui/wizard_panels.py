"""The wizard's step panels. Each panel: enter() / leave() / on_frame(ToneFrame) and records results into the
session (before → after)."""
from __future__ import annotations

import math
import time

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from .. import adjmap as AM, analysis as A, audio, tapeprog as TP, machines, standards as S, tapes, wizard as W
from ..i18n import L
from ..setup import DBV_M10, volts_to_dbu
from ..tapesim import HOLD_AZ10, HOLD_REF, hold_index_for
from .tape_timeline import TAPE_STEPS, TapeTimeline
from .adjmap_ui import AdjMapBox
from . import theme
from .common import LiveText, card, combo, dbl_spin, fmt, hint, int_spin, row, section
from .plots import PlotView
from .widgets import Capture, DeltaMeters, MeasureView, PhasePane, sgn, track_color
from ..numfmt import nz


def _pct_log(v: float) -> str:
    """Label for a log10(%) axis value."""
    return f"{10 ** v:.3g} %"


def _prog_line(prog) -> str:
    """'1 kHz 30 s → 500 Hz 20 s → … → 32 Hz … 20 kHz (13 × 10 s) → 1 kHz 30 s'."""
    out, i = [], 0
    while i < len(prog):
        p = prog[i]
        if p.role == "resp":
            j = i
            while j + 1 < len(prog) and prog[j + 1].role == "resp":
                j += 1
            run = prog[i:j + 1]
            same = len({q.dur for q in run}) == 1
            out.append(f"{run[0].label()} … {run[-1].label()} ({len(run)} × {run[0].dur:g} s)" if same and len(run) > 2
                       else " → ".join(f"{q.label()} {q.dur:g} s" for q in run))
            i = j + 1
        else:
            out.append(f"{p.label()} {p.dur:g} s")
            i += 1
    return " → ".join(out)


def big_label(text: str = "") -> LiveText:
    """Boxed live readout: text changes repaint only the box, never the window (see LiveText)."""
    return LiveText(text, lines=1, boxed=True)


class StepPanel(QWidget):
    key = ""

    def __init__(self, page, key: str):
        super().__init__()
        self.page = page
        self.state = page.state
        self.key = key
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(18, 14, 18, 14)
        self.v.setSpacing(10)
        self.h_title = QLabel(W.step_title(key))
        self.h_title.setObjectName("Title")
        self.v.addWidget(self.h_title)
        self.instr = hint("")
        self.adjbox = None
        if key in AM.STEP_ADJ:
            top = QHBoxLayout()
            top.setContentsMargins(0, 0, 0, 0)
            top.addWidget(self.instr, 1)
            self.adjbox = AdjMapBox(page, key)
            top.addWidget(self.adjbox, 0, Qt.AlignmentFlag.AlignTop)
            self.v.addLayout(top)
        else:
            self.v.addWidget(self.instr)
        self.timeline = None
        if key in TAPE_STEPS:
            self.timeline = TapeTimeline(page, key)
            self.v.addWidget(self.timeline)

    # hooks
    def enter(self):
        pass

    def leave(self):
        pass

    def on_frame(self, fr):
        pass

    def refresh(self):
        pass

    def done(self) -> bool:
        r = self.state.session.records.get(self.key)
        return r is not None and r.ok is not False and (r.ok is True or not r.after or self.key == "perf")

    def capture_before(self, values, unit: str, target: str = ""):
        """The first complete reading of a step is its 'before' in the report (the machine as found), until the user
        stores one with 'Store before'. Not a result: the step is not marked done by it."""
        if self.key in self.state.session.records or not values or any(v is None for v in values):
            return
        self.state.session.record(self.key, W.step_title(self.key), unit, list(values), False, target, as_before=True)

    @property
    def s(self):
        return self.state.setup

    def demo_hold(self, idx):
        sim = self.state.sim
        if sim is not None and self.page.follow_demo:
            sim.tape = "mrl"
            sim.recording = False
            sim.playing = True
            sim.hold = idx

    def demo_hold_freq(self, freq: float, roles: tuple = (), legacy: int | None = None):
        """Demo: loop the tape section that plays `freq` (preferring `roles` on a tape with a program)."""
        sim = self.state.sim
        if sim is None:
            return
        i = sim.hold_for(freq, roles) if sim.program else None
        if i is None and sim.program:
            i = sim.hold_for(freq)
        self.demo_hold(i if i is not None else legacy)

    def demo_record(self, on: bool = True):
        sim = self.state.sim
        if sim is not None and self.page.follow_demo:
            sim.tape = "blank"
            sim.recording = on
            sim.playing = True
            sim.hold = None


# =============================================================================== 1 machine & tapes
class MachinePanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.instr.setText(L("Chọn máy, định dạng, tốc độ và EQ; chọn băng hiệu chuẩn đúng với máy (bề rộng, tốc độ, EQ, fluxivity) và "
                             "operating level của studio. Mục tiêu đọc của tone 1 kHz trên băng hiệu chuẩn được tính tự động.",
                             "Pick the machine, format, speed and EQ; pick the calibration tape that matches it (width, speed, EQ, "
                             "fluxivity) and your operating level. The target reading of the calibration tape's 1 kHz tone is computed."))
        self._loading = True
        grid = QHBoxLayout()
        c1, v1 = card()
        v1.addWidget(section(L("Máy", "Machine")))
        self.machine = QComboBox()
        for m in machines.MACHINES:                          # A–Z (Generic last), group shown after the name
            self.machine.addItem(f"{m.name}  ·  {L(*machines.CATEGORIES[m.category])}", m.key)
        v1.addWidget(row(L("Máy", "Machine"), self.machine))
        self.serial = QLineEdit()
        self.serial.setPlaceholderText(L("số serial / tên máy trong studio", "serial no. / studio name"))
        v1.addWidget(row(L("Serial / tên", "Serial / name"), self.serial))
        self.fmt = QComboBox()
        v1.addWidget(row(L("Định dạng", "Format"), self.fmt))
        self.tracks = int_spin(2, 1, 24)
        v1.addWidget(row(L("Số track đo", "Tracks measured"), self.tracks,
                         L("Số track nối vào interface. Interface 2 kênh với máy multitrack: đo track 1 + track cuối "
                           "(azimuth), rồi đổi cặp.", "Tracks wired to the interface. 2-channel interface on a multitrack: "
                           "measure track 1 + the last track (azimuth), then move the pair.")))
        self.speed = QComboBox()
        v1.addWidget(row(L("Tốc độ", "Speed"), self.speed))
        self.eq = QComboBox()
        v1.addWidget(row("EQ", self.eq))
        self.heads = combo([(L("3 đầu (có repro riêng)", "3-head (separate repro)"), "3"),
                            (L("2 đầu (ghi rồi phát lại)", "2-head (record, then play)"), "2"),
                            (L("Chỉ phát (playback-only)", "Playback only"), "play")])
        v1.addWidget(row(L("Kiểu máy", "Heads"), self.heads))
        self.note = hint("")
        v1.addWidget(self.note)
        v1.addWidget(section(L("Máy này có chỉnh", "Adjustments on this machine")))
        self.adj: dict[str, QCheckBox] = {}
        ah = QGridLayout()
        ah.setContentsMargins(0, 0, 0, 0)
        ah.setHorizontalSpacing(14)
        names = dict(machines.ADJUSTMENTS)
        for i, k in enumerate(machines.OPTIONAL_ADJUST):
            en, vi = names[k]
            cb = QCheckBox(L(vi, en))
            cb.setToolTip(L("Bỏ chọn nếu máy không có nút chỉnh này: wizard sẽ chỉ kiểm tra, không yêu cầu chỉnh.",
                            "Untick when the machine has no such adjustment: the wizard then checks it without asking "
                            "you to adjust it."))
            self.adj[k] = cb
            ah.addWidget(cb, i // 2, i % 2)
            cb.toggled.connect(self._adj_changed)
        ah.setColumnStretch(2, 1)
        v1.addLayout(ah)
        v1.addStretch(1)

        c2, v2 = card()
        v2.addWidget(section(L("Mức hoạt động", "Operating level")))
        self.op = combo([(a, b) for a, b in S.OPERATING_LEVELS])
        v2.addWidget(row("0 VU =", self.op, L("Fluxivity ghi được khi đồng hồ chỉ 0 VU (operating level của studio).",
                                                "Fluxivity recorded at 0 VU (the studio's operating level).")))
        self.ol = combo([(L("+4 dBu (pro, cân bằng)", "+4 dBu (pro, balanced)"), 4.0),
                         (L("−10 dBV (dân dụng)", "−10 dBV (consumer)"), round(DBV_M10, 2)),
                         ("0 dBu", 0.0), ("+6 dBu", 6.0), ("+8 dBu", 8.0)])
        v2.addWidget(row(L("Mức ra/vào ở 0 VU", "Line level at 0 VU"), self.ol))
        v2.addWidget(section(L("Băng hiệu chuẩn", "Calibration tape")))
        self.maker = combo([(name, key) for key, name in tapes.MAKERS])
        v2.addWidget(row(L("Hãng", "Maker"), self.maker))
        self.kind = combo([(L("Multifrequency (~13 tone)", "Multifrequency (~13 tones)"), "multi"),
                           (L("Ngắn (2–6 tone)", "Short (2–6 tones)"), "short"),
                           (L("Slow sweep", "Slow sweep"), "sweep")])
        v2.addWidget(row(L("Loại", "Type"), self.kind))
        self.flux = combo([(S.flux_label(f), f) for f in ["200", "250", "G320", "355", "500"]])
        v2.addWidget(row(L("Fluxivity", "Fluxivity"), self.flux))
        self.sec_db = dbl_spin(-10.0, -20.0, 0.0, " dB", 0, 10.0)
        v2.addWidget(row(L("Phần đáp tuyến", "Frequency section"), self.sec_db,
                         L("Mức của phần đáp tuyến so với reference fluxivity — xem tờ hướng dẫn kèm băng.",
                           "Level of the frequency-response section re the reference fluxivity — see the tape's sheet.")))
        self.fringe = QCheckBox(L("Băng có bù fringing", "Tape is fringing-compensated"))
        v2.addWidget(self.fringe)
        self.catalog = QLineEdit()
        self.catalog.setPlaceholderText("21J403, 21T204, 31J219, …")
        v2.addWidget(row(L("Mã catalog", "Catalog no."), self.catalog,
                         L("Mã MRL 6 ký tự (vd. 21J403): app tự điền bề rộng, tốc độ, EQ, fluxivity, mức phần đáp tuyến và "
                           "các tone trên băng theo đúng thứ tự.",
                           "MRL 6-character number (e.g. 21J403): the app fills in width, speed, EQ, fluxivity, the "
                           "frequency-section level and the tones on the tape in their order.")))
        self.prog_txt = QLineEdit()
        self.prog_txt.setPlaceholderText(L("để trống = theo loại băng; hoặc gõ: 1k/30, 10k/60, 16k/60, 50/60",
                                           "empty = from the tape type; or type: 1k/30, 10k/60, 16k/60, 50/60"))
        v2.addWidget(row(L("Tone trên băng", "Tones on the tape"), self.prog_txt,
                         L("Các tone theo thứ tự trên băng, tần số / giây (giây không bắt buộc). Dùng cho băng không phải MRL "
                           "multifrequency hoặc khi tờ hướng dẫn của băng khác.",
                           "The tape's tones in order, frequency / seconds (seconds optional). For tapes other than MRL "
                           "multifrequency, or when your tape's sheet differs.")))
        self.prog_info = hint("")
        v2.addWidget(self.prog_info)
        self.summary = big_label()
        v2.addWidget(self.summary)
        v2.addStretch(1)
        grid.addWidget(c1, 1)
        grid.addWidget(c2, 1)
        self.v.addLayout(grid, 1)

        self.machine.currentIndexChanged.connect(self._machine_changed)
        for w in (self.fmt, self.speed, self.eq, self.heads, self.op, self.ol, self.kind, self.flux, self.maker):
            w.currentIndexChanged.connect(self._changed)
        for w in (self.tracks, self.sec_db):
            w.valueChanged.connect(self._changed)
        self.fringe.toggled.connect(self._changed)
        self.serial.editingFinished.connect(self._changed)
        self.catalog.editingFinished.connect(self._catalog_changed)
        self.prog_txt.editingFinished.connect(self._changed)
        self.load()

    def load(self):
        self._loading = True
        s = self.s
        i = self.machine.findData(s.machine_key)
        self.machine.setCurrentIndex(max(0, i))
        self._fill_machine(keep=True)
        self.serial.setText(s.serial)
        self.tracks.setValue(s.tracks)
        self._sel(self.heads, s.heads)
        self._sel(self.op, s.op_flux)
        k = self.ol.findData(round(s.ol_dbu, 2))
        if k < 0:
            self.ol.addItem(f"{nz(s.ol_dbu, 1):+.1f} dBu", s.ol_dbu)
            k = self.ol.count() - 1
        self.ol.setCurrentIndex(k)
        ct = s.cal_tape
        self._sel(self.maker, ct.maker)
        self._sel(self.kind, ct.kind if ct.kind != "flutter" else "multi")
        self._sel(self.flux, ct.flux)
        self.sec_db.setValue(ct.freq_section_db)
        self.fringe.setChecked(ct.fringing_comp)
        self.catalog.setText(ct.catalog)
        self.prog_txt.setText(ct.program_text)
        self._load_adj()
        self._loading = False
        self._summary()

    def _load_adj(self):
        for k, cb in self.adj.items():
            cb.blockSignals(True)
            cb.setChecked(self.s.has(k))
            cb.blockSignals(False)

    def _adj_changed(self, *_):
        if self._loading:
            return
        self.s.no_adjust = [k for k, cb in self.adj.items() if not cb.isChecked()] + \
            [k for k in self.s.no_adjust if k not in self.adj]
        self.state.save_setup()

    def _catalog_changed(self):
        """An MRL 6-digit number fills in the tape (and the machine speed / EQ when the machine has them)."""
        if self._loading:
            return
        part = TP.decode_mrl(self.catalog.text())
        self._mrl_msg = ""
        if part is not None:
            self._loading = True
            self._sel(self.maker, "MRL")
            self._sel(self.kind, "multi")
            self._sel(self.flux, part.flux)
            self.sec_db.setValue(part.section_db)
            self.fringe.setChecked(part.fringing_comp)
            self.catalog.setText(part.part)
            self.prog_txt.setText("")
            msgs = []
            if self.speed.findData(float(part.ips)) >= 0:
                self._sel(self.speed, float(part.ips))
                self._fill_eq(machines.by_key(self.machine.currentData()), False)
            else:
                msgs.append(L(f"máy không có tốc độ {part.ips:g} ips", f"the machine has no {part.ips:g} ips"))
            if self.eq.findData(part.eq) >= 0:
                self._sel(self.eq, part.eq)
            elif part.ips != 3.75:
                msgs.append(L(f"máy không có EQ {part.eq}", f"the machine has no {part.eq} EQ"))
            if S.width_label(self.fmt.currentData()) != part.width:
                msgs.append(L(f"băng {part.width} — định dạng máy khác", f"{part.width} tape — the machine format differs"))
            if not part.listed:
                msgs.append(L("mã suy từ quy tắc đặt mã của MRL — đối chiếu tờ hướng dẫn kèm băng",
                              "number built from MRL's numbering pattern — check it against the tape's sheet"))
            self._mrl_msg = part.describe() + ((" · ⚠ " + "; ".join(msgs)) if msgs else "")
            self._loading = False
        elif self.catalog.text().strip() and self.maker.currentData() == "MRL":
            self._mrl_msg = "⚠ " + L("Không đọc được mã này (mã MRL 6 ký tự, vd. 21J403). Chọn loại băng, fluxivity… bằng tay, "
                                     "hoặc gõ các tone ở 'Tone trên băng'.",
                                     "This number isn't one the app can read (MRL 6-character numbers, e.g. 21J403). Set "
                                     "the tape type, fluxivity… by hand, or type its tones under 'Tones on the tape'.")
        self._changed()

    @staticmethod
    def _sel(cb, data):
        i = cb.findData(data)
        if i >= 0:
            cb.setCurrentIndex(i)

    def _fill_machine(self, keep=False):
        m = machines.by_key(self.machine.currentData())
        s = self.s
        was = self._loading
        self._loading = True
        self.fmt.clear()
        keys = list(m.formats) + [f[0] for f in S.FORMATS if f[0] not in m.formats]
        for k in keys:
            self.fmt.addItem(S.FORMAT_BY_KEY[k][1] + ("" if k in m.formats else "  ·  " + L("khác", "other")), k)
        self._sel(self.fmt, s.fmt if keep and s.fmt in keys else m.formats[0])
        self.speed.clear()
        for ips in m.speeds:
            self.speed.addItem(S.speed_label(ips), float(ips))
        if keep and s.ips in m.speeds:
            pick = float(s.ips)
        else:
            pick = 15.0 if 15.0 in m.speeds else float(max(m.speeds))
        self._sel(self.speed, pick)
        self._fill_eq(m, keep)
        if not keep:
            self._sel(self.heads, m.heads)
            self._sel(self.ol, 4.0 if m.io == "+4" else round(DBV_M10, 2))
            self.tracks.setValue(max(1, min(24, S.format_tracks(self.fmt.currentData()))))
        note = L(m.note_vi, m.note_en) if (m.note_vi or m.note_en) else ""
        self.note.setText((note + "<br>" if note else "") + "<span style='color:%s'>⚠ %s</span>" % (
            theme.WARN, L("Tốc độ / EQ / mức theo phiên bản máy — kiểm tra lại với manual.",
                          "Speeds / EQ / levels vary by version — check the manual.")))
        self._loading = was

    def _fill_eq(self, m, keep):
        ips = self.speed.currentData() or 15.0
        cur = self.s.eq if keep else (self.eq.currentData() or "")
        self.eq.blockSignals(True)
        self.eq.clear()
        opts = [e for e in S.eq_options(ips) if e in m.eqs or ips >= 30] or S.eq_options(ips)
        for e in opts:
            self.eq.addItem(S.eq_label(e, ips), e)
        self._sel(self.eq, cur)
        self.eq.blockSignals(False)

    def _machine_changed(self, *_):
        if self._loading:
            return
        self._fill_machine(keep=False)
        self.s.no_adjust = list(machines.by_key(self.machine.currentData()).no_adjust)
        self._load_adj()
        self._changed()

    def _changed(self, *_):
        if self._loading:
            return
        s = self.s
        m = machines.by_key(self.machine.currentData())
        if self.sender() is self.speed:
            self._fill_eq(m, False)
        if self.sender() is self.fmt:
            self.tracks.setValue(max(1, min(24, S.format_tracks(self.fmt.currentData()))))
        s.machine_key = m.key
        s.machine_name = m.name
        s.serial = self.serial.text().strip()
        s.fmt = self.fmt.currentData() or s.fmt
        s.tracks = self.tracks.value()
        s.ips = float(self.speed.currentData() or s.ips)
        s.eq = self.eq.currentData() or s.eq
        s.heads = self.heads.currentData()
        s.op_flux = self.op.currentData()
        s.ol_dbu = float(self.ol.currentData())
        width = S.width_label(s.fmt)
        ct = s.cal_tape
        changed_tape = (ct.width != width or ct.ips != s.ips or ct.eq != s.eq)
        if changed_tape and self.sender() in (self.fmt, self.speed, self.eq, self.machine):
            nt = tapes.default_cal_tape(width, s.ips, s.eq, self.flux.currentData())
            self._loading = True
            self.sec_db.setValue(nt.freq_section_db)
            self.fringe.setChecked(nt.fringing_comp)
            self._loading = False
        ct.width, ct.ips, ct.eq = width, s.ips, s.eq
        mk = self.maker.currentData() or "MRL"
        if mk == "DIN" and ct.maker != "DIN" and self.sender() is self.maker:
            self._loading = True
            self._sel(self.flux, "G320")        # DIN reference tapes: 320 nWb/m (DIN) ≈ 290 nWb/m ANSI
            self._loading = False
        ct.maker = mk
        ct.kind = self.kind.currentData()
        ct.flux = self.flux.currentData()
        ct.freq_section_db = self.sec_db.value()
        ct.fringing_comp = self.fringe.isChecked()
        ct.catalog = self.catalog.text().strip()
        ct.program_text = self.prog_txt.text().strip()
        while len(s.in_map) < s.tracks:
            s.in_map.append(len(s.in_map))
        while len(s.out_map) < s.tracks:
            s.out_map.append(len(s.out_map))
        s.ref_track = min(s.ref_track, s.tracks - 1)
        self.state.save_setup()
        self._summary()

    def _summary(self):
        s = self.s
        prog = s.cal_tape.program()
        if s.cal_tape.program_text.strip() and not prog:
            ptxt = f"<span style='color:{theme.DANGER}'>" + L("Không đọc được danh sách tone (vd. 1k/30, 10k/60, 50/60).",
                                                              "Can't read the tone list (e.g. 1k/30, 10k/60, 50/60).") + "</span>"
        elif prog:
            tot = TP.duration(prog)
            ptxt = (f"<b>{L('Trên băng', 'On the tape')}</b> ({len(prog)} {L('phần', 'sections')}, ≈ {tot / 60:.0f} min): "
                    + _prog_line(prog))
            tip = TP.advice(prog)
            if tip:
                ptxt += f"<br><span style='color:{theme.WARN}'>{tip}</span>"
        else:
            ptxt = L("Không biết thứ tự tone trên băng này — gõ danh sách tone để app theo đúng băng.",
                     "The tone order on this tape is unknown — type its tone list so the app can follow the tape.")
        msg = getattr(self, "_mrl_msg", "")
        self.prog_info.setText((msg + "<br>" if msg else "") + ptxt)
        tgt = s.repro_target_dbu()
        self.summary.setText(theme.sz(
            f"<b>{L('Băng hiệu chuẩn cần dùng', 'calibration tape to use')}:</b> {s.cal_tape.describe()}<br>"
            f"<b>{L('Tone 1 kHz trên băng hiệu chuẩn phải đọc', 'The calibration tape 1 kHz tone must read')}:</b> "
            f"<span style='color:{theme.ACCENT_TEXT}; font-size:16px'><b>{fmt(tgt, 2)} dBu</b></span> "
            f"({sgn(s.target_vu(), 1)} VU)<br>"
            f"{L('Phần đáp tuyến', 'Frequency section')}: {fmt(s.freq_section_target_dbu(), 2)} dBu · "
            f"{L('Overbias mặc định', 'Default overbias')} {s.overbias:.1f} dB @ 10 kHz"))

    def refresh(self):
        self.load()

    def done(self):
        return True


# =============================================================================== 2 interface & channel map
class InterfacePanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.instr.setText(L("Nối ngõ ra (repro / line out) của máy vào ngõ vào interface, và ngõ ra interface vào ngõ vào "
                             "(line in) của máy. Chọn kênh cho từng track. Driver và thiết bị chọn ở trang Audio.",
                             "Wire the machine outputs (repro / line out) to the interface inputs, and the interface outputs to "
                             "the machine inputs (line in). Choose the channel for each track. Driver and device are chosen "
                             "on the Audio page."))
        self.dev = big_label()
        self.v.addWidget(self.dev)
        h = QHBoxLayout()
        self.b_auto = QPushButton(L("Nối 1:1 (track n → kênh n)", "Map 1:1 (track n → channel n)"))
        self.ref = QComboBox()
        h.addWidget(self.b_auto)
        h.addStretch(1)
        h.addWidget(QLabel(L("Track tham chiếu (phase)", "Reference track (phase)")))
        h.addWidget(self.ref)
        self.v.addLayout(h)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Track", L("Ngõ vào interface", "Interface input"),
                                              L("Ngõ ra interface", "Interface output")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.v.addWidget(self.table, 1)
        self.b_auto.clicked.connect(self._auto)
        self.ref.currentIndexChanged.connect(self._ref_changed)
        self.state.engineChanged.connect(self.refresh)
        self.state.setupChanged.connect(self._maybe_refresh)
        self._building = False
        self.refresh()

    def _maybe_refresh(self):
        if self.table.rowCount() != self.s.tracks:
            self.refresh()

    def refresh(self):
        self._building = True
        s = self.s
        eng = self.state.engine
        n_in = eng.n_in if eng else 2
        n_out = eng.n_out if eng else 2
        cfg = self.state.cfg
        self.dev.setText(f"<b>{audio.shown(cfg.api)}</b> · {audio.shown(cfg.in_name)} → {audio.shown(cfg.out_name)} · {n_in} in / {n_out} out" +
                         ("" if eng else f" · <span style='color:{theme.DANGER}'>{L('chưa mở', 'not open')}</span>") +
                         (f"<br><span style='color:{theme.WARN}'>" + L(f"Interface chỉ có {n_in} ngõ vào — đo {n_in} track "
                                                                        f"một lần.", f"The interface has only {n_in} inputs "
                                                                        f"— measure {n_in} tracks at a time.") + "</span>"
                          if s.tracks > n_in else ""))
        self.table.setRowCount(s.tracks)
        names = s.track_names()
        for i in range(s.tracks):
            it = QTableWidgetItem(names[i])
            self.table.setItem(i, 0, it)
            cin = combo([(f"In {k + 1}", k) for k in range(n_in)], s.in_map[i] if i < len(s.in_map) else i)
            cout = combo([(f"Out {k + 1}", k) for k in range(n_out)], s.out_map[i] if i < len(s.out_map) else i)
            cin.currentIndexChanged.connect(self._changed)
            cout.currentIndexChanged.connect(self._changed)
            self.table.setCellWidget(i, 1, cin)
            self.table.setCellWidget(i, 2, cout)
        self.ref.blockSignals(True)
        self.ref.clear()
        for i, nm in enumerate(names):
            self.ref.addItem(nm, i)
        self.ref.setCurrentIndex(min(s.ref_track, len(names) - 1))
        self.ref.blockSignals(False)
        self._building = False
        self._changed()

    def _changed(self, *_):
        if self._building:
            return
        s = self.s
        s.in_map = [self.table.cellWidget(i, 1).currentData() for i in range(self.table.rowCount())]
        s.out_map = [self.table.cellWidget(i, 2).currentData() for i in range(self.table.rowCount())]
        self.state.save_setup()

    def _auto(self):
        for i in range(self.table.rowCount()):
            for c in (1, 2):
                cb = self.table.cellWidget(i, c)
                cb.setCurrentIndex(min(i, cb.count() - 1))

    def _ref_changed(self, *_):
        self.s.ref_track = max(0, self.ref.currentIndex())
        self.state.save_setup()

    def done(self):
        return self.state.engine is not None


# =============================================================================== 3 level calibration
class LevelCalPanel(StepPanel):
    """Interface levels: reference mode (calibrated dBu or relative to the calibration tape), input pad, channel match
    (Y-split), and the three ways to calibrate dBu (spec, AC meter, loopback in either direction)."""

    PADS = [(0.0, L("Không pad", "No pad")), (6.0, "−6 dB"), (10.0, "−10 dB"), (20.0, "−20 dB")]

    def __init__(self, page, key, compact: bool = False):
        super().__init__(page, key)
        self.instr.setText(L(
            "Bạn tin ngõ vào / ra của interface tới đâu thì số đo tin tới đó. Cách tốt nhất: <b>hiệu chuẩn bằng DMM</b> "
            "true-RMS 5½ số (C2) — app lưu chứng nhận cho interface này. <b>Khớp kênh</b> bằng cáp Y (B) để các ngõ vào giống "
            "hệt nhau về mức và thời gian (DMM không thấy được). Máy studio ra tới +24…+28 dBu: nếu interface không chịu nổi, gắn "
            "pad. Không có DMM: dùng chế độ tương đối theo băng hiệu chuẩn.",
            "Measurements are only as trustworthy as the interface's inputs and outputs. Best: <b>calibrate with a 5½-digit "
            "true-RMS DMM</b> (C2) — the app keeps a certificate for this interface. <b>Channel-match</b> the inputs with a "
            "Y-cable (B) so they are identical in level and timing (a DMM can't see that). Studio machines reach +24…+28 dBu: if "
            "your interface can't take that, fit a pad. No DMM: use the mode relative to the calibration tape."))
        inner = QWidget()
        h = QHBoxLayout(inner)
        h.setContentsMargins(0, 0, 0, 0)
        # ---------------- column A: reference, pad, channel match
        c0, v0 = card()
        v0.addWidget(section(L("A · Chuẩn mức", "A · Level reference")))
        self.mode = QComboBox()
        self.mode.addItem(L("dBu đã hiệu chuẩn (DMM / spec / loopback)", "Calibrated dBu (DMM / spec / loopback)"), "abs")
        self.mode.addItem(L("Tương đối theo băng hiệu chuẩn (khi không có DMM)", "Relative to the calibration tape (no DMM)"), "rel")
        v0.addWidget(self.mode)
        self.mode_hint = hint("")
        v0.addWidget(self.mode_hint)
        self.b_rel_reset = QPushButton(L("Xoá chuẩn theo băng", "Clear the tape reference"))
        v0.addWidget(self.b_rel_reset)
        v0.addWidget(section(L("Pad giữa máy và interface", "Pad between machine and interface")))
        self.pad = QComboBox()
        for v, t in self.PADS:
            self.pad.addItem(t, v)
        self.pad.addItem(L("Tuỳ chỉnh…", "Custom…"), -1.0)
        self.pad_custom = dbl_spin(0.0, 0.0, 60.0, " dB", 2, 0.5)
        hp = QHBoxLayout()
        hp.addWidget(self.pad, 1)
        hp.addWidget(self.pad_custom)
        v0.addLayout(hp)
        self.headroom = hint("")
        v0.addWidget(self.headroom)
        v0.addWidget(section(L("B · Khớp kênh (cáp Y)", "B · Channel match (Y-cable)")))
        v0.addWidget(hint(L("Nối 1 ngõ ra của interface (hoặc ngõ CAL của adapter) qua cáp Y vào mọi ngõ vào đang dùng — "
                            "cùng pad như khi đo máy. App phát pink noise 3 s và đo chênh mức + trễ từng ngõ vào so với "
                            "ngõ vào của track tham chiếu.",
                            "Feed one interface output (or the adapter's CAL input) through a Y-cable into every input in use — "
                            "with the same pad as for the machine. The app plays pink noise for 3 s and measures each "
                            "input's level and delay against the reference track's input.")))
        self.cm_out = QComboBox()
        v0.addWidget(row(L("Ngõ ra", "Output"), self.cm_out))
        hb = QHBoxLayout()
        self.b_cm = QPushButton(L("Đo && khớp kênh", "Measure && match"))
        self.b_cm.setObjectName("Primary")
        self.b_cm_clear = QPushButton(L("Bỏ khớp kênh", "Clear match"))
        hb.addWidget(self.b_cm)
        hb.addWidget(self.b_cm_clear)
        v0.addLayout(hb)
        self.cm_res = hint("")
        v0.addWidget(self.cm_res)
        v0.addStretch(1)
        # ---------------- column C: dBu calibration
        c1, v1 = card()
        v1.addWidget(section(L("C · Hiệu chuẩn dBu", "C · dBu calibration")))
        v1.addWidget(hint(L("Ngõ ra luôn cần (để app phát đúng mức OL vào máy). Ngõ vào chỉ cần ở chế độ dBu.",
                            "Outputs always need it (so the app sends exactly OL into the machine). Inputs only in dBu mode.")))
        v1.addWidget(section(L("1 · Theo spec (mọi kênh)", "1 · From the spec (all channels)")))
        self.spec_in = dbl_spin(18.0, -20.0, 30.0, " dBu", 2, 0.5)
        self.spec_out = dbl_spin(18.0, -20.0, 30.0, " dBu", 2, 0.5)
        v1.addWidget(row(L("Ngõ vào: 0 dBFS =", "Input: 0 dBFS ="), self.spec_in))
        v1.addWidget(row(L("Ngõ ra: 0 dBFS =", "Output: 0 dBFS ="), self.spec_out))
        self.b_spec = QPushButton(L("Áp dụng cho mọi kênh", "Apply to all channels"))
        v1.addWidget(self.b_spec)
        v1.addWidget(hint(L("Ví dụ: nhiều interface pro +18 hoặc +24 dBu @ 0 dBFS; Marian / RME có tuỳ chọn mức.",
                            "Examples: many pro interfaces are +18 or +24 dBu @ 0 dBFS; Marian / RME have level options.")))
        v1.addWidget(section(L("2 · Hiệu chuẩn bằng DMM (khuyên dùng)", "2 · Calibrate with a DMM (recommended)")))
        v1.addWidget(hint(L("DMM true-RMS 5½ số: đo từng ngõ ra dưới tải thật, ngõ vào qua loopback, tự kiểm tra độ phẳng / "
                            "nhiễu / méo → chứng nhận cho interface này.",
                            "5½-digit true-RMS DMM: every output under its real load, inputs by loopback, a flatness / noise / "
                            "distortion self-check → a certificate for this interface.")))
        self.b_dmm = QPushButton(L("Hiệu chuẩn bằng DMM…", "Calibrate with a DMM…"))
        self.b_dmm.setObjectName("Primary")
        v1.addWidget(self.b_dmm)
        self.cert_lbl = hint("")
        v1.addWidget(self.cert_lbl)
        v1.addWidget(section(L("3 · Loopback ngõ ra → ngõ vào", "3 · Loopback output → input")))
        self.lb_dir = QComboBox()
        self.lb_dir.addItem(L("Hiệu chuẩn ngõ vào theo ngõ ra", "Calibrate the input from the output"), "in")
        self.lb_dir.addItem(L("Hiệu chuẩn ngõ ra theo ngõ vào", "Calibrate the output from the input"), "out")
        v1.addWidget(self.lb_dir)
        self.lb_out = QComboBox()
        self.lb_in = QComboBox()
        v1.addWidget(row(L("Ngõ ra", "Output"), self.lb_out))
        v1.addWidget(row(L("Ngõ vào", "Input"), self.lb_in))
        self.lb_pad = QCheckBox(L("Cáp loopback đi qua pad (ngõ CAL của adapter)", "Loopback goes through the pad (adapter CAL input)"))
        v1.addWidget(self.lb_pad)
        self.b_lb = QPushButton(L("Đo && hiệu chuẩn", "Measure && calibrate"))
        v1.addWidget(self.b_lb)
        self.lb_res = hint("")
        v1.addWidget(self.lb_res)
        v1.addWidget(section(L("Giá trị hiện tại (dBu @ 0 dBFS)", "Current values (dBu @ 0 dBFS)")))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Track", L("Vào", "In"), L("Ra", "Out"), L("Khớp", "Match")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(110)
        v1.addWidget(self.table, 1)
        h.addWidget(c0, 1)
        h.addWidget(c1, 1)
        from PySide6.QtWidgets import QScrollArea
        sc = QScrollArea()
        sc.setWidget(inner)
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.Shape.NoFrame)
        self.v.addWidget(sc, 1)
        self.b_spec.clicked.connect(self._spec)
        self.b_dmm.clicked.connect(self._dmm)
        self.b_lb.clicked.connect(self._loopback)
        self.b_cm.clicked.connect(self._match)
        self.b_cm_clear.clicked.connect(self._match_clear)
        self.b_rel_reset.clicked.connect(self._rel_reset)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.pad.currentIndexChanged.connect(self._pad_changed)
        self.pad_custom.valueChanged.connect(self._pad_changed)
        self.state.engineChanged.connect(self.refresh)
        self.state.setupChanged.connect(self.refresh)
        self.state.calChanged.connect(self._table)
        self._lb_timer = QTimer(self)
        self._lb_timer.setSingleShot(True)
        self._lb_timer.timeout.connect(self._loopback_read)
        self._cm_timer = QTimer(self)
        self._cm_timer.setSingleShot(True)
        self._cm_timer.timeout.connect(self._match_read)
        self._building = False
        self.refresh()

    # ------------------------------------------------------------------ view
    def refresh(self):
        eng = self.state.engine
        n_in = eng.n_in if eng else 2
        n_out = eng.n_out if eng else 2
        for cb, n, pre in ((self.lb_out, n_out, "Out"), (self.lb_in, n_in, "In"), (self.cm_out, n_out, "Out")):
            cur = cb.currentData()
            cb.blockSignals(True)
            cb.clear()
            for k in range(n):
                cb.addItem(f"{pre} {k + 1}", k)
            if cur is not None and cur < n:
                cb.setCurrentIndex(cur)
            cb.blockSignals(False)
        c = self.state.cal
        self._building = True
        self.mode.setCurrentIndex(max(0, self.mode.findData(c.mode)))
        known = [v for v, _ in self.PADS]
        if c.pad_db in known:
            self.pad.setCurrentIndex(known.index(c.pad_db))
        else:
            self.pad.setCurrentIndex(self.pad.count() - 1)
        self.pad_custom.setValue(c.pad_db)
        self.pad_custom.setEnabled(self.pad.currentData() == -1.0)
        self.lb_pad.setChecked(c.pad_db > 0)
        self._building = False
        self.spec_in.setValue(c.iface_in(self.s.in_map[0] if self.s.in_map else 0))
        self.spec_out.setValue(c.out_cal(self.s.out_map[0] if self.s.out_map else 0))
        self._table()

    def _table(self):
        s, c = self.s, self.state.cal
        names = s.track_names()
        self.table.setRowCount(s.tracks)
        for i in range(s.tracks):
            ci = s.in_map[i] if i < len(s.in_map) else i
            co = s.out_map[i] if i < len(s.out_map) else i
            if c.matched(ci):
                m = L("tham chiếu", "reference") if ci == c.match_ref else \
                    f"{nz(c.match_gain_db(ci), 2):+.2f} dB {nz(c.match_lag_us(ci), 0):+.0f} µs"
            else:
                m = "—"
            for col, txt in enumerate((names[i], f"In {ci + 1}: {nz(c.in_cal(ci), 2):+.2f}", f"Out {co + 1}: {nz(c.out_cal(co), 2):+.2f}", m)):
                self.table.setItem(i, col, QTableWidgetItem(txt))
        # mode text
        if c.relative:
            if c.rel_ready:
                t = L(f"Chuẩn theo băng đã đặt: 0 dBFS = {nz(c.rel_offset, 2):+.2f} dBu (gồm pad). {c.rel_note}",
                      f"tape reference set: 0 dBFS = {nz(c.rel_offset, 2):+.2f} dBu (pad included). {c.rel_note}")
            else:
                t = L("Chuẩn sẽ đặt ở bước <b>Repro level</b>: chỉnh track tham chiếu theo đồng hồ console / đồng hồ bạn tin, "
                      "rồi bấm <i>Dùng làm chuẩn</i>. Các track khác app tự so với track đó.",
                      "The reference is set in the <b>Repro level</b> step: set the reference track by your console meter / a "
                      "meter you trust, then press <i>Use as reference</i>. The app matches every other track to it.")
        else:
            t = L("Mức đọc = dBu thật theo hiệu chuẩn interface (C) + pad.",
                  "Readings = true dBu from the interface calibration (C) plus the pad.")
        self.mode_hint.setText(t)
        self.b_rel_reset.setVisible(c.relative and c.rel_ready)
        cert = c.cert()
        if cert is None:
            self.cert_lbl.setText(f"<span style='color:{theme.WARN}'>" + L(
                "Interface này chưa có chứng nhận DMM — số dBu dựa trên spec / loopback.",
                "This interface has no DMM certificate yet — dBu readings rely on the spec / loopback.") + "</span>")
        elif cert.due():
            self.cert_lbl.setText(f"<span style='color:{theme.WARN}'>" + L(
                f"Chứng nhận đã {cert.age_days():.0f} ngày — nên đo lại. ", f"Certificate is {cert.age_days():.0f} days old — "
                "re-check recommended. ") + cert.summary() + "</span>")
        else:
            self.cert_lbl.setText(f"<span style='color:{theme.CHANNEL}'>✓ " + L("Đã hiệu chuẩn DMM: ", "DMM-calibrated: ")
                                  + "</span>" + cert.summary())
        # headroom
        hr = self.state.input_headroom()
        if hr is None:
            self.headroom.setText("")
        else:
            top, need = hr
            if top + 0.01 < need:
                more = math.ceil((need - top) / 2) * 2
                self.headroom.setText(f"<span style='color:{theme.WARN}'>" + L(
                    f"⚠ Ngõ vào clip ở {nz(top, 1):+.1f} dBu, phép đo MOL cần ≈ {nz(need, 0):+.0f} dBu → thêm pad ≥ {more:.0f} dB "
                    "(hoặc bỏ qua đo MOL).",
                    f"⚠ Inputs clip at {nz(top, 1):+.1f} dBu; the MOL test needs ≈ {nz(need, 0):+.0f} dBu → add ≥ {more:.0f} dB of pad "
                    "(or skip the MOL test).") + "</span>")
            else:
                self.headroom.setText(L(f"✓ Ngõ vào chịu tới {nz(top, 1):+.1f} dBu (MOL cần ≈ {nz(need, 0):+.0f} dBu).",
                                        f"✓ Inputs take up to {nz(top, 1):+.1f} dBu (MOL needs ≈ {nz(need, 0):+.0f} dBu)."))
        if c.match_ref >= 0:
            by_ch = {ch: names[i] for i, ch in enumerate(s.in_map[:s.tracks])}
            parts = [f"{by_ch.get(int(k), 'In ' + str(int(k) + 1))} {nz(float(v), 2):+.2f} dB / {nz(c.match_lag_us(int(k)), 1):+.1f} µs"
                     for k, v in c.match_db.items()]
            flat = max([float(v) for v in c.match_flat_db.values()] or [0.0])
            self.cm_res.setText(L(f"✓ Đã khớp kênh ({c.match_date}): ", f"✓ Channels matched ({c.match_date}): ")
                                + "; ".join(parts) + L(f" · đáp tuyến lệch ≤ {flat:.2f} dB", f" · response difference ≤ {flat:.2f} dB"))
        elif self.state.is_demo:
            self.cm_res.setText(L("Demo: bật 'Interface lệch kênh' trong bảng Máy Demo để thử.",
                                  "Demo: turn on 'Interface channel mismatch' in the Demo machine panel to try it."))
        if self.state.is_demo:
            self.lb_res.setText(L("Demo: interface giả lập +18 dBu @ 0 dBFS (đã hiệu chuẩn sẵn).",
                                  "Demo: the simulated interface is +18 dBu @ 0 dBFS (already calibrated)."))

    # ------------------------------------------------------------------ mode / pad
    def _mode_changed(self, *_):
        if self._building:
            return
        c = self.state.cal
        c.mode = self.mode.currentData() or "abs"
        self.state.save_cal()
        self.state.log.emit(L("Chuẩn mức: ", "Level reference: ") + self.mode.currentText())
        self.page.update_list()

    def _pad_changed(self, *_):
        if self._building:
            return
        v = self.pad.currentData()
        self.pad_custom.setEnabled(v == -1.0)
        pad = self.pad_custom.value() if v == -1.0 else float(v)
        c = self.state.cal
        if abs(pad - c.pad_db) < 1e-9:
            return
        if c.rel_ready:
            c.rel_offset = float(c.rel_offset) + (pad - c.pad_db)     # the reference already included the old pad
        c.pad_db = pad
        self.lb_pad.setChecked(pad > 0)
        self.state.save_cal()

    def _rel_reset(self):
        c = self.state.cal
        c.rel_offset = None
        c.rel_note = ""
        self.state.save_cal()

    # ------------------------------------------------------------------ dBu calibration
    def _spec(self):
        c = self.state.cal
        for i in range(64):
            c.in_dbu[i] = self.spec_in.value()
            c.out_dbu[i] = self.spec_out.value()
        c.in_trusted = c.out_trusted = True
        self.state.save_cal()
        self.state.session.record("levelcal", W.step_title("levelcal"), "dBu",
                                  [self.spec_in.value(), self.spec_out.value()], True, "0 dBFS", L("theo spec", "spec"),
                                  ["In", "Out"])

    def _dmm(self):
        from .dmm_cal import open_dialog
        open_dialog(self.state, self)
        self.refresh()

    def _loopback(self):
        eng = self.state.engine
        if eng is None:
            return
        c = self.state.cal
        if self.lb_dir.currentData() == "out" and c.relative and not c.rel_ready:
            self.lb_res.setText(f"<span style='color:{theme.WARN}'>" + L(
                "Chưa có chuẩn theo băng: đặt chuẩn ở bước Repro level trước, hoặc dùng chế độ dBu.",
                "No tape reference yet: set it in the Repro level step first, or use dBu mode.") + "</span>")
            return
        from ..audio import SineSource
        eng.set_source(SineSource(1000.0, -20.0, [self.lb_out.currentData() or 0]))
        if self.state.is_demo:
            eng.ysplit = self.lb_out.currentData() or 0
        self.state.owner = "levelcal"
        self.lb_res.setText(L("Đang đo…", "Measuring…"))
        self._lb_timer.start(1500)

    def _loopback_read(self):
        eng = self.state.engine
        if eng is None:
            return
        blk = eng.read_latest(16384)
        self.state.stop_gen("levelcal")
        if self.state.is_demo:
            eng.ysplit = None
        ci, co = self.lb_in.currentData() or 0, self.lb_out.currentData() or 0
        if blk is None or ci >= blk.shape[1]:
            return
        fr = A.analyze_block(blk[:, ci].astype(float), eng.fs)
        if not fr.valid or abs(fr.freq - 1000) > 20:
            self.lb_res.setText(f"<span style='color:{theme.DANGER}'>" + L("Không thấy tone 1 kHz — kiểm tra cáp loopback.",
                                                                             "No 1 kHz tone — check the loopback cable.") + "</span>")
            return
        c = self.state.cal
        meas = fr.ch[0].level_dbfs
        through_pad = self.lb_pad.isChecked()
        if self.lb_dir.currentData() == "out":
            # the input's dBu scale for this cable path: with the pad = the machine scale, without = interface only
            in_scale = c.in_cal(ci) if through_pad else c.in_cal(ci) - c.pad_db
            out_cal = meas + in_scale + 20.0
            c.set_out(co, out_cal)
            c.out_trusted = True
            self.state.save_cal()
            self.lb_res.setText(f"Out {co + 1}: {meas:.2f} dBFS → <b>0 dBFS = {nz(out_cal, 2):+.2f} dBu</b>")
            self.state.session.record("levelcal", W.step_title("levelcal"), "dBu", [out_cal], True, "0 dBFS",
                                      "loopback", [f"Out {co + 1}"])
            return
        out_dbu = c.out_cal(co) - 20.0
        cal_in = out_dbu - meas - (c.pad_db if through_pad else 0.0)     # store the interface alone
        c.set_in(ci, cal_in)
        if c.matched(ci) and ci != c.match_ref:
            c.set_in(c.match_ref, cal_in - c.match_gain_db(ci))           # matched inputs share the reference value
        c.in_trusted = True
        self.state.save_cal()
        self.lb_res.setText(f"In {ci + 1}: {meas:.2f} dBFS ← {nz(out_dbu, 2):+.2f} dBu → <b>0 dBFS = {nz(cal_in, 2):+.2f} dBu</b>")
        self.state.session.record("levelcal", W.step_title("levelcal"), "dBu", [cal_in], True, "0 dBFS", "loopback",
                                  [f"In {ci + 1}"])

    # ------------------------------------------------------------------ channel match
    def _match(self):
        eng = self.state.engine
        chs = self.state.in_channels()
        if eng is None or len(chs) < 2:
            self.cm_res.setText(L("Cần ít nhất 2 ngõ vào đang dùng.", "Needs at least 2 inputs in use."))
            return
        from ..audio import NoiseSource
        co = self.cm_out.currentData() or 0
        eng.set_source(NoiseSource("pink", -20.0, [co], eng.fs))
        if self.state.is_demo:
            eng.ysplit = co
        self.state.owner = "levelcal"
        self.b_cm.setEnabled(False)
        self.cm_res.setText(L("Đang phát pink noise và đo… (3 s)", "Playing pink noise and measuring… (3 s)"))
        self._cm_t0 = eng.total
        self._cm_timer.start(3300)

    def _match_read(self):
        eng = self.state.engine
        self.b_cm.setEnabled(True)
        if eng is None:
            return
        n = min(int(2.5 * eng.fs), max(0, eng.total - self._cm_t0 - int(0.4 * eng.fs)))
        blk = eng.read_latest(n) if n > 4096 else None
        self.state.stop_gen("levelcal")
        if self.state.is_demo:
            eng.ysplit = None
        chs = self.state.in_channels()
        if blk is None:
            self.cm_res.setText(L("Không đủ dữ liệu — thử lại.", "Not enough data — try again."))
            return
        x = blk[:, chs].astype(float)
        s, c = self.s, self.state.cal
        ref_i = min(s.ref_track, len(chs) - 1)
        r = A.channel_match(x, eng.fs, ref_i)
        names = s.track_names()
        bad = [names[i] for i, ok in enumerate(r.ok) if not ok]
        if bad:
            self.cm_res.setText(f"<span style='color:{theme.DANGER}'>" + L(
                f"Không khớp được {', '.join(bad)}: không thấy cùng tín hiệu ở ngõ vào đó — kiểm tra cáp Y.",
                f"Could not match {', '.join(bad)}: the same signal is not reaching that input — check the Y-cable.")
                + "</span>")
            return
        c.clear_match()
        c.match_ref = chs[ref_i]
        for i, ch in enumerate(chs):
            if i == ref_i:
                continue
            c.match_db[str(ch)] = float(r.gain_db[i])
            c.match_us[str(ch)] = float(r.lag_us[i])
            c.match_flat_db[str(ch)] = float(r.flat_db[i])
        c.match_date = time.strftime("%Y-%m-%d %H:%M")
        self.state.save_cal()
        self.state.tracker.reset()
        parts = [f"{names[i]} {nz(r.gain_db[i], 2):+.2f} dB / {nz(r.lag_us[i], 1):+.1f} µs" for i in range(len(chs)) if i != ref_i]
        flat = max([r.flat_db[i] for i in range(len(chs)) if i != ref_i] or [0.0])
        self.cm_res.setText(L("✓ Đã khớp: ", "✓ Matched: ") + "; ".join(parts) +
                            L(f" · đáp tuyến giữa các kênh lệch ≤ {flat:.2f} dB", f" · response difference ≤ {flat:.2f} dB"))
        self.state.log.emit(L("Khớp kênh: ", "Channel match: ") + "; ".join(parts))
        self.state.session.record("chmatch", L("Khớp kênh", "Channel match"), "dB",
                                  [0.0 if i == ref_i else r.gain_db[i] for i in range(len(chs))], True,
                                  L("cáp Y", "Y-cable"), "; ".join(parts), names[:len(chs)])
        self._table()

    def _match_clear(self):
        self.state.cal.clear_match()
        self.state.save_cal()
        self.cm_res.setText(L("Đã bỏ khớp kênh.", "Channel match cleared."))

    def leave(self):
        self.state.stop_gen("levelcal")
        if self.state.is_demo and self.state.engine is not None:
            self.state.engine.ysplit = None

    def done(self):
        c = self.state.cal
        return c.relative or c.in_trusted or self.state.is_demo or "levelcal" in self.state.session.records


# =============================================================================== 4 preparation
class PreparePanel(StepPanel):
    ITEMS = [
        (L("Máy đã bật ≥ 20 phút (nóng máy ổn định)", "Machine powered ≥ 20 minutes (warmed up)")),
        (L("Vệ sinh đầu từ, capstan, con lăn, guide bằng isopropyl", "Heads, capstan, pinch roller and guides cleaned "
           "with isopropyl")),
        (L("Khử từ đầu từ và guide (TẮT máy khi khử từ, bỏ đồng hồ / thẻ)", "Heads and guides demagnetised (machine OFF, "
           "watches / cards removed)")),
        (L("Băng hiệu chuẩn đã để ở phòng ≥ 1 giờ, quấn đuôi ra (tails out), tua chậm / library wind",
           "calibration tape acclimatised ≥ 1 h, stored tails-out, wound slowly / library wind")),
        (L("Máy đặt đúng tốc độ, EQ (NAB / IEC) và chế độ repro", "Machine set to the right speed, EQ (NAB / IEC) and "
           "repro mode")),
        (L("Không bao giờ bấm Record khi đang lắp băng hiệu chuẩn", "Never press Record with the calibration tape loaded")),
    ]

    def __init__(self, page, key):
        super().__init__(page, key)
        self.instr.setText(L("Đánh dấu từng mục. Băng hiệu chuẩn đắt và không ghi lại được — bước Record chỉ mở khi đã thay băng trắng.",
                             "Tick each item. calibration tapes are expensive and cannot be re-recorded — the Record steps only open "
                             "after you load a blank tape."))
        self.checks = []
        for t in self.ITEMS:
            cb = QCheckBox(t)
            cb.toggled.connect(self._changed)
            self.checks.append(cb)
            self.v.addWidget(cb)
        self.v.addStretch(1)

    def _changed(self, *_):
        if self.done():
            self.page.update_list()

    def done(self):
        return all(c.isChecked() for c in self.checks)


# =============================================================================== live level (repro level / HF, record level)
class LevelPanel(StepPanel):
    """Live level vs target per track. Repro steps read the calibration tape; record steps send the tone themselves."""

    def __init__(self, page, key):
        super().__init__(page, key)
        self.record_step = key.startswith("rec")
        texts = {
            "rep_level": L("Phát phần <b>reference fluxivity (1 kHz)</b> của băng hiệu chuẩn. Vặn <b>Repro level / Play cal</b> từng "
                           "track cho tới khi thanh về giữa (xanh). Sau đó chỉnh đồng hồ VU của máy về đúng số VU hiển thị.",
                           "Play the <b>reference-fluxivity (1 kHz)</b> section of the calibration tape. Adjust <b>Repro level / "
                           "Play cal</b> on every track until the bar is centred (green). Then set the machine's VU meters "
                           "to the VU value shown."),
            "rep_hf": L("Phát tone <b>10 kHz trong phần đáp tuyến</b> của băng hiệu chuẩn. Vặn <b>Repro HF EQ</b> (treble) từng track "
                        "về giữa. Nếu băng có 16 kHz, kiểm tra thêm nhưng chỉnh theo 10 kHz.",
                        "Play the <b>10 kHz tone of the frequency section</b> of the calibration tape. Adjust <b>Repro HF EQ</b> "
                        "(treble) on each track to the centre. Check 16 kHz too if the tape has it, but align at 10 kHz."),
            "rec_level": L("Băng trắng, máy ở chế độ <b>Record</b>, nghe ở <b>Repro</b>. App phát 1 kHz đúng mức OL vào máy. "
                           "Vặn <b>Record level / Record cal</b> từng track về giữa.",
                           "Blank tape, machine in <b>Record</b>, monitoring <b>Repro</b>. The app sends 1 kHz at OL into "
                           "the machine. Adjust <b>Record level / Record cal</b> on every track to the centre."),
        }
        self._texts = texts
        self.instr.setText(texts.get(key, ""))
        self.tgt = W.target_for(key, self.s)
        self.info = big_label()
        self.v.addWidget(self.info)
        self.meters = DeltaMeters("dB", 3.0)
        self.v.addWidget(self.meters, 1)
        h = QHBoxLayout()
        self.b_before = QPushButton(L("Lưu 'trước'", "Store 'before'"))
        self.b_save = QPushButton(L("Lưu kết quả", "Save result"))
        self.b_save.setObjectName("Primary")
        self.auto = QCheckBox(L("Tự lưu khi ổn định trong dung sai 2 s", "Auto-save when stable in tolerance for 2 s"))
        self.auto.setChecked(True)
        h.addWidget(self.b_before)
        h.addWidget(self.b_save)
        h.addWidget(self.auto)
        h.addStretch(1)
        self.v.addLayout(h)
        # relative mode (calibration tape as the reference): one track sets the level scale
        self.relbox = QWidget()
        hr = QHBoxLayout(self.relbox)
        hr.setContentsMargins(0, 0, 0, 0)
        self.rel_txt = hint("")
        self.rel_track = QComboBox()
        self.b_rel = QPushButton(L("Dùng làm chuẩn", "Use as reference"))
        self.b_rel.setObjectName("Primary")
        hr.addWidget(self.rel_txt, 1)
        hr.addWidget(self.rel_track)
        hr.addWidget(self.b_rel)
        self.v.addWidget(self.relbox)
        self.relbox.setVisible(False)
        self.b_rel.clicked.connect(self._set_reference)
        self.b_before.clicked.connect(lambda: self._save(True))
        self.b_save.clicked.connect(lambda: self._save(False))
        self._ok_since = None
        self._last = None
        self._last_frame = None
        self._have_before = False

    def _hf_freqs(self) -> list[float]:
        """Tones this tape offers for HF EQ (≥ 8 kHz at the frequency-section level); 10 kHz without a program."""
        fo = self.state.follower
        fl = sorted({sec.freq for sec in fo.prog if sec.hf}) if fo is not None else []
        return fl or [10000.0]

    def _accept_freq(self, fr) -> float | None:
        """The tape tone this step accepts that matches the frame, or None."""
        if not fr.valid:
            return None
        fo = self.state.follower
        sp = fo.speed if fo is not None and fo.speed_known else 1.0
        cands = self._hf_freqs() if self.key == "rep_hf" else [self.tgt.freq]
        for f in cands:
            if abs(fr.freq / (f * sp) - 1) <= (0.03 if sp != 1.0 else 0.05):
                return f
        return None

    def enter(self):
        self.tgt = W.target_for(self.key, self.s)
        self.meters.tol = self.tgt.tol
        txt = self._texts.get(self.key, "")
        fo = self.state.follower
        if self.key == "rep_hf" and fo is not None:
            hf = [sec for sec in fo.prog if sec.hf]
            az = [sec for sec in hf if sec.role in TP.AZ_ROLES]
            txt = L("Vặn <b>Repro HF EQ</b> (treble) từng track về giữa trên tone HF của băng: ",
                    "Adjust <b>Repro HF EQ</b> (treble) on each track to the centre on the tape's HF tones: ") + \
                ", ".join(f"<b>{sec.label()}</b> ({sec.dur:g} s)" for sec in (az or hf)[:4])
            tip = TP.advice(fo.prog)
            if tip:
                txt += "<br>" + tip
        self.instr.setText(txt)
        self._ok_since = None
        self._have_before = self.key in self.state.session.records
        self._rel_view()
        if self.record_step:
            self.demo_record(True)
            self.state.play_tone(self.tgt.freq, W.gen_level_db(self.key, self.s), owner="wizard")
        else:
            if self.key == "rep_level":
                self.demo_hold_freq(1000.0, ("ref",), HOLD_REF)
            else:
                sim = self.state.sim
                prog = self.state.tape_program()
                if sim is not None and sim.program and TP.advice(prog):
                    # 10 kHz is too short on this tape: the demo plays the tone the step tells you to use
                    best = TP.nearest_hf(prog)
                    sec = next((prog[i] for i in best if prog[i].role in TP.AZ_ROLES), None)
                    if sec is not None:
                        self.demo_hold_freq(sec.freq, (sec.role,), hold_index_for(10000.0))
                        return
                self.demo_hold_freq(10000.0, ("az_10k", "resp"), hold_index_for(10000.0))

    def leave(self):
        if self.record_step:
            self.state.stop_gen("wizard")

    # ---- relative mode
    def _rel_view(self):
        c = self.state.cal
        show = self.key == "rep_level" and c.relative
        self.relbox.setVisible(show)
        if not show:
            return
        names = self.s.track_names()
        cur = self.rel_track.currentIndex()
        self.rel_track.blockSignals(True)
        self.rel_track.clear()
        for n in names:
            self.rel_track.addItem(n)
        self.rel_track.setCurrentIndex(cur if 0 <= cur < len(names) else min(self.s.ref_track, len(names) - 1))
        self.rel_track.blockSignals(False)
        vu = self.s.target_vu()
        if c.rel_ready:
            self.rel_txt.setText(L(f"Chuẩn theo băng đã đặt ({c.rel_note}). Đặt lại nếu đã chỉnh track chuẩn.",
                                   f"tape reference set ({c.rel_note}). Set it again if you re-adjusted the reference track."))
            self.b_rel.setText(L("Đặt lại chuẩn", "Set reference again"))
        else:
            self.rel_txt.setText(L(
                f"<b>Chế độ tương đối:</b> chỉnh Repro level của track chuẩn tới khi đồng hồ console (hoặc đồng hồ bạn tin) đọc "
                f"<b>{sgn(vu, 1)} VU</b> — hoặc giữ nguyên nếu đã đúng — rồi bấm <i>Dùng làm chuẩn</i>.",
                f"<b>Relative mode:</b> adjust Repro level on the reference track until your console meter (or a meter you "
                f"trust) reads <b>{sgn(vu, 1)} VU</b> — or keep it if it is already right — then press <i>Use as reference</i>."))
            self.b_rel.setText(L("Dùng làm chuẩn", "Use as reference"))

    def _set_reference(self):
        fr = self._last_frame
        if fr is None or not fr.valid or abs(fr.freq / self.tgt.freq - 1) > 0.05:
            self.state.log.emit(L("Cần tone 1 kHz của băng hiệu chuẩn để đặt chuẩn.", "The calibration tape's 1 kHz tone is needed to set the reference."))
            return
        i = max(0, self.rel_track.currentIndex())
        if i >= len(fr.ch):
            return
        c = self.state.cal
        c.rel_offset = float(self.tgt.dbu - fr.ch[i].level_dbfs)
        tape = self.s.cal_tape
        c.rel_note = f"{self.s.track_names()[i]} · {tape.maker} {tape.flux} nWb/m · {time.strftime('%Y-%m-%d %H:%M')}"
        self.state.save_cal()
        self.state.log.emit(L(f"Chuẩn theo băng: track {self.s.track_names()[i]} → 0 dBFS = {nz(c.rel_offset, 2):+.2f} dBu",
                              f"tape reference: track {self.s.track_names()[i]} → 0 dBFS = {nz(c.rel_offset, 2):+.2f} dBu"))
        self._rel_view()

    def on_frame(self, fr):
        s = self.s
        tgt = self.tgt
        names = s.track_names()
        self._last_frame = fr
        c = self.state.cal
        warn = ""
        if self.state.clipping:
            warn = f"<span style='color:{theme.DANGER}'>" + L("⚠ NGÕ VÀO CLIP — gắn pad. ", "⚠ INPUT CLIPPING — fit a pad. ") + "</span>"
        if c.relative and not c.rel_ready:
            if self.key != "rep_level":
                self.info.setText(warn + f"<span style='color:{theme.WARN}'>" + L(
                    "Chế độ tương đối: hãy đặt chuẩn theo băng ở bước Repro level trước.",
                    "Relative mode: set the tape reference in the Repro level step first.") + "</span>")
                self.meters.set_data(names, [None] * len(names))
                return
            # before the reference: show every track against the chosen reference track
            if fr.valid and abs(fr.freq / tgt.freq - 1) <= 0.05 and fr.ch:
                i = min(max(0, self.rel_track.currentIndex()), len(fr.ch) - 1)
                d = [ch.level_dbfs - fr.ch[i].level_dbfs for ch in fr.ch[:s.tracks]]
                self.meters.set_data(names[:len(d)], d, [f"{sgn(v, 2)} dB re {names[i]}" for v in d], tgt.tol)
                self.info.setText(warn + f"<b>{fr.freq:,.0f} Hz</b> · " + L("so với track chuẩn — đặt chuẩn để có số tuyệt đối",
                                                                           "against the reference track — set the reference for levels"))
            else:
                self.meters.set_data(names, [None] * len(names))
                self.info.setText(warn + L("Phát tone 1 kHz (reference fluxivity) của băng hiệu chuẩn.",
                                           "Play the calibration tape's 1 kHz reference-fluxivity tone."))
            return
        acc = self._accept_freq(fr) if not self.record_step else (tgt.freq if fr.valid and
                                                                 abs(fr.freq / tgt.freq - 1) <= 0.05 else None)
        fo = self.state.follower
        if acc is not None and self.key == "rep_level" and fo is not None and fo.active and fo.current() is not None:
            cs = fo.current()
            if cs.role not in ("ref", "ref_end") and abs(cs.level_db) > 0.5:
                self.info.setText(f"<span style='color:{theme.WARN}'>" + L(
                    f"Đây là 1 kHz của phần đáp tuyến ({nz(cs.level_db, 0):+.0f} dB) — dùng tone reference ở đầu / cuối băng.",
                    f"This is the frequency-section 1 kHz ({nz(cs.level_db, 0):+.0f} dB) — use the reference tone at the start / "
                    "end of the tape.") + "</span>")
                self.meters.set_data(names, [None] * len(names))
                self._ok_since = None
                return
        if acc is None:
            want = " / ".join(f"{f / 1000:g} kHz" if f >= 1000 else f"{f:g} Hz" for f in
                              (self._hf_freqs() if self.key == "rep_hf" else [tgt.freq]))
            got = f"{fr.freq:,.0f} Hz" if fr.valid else L("không có tone", "no tone")
            self.info.setText(f"<span style='color:{theme.WARN}'>" + L(f"Cần tone {want} — đang nhận: {got}",
                                                                        f"Waiting for {want} — receiving: {got}") + "</span>"
                              + self._target_text())
            self.meters.set_data(names, [None] * len(names))
            self._ok_since = None
            return
        ev = W.evaluate_level(fr, s, self.state.cal, tgt.dbu, tgt.tol)
        self._last = ev
        vals = [f"{nz(e.dbu, 2):+.2f} dBu · {sgn(e.dbu - s.ol_dbu, 2)} VU" for e in ev]
        self.meters.set_data(names[:len(ev)], [e.delta for e in ev], vals, tgt.tol)
        self.info.setText(warn + f"<b>{fr.freq:,.0f} Hz</b> · " + self._target_text())
        if not self._have_before:
            self._save(True, quiet=True)
        allok = all(e.ok for e in ev) and self.state.tracker.stable()
        now = time.monotonic()
        if allok:
            self._ok_since = self._ok_since or now
            if self.auto.isChecked() and now - self._ok_since > 2.0 and not self._saved_ok():
                self._save(False)
        else:
            self._ok_since = None

    def _target_text(self):
        s = self.s
        t = self.tgt
        extra = f" · {t.note}" if t.note else ""
        return (f"{L('Mục tiêu', 'Target')}: <b>{fmt(t.dbu, 2)} dBu</b> ({sgn(t.dbu - s.ol_dbu, 2)} VU){extra} · "
                f"{L('dung sai', 'tolerance')} ±{t.tol:g} dB")

    def _saved_ok(self):
        r = self.state.session.records.get(self.key)
        return r is not None and r.ok and r.after and self._last is not None and \
            all(abs((a or 0) - e.delta) < 0.05 for a, e in zip(r.after, self._last))

    def _save(self, before: bool, quiet: bool = False):
        ev = self._last
        if not ev:
            return
        ok = all(e.ok for e in ev)
        self.state.session.record(self.key, W.step_title(self.key), "dB", [e.delta for e in ev], ok,
                                  f"{fmt(self.tgt.dbu, 2)} dBu", as_before=before)
        self._have_before = True
        if not before:
            self.state.log.emit(f"{W.step_title(self.key)}: " + ", ".join(sgn(e.delta) for e in ev) + " dB" +
                                (" ✓" if ok else ""))
            self.page.update_list()


# =============================================================================== azimuth
class AzimuthPanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.record_step = key == "rec_az"
        self.instr.setText(
            L("Phát <b>phần azimuth (10 kHz / 16 kHz)</b> của băng hiệu chuẩn. Vặn vít <b>azimuth đầu Repro</b> cho tới khi phase giữa "
              "track ngoài cùng ≈ 0° (XY thành đường chéo mảnh). Thô ở 1 kHz trước nếu lệch nhiều (tránh lệch cả chu kỳ).",
              "Play the <b>azimuth section (10 kHz / 16 kHz)</b> of the calibration tape. Turn the <b>Repro head azimuth</b> screw "
              "until the outer-track phase ≈ 0° (XY becomes a thin diagonal). Go coarse at 1 kHz first if far off "
              "(avoids locking a whole cycle out).") if not self.record_step else
            L("Băng trắng, Record + nghe Repro. App phát 10 kHz. Vặn vít <b>azimuth đầu Record</b> cho phase ≈ 0°. "
              "Đầu Repro đã chỉnh trước đó — không đụng vào.",
              "Blank tape, Record while monitoring Repro. The app sends 10 kHz. Turn the <b>Record head azimuth</b> screw "
              "for ≈ 0° phase. The Repro head is already aligned — leave it alone."))
        top = QHBoxLayout()
        self.info = big_label()
        top.addWidget(self.info, 1)
        if self.record_step:
            self.freq = combo([("10 kHz", 10000.0), ("16 kHz", 16000.0), (L("1 kHz (thô)", "1 kHz (coarse)"), 1000.0)], 10000.0)
            top.addWidget(QLabel(L("Tần số", "Frequency")))
            top.addWidget(self.freq)
            self.freq.currentIndexChanged.connect(self.enter)
        self.v.addLayout(top)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.meters = DeltaMeters("°", 90.0)
        self.meters.tol = S.TOL["azimuth_deg"]
        self.view = PhasePane(self.state.settings)
        split.addWidget(self.meters)
        split.addWidget(self.view)
        split.setSizes([500, 420])
        self.v.addWidget(split, 1)
        h = QHBoxLayout()
        self.b_save = QPushButton(L("Lưu kết quả", "Save result"))
        self.b_save.setObjectName("Primary")
        self.b_clear = QPushButton(L("Xoá phase response", "Clear phase response"))
        h.addWidget(self.b_save)
        h.addWidget(self.b_clear)
        h.addStretch(1)
        self.v.addLayout(h)
        self.b_save.clicked.connect(lambda: self._save(False))
        self.b_clear.clicked.connect(self._clear)
        self.col = A.ResponseCollector(24)
        self._last = None
        self._lf_dt = None

    def _clear(self):
        self.col.clear()
        self.view.plot.clear()

    def enter(self):
        self.view.set_tracks(self.s.track_names())
        if self.record_step:
            self.demo_record(True)
            self.state.play_tone(self.freq.currentData(), S.hf_test_level_db(self.s.ips), owner="wizard")
        else:
            self.demo_hold_freq(16000.0, ("az_fine",), HOLD_AZ10)

    def leave(self):
        if self.record_step:
            self.state.stop_gen("wizard")

    def on_frame(self, fr):
        s = self.s
        names = s.track_names()
        if len(names) < 2:
            self.info.setText(L("Máy mono: azimuth chỉnh theo mức đỉnh của 10 kHz (đọc ở bước Repro HF).",
                                "Mono machine: set azimuth for maximum 10 kHz level (see Repro HF)."))
            return
        if not fr.valid:
            self.info.setText(L("Chưa có tone.", "No tone."))
            self.meters.set_data(names, [None] * len(names))
            return
        if fr.freq < 2500:
            az = W.azimuth_summary(fr, s)
            self._lf_dt = az.get("dt_us", 0.0) * 1e-6
        ev = W.evaluate_phase(fr, s, self.state.cal, S.TOL["azimuth_deg"])
        self._last = (fr, ev)
        vals = [f"{nz(e.extra['dt_us'], 2):+.2f} µs" + (f" · {nz(e.extra['arcmin'], 1):+.1f}′" if e.extra.get('arcmin') is not None
                                                  and i > 0 else "") for i, e in enumerate(ev)]
        self.meters.set_data(names[:len(ev)], [e.delta if i != s.ref_track else None for i, e in enumerate(ev)], vals)
        az = W.azimuth_summary(fr, s)
        if fr.freq > 5000 and self.state.tracker.stable():
            self.capture_before([e.delta for e in ev], "°", f"0° @ {fr.freq:,.0f} Hz")
        slip = ""
        if self._lf_dt is not None and fr.freq > 5000 and A.cycle_slip_warning(self._lf_dt, fr.freq):
            slip = (f"<br><span style='color:{theme.DANGER}'>" +
                    L("Ở 1 kHz lệch quá nửa chu kỳ của tần số này — phase HF có thể sai cả chu kỳ. Chỉnh thô ở 1 kHz trước.",
                      "At 1 kHz the offset exceeds half a period here — the HF phase may be a whole cycle off. Coarse-align "
                      "at 1 kHz first.") + "</span>")
        am = az.get("arcmin")
        self.info.setText(f"<b>{fr.freq:,.0f} Hz</b> · {names[s.ref_track]} ↔ {names[-1]}: "
                          f"<b>{sgn(az['phase'], 1)}°</b> · {sgn(az['dt_us'], 2)} µs"
                          + (f" · ≈ {sgn(am, 1)}′" if am is not None else "")
                          + f" · {L('tổng L+R mất', 'L+R sum loss')} {az['sum_loss_db']:.1f} dB" + slip)
        # XY of reference vs selected track, phase response from the tones seen so far
        k = min(self.view.other_track(), len(fr.ch) - 1)
        self.view.set_xy_tone(fr, s.ref_track, k, f"{names[s.ref_track]} ↔ {names[k]} · {fr.freq:,.0f} Hz")
        self.col.add(fr, 25)
        pts = self.col.points()
        if pts:
            f = np.array([p.freq for p in pts])
            for i in range(min(len(names), len(pts[0].phase_deg))):
                self.view.plot.set_trace(f"t{i}", f, np.array([p.phase_deg[i] for p in pts]), track_color(i), 1.6,
                                         name=names[i], dots=True)

    def _save(self, before: bool):
        if not self._last:
            return
        fr, ev = self._last
        ok = all(e.ok for e in ev)
        az = W.azimuth_summary(fr, self.s)
        self.state.session.record(self.key, W.step_title(self.key), "°", [e.delta for e in ev], ok,
                                  f"0° @ {fr.freq:,.0f} Hz", f"{az.get('dt_us', 0):+.2f} µs", as_before=before)
        self.page.update_list()


# =============================================================================== response (repro: calibration-tape tones; record: noise / stepped)
class ResponsePanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.record_step = key == "rec_resp"
        if not self.record_step:
            self.instr.setText(L(
                "Phát <b>phần đáp tuyến</b> của băng hiệu chuẩn từ đầu tới cuối. App tự nhận từng tone (hoặc slow sweep) và vẽ đáp "
                "tuyến + phase. Tần số < 200 Hz trên băng ¼\" không bù fringing đọc cao hơn thật — chỉ tham khảo, LF chỉnh ở "
                "bước Record response.",
                "Play the <b>frequency section</b> of the calibration tape from start to end. The app picks up every tone (or a slow "
                "sweep) and draws the response + phase. Below 200 Hz an uncompensated ¼\" tape reads high (fringing) — "
                "reference only; set LF in the Record response step."))
        else:
            self.instr.setText(L(
                "Băng trắng, Record + nghe Repro. <b>Pink noise (live)</b>: thấy ngay đáp tuyến + phase khi vặn Record HF / "
                "LF EQ. <b>Stepped sine</b>: chính xác hơn, từng tần số. Chỉnh LF (bass) theo đường cong ở đây.",
                "Blank tape, Record while monitoring Repro. <b>Pink noise (live)</b>: see response + phase instantly while "
                "turning Record HF / LF EQ. <b>Stepped sine</b>: slower, more exact. Set LF (bass) here."))
        h = QHBoxLayout()
        if self.record_step:
            self.mode = combo([(L("Pink noise (live)", "Pink noise (live)"), "noise"), ("Stepped sine", "steps")])
            h.addWidget(QLabel(L("Chế độ", "Mode")))
            h.addWidget(self.mode)
            self.b_run = QPushButton(L("▶ Chạy", "▶ Run"))
            self.b_run.setCheckable(True)
            self.b_run.setObjectName("Primary")
            h.addWidget(self.b_run)
            self.b_run.toggled.connect(self._run)
        self.norm = QCheckBox(L("Chuẩn hoá theo 1 kHz", "Normalise to 1 kHz"))
        self.norm.setChecked(True)
        h.addWidget(self.norm)
        h.addStretch(1)
        self.b_before = QPushButton(L("Giữ làm 'trước'", "Keep as 'before'"))
        self.b_clear = QPushButton(L("Xoá", "Clear"))
        self.b_save = QPushButton(L("Lưu kết quả", "Save result"))
        self.b_save.setObjectName("Primary")
        for b in (self.b_before, self.b_clear, self.b_save):
            h.addWidget(b)
        self.v.addLayout(h)
        self.view = MeasureView(settings=self.state.settings, resp_range=(-6, 6))
        self.view.set_tolerance(S.TOL["response"])
        self.v.addWidget(self.view, 1)
        self.summary = LiveText("", lines=1, muted=True, px=12)
        self.v.addWidget(self.summary)
        self.col = A.ResponseCollector(48)
        self.b_before.clicked.connect(self.view.store_ref)
        self.b_clear.clicked.connect(self._clear)
        self.b_save.clicked.connect(self._save)
        self._noise = None
        self._steps: list[float] = []
        self._step_i = 0
        self._step_t0 = 0.0
        self._tf = None
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._tick)
        self._ema: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def _clear(self):
        self.col.clear()
        fo = self._fo()
        if fo is not None:
            for sec, r in zip(fo.prog, fo.results):
                if sec.role == "resp":
                    r.clear()
        self.view.clear(keep_ref=True)
        self._tf = None
        self._ema = {}

    def _fo(self):
        """The tape follower when this is the repro step and the tape has a frequency-response section."""
        fo = self.state.follower
        if self.record_step or fo is None or not any(sec.role == "resp" for sec in fo.prog):
            return None
        return fo

    def _lf_note(self) -> str:
        s = self.s
        if self.record_step:
            if not s.has("rec_lf"):
                return L(" Máy này không có chỉnh LF (bass) khi ghi: phần LF chỉ để kiểm tra.",
                         " This machine has no record LF (bass) EQ: the LF part is a check only.")
            return ""
        if not s.has("rep_lf"):
            return L(" <b>Máy này không có chỉnh bass khi phát (repro LF EQ)</b>: phần LF chỉ để kiểm tra, không chỉnh — "
                     "đánh giá đạt/không tính từ 200 Hz.",
                     " <b>This machine has no playback bass EQ (repro LF)</b>: the LF part is checked, not adjusted — "
                     "pass / fail counts from 200 Hz up.")
        return ""

    def enter(self):
        self.view.set_tracks(self.s.track_names())
        eng = self.state.engine
        self.view.set_band(eng.fs if eng else None)
        base = self._base_instr if hasattr(self, "_base_instr") else self.instr.text()
        self._base_instr = base
        extra = self._lf_note()
        fo = self._fo()
        if fo is not None:
            tones = ", ".join(sec.label() for sec in fo.prog if sec.role == "resp")
            extra += L(f" App đo từng tone đúng theo thứ tự trên băng ({tones}).",
                       f" The app measures each tone in the tape's own order ({tones}).")
        self.instr.setText(base + extra)
        if self.record_step:
            self.demo_record(True)
        else:
            self.demo_hold(None)
            sim = self.state.sim
            if sim is not None and self.page.follow_demo:
                if sim.program:
                    first = next((i for i, p in enumerate(sim.program) if p.role == "resp"), 0)
                    sim.t = sim.section_start(first)                       # start of the frequency section
                else:
                    sim.t = sum(p[2] + 0.4 for p in sim._mrl_plan()[:3])

    def leave(self):
        if self.record_step and self.b_run.isChecked():
            self.b_run.setChecked(False)

    # ---------------------------------------------------------------- record modes
    def _run(self, on):
        if not on:
            self.timer.stop()
            self.state.stop_gen("wizard")
            self.b_run.setText(L("▶ Chạy", "▶ Run"))
            self.view.set_message("")
            return
        self.b_run.setText(L("■ Dừng", "■ Stop"))
        self._ema = {}
        self._run_t0 = time.monotonic()
        self.demo_record(True)
        if self.mode.currentData() == "noise":
            self._noise = self.state.play_noise(-20.0, owner="wizard")
            self.view.set_info(L("Pink noise −20 dB re OL · cập nhật ~10 lần/s", "Pink noise −20 dB re OL · ~10 updates/s"))
        else:
            eng = self.state.engine
            self._steps = S.response_freqs(self.s.ips, fs=eng.fs if eng else None)
            self._step_i = 0
            self._step_t0 = time.monotonic()
            self.state.play_tone(self._steps[0], S.hf_test_level_db(self.s.ips), owner="wizard")
            self.state.tracker.reset()
        self.timer.start()

    def _tick(self):
        if self.mode.currentData() == "noise":
            self._tick_noise()
        else:
            self._tick_steps()

    def _tick_noise(self):
        src = self._noise
        eng = self.state.engine
        if src is None or eng is None:
            return
        P = src.period
        x = self.state.track_data(P * 2)
        if x is None:
            return
        self.view.set_band(eng.fs)
        tr = A.transfer_periodic(x, src.buf, eng.fs, min(self.s.ref_track, x.shape[1] - 1), 2, latest=True,
                                 f2=S.band_top(eng.fs))
        self._tf = tr
        names = self.s.track_names()
        coh = float(np.mean(tr.coh[(tr.freqs > 100) & (tr.freqs < 10000)]))
        if coh < 0.4 and time.monotonic() - getattr(self, "_run_t0", 0.0) > 1.5:
            # what comes back is not the noise the app sends: no curve (it would be meaningless)
            self.view.clear(keep_ref=True)
            self._ema.clear()
            self.view.set_message(L("Không nhận lại được noise app phát (coherence thấp). Máy đang Record băng trắng và "
                                    "nghe đầu Repro chưa? Dây ra/vào đúng kênh chưa?",
                                    "The noise the app sends is not coming back (low coherence). Is the machine "
                                    "recording blank tape and monitoring repro? Are the outputs / inputs wired to the "
                                    "right channels?"))
            self.view.set_info(f"coherence {coh:.2f}")
            return
        self.view.set_message("")
        # 35 kHz at 88.2 / 96 kHz (head / gap behaviour past the audio band), else the speed's own top
        top = S.band_top(eng.fs) if S.extended(eng.fs) else S.response_freqs(self.s.ips)[-1]
        a = 0.65                     # light smoothing between updates: steady, but a pot turn shows within ≈ ½ s
        for i in range(x.shape[1]):
            mag = A.db(tr.H[:, i])
            if self.norm.isChecked():
                k = int(np.argmin(np.abs(tr.freqs - 1000)))
                mag = mag - np.median(mag[max(1, k - 3):k + 4])
            g, m = A.smooth_log(tr.freqs, mag, 12, 300, 20, top, weights=tr.coh[:, i])
            _, ph = A.smooth_log(tr.freqs, tr.inter_phase[:, i], 12, 300, 20, top, weights=tr.coh[:, i], circular=True)
            corr = self.state.loop_correction(i, g)       # the interface's own out→in response (DMM self-check)
            if corr is not None:
                m = m - corr
            prev = self._ema.get(i)
            if prev is not None and len(prev[0]) == len(m):
                m = np.where(np.isfinite(prev[0]), a * m + (1 - a) * prev[0], m)
                z = a * np.exp(1j * np.radians(ph)) + (1 - a) * np.exp(1j * np.radians(prev[1]))
                ph = np.where(np.isfinite(prev[1]), np.degrees(np.angle(z)), ph)
            self._ema[i] = (m, ph)
            self.view.set_track(i, names[i], g, m, ph)
        dts = ", ".join(f"{names[i]} {nz(tr.inter_dt_s[i] * 1e6, 2):+.2f} µs" for i in range(1, x.shape[1]))
        # periodic noise gives the delay only modulo one period (0.34 s): show it in [0, period) and say so
        per_ms = src.period / eng.fs * 1000
        d_ms = (tr.delay_s[0] * 1000) % per_ms
        self.view.set_info(f"coherence {coh:.2f} · {L('trễ record→repro', 'record→repro delay')} "
                           f"{d_ms:.0f} ms " + L(f"(chu kỳ {per_ms:.0f} ms)", f"(modulo {per_ms:.0f} ms)") +
                           (f" · {dts}" if dts else ""))
        if x.shape[1] > 1:
            k = min(self.view.other_track(), x.shape[1] - 1)
            self.view.set_xy(x[-480:, self.s.ref_track], x[-480:, k], f"{names[self.s.ref_track]} ↔ {names[k]} (noise)")
        self._summary_from_curves()

    def _tick_steps(self):
        if self._step_i >= len(self._steps):
            self.b_run.setChecked(False)
            return
        f = self._steps[self._step_i]
        el = time.monotonic() - self._step_t0
        tr = self.state.tracker
        if el > 0.9 and tr.stable():
            av = tr.averaged()
            if av is not None and abs(av.freq / f - 1) < 0.03:
                self.col.add_point(f, [c.level_dbfs for c in av.ch], [c.phase_deg for c in av.ch])
                self._next_step()
                self._draw_points()
                return
        if el > 3.0:
            self._next_step()

    def _next_step(self):
        self._step_i += 1
        if self._step_i < len(self._steps):
            self._step_t0 = time.monotonic()
            self.state.tracker.reset()
            self.state.play_tone(self._steps[self._step_i], S.hf_test_level_db(self.s.ips), owner="wizard")
            self.view.set_info(f"{self._steps[self._step_i]:g} Hz ({self._step_i + 1}/{len(self._steps)})")

    # ---------------------------------------------------------------- tones (repro, stepped)
    def on_frame(self, fr):
        if self.record_step:
            return
        fo = self._fo()
        if fo is not None:
            self._draw_follow(fo)
            if fr.valid and len(fr.ch) > 1:
                names = self.s.track_names()
                k = min(self.view.other_track(), len(fr.ch) - 1)
                self.view.set_xy_tone(fr, self.s.ref_track, k, f"{names[self.s.ref_track]} ↔ {names[k]} · {fr.freq:,.0f} Hz")
            n_ok = len(fo.response())
            n_all = sum(1 for sec in fo.prog if sec.role == "resp")
            cur = fo.current()
            self.view.set_info((f"{cur.label()} · " if cur is not None and fo.active else "") +
                               f"{n_ok}/{n_all} " + L("tone đã đo", "tones measured"))
            return
        if fr.valid:
            # only frames that agree with the frames before them: the start of a tone (level still settling)
            # would otherwise add a wrong extra point
            pv = getattr(self, "_prev_fr", None)
            if (pv is not None and pv.valid and len(pv.ch) == len(fr.ch) and abs(fr.freq / pv.freq - 1) < 0.01
                    and max(abs(a.level_dbfs - b.level_dbfs) for a, b in zip(fr.ch, pv.ch)) < 2.0):
                self.col.add(fr, 25)
            self._draw_points()
            names = self.s.track_names()
            if len(fr.ch) > 1:
                k = min(self.view.other_track(), len(fr.ch) - 1)
                self.view.set_xy_tone(fr, self.s.ref_track, k, f"{names[self.s.ref_track]} ↔ {names[k]} · {fr.freq:,.0f} Hz")
            self.view.set_info(f"{fr.freq:,.0f} Hz · {len(self.col.points())} " + L("điểm", "points"))
        self._prev_fr = fr if fr.valid else None

    def _draw_points(self):
        pts = self.col.points()
        if not pts:
            return
        names = self.s.track_names()
        f = np.array([p.freq for p in pts])
        nch = len(pts[0].level_dbfs)
        for i in range(min(nch, len(names))):
            lv = np.array([p.level_dbfs[i] for p in pts])
            ref = self._ref_level(i)
            self.view.set_track(i, names[i], f, lv - ref, np.array([p.phase_deg[i] for p in pts]), points=True)
        self._summary_from_curves()

    def _draw_follow(self, fo):
        pts = fo.response()
        if not pts:
            return
        names = self.s.track_names()
        nch = len(pts[0][1])
        one_k = next((p for p in pts if p[0] == 1000.0), None)
        # every response tone of the tape in frequency order; a tone not measured yet breaks the line (no
        # straight line drawn across tones that have not been read)
        got = {p[0]: p for p in pts}
        freqs = sorted({sec.freq for sec in fo.prog if sec.role == "resp"} | set(got))
        f = np.array(freqs, float)
        nan = [float("nan")] * nch
        for i in range(min(nch, len(names))):
            lv = np.array([got[x][1][i] if x in got else nan[i] for x in freqs])
            ph = np.array([got[x][2][i] if x in got else nan[i] for x in freqs])
            ref = one_k[1][i] if (self.norm.isChecked() and one_k is not None) else self._ref_level(i, absolute=True)
            self.view.set_track(i, names[i], f, lv - ref, ph, points=True)
        self._summary_from_curves()
        miss = fo.missing()
        if miss:
            self.summary.setText(self.summary.text() + " · " + L("chưa đo", "missing") + ": " +
                                 ", ".join(sec.label() for sec in miss) +
                                 L(" — phát lại các phần đó", " — play those sections again"))

    def _ref_level(self, i, absolute: bool = False):
        lv1k = None if absolute else self.col.level_at(1000.0, i, 1 / 24)
        if self.norm.isChecked() and lv1k is not None:
            return lv1k
        # absolute: re the expected frequency-section level (repro) or −10 dB re OL (record)
        s = self.s
        ch = s.in_map[i] if i < len(s.in_map) else i
        exp_dbu = s.freq_section_target_dbu() if not self.record_step else s.ol_dbu + S.hf_test_level_db(s.ips)
        return exp_dbu - self.state.cal.in_cal(ch)

    def _summary_from_curves(self):
        names = self.s.track_names()
        top = S.response_freqs(self.s.ips)[-1]
        parts = []
        dev = []
        for i in range(len(names)):
            t = self.view.resp.traces.get(f"t{i}")
            if t is None:
                continue
            lo_f = 200 if (not self.record_step or not self.s.has("rec_lf")) else 40
            sel = (t.x >= lo_f) & (t.x <= top * 0.8) & np.isfinite(t.y)
            if np.any(sel):
                d = float(np.max(np.abs(t.y[sel])))
                dev.append(d)
                parts.append(f"{names[i]}: ±{d:.1f} dB")
        if parts:
            lo = 200 if (not self.record_step or not self.s.has("rec_lf")) else 40
            self.summary.setText(L(f"Lệch lớn nhất {lo:g} Hz – {top * 0.8 / 1000:g} kHz: ", f"Max deviation "
                                   f"{lo:g} Hz – {top * 0.8 / 1000:g} kHz: ") + " · ".join(parts))
        self._dev = dev

    def leave_by_tape(self):
        """Follow the tape is moving on to another step: keep a complete tape response (it is not lost if the user
        forgot to press Save)."""
        fo = self._fo() if not self.record_step else None
        if fo is None:
            return
        n_resp = sum(1 for sec in fo.prog if sec.role == "resp")
        if n_resp and len(fo.response()) >= n_resp - 1:
            self._save()
            self.state.log.emit(L(f"{W.step_title(self.key)}: đã tự lưu ({len(fo.response())}/{n_resp} tone)",
                                  f"{W.step_title(self.key)}: saved automatically ({len(fo.response())}/{n_resp} tones)"))

    def _save(self):
        names = self.s.track_names()
        curves = {"freqs": [], "tracks": [], "names": names}
        for i in range(len(names)):
            t = self.view.resp.traces.get(f"t{i}")
            if t is None:
                continue
            if not curves["freqs"]:
                curves["freqs"] = [float(v) for v in t.x]
            curves["tracks"].append([float(v) if np.isfinite(v) else None for v in np.interp(curves["freqs"], t.x, t.y)])
        if not curves["tracks"]:
            return
        self.state.session.curves[self.key] = curves
        dev = getattr(self, "_dev", [])
        tol = S.TOL["response"]
        ok = bool(dev) and all(d <= tol * (2 if not self.record_step else 1.5) for d in dev)
        self.state.session.record(self.key, W.step_title(self.key), "dB", dev, ok, f"±{tol:g} dB",
                                  L("lệch lớn nhất", "max deviation"))
        self.page.update_list()


# =============================================================================== speed & flutter
class FlutterPanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.instr.setText(L(
            "Phát <b>băng flutter & speed (3150 Hz)</b> (băng hiệu chuẩn). Bấm Đo (≥ 5 s). Sai tốc độ chỉnh bằng speed trim / servo "
            "theo manual; flutter cao → kiểm tra con lăn, capstan, lực căng băng.",
            "Play the <b>flutter & speed tape (3150 Hz)</b>. Press Measure (≥ 5 s). Correct speed with the speed trim / "
            "servo per the manual; high flutter → check the pinch roller, capstan, tape tension."))
        self.order = QLabel()                       # where to buy the right flutter & speed tape
        self.order.setTextFormat(Qt.TextFormat.RichText)
        self.order.setOpenExternalLinks(True)
        self.order.setWordWrap(True)
        self.v.addWidget(self.order)
        h = QHBoxLayout()
        self.nominal = combo([("3150 Hz (IEC / DIN)", 3150.0), ("3000 Hz (NAB)", 3000.0)])
        self.secs = combo([("5 s", 5.0), ("10 s", 10.0), ("20 s", 20.0)], 10.0)
        self.b_meas = QPushButton(L("▶ Đo", "▶ Measure"))
        self.b_meas.setObjectName("Primary")
        self.prog = QProgressBar()
        self.prog.setMaximumWidth(200)
        h.addWidget(QLabel(L("Tone", "Tone")))
        h.addWidget(self.nominal)
        h.addWidget(self.secs)
        h.addWidget(self.b_meas)
        h.addWidget(self.prog)
        h.addStretch(1)
        self.v.addLayout(h)
        self.live = big_label()
        self.v.addWidget(self.live)
        self.res = big_label()
        self.v.addWidget(self.res)
        split = QSplitter(Qt.Orientation.Vertical)
        self.spec = PlotView(True, (0.2, 200), (0, 0.1), " %")
        self.dev = PlotView(False, (0, 10), (-0.15, 0.15), " %", x_unit="s")
        split.addWidget(self.spec)
        split.addWidget(self.dev)
        self.v.addWidget(split, 1)
        self.cap = Capture(self.state, self)
        self.cap.progress.connect(lambda t: self.prog.setValue(int(100 * t / self.secs.currentData())))
        self.cap.finished.connect(self._done)
        self.b_meas.clicked.connect(self._measure)

    def _order_text(self):
        s = self.s
        part, url = tapes.mrl_flutter(s.fmt, s.ips)
        what = f"MRL {S.width_label(s.fmt)} {s.ips:g} ips" + (f" · <b>{part}</b>" if part else "")
        link = f"color:{theme.ACCENT_TEXT}"
        self.order.setText(f"<span style='color:{theme.MUTED}'>" +
                           L("Chưa có băng flutter & speed? ", "No flutter & speed tape? ") + what + " · " +
                           f"<a style='{link}' href='{url}'>" + L("Đặt mua từ MRL", "Order from MRL") + "</a> · " +
                           f"<a style='{link}' href='{tapes.MRL_DEALERS}'>" + L("Tìm đại lý", "Find a dealer") +
                           "</a></span>")

    def enter(self):
        self._order_text()
        sim = self.state.sim
        if sim is not None and self.page.follow_demo:
            sim.tape, sim.recording, sim.playing, sim.hold = "flutter", False, True, None

    def leave(self):
        self.cap.stop(emit=False)
        sim = self.state.sim
        if sim is not None and self.page.follow_demo and sim.tape == "flutter":
            sim.tape = "mrl"

    def on_frame(self, fr):
        nom = self.nominal.currentData()
        if fr.valid and abs(fr.freq / nom - 1) < 0.05:
            self.live.setText(f"Live: <b>{fr.freq:,.1f} Hz</b> → {L('tốc độ', 'speed')} "
                              f"<b>{sgn((fr.freq / nom - 1) * 100, 2)} %</b>")
        else:
            self.live.setText(L(f"Chờ tone {nom:g} Hz…", f"Waiting for {nom:g} Hz…"))

    def _measure(self):
        self.prog.setValue(0)
        self.cap.start(self.secs.currentData(), 0.2)

    def _done(self, x):
        eng = self.state.engine
        if eng is None or len(x) < eng.fs:
            return
        r = A.flutter(x[:, min(self.s.ref_track, x.shape[1] - 1)], eng.fs, self.nominal.currentData())
        if r is None:
            self.res.setText(f"<span style='color:{theme.DANGER}'>" + L("Không thấy tone flutter.", "No flutter tone found.")
                             + "</span>")
            return
        okspeed = abs(r.speed_pct) <= S.TOL["speed_pct"]
        col = theme.CHANNEL if okspeed else theme.DANGER
        self.res.setText(
            f"{L('Sai tốc độ', 'Speed error')}: <b style='color:{col}'>{sgn(r.speed_pct, 3)} %</b> "
            f"({r.carrier:,.2f} Hz) · drift {r.drift_pct:.3f} %<br>"
            f"{L('Flutter có trọng số', 'Weighted flutter')} (IEC 60386, ≈ {L('đỉnh', 'peak')}): <b>{r.w_peak_pct:.3f} %</b> · "
            f"WRMS <b>{r.w_rms_pct:.3f} %</b> · {L('không trọng số', 'unweighted')} {r.unw_peak_pct:.3f} %")
        self.spec.set_y_range(0, max(0.02, float(np.max(r.spec_pct)) * 1.3), full=True)
        self.spec.set_trace("s", r.spec_f, r.spec_pct, theme.ACCENT, 1.4, name=L("phổ flutter (có trọng số)",
                                                                                  "flutter spectrum (weighted)"))
        k = int(np.argmax(r.spec_pct))
        self.spec.markers = [(float(r.spec_f[k]), theme.WARN, f"{r.spec_f[k]:.2f} Hz")]
        m = min(len(r.dev_t), int(10 * 2000))
        self.dev.set_x_range(0, float(r.dev_t[m - 1]) if m else 10, full=True)
        lim = max(0.02, float(np.max(np.abs(r.dev_pct[:m]))) * 1.2) if m else 0.1
        self.dev.set_y_range(-lim, lim, full=True)
        self.dev.set_trace("d", r.dev_t[:m], r.dev_pct[:m], theme.LIVE, 1.0, name=L("độ lệch có trọng số", "weighted deviation"))
        self.state.session.extras["flutter"] = {"speed_pct": r.speed_pct, "w_peak_pct": r.w_peak_pct, "w_rms_pct": r.w_rms_pct,
                                                "unw_peak_pct": r.unw_peak_pct, "drift_pct": r.drift_pct, "carrier": r.carrier}
        self.state.session.record("flutter", W.step_title("flutter"), "%", [r.speed_pct, r.w_peak_pct], okspeed,
                                  f"±{S.TOL['speed_pct']:g} %", L("tốc độ · flutter", "speed · flutter"),
                                  [L("Tốc độ", "Speed"), "Flutter"])
        self.page.update_list()


# =============================================================================== blank tape
class BlankPanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.instr.setText(L("Tháo băng hiệu chuẩn ra, cất lại (tails out). Lắp băng trắng cùng loại bạn sẽ dùng để thu.",
                             "Remove the calibration tape and store it (tails out). Load blank tape of the stock you will record on."))
        self.confirm = QCheckBox(L("Đã tháo băng hiệu chuẩn và lắp băng trắng", "calibration tape removed, blank tape loaded"))
        self.confirm.setStyleSheet(f"QCheckBox {{ color: {theme.WARN}; font-weight: 700; }}")
        self.v.addWidget(self.confirm)
        c, cv = card()
        self.stock = combo([(b.name, b.key) for b in tapes.BLANKS], self.s.blank_key)
        cv.addWidget(row(L("Loại băng", "Tape stock"), self.stock))
        self.ob = dbl_spin(self.s.overbias_15, 0.5, 8.0, " dB", 2, 0.25)
        cv.addWidget(row(L("Overbias @ 10 kHz, 15 ips", "Overbias @ 10 kHz, 15 ips"), self.ob))
        self.src = hint("")
        cv.addWidget(self.src)
        self.v.addWidget(c)
        self.v.addStretch(1)
        self.stock.currentIndexChanged.connect(self._stock)
        self.ob.valueChanged.connect(self._ob)
        self.confirm.toggled.connect(self._confirm)
        self._text()

    def _stock(self, *_):
        b = tapes.BLANK_BY_KEY[self.stock.currentData()]
        self.s.blank_key = b.key
        if b.key != "custom":
            self.ob.setValue(b.overbias_15)
        self.state.save_setup()
        self._text()

    def _ob(self, v):
        self.s.overbias_15 = v
        self.state.save_setup()
        self._text()

    def _confirm(self, on):
        if on:
            self.demo_record(True)
        self.page.update_list()

    def _text(self):
        b = tapes.BLANK_BY_KEY.get(self.s.blank_key, tapes.BLANKS[0])
        s = self.s
        self.src.setText(f"{L('Nguồn', 'Source')}: {b.source} · {L('ở', 'at')} {S.speed_label(s.ips)}: "
                         f"<b>{s.overbias:.2f} dB</b> overbias @ 10 kHz "
                         f"({L('30 ips: ½; 7½ ips: ×2', '30 ips: ½; 7½ ips: ×2')}) · "
                         f"{L('tone bias', 'bias tone')} {nz(S.bias_test_level_db(s.ips), 0):+.0f} dB re OL. "
                         f"<span style='color:{theme.WARN}'>⚠ " + L("Giá trị phụ thuộc khe đầu ghi — theo manual máy / hãng băng.",
                                                                    "Depends on the record-head gap — follow the machine / "
                                                                    "tape maker.") + "</span>")

    def done(self):
        return self.confirm.isChecked()


# =============================================================================== bias (3-head live)
class BiasPanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.instr.setText(L(
            "App phát 10 kHz. Vặn <b>Bias</b> từ thấp lên: mức 10 kHz tăng tới <b>đỉnh</b> rồi giảm. App nhớ đỉnh của từng "
            "track. Tiếp tục tăng bias cho tới khi mức <b>tụt đúng overbias</b> so với đỉnh (thanh về giữa). Nếu vặn quá, "
            "giảm bias xuống dưới đỉnh và làm lại (bấm 'Xoá đỉnh').",
            "The app sends 10 kHz. Turn <b>Bias</b> up from low: the 10 kHz level rises to a <b>peak</b>, then falls. The "
            "app remembers each track's peak. Keep increasing bias until the level has <b>dropped by the overbias</b> from "
            "the peak (bar centred). If you overshoot, go back below the peak and repeat ('Reset peak')."))
        self.info = big_label()
        self.v.addWidget(self.info)
        self.meters = DeltaMeters("dB", 4.0)
        self.meters.tol = S.TOL["bias"]
        self.v.addWidget(self.meters, 1)
        h = QHBoxLayout()
        self.b_reset = QPushButton(L("Xoá đỉnh", "Reset peak"))
        self.b_save = QPushButton(L("Lưu kết quả", "Save result"))
        self.b_save.setObjectName("Primary")
        h.addWidget(self.b_reset)
        h.addWidget(self.b_save)
        h.addStretch(1)
        self.v.addLayout(h)
        self.bt = W.BiasTracker(self.s.tracks)
        self.b_reset.clicked.connect(lambda: self.bt.reset(self.s.tracks))
        self.b_save.clicked.connect(self._save)
        self._last = None

    def enter(self):
        self.bt.reset(self.s.tracks)
        self.demo_record(True)
        self.state.play_tone(10000.0, S.bias_test_level_db(self.s.ips), owner="wizard")

    def leave(self):
        self.state.stop_gen("wizard")

    def on_frame(self, fr):
        s = self.s
        names = s.track_names()
        if not fr.valid or abs(fr.freq / 10000 - 1) > 0.05:
            self.info.setText(L("Chờ 10 kHz từ đầu Repro… (máy ở Record?)", "Waiting for 10 kHz from repro… (machine in Record?)"))
            return
        lv = [c.level_dbfs for c in fr.ch[: s.tracks]]
        self.bt.push(lv)
        ob = s.overbias
        deltas, vals, st = [], [], []
        for i, v in enumerate(lv):
            d = self.bt.drop(i, v)
            passed = self.bt.passed_peak(i)
            deltas.append(None if d is None or not passed else d + ob)
            vals.append(f"{L('so với đỉnh', 're peak')} {sgn(d or 0, 2)} dB" if passed else
                        L("↑ tăng bias — chưa qua đỉnh", "↑ more bias — no peak yet"))
            st.append(passed)
        self._last = (lv, deltas)
        if all(st):
            self.capture_before(deltas, "dB", f"−{ob:.2f} dB re peak")
        self.meters.set_data(names[: len(lv)], deltas, vals, S.TOL["bias"])
        self.info.setText(f"{L('Mục tiêu', 'Target')}: <b>{L('tụt', 'drop')} {ob:.2f} dB</b> {L('so với đỉnh 10 kHz', 'from the 10 kHz peak')} "
                          f"({S.speed_label(s.ips)}) · {L('thanh dương = chưa đủ bias, âm = quá bias', 'positive = more bias needed, negative = too much')}")

    def _save(self):
        if not self._last:
            return
        lv, deltas = self._last
        ok = all(d is not None and abs(d) <= S.TOL["bias"] for d in deltas)
        self.state.session.record("bias", "Bias", "dB", deltas, ok, f"−{self.s.overbias:.2f} dB re peak")
        self.page.update_list()


# =============================================================================== record HF (alternating 1 k / 10 k)
class RecHfPanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.instr.setText(L(
            "App phát luân phiên <b>1 kHz và 10 kHz</b> (2 s mỗi tone, cùng mức −10 dB re OL). Vặn <b>Record HF EQ</b> cho "
            "10 kHz bằng 1 kHz (thanh về giữa).",
            "The app alternates <b>1 kHz and 10 kHz</b> (2 s each, both −10 dB re OL). Adjust <b>Record HF EQ</b> until "
            "10 kHz equals 1 kHz (bar centred)."))
        self.info = big_label()
        self.v.addWidget(self.info)
        self.meters = DeltaMeters("dB", 3.0)
        self.meters.tol = S.TOL["hf"]
        self.v.addWidget(self.meters, 1)
        h = QHBoxLayout()
        self.b_save = QPushButton(L("Lưu kết quả", "Save result"))
        self.b_save.setObjectName("Primary")
        h.addWidget(self.b_save)
        h.addStretch(1)
        self.v.addLayout(h)
        self.b_save.clicked.connect(self._save)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self._flip)
        self.cur = 1000.0
        self.lv = {1000.0: None, 10000.0: None}
        self._d = None

    def enter(self):
        self.demo_record(True)
        self.cur = 1000.0
        self.state.play_tone(self.cur, S.hf_test_level_db(self.s.ips), owner="wizard")
        self.state.tracker.reset()
        self.timer.start()

    def leave(self):
        self.timer.stop()
        self.state.stop_gen("wizard")

    def _flip(self):
        self.cur = 10000.0 if self.cur == 1000.0 else 1000.0
        self.state.tracker.reset()
        self.state.play_tone(self.cur, S.hf_test_level_db(self.s.ips), owner="wizard")

    def on_frame(self, fr):
        if not fr.valid:
            return
        key = 1000.0 if abs(fr.freq / 1000 - 1) < 0.05 else (10000.0 if abs(fr.freq / 10000 - 1) < 0.05 else None)
        if key is None or not self.state.tracker.stable():
            return
        av = self.state.tracker.averaged()
        self.lv[key] = [c.level_dbfs for c in av.ch]
        a, b = self.lv[1000.0], self.lv[10000.0]
        names = self.s.track_names()
        if a and b:
            self._d = [y - x for x, y in zip(a, b)]
            self.capture_before(self._d, "dB", "10k − 1k = 0 dB")
            self.meters.set_data(names[: len(self._d)], self._d,
                                 [f"1 kHz {nz(self.state.dbu(i, x), 2):+.2f} · 10 kHz {nz(self.state.dbu(i, y), 2):+.2f} dBu"
                                  for i, (x, y) in enumerate(zip(a, b))], S.TOL["hf"])
        self.info.setText(L("Đang phát", "Playing") + f" <b>{self.cur:g} Hz</b> · 10 kHz − 1 kHz → 0 dB")

    def _save(self):
        if self._d:
            ok = all(abs(d) <= S.TOL["hf"] for d in self._d)
            self.state.session.record(self.key, W.step_title(self.key), "dB", self._d, ok, "10k − 1k = 0 dB")
            self.page.update_list()


# =============================================================================== performance (3-head)
class PerfPanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.instr.setText(L(
            "Tuỳ chọn. <b>MOL</b>: app tăng 1 kHz từ −4 tới +14 dB re OL, tìm mức có méo bậc 3 = 3 %. <b>Noise</b>: ngắt tín hiệu, "
            "đo hiss (máy vẫn Record). <b>Crosstalk</b>: tone chỉ ở track tham chiếu, đo rò sang các track khác.",
            "Optional. <b>MOL</b>: the app steps 1 kHz from −4 to +14 dB re OL and finds 3 % third-harmonic distortion. "
            "<b>Noise</b>: no signal, measure hiss (machine still recording). <b>Crosstalk</b>: tone on the reference track "
            "only, measure the leak into the others."))
        h = QHBoxLayout()
        self.b_mol = QPushButton("▶ MOL")
        self.b_noise = QPushButton("▶ Noise / S/N")
        self.b_xt = QPushButton("▶ Crosstalk")
        for b in (self.b_mol, self.b_noise, self.b_xt):
            h.addWidget(b)
        h.addStretch(1)
        self.v.addLayout(h)
        self.res = big_label(L("Chưa đo.", "Not measured yet."))
        self.v.addWidget(self.res)
        self.plot = PlotView(False, (-4, 14), (0.01, 10), " %", x_unit="dB")
        self.v.addWidget(self.plot, 1)
        self.b_mol.clicked.connect(self._mol)
        self.b_noise.clicked.connect(self._noise)
        self.b_xt.clicked.connect(self._xt)
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self._tick)
        self.job = None
        self.results: dict[str, str] = {}

    def enter(self):
        self.demo_record(True)

    def leave(self):
        self.timer.stop()
        self.job = None
        self.state.stop_gen("wizard")

    def _mol(self):
        self.job = {"kind": "mol", "levels": list(range(-4, 16, 2)), "i": 0, "t0": time.monotonic(), "h3": [], "lv": []}
        self.state.play_tone(1000.0, -4.0, owner="wizard")
        self.state.tracker.reset()
        self.timer.start()

    def _noise(self):
        self.state.stop_gen("wizard")
        self.job = {"kind": "noise", "t0": time.monotonic()}
        self.timer.start()

    def _xt(self):
        self.state.play_tone(1000.0, 0.0, tracks=[self.s.ref_track], owner="wizard")
        self.state.tracker.reset()
        self.job = {"kind": "xt", "t0": time.monotonic()}
        self.timer.start()

    def _tick(self):
        j = self.job
        eng = self.state.engine
        if j is None or eng is None:
            self.timer.stop()
            return
        el = time.monotonic() - j["t0"]
        names = self.s.track_names()
        if j["kind"] == "mol":
            if el > 1.2:
                fr = self.state.last_frame
                if fr is not None and fr.valid:
                    j["lv"].append(j["levels"][j["i"]])
                    j["h3"].append([c.h3_pct for c in fr.ch])
                j["i"] += 1
                if j["i"] >= len(j["levels"]):
                    self.state.stop_gen("wizard")
                    self.timer.stop()
                    self.job = None
                    h3 = np.array(j["h3"])
                    mols = [A.mol_from_sweep(j["lv"], list(h3[:, i])) for i in range(h3.shape[1])]
                    for i in range(h3.shape[1]):
                        self.plot.set_trace(f"t{i}", j["lv"], np.log10(np.maximum(h3[:, i], 1e-3)), track_color(i), 1.6,
                                            name=names[i])
                    self.plot.set_y_range(-2, 1.3, full=True)
                    self.plot.y_unit = " %"
                    self.plot.y_ticks = [math.log10(v) for v in (0.01, 0.03, 0.1, 0.3, 1, 3, 10, 20)]
                    self.plot.y_fmt = _pct_log                       # the axis is log10(THD %): label it in %
                    self.plot.hlines = [(math.log10(3), theme.WARN)]
                    self.results["mol"] = "MOL (3 % THD3): " + " · ".join(
                        f"{names[i]} {('+%.1f' % m) if m is not None else '> +14'} dB re OL" for i, m in enumerate(mols))
                    self.state.session.extras["mol"] = [m for m in mols]
                    self._show()
                    return
                j["t0"] = time.monotonic()
                self.state.play_tone(1000.0, float(j["levels"][j["i"]]), owner="wizard")
        elif j["kind"] == "noise":
            if el > 3.5:
                self.timer.stop()
                self.job = None
                x = self.state.track_data(int(2.5 * eng.fs))
                if x is None:
                    return
                parts = []
                mols = self.state.session.extras.get("mol") or [None] * x.shape[1]
                for i in range(x.shape[1]):
                    un = self.state.dbu(i, A.noise_dbfs(x[:, i], eng.fs))
                    aw = self.state.dbu(i, A.noise_dbfs(x[:, i], eng.fs, "A"))
                    snr = self.s.ol_dbu - aw
                    m = mols[i] if i < len(mols) else None
                    parts.append(f"{names[i]}: {un:.1f} dBu ({aw:.1f} dBu A) · S/N {snr:.1f} dB(A) re OL"
                                 + (f" · {snr + m:.1f} dB(A) re MOL" if m is not None else ""))
                self.results["noise"] = "Noise: " + " · ".join(parts)
                self._show()
        elif j["kind"] == "xt":
            if el > 1.5:
                self.timer.stop()
                self.job = None
                self.state.stop_gen("wizard")
                fr = self.state.last_frame
                if fr is None or not fr.valid:
                    return
                r = self.s.ref_track
                parts = [f"{names[r]} → {names[i]}: {fr.ch[i].level_dbfs - fr.ch[r].level_dbfs:.1f} dB"
                         for i in range(len(fr.ch)) if i != r]
                self.results["xt"] = "Crosstalk 1 kHz: " + " · ".join(parts)
                self._show()

    def _show(self):
        txt = "<br>".join(self.results.values())
        self.res.setText(txt)
        self.state.session.extras["perf"] = {"text": " | ".join(self.results.values())}
        mol = self.state.session.extras.get("mol") or []
        self.state.session.record("perf", W.step_title("perf"), "dB re OL" if mol else "", list(mol), None,
                                  "MOL @ 3 % THD3" if mol else "", L("xem chi tiết", "see details"))
        self.page.update_list()


# =============================================================================== record-then-play program (2-head)
class ProgramPanel(StepPanel):
    """2-head machines: record a tone program, rewind, play it back, analyse."""

    def __init__(self, page, key, kind: str):
        super().__init__(page, key)
        self.kind = kind            # "bias" | "full"
        if kind == "bias":
            self.instr.setText(L(
                "Máy 2 đầu không nghe được khi đang ghi. <b>1.</b> Đặt bias thấp (vạch 1) rồi bấm Phát + Record trên máy. Trong "
                "mỗi khoảng lặng 3 s app nhắc <b>vặn bias tới vạch tiếp theo</b> (đánh dấu vị trí chiết áp: vạch 1…7 từ thấp "
                "đến cao). <b>2.</b> Tua lại, bấm Đo rồi Play. App vẽ mức 10 kHz theo vạch và chỉ ra vạch đạt overbias.",
                "A 2-head machine cannot play while recording. <b>1.</b> Set bias low (mark 1), press Play here and Record on "
                "the machine. In each 3 s gap the app tells you to <b>turn bias to the next mark</b> (mark the pot positions "
                "1…7, low to high). <b>2.</b> Rewind, press Measure, then Play. The app plots the 10 kHz level per mark and "
                "shows the mark that gives the overbias."))
        else:
            self.instr.setText(L(
                "<b>1.</b> Bấm Record trên máy rồi Phát chương trình (1 kHz OL, 1 kHz / 10 kHz, đáp tuyến, MOL, im lặng). "
                "<b>2.</b> Tua lại, bấm Đo rồi Play. App đọc record level, HF, phase 10 kHz (azimuth), đáp tuyến, MOL và noise. "
                "Chỉnh rồi lặp lại tới khi đạt.",
                "<b>1.</b> Put the machine in Record and press Play program (1 kHz OL, 1 kHz / 10 kHz, response, MOL, "
                "silence). <b>2.</b> Rewind, press Measure, then Play the tape. The app reads record level, HF, 10 kHz phase "
                "(azimuth), response, MOL and noise. Adjust and repeat until it passes."))
        h = QHBoxLayout()
        self.b_play = QPushButton(L("▶ 1 · Phát chương trình (ghi)", "▶ 1 · Play program (record)"))
        self.b_play.setObjectName("Primary")
        self.b_meas = QPushButton(L("⏺ 2 · Đo khi phát lại", "⏺ 2 · Measure playback"))
        self.b_stop = QPushButton(L("■ Dừng", "■ Stop"))
        for b in (self.b_play, self.b_meas, self.b_stop):
            h.addWidget(b)
        self.prog = QProgressBar()
        h.addWidget(self.prog, 1)
        self.v.addLayout(h)
        self.now = big_label()
        self.v.addWidget(self.now)
        self.res = big_label()
        self.v.addWidget(self.res)
        if kind == "full":
            self.view = MeasureView(settings=self.state.settings)
            self.view.set_tolerance(S.TOL["response"])
            self.v.addWidget(self.view, 1)
        else:
            self.plot = PlotView(False, (0.5, 7.5), (-12, 2), " dB", x_unit=L("vạch", "mark"))
            self.v.addWidget(self.plot, 1)
        self.cap = Capture(self.state, self)
        self.cap.progress.connect(self._cap_prog)
        self.cap.finished.connect(self._analyse)
        self.b_play.clicked.connect(self._play)
        self.b_meas.clicked.connect(self._measure)
        self.b_stop.clicked.connect(self._stop)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._tick)
        self.items = []
        self.starts = []
        self.length = 0.0
        self.t0 = 0.0
        self.mode = ""

    def _items(self):
        return W.bias_program(self.s) if self.kind == "bias" else W.full_program(self.s)

    def enter(self):
        if self.kind == "full":
            self.view.set_tracks(self.s.track_names())
            eng = self.state.engine
            self.view.set_band(eng.fs if eng else None)

    def _play(self):
        eng = self.state.engine
        if eng is None:
            return
        self.items = self._items()
        sig, self.starts = W.render_program(self.items, eng.fs, self.state.out_dbfs_at_ol())
        self.length = len(sig) / eng.fs
        sim = self.state.sim
        if sim is not None and self.page.follow_demo:
            sim.tape, sim.hold = "blank", None
            sim.erase()
            sim.recording, sim.playing = True, False
            if self.kind == "bias":
                for k in range(sim.tracks):
                    sim.set_pot("bias", k, 20.0)
        self.state.play_data(sig, owner="wizard")
        self.t0 = time.monotonic()
        self.mode = "play"
        self.timer.start()

    def _tick(self):
        el = time.monotonic() - self.t0
        if self.mode != "play":
            return
        self.prog.setValue(int(100 * min(1, el / max(1e-6, self.length))))
        i = max(0, int(np.searchsorted(self.starts, el, side="right")) - 1)
        it = self.items[i] if self.items else None
        sim = self.state.sim
        if it is not None:
            if self.kind == "bias" and it.kind == "bias":
                in_tone = el <= self.starts[i] + it.dur
                if in_tone:
                    self.now.setText(f"<b>{it.label}</b> · 10 kHz " + L("đang ghi — giữ nguyên bias", "recording — keep bias"))
                elif i + 1 < len(self.items):
                    mark2 = int(self.items[i + 1].label.split()[-1])
                    self.now.setText(theme.sz(L(f"<b style='font-size:18px'>Vặn bias tới vạch {mark2}</b>",
                                                f"<b style='font-size:18px'>Turn bias to mark {mark2}</b>")))
                    if sim is not None and self.page.follow_demo:
                        for k in range(sim.tracks):
                            sim.set_pot("bias", k, 20.0 + 10.0 * (mark2 - 1))
            elif self.kind == "bias" and i + 1 < len(self.items) and self.items[i + 1].kind == "bias":
                self.now.setText(theme.sz(L("<b style='font-size:18px'>Đặt bias ở vạch 1</b>",
                                            "<b style='font-size:18px'>Set bias to mark 1</b>")))
            else:
                self.now.setText(f"{L('Đang phát', 'Playing')}: <b>{it.label}</b>")
        if el > self.length + 0.3:
            self.timer.stop()
            self.mode = ""
            if sim is not None and self.page.follow_demo:
                sim.recording = False
            self.now.setText(L("Xong. Tua lại băng, bấm <b>2 · Đo</b> rồi Play.", "Done. Rewind the tape, press "
                               "<b>2 · Measure</b>, then Play."))

    def _measure(self):
        if not self.items:
            self.items = self._items()
            eng = self.state.engine
            _, self.starts = W.render_program(self.items, eng.fs if eng else 48000, self.state.out_dbfs_at_ol())
            self.length = self.starts[-1] + self.items[-1].dur + 1.0
        sim = self.state.sim
        if sim is not None and self.page.follow_demo:
            sim.recording = False
            sim.rewind()
            sim.playing = True
        self.prog.setValue(0)
        self.mode = "meas"
        self.cap.start(self.length + 6.0)
        self.now.setText(L("Đang thu… bấm Play trên máy (Dừng khi xong).", "Capturing… press Play on the machine (Stop "
                           "when done)."))

    def _cap_prog(self, t):
        self.prog.setValue(int(100 * min(1, t / max(1e-6, self.length + 6.0))))

    def _stop(self):
        self.timer.stop()
        if self.mode == "play":
            self.state.stop_gen("wizard")
            sim = self.state.sim
            if sim is not None:
                sim.recording = False
        if self.cap.active:
            self.cap.stop()
        self.mode = ""

    def leave(self):
        self.timer.stop()
        self.cap.stop(emit=False)
        self.state.stop_gen("wizard")

    def _analyse(self, x):
        eng = self.state.engine
        if eng is None or len(x) < eng.fs:
            return
        s = self.s
        res = W.analyze_program(x, eng.fs, self.items or self._items(), s, self.state.cal)
        names = s.track_names()
        if self.kind == "bias":
            if not res.bias_levels:
                self.res.setText(f"<span style='color:{theme.DANGER}'>" + L("Không tìm thấy đoạn 10 kHz.", "No 10 kHz segments found.")
                                 + "</span>")
                return
            lines = []
            marks = np.arange(1, len(res.bias_levels) + 1)
            vals = []
            for i in range(len(names)):
                v = np.array([m[i] for m in res.bias_levels])
                self.plot.set_trace(f"t{i}", marks, v - v.max(), track_color(i), 1.8, name=names[i])
                m, pk = W.best_bias_mark(res.bias_levels, i, s.overbias)
                vals.append(m)
                lines.append(f"{names[i]}: {L('đỉnh ở vạch', 'peak at mark')} {pk} → "
                             + (f"<b>{L('đặt bias ở vạch', 'set bias at mark')} {m:.1f}</b>" if m is not None else
                                L("chưa tụt đủ — cần thêm vạch cao hơn", "not enough drop — add higher marks")))
            self.plot.hlines = [(-s.overbias, theme.WARN), (0, theme.ZERO)]
            self.plot.update()
            self.res.setText("<br>".join(lines))
            self.state.session.record("bias", "Bias", L("vạch", "mark"), vals, all(v is not None for v in vals),
                                      f"−{s.overbias:.2f} dB re peak", L("ghi rồi phát", "record-then-play"))
        else:
            out = [f"{L('Tìm thấy', 'Found')} {res.found}/{res.expected} " + L("đoạn", "segments")]
            if res.level:
                out.append("Record level: " + " · ".join(f"{names[i]} {nz(v, 2):+.2f} dBu ({sgn(v - s.ol_dbu)} dB)"
                                                          for i, v in enumerate(res.level)))
                self.state.session.record("rec_level", "Record level", "dB", [v - s.ol_dbu for v in res.level],
                                          all(abs(v - s.ol_dbu) <= S.TOL["level"] for v in res.level), f"{nz(s.ol_dbu, 1):+.1f} dBu")
            if res.hf_delta:
                out.append("HF 10k − 1k: " + " · ".join(f"{names[i]} {sgn(v)} dB" for i, v in enumerate(res.hf_delta)))
                self.state.session.record("rec_hf", "Record HF EQ", "dB", res.hf_delta,
                                          all(abs(v) <= S.TOL["hf"] for v in res.hf_delta), "0 dB")
            if res.hf_phase and len(names) > 1:
                out.append(L("Phase 10 kHz (azimuth)", "10 kHz phase (azimuth)") + ": " +
                           " · ".join(f"{names[i]} {sgn(v, 1)}°" for i, v in enumerate(res.hf_phase) if i != s.ref_track))
                self.state.session.record("rec_az", "Record azimuth", "°", res.hf_phase,
                                          all(abs(v) <= S.TOL["azimuth_deg"] for v in res.hf_phase), "0°")
            if res.mol:
                out.append("MOL: " + " · ".join(f"{names[i]} {('+%.1f' % m) if m is not None else '—'} dB"
                                                for i, m in enumerate(res.mol)))
                self.state.session.extras["mol"] = res.mol
            if res.noise_a_dbfs:
                out.append("Noise: " + " · ".join(f"{names[i]} {self.state.dbu(i, v):.1f} dBu(A) · S/N "
                                                  f"{s.ol_dbu - self.state.dbu(i, v):.1f} dB"
                                                  for i, v in enumerate(res.noise_a_dbfs)))
            self.state.session.extras["perf"] = {"text": " | ".join(out[1:])}
            self.res.setText("<br>".join(out))
            if res.response:
                f = np.array([r[0] for r in res.response])
                dev = []
                for i in range(len(names)):
                    lv = np.array([r[1][i] for r in res.response])
                    ph = np.array([r[2][i] for r in res.response])
                    self.view.set_track(i, names[i], f, lv, ph, points=True)
                    sel = (f >= 40) & (f <= f.max() * 0.8)
                    dev.append(float(np.max(np.abs(lv[sel]))) if np.any(sel) else 0.0)
                self.state.session.curves["rec_resp"] = {"freqs": list(map(float, f)), "names": names,
                                                         "tracks": [[float(r[1][i]) for r in res.response]
                                                                    for i in range(len(names))]}
                self.state.session.record("rec_resp", W.step_title("rec_resp"), "dB", dev,
                                          all(d <= 1.5 * S.TOL["response"] for d in dev), f"±{S.TOL['response']:g} dB",
                                          L("lệch lớn nhất", "max deviation"))
            self.state.session.record(self.key, W.step_title(self.key), "", [], res.found >= res.expected - 1, "",
                                      f"{res.found}/{res.expected}")
        self.page.update_list()


# =============================================================================== report
class ReportPanel(StepPanel):
    def __init__(self, page, key):
        super().__init__(page, key)
        self.instr.setText(L("Tổng kết trước → sau. Lưu phiên (.atcal) để mở lại, xuất báo cáo HTML cho khách / hồ sơ máy.",
                             "Before → after summary. Save the session (.atcal) to reopen it; export an HTML report for the "
                             "client / machine log."))
        f = QHBoxLayout()
        self.operator = QLineEdit()
        self.operator.setPlaceholderText(L("Người đo", "Operator"))
        f.addWidget(self.operator)
        self.b_save = QPushButton(L("Lưu phiên…", "Save session…"))
        self.b_open = QPushButton(L("Mở phiên…", "Open session…"))
        self.b_html = QPushButton(L("Xuất báo cáo HTML…", "Export HTML report…"))
        self.b_html.setObjectName("Primary")
        self.b_new = QPushButton(L("Phiên mới", "New session"))
        for b in (self.b_save, self.b_open, self.b_html, self.b_new):
            f.addWidget(b)
        self.v.addLayout(f)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([L("Bước", "Step"), L("Mục tiêu", "Target"), L("Trước", "Before"),
                                              L("Sau", "After"), ""])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.v.addWidget(self.table, 1)
        self.extra = hint("")
        self.v.addWidget(self.extra)
        self.b_save.clicked.connect(self._save)
        self.b_open.clicked.connect(self._open)
        self.b_html.clicked.connect(self._html)
        self.b_new.clicked.connect(self._new)

    def enter(self):
        self.operator.setText(self.s.operator)
        self.refresh()

    def refresh(self):
        recs = list(self.state.session.records.values())
        self.table.setRowCount(len(recs))
        for r_i, r in enumerate(recs):
            b = ", ".join(sgn(v) if isinstance(v, (int, float)) else "—" for v in r.before)
            a = ", ".join(sgn(v) if isinstance(v, (int, float)) else "—" for v in r.after)
            st = "✓" if r.ok else ("✗" if r.ok is False else "")
            for c, t in enumerate((r.title, r.target, f"{b} {r.unit}", f"{a} {r.unit}", st)):
                it = QTableWidgetItem(t)
                if c == 4:
                    it.setForeground(QColor(theme.CHANNEL if r.ok else theme.DANGER))
                self.table.setItem(r_i, c, it)
        ex = self.state.session.extras
        lines = []
        if "flutter" in ex:
            fl = ex["flutter"]
            lines.append(f"Speed {sgn(fl['speed_pct'], 3)} % · flutter {fl['w_peak_pct']:.3f} % (WRMS {fl['w_rms_pct']:.3f} %)")
        if "perf" in ex:
            lines.append(ex["perf"].get("text", ""))
        self.extra.setText("<br>".join(lines))

    def _base(self):
        s = self.s
        nm = (s.serial or s.machine.name).replace("/", "-").replace(" ", "_")
        return str(self.state.docs_dir() / "Sessions" / f"{nm}_{time.strftime('%Y-%m-%d_%H%M')}")

    def _save(self):
        self.s.operator = self.operator.text().strip()
        p, _ = QFileDialog.getSaveFileName(self, L("Lưu phiên", "Save session"), self._base() + ".atcal",
                                           "AnalogTapeCalibrator (*.atcal)")
        if p:
            self.state.session.save(p)
            self.state.log.emit(L("Đã lưu ", "Saved ") + p)

    def _open(self):
        from ..session import Session
        p, _ = QFileDialog.getOpenFileName(self, L("Mở phiên", "Open session"), str(self.state.docs_dir() / "Sessions"),
                                           "AnalogTapeCalibrator (*.atcal)")
        if p:
            ses = Session.load(p)
            self.state.session = ses
            self.state.setup = ses.setup
            self.state.save_setup()
            self.page.reload()
            self.refresh()

    def _new(self):
        from ..session import Session
        self.state.session = Session(self.state.setup, self.state.cal)
        self.page.update_list()
        self.refresh()

    def _html(self):
        from ..session import curve_svg, report_html
        self.s.operator = self.operator.text().strip()
        p, _ = QFileDialog.getSaveFileName(self, L("Xuất báo cáo", "Export report"), self._base() + ".html", "HTML (*.html)")
        if not p:
            return
        svgs = {}
        for k, c in self.state.session.curves.items():
            if c.get("freqs") and c.get("tracks"):
                svgs[W.step_title(k)] = curve_svg(c["freqs"], c["tracks"], c.get("names", []))
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(report_html(self.state.session, svgs))
        self.state.log.emit(L("Đã xuất báo cáo ", "Report exported ") + p)
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    def done(self):
        return bool(self.state.session.records)
