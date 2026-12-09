"""Guided interface calibration with a DMM (outputs), loopback (inputs) and a loopback self-check, ending in a
certificate tied to the audio device. Clarity Productions — Engineered for Clarity."""
from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout, QWidget)

from .. import analysis as A, audio, ifacecal as IC
from ..i18n import L
from ..tapesim import SIM_IFACE_DBU
from . import theme
from .common import card, dbl_spin, hint, section
from ..numfmt import nz


class DmmCalWidget(QWidget):
    """1 · outputs with the DMM · 2 · inputs by loopback · 3 · self-check · save the certificate."""

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        self.cert = IC.Certificate()
        old = state.cal.cert()
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        v.addWidget(hint(L(
            "Đo ngõ ra bằng <b>DMM true-RMS 5½ số</b> ở 1 kHz, nối vào <b>tải thật</b> (ngõ vào máy hoặc adapter) — đo vi sai "
            "chân 2–3. App chọn mức để đồng hồ đọc ≈ 0,9 V (đỉnh thang 1 V, chính xác nhất). Ngõ vào được hiệu chuẩn từ các ngõ "
            "ra đã đo (loopback), rồi tự kiểm tra độ phẳng, nhiễu nền, méo. Kết quả là chứng nhận gắn với interface này.",
            "Measure the outputs with a <b>5½-digit true-RMS DMM</b> at 1 kHz, connected to their <b>real load</b> (the machine "
            "input or the adapter) — differentially across pins 2–3. The app picks a level that reads ≈ 0.9 V (top of the 1 V "
            "range, where the meter is most accurate). The inputs are then calibrated from those outputs (loopback), and a "
            "self-check measures flatness, noise floor and distortion. The result is a certificate tied to this interface.")))
        hm = QHBoxLayout()
        self.meter = QLineEdit(old.meter if old else str(state.settings.value("dmm/meter", "")))
        self.meter.setPlaceholderText(L("Hãng / model đồng hồ", "Meter make / model"))
        self.serial = QLineEdit(old.serial if old else str(state.settings.value("dmm/serial", "")))
        self.serial.setPlaceholderText(L("Số serial", "Serial no."))
        hm.addWidget(QLabel("DMM"))
        hm.addWidget(self.meter, 2)
        hm.addWidget(self.serial, 1)
        v.addLayout(hm)

        # ---------------- 1 outputs
        c1, v1 = card()
        v1.addWidget(section(L("1 · Ngõ ra (đồng hồ)", "1 · Outputs (meter)")))
        self.grid = QGridLayout()
        for col, t in enumerate([L("Track → ngõ ra", "Track → output"), L("Mức thử", "Test level"), "",
                                 L("Đồng hồ đọc", "Meter reads"), "", L("Ở −10 dB", "At −10 dB"), L("Kết quả", "Result")]):
            self.grid.addWidget(QLabel(f"<b>{t}</b>"), 0, col)
        self.rows: list[dict] = []
        v1.addLayout(self.grid)
        v.addWidget(c1)

        # ---------------- 2 inputs
        c2, v2 = card()
        v2.addWidget(section(L("2 · Ngõ vào (loopback từ ngõ ra đã đo)", "2 · Inputs (loopback from the measured outputs)")))
        self.src = QComboBox()
        self.src.addItem(L("Mỗi track: ngõ ra của nó → ngõ vào của nó (cáp thẳng)",
                           "Each track: its output → its input (straight cables)"), "own")
        self.src.addItem(L("Ngõ ra của track 1 → mọi ngõ vào (cáp Y / CAL của adapter)",
                           "Track 1's output → every input (Y-cable / adapter CAL)"), "y")
        v2.addWidget(self.src)
        self.thru_pad = QCheckBox(L("Loopback đi qua pad / adapter", "Loopback goes through the pad / adapter"))
        self.thru_pad.setChecked(state.cal.pad_db > 0)
        v2.addWidget(self.thru_pad)
        hb = QHBoxLayout()
        self.b_in = QPushButton(L("Đo ngõ vào", "Measure the inputs"))
        hb.addWidget(self.b_in)
        hb.addStretch(1)
        v2.addLayout(hb)
        self.in_res = hint("")
        v2.addWidget(self.in_res)
        v.addWidget(c2)

        # ---------------- 3 self-check
        c3, v3 = card()
        v3.addWidget(section(L("3 · Tự kiểm tra interface (loopback)", "3 · Interface self-check (loopback)")))
        v3.addWidget(hint(L("Cùng cách nối như bước 2. Pink noise → độ phẳng 20 Hz–20 kHz; 1 kHz −6 dBFS → méo; im lặng → "
                            "nhiễu nền. Độ lệch đáp tuyến được trừ khỏi phép đo đáp tuyến record → repro.",
                            "Same cabling as step 2. Pink noise → flatness 20 Hz–20 kHz; 1 kHz at −6 dBFS → distortion; "
                            "silence → noise floor. The response deviation is removed from record → repro response "
                            "measurements.")))
        hc = QHBoxLayout()
        self.b_chk = QPushButton(L("Chạy tự kiểm tra (≈ 6 s)", "Run the self-check (≈ 6 s)"))
        hc.addWidget(self.b_chk)
        hc.addStretch(1)
        v3.addLayout(hc)
        self.chk_res = hint("")
        v3.addWidget(self.chk_res)
        v.addWidget(c3)

        hs = QHBoxLayout()
        self.status = hint("")
        self.b_save = QPushButton(L("Lưu chứng nhận", "Save the certificate"))
        self.b_save.setObjectName("Primary")
        hs.addWidget(self.status, 1)
        hs.addWidget(self.b_save)
        v.addLayout(hs)

        self.b_in.clicked.connect(self._inputs)
        self.b_chk.clicked.connect(self._check)
        self.b_save.clicked.connect(self._save)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fire)
        self._stage = ""
        self._noise = None
        self.build_rows()

    # ------------------------------------------------------------------ helpers
    @property
    def s(self):
        return self.state.setup

    def out_chs(self) -> list[int]:
        return self.state.out_channels()

    def in_chs(self) -> list[int]:
        return self.state.in_channels()

    def build_rows(self):
        for r in self.rows:
            for w in r["widgets"]:
                w.setParent(None)
        self.rows = []
        names = self.s.track_names()
        for i, ch in enumerate(self.out_chs()):
            est = self.state.cal.out_cal(ch)
            lv = IC.test_dbfs_for(IC.TARGET_V, est)
            lab = QLabel(f"{names[i] if i < len(names) else i + 1} → Out {ch + 1}")
            lvl = QLabel(f"{lv:.1f} dBFS")
            b1 = QPushButton("▶")
            b1.setCheckable(True)
            v1 = dbl_spin(0.0, 0.0, 30.0, " V", 5, 0.001)
            b2 = QPushButton("▶")
            b2.setCheckable(True)
            v2 = dbl_spin(0.0, 0.0, 30.0, " V", 5, 0.001)
            res = QLabel("—")
            r = {"i": i, "ch": ch, "dbfs": lv, "b1": b1, "v1": v1, "b2": b2, "v2": v2, "res": res,
                 "widgets": [lab, lvl, b1, v1, b2, v2, res]}
            b1.toggled.connect(lambda on, r=r: self._play(r, on, 0.0))
            b2.toggled.connect(lambda on, r=r: self._play(r, on, IC.LIN_STEP_DB))
            v1.valueChanged.connect(lambda _=0, r=r: self._row_result(r))
            v2.valueChanged.connect(lambda _=0, r=r: self._row_result(r))
            for col, w in enumerate(r["widgets"]):
                self.grid.addWidget(w, i + 1, col)
            self.rows.append(r)

    def _play(self, r, on: bool, offset_db: float):
        eng = self.state.engine
        other = r["b2"] if offset_db else r["b1"]
        if on:
            for rr in self.rows:                       # one tone at a time
                for b in (rr["b1"], rr["b2"]):
                    if b is not (r["b1"] if not offset_db else r["b2"]) and b.isChecked():
                        b.blockSignals(True)
                        b.setChecked(False)
                        b.blockSignals(False)
            if eng is None:
                return
            lv = r["dbfs"] + offset_db
            eng.set_source(audio.SineSource(1000.0, lv, [r["ch"]]))
            self.state.owner = "dmm"
            if self.state.is_demo:                     # the demo "meter" reads the simulated interface
                spin = r["v2"] if offset_db else r["v1"]
                spin.setValue(round(IC.expected_volts(lv, SIM_IFACE_DBU), 5))
        else:
            if not other.isChecked():
                self.state.stop_gen("dmm")

    def _row_result(self, r):
        v1, v2 = r["v1"].value(), r["v2"].value()
        if v1 <= 0:
            r["res"].setText("—")
            return
        cal = IC.output_cal(r["dbfs"], v1)
        txt = f"0 dBFS = <b>{nz(cal, 2):+.2f} dBu</b>"
        if v2 > 0:
            lin = IC.linearity_db(r["dbfs"], v1, r["dbfs"] + IC.LIN_STEP_DB, v2)
            col = theme.CHANNEL if abs(lin) <= IC.LIN_TOL_DB else theme.WARN
            txt += f" · <span style='color:{col}'>lin {nz(lin, 3):+.3f} dB</span>"
            r["lin"] = lin
        r["cal"] = cal
        r["res"].setText(txt)
        self.cert.outputs[str(r["ch"])] = {"dbu": cal, "lin_db": r.get("lin", 0.0), "volts": v1, "dbfs": r["dbfs"]}

    def _stop_rows(self):
        """Release every meter-tone button (another measurement takes over the outputs)."""
        for rr in self.rows:
            for b in (rr["b1"], rr["b2"]):
                if b.isChecked():
                    b.blockSignals(True)
                    b.setChecked(False)
                    b.blockSignals(False)

    def _out_cal(self, ch: int) -> float:
        o = self.cert.outputs.get(str(ch))
        return float(o["dbu"]) if o else self.state.cal.out_cal(ch)

    def _route_demo(self, on: bool):
        eng = self.state.engine
        if not self.state.is_demo or eng is None:
            return
        own = self.src.currentData() == "own"
        eng.loopback = on and own
        eng.ysplit = (self.out_chs()[0] if self.out_chs() else 0) if (on and not own) else None

    def _sources(self) -> tuple[list[int], list[float]]:
        """Output channels to drive and the level used on each (−10 dBFS)."""
        outs = self.out_chs()
        if self.src.currentData() == "y":
            outs = outs[:1]
        return outs, [-10.0] * len(outs)

    # ------------------------------------------------------------------ 2 inputs
    def _inputs(self):
        eng = self.state.engine
        if eng is None:
            return
        outs, lv = self._sources()
        if not outs:
            return
        self._stop_rows()
        eng.set_source(audio.SineSource(1000.0, 0.0, outs, lv))
        self.state.owner = "dmm"
        self._route_demo(True)
        self.in_res.setText(L("Đang đo…", "Measuring…"))
        self._run_later(1500, self._inputs_read)

    def _inputs_read(self):
        eng = self.state.engine
        if eng is None:
            return
        blk = eng.read_latest(16384)
        self.state.stop_gen("dmm")
        self._route_demo(False)
        chs = self.in_chs()
        outs, lv = self._sources()
        if blk is None or not chs:
            return
        fr = A.analyze_block(blk[:, chs].astype(float), eng.fs)
        if not fr.valid or abs(fr.freq - 1000) > 20:
            self.in_res.setText(f"<span style='color:{theme.DANGER}'>" + L("Không thấy tone 1 kHz — kiểm tra cáp loopback.",
                                                                            "No 1 kHz tone — check the loopback cables.") + "</span>")
            return
        pad = self.state.cal.pad_db if self.thru_pad.isChecked() else 0.0
        names = self.s.track_names()
        parts = []
        self.cert.inputs = {}
        for i, ch in enumerate(chs):
            src_out = outs[i] if len(outs) > 1 and i < len(outs) else outs[0]
            sent = self._out_cal(src_out) + lv[0]
            cal = sent - fr.ch[i].level_dbfs - pad
            self.cert.inputs[str(ch)] = cal
            parts.append(f"{names[i]} In {ch + 1}: 0 dBFS = {nz(cal, 2):+.2f} dBu")
        self.in_res.setText("✓ " + " · ".join(parts))

    # ------------------------------------------------------------------ 3 self-check
    def _check(self):
        eng = self.state.engine
        if eng is None:
            return
        outs, _ = self._sources()
        self._stop_rows()
        P = 1 << int(round(np.log2(0.68 * eng.fs)))
        self._noise = audio.NoiseSource("pink", -20.0, outs, eng.fs, period=P)
        eng.set_source(self._noise)
        self.state.owner = "dmm"
        self._route_demo(True)
        self.b_chk.setEnabled(False)
        self.chk_res.setText(L("Pink noise…", "Pink noise…"))
        self._run_later(2600, self._check_noise)

    def _check_noise(self):
        eng = self.state.engine
        chs = self.in_chs()
        if eng is None or not chs:
            return self._check_done()
        P = self._noise.period
        blk = eng.read_latest(P * 3)
        if blk is not None:
            y = blk[:, chs].astype(float)
            freqs, dev, flat = IC.loop_response(y, self._noise.ref, eng.fs)
            self.cert.loop_freqs = freqs
            self.cert.loop_dev = {str(ch): dev[i] for i, ch in enumerate(chs)}
            self.cert.flat_db = {str(ch): flat[i] for i, ch in enumerate(chs)}
        outs, _ = self._sources()
        eng.set_source(audio.SineSource(1000.0, 0.0, outs, [-6.0] * len(outs)))
        self.chk_res.setText(L("1 kHz −6 dBFS…", "1 kHz at −6 dBFS…"))
        self._run_later(1500, self._check_thd)

    def _check_thd(self):
        eng = self.state.engine
        chs = self.in_chs()
        if eng is None or not chs:
            return self._check_done()
        blk = eng.read_latest(32768)
        if blk is not None:
            t = IC.thd_pct(blk[:, chs], eng.fs)
            self.cert.thd_pct = {str(ch): t[i] for i, ch in enumerate(chs)}
        self.state.stop_gen("dmm")
        self.chk_res.setText(L("Im lặng (nhiễu nền)…", "Silence (noise floor)…"))
        self._run_later(1600, self._check_floor)

    def _check_floor(self):
        eng = self.state.engine
        chs = self.in_chs()
        if eng is not None and chs:
            blk = eng.read_latest(int(eng.fs))
            if blk is not None:
                nf = IC.noise_dbfs(blk[:, chs], eng.fs)
                c = self.state.cal
                self.cert.noise_dbu = {str(ch): nf[i] + (self.cert.inputs.get(str(ch)) or c.iface_in(ch))
                                       for i, ch in enumerate(chs)}
        self._check_done()

    def _check_done(self):
        self._route_demo(False)
        self.b_chk.setEnabled(True)
        names = self.s.track_names()
        lines = []
        for i, ch in enumerate(self.in_chs()):
            k = str(ch)
            if k not in self.cert.flat_db:
                continue
            fl = self.cert.flat_db[k]
            col = theme.CHANNEL if fl <= IC.FLAT_TOL_DB else theme.WARN
            lines.append(f"{names[i]}: <span style='color:{col}'>±{fl:.2f} dB</span> · THD "
                         f"{self.cert.thd_pct.get(k, float('nan')):.4f} % · "
                         + L("nhiễu", "noise") + f" {self.cert.noise_dbu.get(k, float('nan')):.1f} dBu")
        self.chk_res.setText("<br>".join(lines) or L("Không đo được — kiểm tra cáp.", "No result — check the cables."))

    def _run_later(self, ms: int, fn):
        """One pending step at a time: the timer always calls the latest `fn` (no disconnect juggling)."""
        self._pending = fn
        self._timer.start(ms)

    def _fire(self):
        fn, self._pending = getattr(self, "_pending", None), None
        if fn is not None:
            fn()

    # ------------------------------------------------------------------ save
    def _save(self):
        if not self.cert.outputs:
            self.status.setText(f"<span style='color:{theme.WARN}'>" + L("Cần ít nhất một ngõ ra đã đo bằng đồng hồ.",
                                                                          "Measure at least one output with the meter.") + "</span>")
            return False
        self.cert.meter = self.meter.text().strip()
        self.cert.serial = self.serial.text().strip()
        self.state.settings.setValue("dmm/meter", self.cert.meter)
        self.state.settings.setValue("dmm/serial", self.cert.serial)
        self.cert.stamp()
        c = self.state.cal
        c.set_cert(self.cert)
        if c.relative and self.cert.inputs:
            c.mode = "abs"                      # a DMM-calibrated interface is the trusted reference now
        self.state.save_cal()
        self.state.session.record("ifacecal", L("Hiệu chuẩn interface (DMM)", "Interface calibration (DMM)"), "dBu",
                                  [float(v["dbu"]) for v in self.cert.outputs.values()], True, "0 dBFS",
                                  self.cert.summary(), [f"Out {int(k) + 1}" for k in self.cert.outputs])
        self.state.log.emit(L("Đã lưu chứng nhận interface: ", "Interface certificate saved: ") + self.cert.summary())
        self.status.setText("✓ " + self.cert.summary())
        return True

    def shutdown(self):
        self._timer.stop()
        self._stop_rows()
        self.state.stop_gen("dmm")
        self._route_demo(False)


def open_dialog(state, parent=None):
    from PySide6.QtWidgets import QDialog, QDialogButtonBox
    dlg = QDialog(parent)
    dlg.setWindowTitle(L("Hiệu chuẩn interface bằng DMM", "Calibrate the interface with a DMM"))
    dlg.setMinimumSize(900, 640)
    lay = QVBoxLayout(dlg)
    w = DmmCalWidget(state, dlg)
    lay.addWidget(w)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    dlg.finished.connect(lambda _=0: w.shutdown())
    dlg.exec()
    return w
