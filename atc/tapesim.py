"""Simulated tape machine (Demo): an MRL calibration tape, a flutter tape and a blank tape, with virtual trim pots.

Everything inside is in the 'flux' domain: a sine of peak 1.0 = operating level (0 VU). The machine's analogue
output is OL_dBu at 0 VU; the simulated interface reads/writes +18 dBu at 0 dBFS on every channel.
Pots run 0…100; the correct position of each is hidden (that is what the wizard has to find)."""
from __future__ import annotations

import threading
import time

import numpy as np

from . import standards as S
from .audio import AudioConfig, EngineBase

SIM_IFACE_DBU = 18.0

POT_NAMES = ["rep_level", "rep_hf", "rep_lf", "rec_level", "bias", "rec_hf"]   # per track
HEAD_POTS = ["rep_az", "rec_az", "speed"]                                    # per head / machine
POT_STEP = {"rep_level": 0.1, "rep_hf": 0.08, "rep_lf": 0.06, "rec_level": 0.1, "bias": 0.1, "rec_hf": 0.08,
            "rep_az": 0.25, "rec_az": 0.25, "speed": 0.01}                  # dB, dB, dB, dB, dB-bias, dB, ′, ′, %

HOLD_REF, HOLD_AZ10, HOLD_AZ16, HOLD_FREQ0 = 0, 1, 2, 3          # sections of the simulated MRL tape
MRL_FREQ_SECTION = [1000, 20000, 16000, 12500, 10000, 8000, 6300, 4000, 2000, 1000, 500, 250, 125, 63, 31.5]


def hf_shape(f):
    r = (np.asarray(f, float) / 10000.0) ** 2
    return 2 * r / (1 + r)


def lf_shape(f):
    return 1.0 / (1.0 + (np.asarray(f, float) / 90.0) ** 2)


def head_bump(f, ips):
    """Classic repro head bump: +1 dB around a speed-dependent frequency, dip below."""
    f = np.maximum(np.asarray(f, float), 1.0)
    fb = 3.3 * ips                            # ≈ 50 Hz at 15 ips
    x = np.log2(f / fb)
    return 1.0 * np.exp(-(x / 0.6) ** 2) - 2.5 * np.exp(-((x + 1.3) / 0.6) ** 2)


class TapeSim:
    """The analogue machine (no audio I/O)."""

    def __init__(self, tracks: int = 2, fs: float = 48000.0, seed: int = 5):
        self.fs = fs
        self.rng = np.random.default_rng(seed)
        self.tracks = tracks
        self.ips = 15.0
        self.ol_dbu = 4.0
        self.mrl_db = S.flux_db("250") - S.flux_db("355")   # MRL reference re operating level
        self.section_db = 0.0
        self.fringing = 0.0                                  # dB of LF fringing boost (uncompensated full-track tape)
        self.span_mm = S.track_span_mm("q_2t_nab")
        self.heads = "3"
        self.tape = "mrl"                                    # "mrl" | "flutter" | "blank"
        self.recording = False
        self.playing = True
        self.noise_db = -66.0
        self.hold: int | None = None                         # loop one MRL section (index in _mrl_plan), None = whole tape
        self.program = None                                  # tapeprog sections of the calibration tape (None = legacy plan)
        self.prog_scale = 0.25                               # demo: tones play at ¼ of their real length
        self.min_tone = 1.5                                  # … but at least this long (s)
        self.gap = 1.2                                       # gap between sections (voice announcement), program tapes
        self.voice = True                                    # voice-like announcements in the gaps (program tapes)
        self.hum_db: float | None = None                     # mains hum (50 + 150 Hz) re OL, None = none
        self.ok: dict[str, list[float]] = {}
        self.pots: dict[str, list[float]] = {}
        self._make_pots()
        self.t = 0.0
        # record path state
        self._fir = None
        self._fir_dirty = True
        self._ola = None
        self._delay = None
        self._dlen = -1
        self._dpos = 0
        self.memory = None                                   # 2-head machines: recorded flux
        self.mem_pos = 0
        self.mem_len = 0

    # ------------------------------------------------------------------ pots
    def _make_pots(self):
        r = np.random.default_rng(42)
        n = self.tracks
        self.ok = {k: list(np.round(r.uniform(35, 65, n), 1)) for k in POT_NAMES}
        self.ok.update({k: [float(np.round(r.uniform(40, 60), 1))] for k in HEAD_POTS})
        # factory "mis-alignment" the wizard has to fix
        start_off = {"rep_level": (8, 14), "rep_hf": (-20, 18), "rep_lf": (6, 10), "rec_level": (-12, 16),
                     "bias": (-15, -8), "rec_hf": (14, -22)}
        self.pots = {}
        for k in POT_NAMES:
            a, b = start_off[k]
            offs = np.linspace(a, b, n) if n > 1 else [a]
            self.pots[k] = [float(np.clip(o + d, 0, 100)) for o, d in zip(self.ok[k], offs)]
        self.pots["rep_az"] = [self.ok["rep_az"][0] + 12.0]
        self.pots["rec_az"] = [self.ok["rec_az"][0] - 8.0]
        self.pots["speed"] = [self.ok["speed"][0] + 12.0]
        self._fir_dirty = True

    def err(self, name: str, k: int = 0) -> float:
        p = self.pots[name][min(k, len(self.pots[name]) - 1)]
        o = self.ok[name][min(k, len(self.ok[name]) - 1)]
        return (p - o) * POT_STEP[name]

    def set_pot(self, name: str, k: int, v: float):
        self.pots[name][k] = float(np.clip(v, 0, 100))
        self._fir_dirty = True

    def bias_u(self, k):
        """Bias in dB re the 10 kHz peak (0 = peak). The correct pot gives the speed-scaled 3 dB overbias."""
        return self.err("bias", k) + float(np.sqrt(3.0 * S.overbias_for_speed(3.0, self.ips)))

    # ------------------------------------------------------------------ configuration
    def configure(self, tracks: int, ips: float, ol_dbu: float, mrl_flux: str, op_flux: str, section_db: float,
                  fringing_comp: bool, fmt: str, heads: str):
        if tracks != self.tracks:
            self.tracks = tracks
            self._make_pots()
        self.ips = ips
        self.ol_dbu = ol_dbu
        self.mrl_db = S.flux_db(mrl_flux) - S.flux_db(op_flux)
        self.section_db = section_db
        narrow = S.FORMAT_BY_KEY.get(fmt, S.FORMATS[2])[3] > 1
        self.fringing = 0.0 if (fringing_comp or not narrow) else 2.0
        self.span_mm = S.track_span_mm(fmt) or 3.5
        self.heads = heads
        self._fir_dirty = True
        self._delay = None

    def track_pos(self) -> np.ndarray:
        """Position of each track across the tape (mm), track 0 at 0."""
        n = self.tracks
        return np.linspace(0, self.span_mm, n) if n > 1 else np.zeros(1)

    def tau(self, az_err_arcmin: float) -> np.ndarray:
        """Time offset per track for a head tilted by az_err (positive → later tracks late)."""
        v = self.ips * S.IPS_TO_MS * 1000.0               # mm/s
        return self.track_pos() * np.tan(np.radians(az_err_arcmin / 60.0)) / v

    # ------------------------------------------------------------------ responses
    def repro_resp(self, f, k, fringe=True):
        f = np.asarray(f, float)
        g = self.err("rep_level", k) + self.err("rep_hf", k) * hf_shape(f) + self.err("rep_lf", k) * lf_shape(f)
        if fringe and self.fringing:
            g = g + self.fringing * lf_shape(f * 0.9)
        tau = self.tau(self.err("rep_az"))[k]
        return 10 ** (g / 20) * np.exp(-2j * np.pi * f * tau)

    def _sens(self, f, u):
        """Record sensitivity (dB) vs bias u (dB re the 10 kHz peak): 1 kHz peaks at +3 dB, 10 kHz at 0 dB."""
        upk = np.clip(3.0 * (1 - np.log10(f / 1000.0)), 0.0, 3.5)
        x = u - upk
        return np.where(x > 0, -(x ** 2) / 3.0 * np.clip(f / 10000.0, 0.15, 1.6), -(x ** 2) * 1.0)

    def record_resp(self, f, k):
        f = np.maximum(np.asarray(f, float), 1.0)
        u = self.bias_u(k)
        u_nom = float(np.sqrt(3.0 * S.overbias_for_speed(3.0, self.ips)))
        # the factory record EQ flattens the response at the nominal bias
        g = (self.err("rec_level", k) + self._sens(f, u) - self._sens(f, u_nom) + self.err("rec_hf", k) * hf_shape(f)
             + head_bump(f, self.ips))
        tau = self.tau(self.err("rec_az"))[k]
        return 10 ** (g / 20) * np.exp(-2j * np.pi * f * tau)

    def mol_amp(self, k) -> float:
        """Peak amplitude (re OL) where the 3rd harmonic reaches 3 %: ≈ OL+10 dB at correct bias, lower underbiased."""
        u = self.bias_u(k) - float(np.sqrt(3.0 * S.overbias_for_speed(3.0, self.ips)))
        mol_db = 10.0 - max(0.0, -u) * 1.2 - max(0.0, u - 2.0) * 0.5
        return 10 ** (mol_db / 20)

    # ------------------------------------------------------------------ MRL / flutter tape (analytic)
    def _mrl_plan(self):
        if self.program:
            return [(float(p.freq), float(p.level_db), max(self.min_tone, p.dur * self.prog_scale)) for p in self.program]
        plan = [(1000.0, 0.0, 12.0), (10000.0, 0.0, 10.0), (16000.0, 0.0, 6.0)]
        for f in MRL_FREQ_SECTION:
            plan.append((float(f), self.section_db, 3.0))
        return plan

    def gap_s(self) -> float:
        return self.gap if self.program else 0.4

    def mrl_duration(self) -> float:
        return sum(p[2] + self.gap_s() for p in self._mrl_plan())

    def section_start(self, i: int) -> float:
        """Tape time where section i of the plan starts."""
        return sum(p[2] + self.gap_s() for p in self._mrl_plan()[:i])

    def hold_for(self, freq: float, roles: tuple = ()) -> int | None:
        """Index of the plan section that plays `freq` (first match; with `roles`, the first section with one of
        those roles when the tape has a program)."""
        plan = self._mrl_plan()
        for i, p in enumerate(plan):
            if abs(p[0] - freq) < 1e-6 and (not roles or not self.program or self.program[i].role in roles):
                return i
        return None

    def _voice(self, tt: np.ndarray, gap_i: int) -> np.ndarray:
        """A spoken-announcement stand-in: a gliding harmonic buzz with syllable-rate amplitude."""
        f0 = 120.0 + (gap_i * 37) % 90
        ph = 2 * np.pi * f0 * (tt + 0.04 * np.sin(2 * np.pi * 3.1 * tt) / (2 * np.pi * 3.1) * 6)
        v = sum((0.6 / h) * np.sin(h * ph) for h in range(1, 7))
        env = np.clip(np.sin(2 * np.pi * 3.7 * tt), 0, None) ** 0.5
        return v * env * 10 ** ((self.mrl_db - 8) / 20)

    def speed_factor(self) -> float:
        return 1.0 + self.err("speed") / 100.0

    def _flutter_phase(self, t, f):
        comps = [(0.035, 4.8 * self.ips / 15), (0.012, 0.9 * self.ips / 15), (0.008, 31.0)]
        ph = np.zeros_like(t)
        for d, ff in comps:
            ph += f * (d / 100.0) / ff * -np.cos(2 * np.pi * ff * t)
        return ph

    def render_tape(self, n: int) -> np.ndarray:
        """Machine output in dBu-scaled 'flux' units for the MRL / flutter tape (n, tracks)."""
        fs = self.fs
        t = self.t + np.arange(n) / fs
        out = np.zeros((n, self.tracks))
        sp = self.speed_factor()
        if self.tape == "flutter":
            segs = [(0.0, 1e9, 3150.0, 0.0)]
            tt = t
        else:
            plan = self._mrl_plan()
            if self.hold is not None and 0 <= self.hold < len(plan):
                f, lv, d = plan[self.hold]
                segs = [(0.0, 1e9, f, lv)]
                tt = t
            else:
                dur = self.mrl_duration()
                tt = np.mod(t, dur)
                segs = []
                s0 = 0.0
                gap = self.gap_s()
                for gi, (f, lv, d) in enumerate(plan):
                    segs.append((s0, s0 + d, f, lv))
                    if self.program and self.voice:
                        m = (tt >= s0 + d + 0.15) & (tt < s0 + d + gap - 0.15)
                        if np.any(m):
                            out[m, :] += self._voice(tt[m] - (s0 + d), gi)[:, None]
                    s0 += d + gap
        for s0, s1, f, lv in segs:
            m = (tt >= s0) & (tt < s1)
            if not np.any(m):
                continue
            ts = tt[m] - s0
            fp = f * sp
            amp = 10 ** ((self.mrl_db + lv) / 20)
            for k in range(self.tracks):
                h = self.repro_resp(fp, k)
                tau = np.angle(h) / (2 * np.pi * fp)
                ph = 2 * np.pi * fp * (ts + tau) + self._flutter_phase(t[m], fp)
                out[m, k] = amp * np.abs(h) * np.sin(ph)
        return out

    # ------------------------------------------------------------------ record path (FIR, streaming)
    def _build_fir(self, N=2048):
        f = np.fft.rfftfreq(N, 1 / self.fs)
        H = np.zeros((len(f), self.tracks), complex)
        for k in range(self.tracks):
            H[:, k] = self.record_resp(f, k)
        # fixed bulk delay of N/2 so the FIR is causal around the small azimuth offsets
        H *= np.exp(-2j * np.pi * f * (N / 2) / self.fs)[:, None]
        h = np.fft.irfft(H, N, axis=0) * np.hanning(N)[:, None]
        Hr = np.zeros((len(f), self.tracks), complex)
        for k in range(self.tracks):
            Hr[:, k] = self.repro_resp(f, k, fringe=False)
        Hr *= np.exp(-2j * np.pi * f * (N / 2) / self.fs)[:, None]
        hr = np.fft.irfft(Hr, N, axis=0) * np.hanning(N)[:, None]
        self._fir = (h, hr, N)
        self._fir_dirty = False
        self._ola = [np.zeros((N - 1, self.tracks)), np.zeros((N - 1, self.tracks))]

    def _conv(self, x, which):
        """Streaming overlap-add convolution with FIR `which` (0 = record path, 1 = repro path)."""
        h = self._fir[which]
        N = self._fir[2]
        n = len(x)
        L = 1 << int(np.ceil(np.log2(n + N)))
        y = np.fft.irfft(np.fft.rfft(x, L, axis=0) * np.fft.rfft(h, L, axis=0), L, axis=0)[:n + N - 1]
        tail = self._ola[which]
        if tail.shape != (N - 1, self.tracks):
            tail = np.zeros((N - 1, self.tracks))
        y[:N - 1] += tail
        self._ola[which] = y[n:n + N - 1].copy()
        return y[:n].copy()

    def record_flux(self, x_dbfs: np.ndarray) -> np.ndarray:
        """Interface output (dBFS) → recorded flux on tape (re OL), incl. bias/EQ response and saturation."""
        if self._fir is None or self._fir_dirty:
            self._build_fir()
        flux = x_dbfs * 10 ** ((SIM_IFACE_DBU - self.ol_dbu) / 20)
        y = self._conv(flux, 0)
        for k in range(self.tracks):
            a = self.mol_amp(k) / 0.6
            y[:, k] = a * np.tanh(y[:, k] / a)
        return y

    def play_flux(self, flux: np.ndarray) -> np.ndarray:
        if self._fir is None or self._fir_dirty:
            self._build_fir()
        return self._conv(flux, 1)

    def head_delay_s(self) -> float:
        return 0.05 / (self.ips * S.IPS_TO_MS)          # 50 mm between record and repro head

    # ------------------------------------------------------------------ one block
    def process(self, x_out: np.ndarray) -> np.ndarray:
        """x_out: (n, tracks) interface output → (n, tracks) interface input, both in dBFS units."""
        n = len(x_out)
        noise = self.rng.normal(scale=10 ** (self.noise_db / 20) * np.sqrt(2), size=(n, self.tracks))
        if self.tape in ("mrl", "flutter"):
            y = self.render_tape(n) if self.playing else np.zeros((n, self.tracks))
        elif self.heads == "2":
            y = np.zeros((n, self.tracks))
            if self.recording:
                flux = self.record_flux(x_out)
                self._mem_write(flux)
                y = x_out * 10 ** ((SIM_IFACE_DBU - self.ol_dbu) / 20)   # input monitoring
            elif self.playing and self.memory is not None:
                y = self.play_flux(self._mem_read(n))
        else:
            d = int(self.head_delay_s() * self.fs)
            if self._delay is None or self._dlen != d or self._delay.shape[1] != self.tracks:
                self._delay = np.zeros((max(d, 1) + 8192, self.tracks))
                self._dlen = d
                self._dpos = 0
            flux = self.record_flux(x_out) if self.recording else np.zeros((n, self.tracks))
            buf = self._delay
            L = len(buf)
            idx_w = (self._dpos + d + np.arange(n)) % L
            buf[idx_w] = flux
            idx_r = (self._dpos + np.arange(n)) % L
            fl = buf[idx_r].copy()
            buf[idx_r] = 0
            self._dpos = (self._dpos + n) % L
            y = self.play_flux(fl) if (self.recording or self.playing) else np.zeros((n, self.tracks))
        if self.hum_db is not None:
            th = self.t + np.arange(n) / self.fs
            h = 10 ** (self.hum_db / 20) * (np.sin(2 * np.pi * 50 * th) + 0.5 * np.sin(2 * np.pi * 150 * th + 0.3))
            y = y + h[:, None]
        self.t += n / self.fs
        y = y + noise * (1.0 if self.tape != "blank" or self.recording or self.playing else 0.1)
        return y * 10 ** ((self.ol_dbu - SIM_IFACE_DBU) / 20)

    # ------------------------------------------------------------------ 2-head tape memory
    def _mem_write(self, flux):
        if self.memory is None:
            secs = 150 if self.tracks <= 4 else 40
            self.memory = np.zeros((int(secs * self.fs), self.tracks), np.float32)
        n = len(flux)
        end = min(len(self.memory), self.mem_pos + n)
        self.memory[self.mem_pos:end] = flux[:end - self.mem_pos]
        self.mem_pos = end
        self.mem_len = max(self.mem_len, end)

    def _mem_read(self, n):
        out = np.zeros((n, self.tracks))
        if self.memory is None:
            return out
        end = min(self.mem_len, self.mem_pos + n)
        k = max(0, end - self.mem_pos)
        out[:k] = self.memory[self.mem_pos:end]
        self.mem_pos += n
        if self.mem_pos >= self.mem_len:
            self.playing = False
        return out

    def rewind(self):
        self.mem_pos = 0

    def erase(self):
        self.memory = None
        self.mem_pos = self.mem_len = 0


class TapeSimEngine(EngineBase):
    """Engine that feeds the interface outputs into the simulated machine and returns its outputs."""

    BLOCK = 1024

    def __init__(self, cfg: AudioConfig, realtime: bool = True):
        super().__init__(cfg)
        self.fs = 96000.0 if cfg.fs >= 88200 else 48000.0     # the demo interface runs at 48 kHz unless 88.2 / 96 is chosen
        self.device_fs = self.fs
        tracks = max(1, min(24, cfg.n_in))
        self.n_out = tracks
        self.sim = TapeSim(tracks, self.fs)
        self._alloc(tracks, seconds=40.0)
        self.realtime = realtime
        self._thr = None
        # simulated interface between the machine and the app (all off by default)
        self.pad_db = 0.0                    # pad fitted between machine outputs and interface inputs
        self.iface_gain_db: list[float] = []  # per-input gain error of the interface
        self.iface_lag: list[float] = []      # per-input lag in samples (fractional)
        self.ysplit: int | None = None        # Y-cable: this output feeds every input (channel-match test)
        self.loopback = False                 # straight cables: output k → input k (interface self-check)
        self._fd_hist = None

    def set_mismatch(self, gains_db: list[float], lags_samples: list[float]):
        self.iface_gain_db = list(gains_db)
        self.iface_lag = list(lags_samples)
        self._fd_hist = None

    _FD_TAPS = 63

    def _iface(self, y: np.ndarray) -> np.ndarray:
        """Interface input stage: pad, per-channel gain and fractional delay (stateful windowed-sinc FIR)."""
        if self.pad_db:
            y = y * 10 ** (-self.pad_db / 20)
        if not self.iface_gain_db and not self.iface_lag:
            return y
        n, nch = y.shape
        g = np.array([10 ** (self.iface_gain_db[c] / 20) if c < len(self.iface_gain_db) else 1.0 for c in range(nch)])
        y = y * g[None, :]
        lags = [self.iface_lag[c] if c < len(self.iface_lag) else 0.0 for c in range(nch)]
        if not any(lags):
            return y
        T = self._FD_TAPS
        if self._fd_hist is None or self._fd_hist.shape[1] != nch:
            self._fd_hist = np.zeros((T - 1, nch))
        buf = np.vstack([self._fd_hist, y])
        self._fd_hist = buf[-(T - 1):]
        out = np.empty_like(y)
        k = np.arange(T) - (T - 1) / 2
        for c in range(nch):
            h = np.sinc(k - lags[c]) * np.blackman(T)
            h /= h.sum()
            out[:, c] = np.convolve(buf[:, c], h, mode="valid")[:n]
        return out

    def set_tracks(self, n: int):
        n = max(1, min(24, n))
        if n == self.sim.tracks:
            return
        self.sim.tracks = n
        self.sim._make_pots()
        self.n_out = n
        self._alloc(n, seconds=40.0)

    def _process(self, frames):
        out = self._render_out(frames).astype(float)
        nt = self.sim.tracks
        x = np.zeros((frames, nt))
        k = min(nt, out.shape[1])
        x[:, :k] = out[:, :k]
        if self.loopback:
            y = np.zeros((frames, nt))
            y[:, :k] = out[:, :k]
        elif self.ysplit is not None and 0 <= self.ysplit < out.shape[1]:
            y = np.repeat(out[:, self.ysplit:self.ysplit + 1], nt, axis=1)     # Y-cable straight into the inputs
        else:
            y = self.sim.process(x)
        y = self._iface(y)
        self._write_in(y.astype(np.float32))

    def run_frames(self, frames: int):
        while frames > 0:
            n = min(self.BLOCK, frames)
            self._process(n)
            frames -= n

    def _loop(self):
        t0 = time.perf_counter()
        made = 0
        while self.running:
            due = int((time.perf_counter() - t0) * self.fs) - made
            if due >= self.BLOCK:
                try:
                    self._process(self.BLOCK)
                except Exception:  # noqa: BLE001 — never kill the demo thread
                    pass
                made += self.BLOCK
                if due > self.fs:          # fell far behind (sleep/debugger): skip ahead
                    made = int((time.perf_counter() - t0) * self.fs)
            else:
                time.sleep(0.004)

    def start(self):
        self.running = True
        if self.realtime:
            self._thr = threading.Thread(target=self._loop, name="tape-sim", daemon=True)
            self._thr.start()

    def stop(self):
        self.running = False
        if self._thr is not None:
            self._thr.join(timeout=1.0)
            self._thr = None


def hold_index_for(freq: float, in_freq_section: bool = True) -> int | None:
    """Index of the simulated MRL section that plays `freq`."""
    if not in_freq_section:
        return {1000.0: HOLD_REF, 10000.0: HOLD_AZ10, 16000.0: HOLD_AZ16}.get(float(freq))
    for i, f in enumerate(MRL_FREQ_SECTION):
        if abs(f - freq) < 1e-6:
            return HOLD_FREQ0 + i
    return None
