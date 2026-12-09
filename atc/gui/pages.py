"""Pages outside the wizard: Meters, Measure (response + phase), Generator, Flutter, Library, Audio, Log."""
from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit,
                               QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import APP_NAME, AUTHOR, COMPANY, SLOGAN, VERSION, audio, machines, standards as S, tapes
from ..i18n import L
from . import theme
from .common import LiveText, card, combo, dbl_spin, hint, int_spin, open_folder, row, section
from .plots import LevelMeter
from .state import AppState
from .widgets import PhasePane, sgn, track_color
from .wizard_panels import FlutterPanel, ResponsePanel
from ..numfmt import nz



class _OrderedItem(QTableWidgetItem):
    """Machine-name cell: sorts in the library's A–Z order (numbers numeric, Generic last), not plain text order."""

    def __init__(self, text: str, order: int):
        super().__init__(text)
        self._order = order

    def __lt__(self, other):
        o = getattr(other, "_order", None)
        return self._order < o if o is not None else super().__lt__(other)

class _Shim:
    """Lets wizard panels live on a normal page (no demo following, no step list)."""

    def __init__(self, state):
        self.state = state
        self.follow_demo = False

    def update_list(self):
        pass

    def reload(self):
        pass


class PanelHost(QWidget):
    """Hosts one or more wizard panels in tabs and forwards frames / enter / leave."""

    def __init__(self, state: AppState, panels: list[tuple[str, QWidget]], parent=None):
        super().__init__(parent)
        self.state = state
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.panels = []
        for name, p in panels:
            p.h_title.setVisible(False)
            self.tabs.addTab(p, name)
            self.panels.append(p)
        if len(panels) == 1:
            self.tabs.tabBar().setVisible(False)
        v.addWidget(self.tabs)
        self.tabs.currentChanged.connect(self._tab)
        state.frame.connect(self._frame)
        self._cur = None

    def current(self):
        return self.tabs.currentWidget()

    def _tab(self, *_):
        if self._cur is not None:
            self._cur.leave()
        self._cur = self.current()
        if self.isVisible():
            self._cur.enter()

    def showEvent(self, e):
        super().showEvent(e)
        self._cur = self.current()
        self._cur.enter()

    def hideEvent(self, e):
        if self._cur is not None:
            self._cur.leave()
        super().hideEvent(e)

    def _frame(self, fr):
        if self.isVisible() and self._cur is not None:
            self._cur.on_frame(fr)

    def shutdown(self):
        for p in self.panels:
            try:
                p.leave()
            except Exception:  # noqa: BLE001
                pass


def measure_page(state):
    shim = _Shim(state)
    a = ResponsePanel(shim, "rep_resp")
    b = ResponsePanel(shim, "rec_resp")
    return PanelHost(state, [(L("Tone từ băng (băng hiệu chuẩn / sweep)", "Tape tones (calibration tape / sweep)"), a),
                             (L("Record → Repro (noise / stepped)", "Record → Repro (noise / stepped)"), b)])


def flutter_page(state):
    return PanelHost(state, [("Flutter", FlutterPanel(_Shim(state), "flutter"))])


# =============================================================================== meters
class MetersPage(QWidget):
    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        left = QVBoxLayout()
        self.head = LiveText("", lines=1, boxed=True)
        left.addWidget(self.head)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([L("Track", "Track"), "dBu", "VU (re OL)", "dBFS", "THD %", "H3 %", L("Pha °", "Phase °")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        left.addWidget(self.table, 1)
        self.meters_box = QVBoxLayout()
        left.addLayout(self.meters_box)
        self.meters: list[LevelMeter] = []
        lw = QWidget()
        lw.setLayout(left)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(lw)
        self.phase = PhasePane(state.settings)
        split.addWidget(self.phase)
        split.setSizes([700, 420])
        root.addWidget(split)
        state.frame.connect(self._frame)
        self.hist: dict[int, tuple[float, list[float]]] = {}

    def _frame(self, fr):
        if not self.isVisible():
            return
        s = self.state.setup
        names = s.track_names()
        n = min(len(fr.ch), len(names))
        if self.table.rowCount() != n:
            self.table.setRowCount(n)
            for m in self.meters:
                m.setParent(None)
            self.meters = []
            for i in range(n):
                m = LevelMeter(names[i])
                self.meters.append(m)
                self.meters_box.addWidget(m)
            self.phase.set_tracks(names[:n])
        self.head.setText((f"<b style='font-size:18px'>{fr.freq:,.1f} Hz</b>" if fr.valid else L("Không có tone rõ ràng",
                          "No clear tone")) + f" · 0 VU = {nz(s.ol_dbu, 1):+.1f} dBu = {s.op_flux} nWb/m")
        for i in range(n):
            c = fr.ch[i]
            dbu = self.state.dbu(i, c.level_dbfs if fr.valid else c.rms_dbfs)
            tone = fr.valid                      # THD, H3 and phase only mean something on a clear tone
            vals = [names[i], f"{nz(dbu, 2):+.2f}", sgn(dbu - s.ol_dbu, 2),
                    f"{c.level_dbfs:.2f}" if tone else f"{c.rms_dbfs:.2f}",
                    f"{c.thd_pct:.2f}" if tone else "—", f"{c.h3_pct:.2f}" if tone else "—",
                    "ref" if i == s.ref_track else (sgn(c.phase_deg, 1) if tone else "—")]
            for k, t in enumerate(vals):
                it = self.table.item(i, k)
                if it is None:
                    it = QTableWidgetItem()
                    self.table.setItem(i, k, it)
                it.setText(t)
                if k == 0:
                    it.setForeground(QColor(track_color(i)))
            self.meters[i].set_level(c.rms_dbfs)
            if fr.valid:
                self.hist[i] = (fr.freq, c.phase_deg)
        if n > 1:
            k = min(self.phase.other_track(), n - 1)
            lbl = f"{names[s.ref_track]} ↔ {names[k]}"
            if not self.phase.set_xy_tone(fr, s.ref_track, k, lbl):
                x = self.state.track_data(480)
                if x is not None and x.shape[1] > k:
                    self.phase.set_xy(x[:, s.ref_track], x[:, k], lbl)
        # phase response: keep one point per tone frequency seen
        if fr.valid and len(fr.ch) > 1:
            if not hasattr(self, "_pts"):
                self._pts = {}
            key = round(np.log2(fr.freq) * 24)
            self._pts[key] = (fr.freq, [c.phase_deg for c in fr.ch])
            ks = sorted(self._pts)
            f = np.array([self._pts[q][0] for q in ks])
            for i in range(len(fr.ch)):
                ph = np.array([self._pts[q][1][i] if i < len(self._pts[q][1]) else np.nan for q in ks])
                self.phase.plot.set_trace(f"t{i}", f, ph, track_color(i), 1.6, name=names[i] if i < len(names) else str(i))


# =============================================================================== generator
class GeneratorPage(QWidget):
    FREQS = [31.5, 40, 50, 63, 100, 125, 250, 315, 500, 700, 1000, 2000, 3000, 3150, 4000, 5000, 6300, 8000, 10000,
             12500, 15000, 16000, 20000]

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        c, cv = card()
        cv.addWidget(section(L("Máy phát tín hiệu (đã hiệu chuẩn dBu)", "Signal generator (dBu-calibrated)")))
        self.kind = combo([(L("Sine", "Sine"), "sine"), (L("Pink noise (tuần hoàn)", "Pink noise (periodic)"), "pink")])
        cv.addWidget(row(L("Tín hiệu", "Signal"), self.kind))
        self.freq = combo([(f"{f:g} Hz", float(f)) for f in self.FREQS], 1000.0)
        self.freq.setEditable(False)
        cv.addWidget(row(L("Tần số", "Frequency"), self.freq))
        self.level = dbl_spin(0.0, -40.0, 15.0, " dB re OL", 1, 1.0)
        cv.addWidget(row(L("Mức", "Level"), self.level))
        self.tracks = combo([(L("Mọi track", "All tracks"), "all"), (L("Chỉ track tham chiếu", "Reference track only"), "ref")])
        cv.addWidget(row(L("Số track", "Tracks"), self.tracks))
        self.out = hint("")
        cv.addWidget(self.out)
        h = QHBoxLayout()
        self.b_play = QPushButton(L("▶ Phát", "▶ Play"))
        self.b_play.setObjectName("Primary")
        self.b_stop = QPushButton(L("■ Dừng", "■ Stop"))
        self.b_stop.setObjectName("Stop")
        h.addWidget(self.b_play)
        h.addWidget(self.b_stop)
        self.status = QLabel("")
        h.addWidget(self.status)
        h.addStretch(1)
        cv.addLayout(h)
        v.addWidget(c)
        v.addWidget(hint(L("Mức tính theo operating level: 0 dB re OL = mức line ở 0 VU (vd. +4 dBu). Băng ở 7½ ips trở xuống: "
                           "thử HF ở −10 / −20 dB để tránh bão hoà.",
                           "Levels are relative to the operating level: 0 dB re OL = line level at 0 VU (e.g. +4 dBu). At "
                           "7½ ips and below test HF at −10 / −20 dB to avoid saturation.")))
        v.addStretch(1)
        self.b_play.clicked.connect(self._play)
        self.b_stop.clicked.connect(lambda: self.state.stop_gen())
        for w in (self.level, ):
            w.valueChanged.connect(self._text)
        self.freq.currentIndexChanged.connect(self._live)
        self.level.valueChanged.connect(self._live)
        self._text()
        self._st_timer = QTimer(self)
        self._st_timer.setInterval(400)
        self._st_timer.timeout.connect(self._status)
        self._st_timer.start()

    def _status(self):
        """Show whether the generator is sending (Play / Stop look the same otherwise)."""
        if not self.isVisible():
            return
        on = self.state.owner == "gen" and self.state.engine is not None and self.state.engine.source is not None
        self.status.setText(f"<span style='color:{theme.CHANNEL}'>● {L('Đang phát', 'Playing')}</span>" if on else
                            f"<span style='color:{theme.MUTED}'>○ {L('Đã dừng', 'Stopped')}</span>")

    def _tracks(self):
        return None if self.tracks.currentData() == "all" else [self.state.setup.ref_track]

    def _text(self, *_):
        s = self.state.setup
        dbu = s.ol_dbu + self.level.value()
        lv = [v + self.level.value() for v in self.state.out_dbfs_at_ol(self._tracks())]
        self.out.setText(f"→ <b>{nz(dbu, 1):+.1f} dBu</b> " + L("vào máy", "into the machine") +
                         (f" · {min(lv):.1f} dBFS" if lv else ""))

    def _play(self):
        if self.kind.currentData() == "sine":
            self.state.play_tone(self.freq.currentData(), self.level.value(), self._tracks(), owner="gen")
        else:
            self.state.play_noise(self.level.value(), self._tracks(), owner="gen")

    def _live(self, *_):
        self._text()
        eng = self.state.engine
        if eng is not None and self.state.owner == "gen" and isinstance(eng.source, audio.SineSource):
            self._play()

    def shutdown(self):
        self.state.stop_gen("gen")


# =============================================================================== library
class LibraryPage(QWidget):
    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        tabs = QTabWidget()
        # machines
        t = QTableWidget(len(machines.MACHINES), 8)
        t.setHorizontalHeaderLabels([L("Máy", "Machine"), L("Nhóm", "Group"), L("Định dạng", "Formats"),
                                     L("Tốc độ (ips)", "Speeds (ips)"), "EQ", L("Đầu", "Heads"), "I/O", L("Ghi chú", "Notes")])
        for i, m in enumerate(machines.MACHINES):
            vals = [m.name, L(*machines.CATEGORIES[m.category]), ", ".join(S.FORMAT_BY_KEY[f][1] for f in m.formats),
                    ", ".join(f"{x:g}" for x in m.speeds), ", ".join(m.eqs),
                    {"3": "3", "2": "2", "play": L("chỉ phát", "play only")}[m.heads],
                    "+4 dBu" if m.io == "+4" else "−10 dBV", L(m.note_vi, m.note_en)]
            for k, val in enumerate(vals):
                t.setItem(i, k, _OrderedItem(val, i) if k == 0 else QTableWidgetItem(val))
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        t.horizontalHeader().setStretchLastSection(True)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.horizontalHeader().setSortIndicator(0, Qt.SortOrder.AscendingOrder)   # open A–Z (Qt's default is Z–A)
        t.setSortingEnabled(True)
        tabs.addTab(t, L("Máy băng", "Tape machines"))
        # MRL
        w = QWidget()
        wv = QVBoxLayout(w)
        wv.addWidget(hint(L(
            "<b>Chọn băng hiệu chuẩn</b>: bề rộng (¼\" ½\" 1\" 2\") · tốc độ · EQ (NAB / IEC1=CCIR cho 7½–15 ips, AES cho 30 ips) · "
            "fluxivity (200, 250, G320, 355; 500 theo đặt hàng) · loại (multifrequency ~13 tone, ngắn 2–6 tone, flutter "
            "3150 Hz). G320 = 320 nWb/m theo đo lường Đức cũ ≈ 290 nWb/m ANSI. ½\" trở lên thường có bù fringing. "
            "Tờ hướng dẫn kèm băng là chuẩn cuối cùng (mức phần đáp tuyến, thứ tự tone). Mã MRL 6 ký tự bất kỳ (vd. 21J403) "
            "gõ vào ô Mã catalog ở Máy & băng: app tự điền băng và biết thứ tự các tone.",
            "<b>Choosing a calibration tape</b>: width (¼\" ½\" 1\" 2\") · speed · EQ (NAB / IEC1=CCIR for 7½–15 ips, AES for 30 ips) · "
            "fluxivity (200, 250, G320, 355; 500 on request) · type (multifrequency ~13 tones, short 2–6 tones, flutter "
            "3150 Hz). G320 = 320 nWb/m by the old German measurement ≈ 290 nWb/m ANSI. ½\" and wider are usually "
            "fringing-compensated. The sheet that comes with the tape is authoritative (section levels, tone order). Type "
            "any MRL 6-character number (e.g. 21J403) under Catalog no. in Machine & tapes: the app fills in the tape and "
            "knows the order of its tones.")))
        t2 = QTableWidget(len(tapes.EXAMPLES), 7)
        t2.setHorizontalHeaderLabels([L("Mã", "Catalog"), L("Bề rộng", "Width"), "ips", "EQ", "nWb/m", L("Loại", "Type"),
                                      "Fringing"])
        for i, e in enumerate(tapes.EXAMPLES):
            for k, val in enumerate((e[0], e[1], f"{e[2]:g}", e[3], e[4], e[5], "✓" if e[7] else "—")):
                t2.setItem(i, k, QTableWidgetItem(val))
        t2.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t2.verticalHeader().setVisible(False)
        wv.addWidget(t2)
        t3 = QTableWidget(len(S.FLUXIVITIES), 3)
        t3.setHorizontalHeaderLabels([L("Fluxivity", "Fluxivity"), L("dB so với 185", "dB re 185"), L("Dùng cho", "Typical use")])
        uses = {"185": "NAB / Ampex 1960s", "200": "DIN / IEC", "250": L("+3, phổ biến", "+3, common"),
                "G320": "DIN (≈ 290 ANSI)", "355": L("+6, băng hiện đại (SM900 / ATR)", "+6, modern tape (SM900 / ATR)"),
                "500": "+9"}
        for i, f in enumerate(S.FLUXIVITIES):
            for k, val in enumerate((f + " nWb/m", f"{nz(S.flux_db(f), 1):+.1f}", uses.get(f, ""))):
                t3.setItem(i, k, QTableWidgetItem(val))
        t3.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t3.verticalHeader().setVisible(False)
        wv.addWidget(t3)
        tabs.addTab(w, L("Băng hiệu chuẩn && fluxivity", "calibration tapes && fluxivity"))
        # blank stocks
        t4 = QTableWidget(len(tapes.BLANKS), 4)
        t4.setHorizontalHeaderLabels([L("Băng trắng", "Blank tape"), "Overbias @10k 15 ips", L("Mức thường dùng", "Typical OL"),
                                      L("Nguồn", "Source")])
        for i, b in enumerate(tapes.BLANKS):
            for k, val in enumerate((b.name, f"{b.overbias_15:.1f} dB", b.op_flux + " nWb/m", b.source)):
                t4.setItem(i, k, QTableWidgetItem(val))
        t4.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t4.verticalHeader().setVisible(False)
        tabs.addTab(t4, L("Băng trắng && bias", "Blank tape && bias"))
        v.addWidget(tabs)


# =============================================================================== audio
RATES = [44100, 48000, 88200, 96000]
BUFFERS = [(L("Tự động", "Auto"), 0), ("256", 256), ("512", 512), ("1024", 1024), ("2048", 2048), ("4096", 4096)]


class AudioPage(QWidget):
    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self._loading = False
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        left, lv = card()
        lv.addWidget(section(L("Driver & thiết bị", "Driver & device")))
        self.api = QComboBox()
        lv.addWidget(row(L("Driver (host API)", "Driver (host API)"), self.api, L("macOS: Core Audio. Windows: ASIO (interface pro), WASAPI, MME. Linux: JACK / PipeWire, ALSA.",
                                                         "macOS: Core Audio. Windows: ASIO (pro interfaces), WASAPI, MME. Linux: JACK / PipeWire, ALSA.")))
        self.in_dev = QComboBox()
        self.out_dev = QComboBox()
        lv.addWidget(row(L("Ngõ vào", "Input"), self.in_dev))
        lv.addWidget(row(L("Ngõ ra", "Output"), self.out_dev))
        self.rate = combo([(L("Theo interface", "Interface rate"), 0)] + [(f"{r / 1000:g} kHz", r) for r in RATES],
                          state.cfg.fs)
        self.buf = combo(BUFFERS, state.cfg.blocksize)
        lv.addWidget(row(L("Tần số lấy mẫu", "Sample rate"), self.rate))
        lv.addWidget(hint(L("‘Theo interface’ dùng tần số đang đặt trên interface — nhiều interface USB chỉ đổi được trong "
                           "bảng điều khiển của nó hoặc Audio MIDI Setup (Mac); đổi xong bấm Quét lại. 88,2 / 96 kHz: "
                           "đáp tuyến đo tới 35 kHz.",
                           "‘Interface rate’ uses the rate set on the interface — many USB interfaces can only be switched "
                           "in their own control panel or Audio MIDI Setup (Mac); press Rescan after changing it. "
                           "88.2 / 96 kHz: responses are measured up to 35 kHz.")))
        lv.addWidget(row(L("Bộ đệm (buffer)", "Buffer"), self.buf))
        self.n_in = int_spin(state.cfg.n_in, 1, 64)
        self.n_out = int_spin(state.cfg.n_out, 1, 64)
        lv.addWidget(row(L("Số kênh vào mở", "Inputs to open"), self.n_in))
        lv.addWidget(row(L("Số kênh ra mở", "Outputs to open"), self.n_out))
        h = QHBoxLayout()
        self.b_apply = QPushButton(L("Áp dụng && mở", "Apply && open"))
        self.b_apply.setObjectName("Primary")
        self.b_refresh = QPushButton(L("Quét lại", "Rescan"))
        self.b_close = QPushButton(L("Đóng", "Close"))
        for b in (self.b_apply, self.b_refresh, self.b_close):
            h.addWidget(b)
        lv.addLayout(h)
        self.status = QLabel()
        self.status.setObjectName("Readout")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        lv.addWidget(self.status)
        lv.addStretch(1)
        right, rv = card()
        rv.addWidget(section(L("Mức ngõ vào", "Input levels")))
        self.mbox = QVBoxLayout()
        rv.addLayout(self.mbox)
        self.meters: list[LevelMeter] = []
        rv.addWidget(section(L("Đấu nối", "Hook-up")))
        rv.addWidget(hint(L(
            "Ngõ ra của máy băng (repro / line out, theo từng track) → ngõ vào interface. Ngõ ra interface → ngõ vào line của "
            "máy. Dùng cáp cân bằng cho máy pro (+4 dBu). Hiệu chuẩn mức dBu ở bước 3 của wizard. "
            "<b>Demo</b>: máy băng giả lập có băng hiệu chuẩn, băng flutter, băng trắng và chiết áp ảo (bảng bên phải).",
            "Machine outputs (repro / line out, one per track) → interface inputs. Interface outputs → machine line inputs. "
            "Use balanced cables for pro machines (+4 dBu). Calibrate dBu levels in wizard step 3. "
            "<b>Demo</b>: a simulated machine with a calibration tape, a flutter tape, blank tape and virtual pots (right-hand panel).")))
        rv.addStretch(1)
        root.addWidget(left, 1)
        root.addWidget(right, 1)
        self.api.currentIndexChanged.connect(self._api_changed)
        self.b_apply.clicked.connect(self.apply)
        self.b_refresh.clicked.connect(self.rescan)
        self.b_close.clicked.connect(self._close)
        state.engineChanged.connect(self._status)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._meters)
        self.timer.start()
        self.populate()
        self._status()

    def rescan(self):
        """Restart PortAudio (new devices, a rate changed on the interface), then reopen what was open."""
        was = self.state.engine is not None and not self.state.is_demo
        if was:
            self.state.stop_engine()
        audio.rescan()
        self.populate()
        if was:
            self.state.start_engine()
        self._status()

    def populate(self):
        self._loading = True
        self.api.clear()
        for a in audio.host_apis():
            self.api.addItem(audio.shown(a), a)
        i = self.api.findData(self.state.cfg.api)
        self.api.setCurrentIndex(i if i >= 0 else 0)
        self._loading = False
        self._api_changed()

    def _api_changed(self, *_):
        if self._loading:
            return
        api = self.api.currentData()
        devs = audio.devices(api) if api else []
        self.in_dev.clear()
        self.out_dev.clear()
        for d in devs:
            if d.max_in > 0:
                self.in_dev.addItem(f"{audio.shown(d.name)}  ({d.max_in} in)", d)
            if d.max_out > 0:
                self.out_dev.addItem(f"{audio.shown(d.name)}  ({d.max_out} out)", d)
        cfg = self.state.cfg
        for cb, name in ((self.in_dev, cfg.in_name), (self.out_dev, cfg.out_name)):
            for k in range(cb.count()):
                if cb.itemData(k).name == name:
                    cb.setCurrentIndex(k)

    def apply(self):
        di, do = self.in_dev.currentData(), self.out_dev.currentData()
        if di is None or do is None:
            return
        cfg = audio.AudioConfig(api=self.api.currentData(), in_name=di.name, out_name=do.name,
                                fs=int(self.rate.currentData()), blocksize=int(self.buf.currentData()),
                                n_in=min(self.n_in.value(), di.max_in), n_out=min(self.n_out.value(), do.max_out))
        ok, msg = self.state.start_engine(cfg)
        if not ok:
            self.status.setText(f"<span style='color:{theme.DANGER}'>{msg}</span>")

    def _close(self):
        self.state.stop_engine()
        self.state.engineChanged.emit()

    def _status(self):
        eng = self.state.engine
        cfg = self.state.cfg
        if eng is None:
            self.status.setText(L("Chưa mở thiết bị.", "No device open."))
        else:
            rate = f"{int(eng.fs)} Hz" + (L(" (theo interface)", " (interface rate)") if not cfg.fs else "")
            if getattr(eng, "device_fs", eng.fs) != eng.fs:
                rate += " · " + L(f"thiết bị chạy {eng.device_fs / 1000:g} kHz (hệ điều hành chuyển đổi)",
                                  f"device runs at {eng.device_fs / 1000:g} kHz (converted by the OS)")
            self.status.setText(f"<b>{audio.shown(cfg.api)}</b><br>{audio.shown(cfg.in_name)} → {audio.shown(cfg.out_name)}<br>{rate} · "
                                f"{eng.n_in} in / {eng.n_out} out · {L('độ trễ', 'latency')} in {eng.latency_io()[0] * 1000:.0f} ms + "
                                f"out {eng.latency_io()[1] * 1000:.0f} ms")

    def _meters(self):
        eng = self.state.engine
        if eng is None or not self.isVisible():
            return
        p, _ = eng.meters()
        n = len(p)
        if len(self.meters) != n:
            for m in self.meters:
                m.setParent(None)
            self.meters = [LevelMeter(f"In {i + 1}") for i in range(n)]
            for m in self.meters[:24]:
                self.mbox.addWidget(m)
        for m, v in zip(self.meters, p):
            m.set_level(20 * np.log10(max(float(v), 1e-6)))


# =============================================================================== log
class LogPage(QWidget):
    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        pa = audio.sd.get_portaudio_version()[1] if audio.sd is not None else L("không có", "not available")
        about = QLabel(f"<b style='font-size:16px'>{APP_NAME}</b> {VERSION} — "
                       + L("cân chỉnh máy băng cối analog với băng hiệu chuẩn (NAB / CCIR)",
                           "analog tape machine alignment with calibration tapes (NAB / CCIR)") +
                       f"<br>{L('Thiết kế &amp; phát triển', 'Designed &amp; developed by')} {AUTHOR} · {COMPANY} · "
                       f"<i style='color:{theme.ACCENT_TEXT}'>{SLOGAN}</i><br>"
                       f"<span style='color:{theme.MUTED}'>PortAudio: {pa}</span>")
        about.setText(theme.sz(about.text()))
        about.setTextFormat(Qt.TextFormat.RichText)
        about.setWordWrap(True)
        v.addWidget(about)
        h = QHBoxLayout()
        b1 = QPushButton(L("Mở thư mục dữ liệu", "Open data folder"))
        b1.clicked.connect(lambda: open_folder(state.docs_dir()))
        b2 = QPushButton(L("Xoá nhật ký", "Clear log"))
        h.addWidget(b1)
        h.addWidget(b2)
        h.addStretch(1)
        v.addLayout(h)
        # updates (filled in by attach_updates)
        u = QHBoxLayout()
        self.b_update = QPushButton(L("⟳  Kiểm tra cập nhật", "⟳  Check for updates"))
        self.b_update.setEnabled(False)
        self.c_auto = QCheckBox(L("Tự kiểm tra bản mới (tối đa 2 lần/ngày)",
                                  "Check for updates automatically (at most twice a day)"))
        self.upd_lbl = QLabel("")
        self.upd_lbl.setObjectName("Muted")
        u.addWidget(self.b_update)
        u.addWidget(self.c_auto)
        u.addSpacing(10)
        u.addWidget(self.upd_lbl, 1)
        v.addLayout(u)
        self.updates = None
        self.txt = QPlainTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setMaximumBlockCount(5000)
        v.addWidget(self.txt, 1)
        b2.clicked.connect(self.txt.clear)
        state.log.connect(self.add)

    def attach_updates(self, ctl):
        self.updates = ctl
        self.b_update.setEnabled(True)
        self.b_update.clicked.connect(self._check_updates)
        self.c_auto.setChecked(ctl.auto_enabled())
        self.c_auto.toggled.connect(ctl.set_auto)
        self.upd_lbl.setText(ctl.last_check_text())
        ctl.sig.status.connect(self.upd_lbl.setText)
        ctl.sig.busy.connect(lambda b: self.b_update.setEnabled(not b))

    def _check_updates(self):
        if self.updates is not None:
            self.updates.button_clicked()

    def add(self, s: str):
        self.txt.appendPlainText(f"{time.strftime('%H:%M:%S')}  {s}")
