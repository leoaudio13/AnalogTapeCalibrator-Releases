"""Application state shared by all pages: settings, audio engine, alignment set-up, level calibration, live analysis,
generator helpers, the alignment session and the demo machine."""
from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QSettings, QStandardPaths, QTimer, Signal

from .. import APP_NAME, COMPANY, analysis as A, audio, session as SS, tapeprog as TP
from ..i18n import L
from ..setup import AlignSetup, LevelCal
from ..tapesim import SIM_IFACE_DBU, TapeSimEngine


def make_settings() -> QSettings:
    """App settings; tests point ATC_SETTINGS_INI at a temp file so the user's settings are never touched."""
    ini = os.environ.get("ATC_SETTINGS_INI")
    if ini:
        return QSettings(ini, QSettings.Format.IniFormat)
    return QSettings(COMPANY, APP_NAME)


class AppState(QObject):
    log = Signal(str)
    engineChanged = Signal()
    setupChanged = Signal()
    calChanged = Signal()
    frame = Signal(object)           # analysis.ToneFrame of the mapped tracks, ~10×/s
    sessionChanged = Signal()
    tapeSection = Signal(int)        # the calibration-tape section now playing changed (index in the tape program)
    mapsChanged = Signal()           # an adjustment map (photo + markers) was saved, imported or exported

    BLOCK = 16384          # long window: only used for tones below ~150 Hz (frequency resolution)
    FAST_S = 0.17          # analysis window for everything else (≈ 8192 samples at 48 kHz)
    TICK_MS = 50           # live analysis / display rate (20 updates per second)

    def __init__(self):
        super().__init__()
        self.settings = make_settings()
        self.cfg = self._load_cfg()
        self.engine: audio.EngineBase | None = None
        self.setup = self._load_setup()
        self.cal = self._load_cal()
        self.session = SS.Session(self.setup, self.cal)
        self.tracker = A.ToneTracker()
        self.follower: TP.TapeFollower | None = None   # which calibration-tape section is playing (repro steps)
        self.follow_active = False                      # fed only while a repro step that uses the tape is shown
        self._prog_sig = None
        self.rebuild_follower()
        self.last_frame: A.ToneFrame | None = None
        self.analysis_block = self.BLOCK
        self.owner = ""                  # who drives the generator ("wizard", "gen", …)
        self.timer = QTimer(self)
        self.timer.setInterval(self.TICK_MS)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self.paused = False
        self.clip_at = -1e9
        self._cert_cache = None
        self._refresh_cert()
        self.calChanged.connect(self._refresh_cert)

    # ------------------------------------------------------------------ persistence
    def _load_cfg(self) -> audio.AudioConfig:
        cfg = audio.AudioConfig()
        raw = self.settings.value("audio/cfg", "")
        if raw:
            try:
                for k, v in json.loads(str(raw)).items():
                    if hasattr(cfg, k):
                        setattr(cfg, k, type(getattr(cfg, k))(v))
            except Exception:  # noqa: BLE001
                pass
        return cfg

    def save_cfg(self):
        self.settings.setValue("audio/cfg", json.dumps(asdict(self.cfg)))

    def _load_setup(self) -> AlignSetup:
        raw = self.settings.value("align/setup", "")
        if raw:
            try:
                return AlignSetup.from_dict(json.loads(str(raw)))
            except Exception:  # noqa: BLE001
                pass
        return AlignSetup()

    def save_setup(self):
        self.settings.setValue("align/setup", json.dumps(self.setup.to_dict()))
        self.session.setup = self.setup
        self.rebuild_follower()
        self.configure_demo()
        self.setupChanged.emit()

    def tape_program(self) -> list:
        return self.setup.cal_tape.program()

    def rebuild_follower(self, force: bool = False):
        """A new follower when the calibration tape's program changed (results kept otherwise)."""
        prog = self.tape_program()
        sig = (self.setup.tracks,) + tuple((p.role, p.freq, p.dur, p.level_db) for p in prog)
        if not force and sig == self._prog_sig and (self.follower is not None or not prog):
            return
        self._prog_sig = sig
        self.follower = TP.TapeFollower(prog) if prog else None

    def _load_cal(self) -> LevelCal:
        c = LevelCal()
        try:
            c.update_from(json.loads(str(self.settings.value("audio/levelcal", "{}"))))
        except Exception:  # noqa: BLE001
            pass
        return c

    def save_cal(self):
        self.settings.setValue("audio/levelcal", json.dumps(self.cal.to_dict()))
        self.session.cal = self.cal
        if self.is_demo:
            self.engine.pad_db = self.cal.pad_db          # the demo "has" the pad the user says is fitted
        self.calChanged.emit()

    def save_cal_quiet(self):
        self.settings.setValue("audio/levelcal", json.dumps(self.cal.to_dict()))

    # ------------------------------------------------------------------ restart (language change) keeps the session
    def _restart_file(self) -> Path:
        return self.docs_dir() / ".restart-session.atcal"

    def save_restart_session(self):
        try:
            self.session.setup = self.setup
            self.session.save(self._restart_file())
        except OSError:
            pass

    def restore_restart_session(self) -> bool:
        """After a restart for a language change: take back the measurements of the session that was open."""
        f = self._restart_file()
        if not f.exists():
            return False
        try:
            import time as _t
            fresh = _t.time() - f.stat().st_mtime < 600
            old = SS.Session.load(f) if fresh else None
        except Exception:  # noqa: BLE001
            old = None
        try:
            f.unlink()
        except OSError:
            pass
        if old is None:
            return False
        self.session.records, self.session.curves = old.records, old.curves
        self.session.extras, self.session.created = old.extras, old.created
        return True

    def docs_dir(self) -> Path:
        base = os.environ.get("ATC_DOCS_DIR") or \
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or str(Path.home())
        p = Path(base) / APP_NAME
        try:
            (p / "Sessions").mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return p

    # ------------------------------------------------------------------ engine
    def start_engine(self, cfg: audio.AudioConfig | None = None) -> tuple[bool, str]:
        if cfg is not None:
            self.cfg = cfg
        self.stop_engine()
        if self.cfg.api == audio.DEMO_API:
            self.cfg.n_in = self.cfg.n_out = max(1, min(24, self.setup.tracks))
        eng = audio.make_engine(self.cfg)
        try:
            eng.start()
        except Exception as e:  # noqa: BLE001
            self.engine = None
            self.engineChanged.emit()
            self.log.emit(L("Không mở được soundcard: ", "Could not open the audio device: ") + str(e))
            return False, str(e)
        self.engine = eng
        dev = f"{self.cfg.api}|{self.cfg.in_name}"
        if self.cal.device_changed(dev):
            self.log.emit(L("Interface khác: đã bỏ khớp kênh và chuẩn theo băng của interface trước — đo lại ở bước Hiệu chuẩn mức.",
                            "Different interface: the previous channel match and tape reference were cleared — measure "
                            "them again in Level calibration."))
        self.save_cal_quiet()
        if self.is_demo:
            for i in range(64):
                self.cal.in_dbu[i] = SIM_IFACE_DBU
                self.cal.out_dbu[i] = SIM_IFACE_DBU
            eng.pad_db = self.cal.pad_db
            self.setup.in_map = list(range(self.setup.tracks))
            self.setup.out_map = list(range(self.setup.tracks))
            self.configure_demo()
        self.save_cfg()
        self.log.emit(L("Âm thanh: ", "Audio: ") + f"{audio.shown(self.cfg.api)} · {audio.shown(self.cfg.in_name)} → {audio.shown(self.cfg.out_name)} · "
                      f"{int(eng.fs)} Hz · {eng.n_in} in / {eng.n_out} out")
        self.engineChanged.emit()
        return True, ""

    def stop_engine(self):
        if self.engine is not None:
            try:
                self.engine.stop()
            except Exception:  # noqa: BLE001
                pass
        self.engine = None

    def shutdown(self):
        self.timer.stop()
        self.stop_engine()
        self.settings.sync()

    @property
    def is_demo(self) -> bool:
        return isinstance(self.engine, TapeSimEngine)

    @property
    def sim(self):
        return self.engine.sim if self.is_demo else None

    def configure_demo(self):
        if not self.is_demo:
            return
        s = self.setup
        eng: TapeSimEngine = self.engine
        if eng.sim.tracks != s.tracks:
            eng.set_tracks(s.tracks)
            self.tracker.reset()
        eng.sim.configure(s.tracks, s.ips, s.ol_dbu, s.cal_tape.flux, s.op_flux, s.cal_tape.freq_section_db,
                          s.cal_tape.fringing_comp, s.fmt, s.heads)
        eng.sim.program = self.tape_program() or None        # the demo plays the calibration tape's own program
        for k in s.no_adjust:                                  # a control the machine doesn't have is right as built
            if k in eng.sim.pots and k in eng.sim.ok:
                eng.sim.pots[k] = list(eng.sim.ok[k])

    # ------------------------------------------------------------------ live analysis
    def in_channels(self) -> list[int]:
        n = self.engine.n_in if self.engine else 0
        return [c for c in self.setup.in_map[: self.setup.tracks] if 0 <= c < n]

    def track_data(self, n: int) -> np.ndarray | None:
        eng = self.engine
        if eng is None:
            return None
        blk = eng.read_latest(n)
        if blk is None:
            return None
        chs = self.in_channels()
        if not chs:
            return None
        x = blk[:, chs].astype(float)
        self._check_clip(x)
        return self.correct(x, chs)

    def correct(self, x: np.ndarray, chs: list[int] | None = None) -> np.ndarray:
        """Channel-match correction (gain + delay per input) on mapped-track data."""
        c = self.cal
        if c.match_ref < 0 or x is None or not len(x):
            return x
        chs = self.in_channels() if chs is None else chs
        if c.match_ref not in chs and not any(c.matched(ch) for ch in chs):
            return x
        fs = self.engine.fs if self.engine else 48000.0
        g = [c.match_gain_db(ch) for ch in chs]
        lag = [c.match_lag_us(ch) * 1e-6 * fs for ch in chs]
        if not any(g) and not any(lag):
            return x
        return A.apply_match(x, g, lag)

    def loop_correction(self, track: int, freqs) -> np.ndarray | None:
        """Interface out→in response (DMM certificate self-check) for this track, to remove from record→repro curves."""
        cert = self._cert_cache
        if cert is None:
            return None
        ch = self.setup.in_map[track] if track < len(self.setup.in_map) else track
        return cert.loop_correction(ch, freqs)

    def _refresh_cert(self):
        try:
            self._cert_cache = self.cal.cert()
        except Exception:  # noqa: BLE001
            self._cert_cache = None

    CLIP_DBFS = -0.3

    def _check_clip(self, x: np.ndarray):
        pk = float(np.max(np.abs(x))) if len(x) else 0.0
        if pk >= 10 ** (self.CLIP_DBFS / 20):
            import time as _t
            now = _t.monotonic()
            if now - self.clip_at > 5.0:
                self.log.emit(L("⚠ Ngõ vào interface bị CLIP — dùng pad (−10 / −20 dB) giữa máy và interface.",
                                "⚠ Interface input CLIPPING — use a pad (−10 / −20 dB) between the machine and the interface."))
            self.clip_at = now

    @property
    def clipping(self) -> bool:
        import time as _t
        return _t.monotonic() - self.clip_at < 1.0

    def input_headroom(self) -> tuple[float, float] | None:
        """(highest machine level the inputs take before clipping, level the MOL test needs) in dBu."""
        chs = self.in_channels() or [0]
        if self.cal.relative and not self.cal.rel_ready:
            return None
        top = min(self.cal.in_cal(ch) for ch in chs) + self.CLIP_DBFS
        return top, self.setup.ol_dbu + self.MOL_MARGIN_DB

    MOL_MARGIN_DB = 16.0          # the MOL sweep drives the machine up to ≈ OL + 15 dB

    def _tick(self):
        if self.paused or self.engine is None:
            return
        x = self.track_data(self.block_size())
        if x is None:
            return
        ref = min(self.setup.ref_track, x.shape[1] - 1)
        t = self.engine.total / self.engine.fs
        fr = A.analyze_block(x, self.engine.fs, ref, t=t)
        self.last_frame = fr
        self.tracker.push(fr)
        fo = self.follower
        if fo is not None and self.follow_active:
            n = fo.block_n(self.engine.fs)
            xl = x if n <= len(x) else self.track_data(n)
            if fo.feed(x, self.engine.fs, t, ref, xl):
                self.tapeSection.emit(fo.cur)
        self.frame.emit(fr)

    def block_size(self) -> int:
        """Short window (fast meters / phase) unless the current tone is low (needs frequency resolution)."""
        fs = self.engine.fs if self.engine else 48000.0
        fast = 1 << int(round(np.log2(self.FAST_S * fs)))
        lf = self.last_frame
        if lf is not None and lf.valid and lf.freq < 150.0:
            return max(fast, int(self.analysis_block * fs / 48000.0))
        return fast

    def dbu(self, track: int, dbfs: float) -> float:
        ch = self.setup.in_map[track] if track < len(self.setup.in_map) else track
        return self.cal.to_dbu(dbfs, ch)

    # ------------------------------------------------------------------ generator
    def out_channels(self, tracks: list[int] | None = None) -> list[int]:
        n = self.engine.n_out if self.engine else 0
        idx = range(self.setup.tracks) if tracks is None else tracks
        return [self.setup.out_map[i] for i in idx if i < len(self.setup.out_map) and 0 <= self.setup.out_map[i] < n]

    def out_dbfs_at_ol(self, tracks: list[int] | None = None) -> list[float]:
        """Interface output level (dBFS) that puts the machine input at OL (0 VU) for each output channel."""
        return [self.cal.out_dbfs_for(self.setup.ol_dbu, ch) for ch in self.out_channels(tracks)]

    def play_tone(self, freq: float, level_db: float = 0.0, tracks: list[int] | None = None, owner: str = "") -> bool:
        """Sine at `level_db` re OL into the machine inputs (calibrated per output channel)."""
        eng = self.engine
        if eng is None:
            return False
        chs = self.out_channels(tracks)
        lv = [min(self.cfg.gen_level_limit, v + level_db) for v in self.out_dbfs_at_ol(tracks)]
        src = eng.source
        if isinstance(src, audio.SineSource) and not src._stop and src.targets == [[c] for c in chs] \
                and np.allclose(src.amps, [10 ** (v / 20) for v in lv]):
            src.set_freq(freq)
            return True
        eng.set_source(audio.SineSource(freq, 0.0, chs, lv))
        self.owner = owner
        return True

    def play_noise(self, level_db: float = -20.0, tracks: list[int] | None = None, owner: str = "") -> audio.NoiseSource | None:
        eng = self.engine
        if eng is None:
            return None
        chs = self.out_channels(tracks)
        base = self.out_dbfs_at_ol(tracks)
        # period ≈ 0.34 s: short enough for a live view, 2.9 Hz resolution at 48 kHz
        period = 1 << int(round(np.log2(0.34 * eng.fs)))
        src = audio.NoiseSource("pink", min(self.cfg.gen_level_limit - 12, (base[0] if base else -14) + level_db), chs,
                                eng.fs, period=period)
        eng.set_source(src)
        self.owner = owner
        return src

    def play_data(self, data: np.ndarray, tracks: list[int] | None = None, owner: str = "") -> int:
        eng = self.engine
        if eng is None:
            return -1
        chs = self.out_channels(tracks)
        tg = [[c] for c in chs]
        self.owner = owner
        return eng.play_sequence(data[:, : len(tg)], tg)

    def stop_gen(self, owner: str | None = None):
        if self.engine is not None and (owner is None or owner == self.owner or not self.owner):
            self.engine.stop_source()
            self.owner = ""

    # ------------------------------------------------------------------ demo transport
    def demo_tape(self, kind: str, recording: bool | None = None):
        sim = self.sim
        if sim is None:
            return
        sim.tape = kind
        if recording is not None:
            sim.recording = recording and kind == "blank"
        sim.playing = True
        self.tracker.reset()
