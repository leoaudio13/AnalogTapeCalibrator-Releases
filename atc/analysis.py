"""Measurement core: tone level / frequency / phase, response collection, periodic-noise transfer function,
speed & flutter, THD / MOL, noise, tone-segment detection for record-then-play programs.

Convention: 0 dBFS = a sine with peak 1.0 (so a full-scale sine reads 0 dBFS)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import standards as S

EPS = 1e-15


def db(x):
    return 20.0 * np.log10(np.maximum(np.abs(x), EPS))


def wrap_deg(p):
    return (np.asarray(p) + 180.0) % 360.0 - 180.0


def blackman_harris(n: int) -> np.ndarray:
    k = np.arange(n) / n
    a = (0.35875, 0.48829, 0.14128, 0.01168)
    return a[0] - a[1] * np.cos(2 * np.pi * k) + a[2] * np.cos(4 * np.pi * k) - a[3] * np.cos(6 * np.pi * k)


# --------------------------------------------------------------------------- single-block tone analysis
@dataclass
class ChannelTone:
    level_dbfs: float          # fundamental
    rms_dbfs: float            # broadband (sine-referenced)
    thd_pct: float             # 2nd…5th harmonic
    h3_pct: float              # 3rd harmonic only (tape MOL criterion)
    phase_deg: float           # fundamental phase relative to the reference channel (0 for the reference)
    snr_db: float              # fundamental vs everything else


@dataclass
class ToneFrame:
    t: float                   # seconds (engine clock) of the block end
    freq: float                # Hz (0 = no tone)
    ch: list[ChannelTone]
    valid: bool = False        # a clean tone is present


_WIN_CACHE: dict[int, tuple[np.ndarray, float]] = {}


def _window(n):
    w = _WIN_CACHE.get(n)
    if w is None:
        win = blackman_harris(n)
        w = (win, float(np.sum(win ** 2)))
        _WIN_CACHE[n] = w
    return w


TONE_BAND = 0.005          # ± fraction of the tone frequency counted as the tone (flutter sidebands)


def analyze_block(x: np.ndarray, fs: float, ref: int = 0, t: float = 0.0, fmin: float = 15.0,
                  fmax: float | None = None) -> ToneFrame:
    """x: (n, channels). Finds the dominant tone (strongest summed across channels) between fmin and fmax and
    measures every channel."""
    x = np.asarray(x, float)
    if x.ndim == 1:
        x = x[:, None]
    n, nch = x.shape
    win, sw2 = _window(n)
    X = np.fft.rfft((x - x.mean(axis=0)) * win[:, None], axis=0)
    P = np.abs(X) ** 2
    df = fs / n
    k0 = max(2, int(fmin / df))
    tot = P.sum(axis=1)
    k1 = len(tot) - 3 if fmax is None else min(len(tot) - 3, int(math.ceil(fmax / df)) + 1)
    if k0 >= k1:
        return ToneFrame(t, 0.0, [], False)
    kp = k0 + int(np.argmax(tot[k0:k1]))
    # parabolic interpolation on log magnitude
    a, b, c = (np.log(tot[kp - 1] + EPS), np.log(tot[kp] + EPS), np.log(tot[kp + 1] + EPS))
    den = a - 2 * b + c
    delta = 0.5 * (a - c) / den if abs(den) > 1e-12 else 0.0
    delta = float(np.clip(delta, -0.5, 0.5))
    f0 = (kp + delta) * df
    # the tone's band: ±4 bins, widened to ±0.5 % of the frequency. Tape flutter is FM: its sidebands spread a tone by
    # ±(flutter × f) — ±16 Hz at 16 kHz for 0.1 % — so a fixed narrow band under-reads HF tones and their SNR, and
    # HF tones of a real machine were rejected (the response stopped near 10 kHz).
    span0 = max(4, int(math.ceil(TONE_BAND * f0 / df)))
    norm = 2.0 / (n * sw2)

    def band(k, span=span0):
        lo, hi = max(1, k - span), min(len(tot) - 1, k + span + 1)
        return lo, hi

    chans = []
    lo, hi = band(kp)
    for c_ in range(nch):
        pf = P[lo:hi, c_].sum()
        a_rms2 = pf * norm
        total2 = P[1:, c_].sum() * norm
        harm = []
        for h in range(2, 6):
            kh = int(round((kp + delta) * h))
            if kh + 4 + 1 >= len(tot):
                break
            l2, h2 = band(kh, max(4, int(math.ceil(TONE_BAND * f0 * h / df))))
            harm.append(P[l2:h2, c_].sum() * norm)
        fund = math.sqrt(max(a_rms2, EPS))
        thd = math.sqrt(sum(harm)) / fund * 100 if harm else 0.0
        h3 = math.sqrt(harm[1]) / fund * 100 if len(harm) > 1 else 0.0
        resid = max(total2 - a_rms2, EPS)
        level = 10 * math.log10(2 * a_rms2 + EPS)
        rms = 10 * math.log10(2 * total2 + EPS)
        if c_ == ref or ref >= nch:
            ph = 0.0
        else:
            cr = np.sum(X[lo:hi, c_] * np.conj(X[lo:hi, ref]))
            ph = float(np.degrees(np.angle(cr)))
        chans.append(ChannelTone(level, rms, thd, h3, ph, 10 * math.log10(max(a_rms2, EPS) / resid)))
    best_snr = max(ch.snr_db for ch in chans)
    valid = best_snr > 15.0 and max(ch.level_dbfs for ch in chans) > -80
    return ToneFrame(t, float(f0), chans, valid)


def measure_at(x: np.ndarray, fs: float, freq: float, ref: int = 0, t: float = 0.0, tol: float = 0.03,
               min_prom_db: float = 15.0) -> ToneFrame:
    """Measures the tone expected near `freq` (±tol), ignoring anything stronger elsewhere (hum, a voice
    announcement, a neighbouring track's tone). valid = a clear spectral peak there: at least `min_prom_db` above the
    median spectrum within ±½ octave (hum or noise elsewhere does not lower it)."""
    fr = analyze_block(x, fs, ref, t, fmin=freq * (1 - tol), fmax=freq * (1 + tol))
    if not fr.ch or fr.freq <= 0:
        return ToneFrame(t, 0.0, [], False)
    xx = np.asarray(x, float)
    if xx.ndim == 1:
        xx = xx[:, None]
    n = xx.shape[0]
    win, _ = _window(n)
    P = (np.abs(np.fft.rfft((xx - xx.mean(axis=0)) * win[:, None], axis=0)) ** 2).sum(axis=1)
    df = fs / n
    kp = int(round(fr.freq / df))
    lo, hi = max(1, int(fr.freq / 1.41 / df)), min(len(P) - 1, int(fr.freq * 1.41 / df) + 1)
    mask = np.ones(hi - lo, bool)
    ex = max(6, int(math.ceil(1.2 * TONE_BAND * fr.freq / df)))       # the tone and its flutter sidebands
    a, b = max(lo, kp - ex) - lo, min(hi, kp + ex + 1) - lo
    mask[max(0, a):max(0, b)] = False
    ref_p = float(np.median(P[lo:hi][mask])) if np.any(mask) else EPS
    prom = 10 * math.log10((P[min(max(kp, 0), len(P) - 1)] + EPS) / (ref_p + EPS))
    ok = prom >= min_prom_db and max(c.level_dbfs for c in fr.ch) > -90 and abs(fr.freq / freq - 1) <= tol
    return ToneFrame(t, fr.freq, fr.ch, bool(ok))


# --------------------------------------------------------------------------- tone stability
class ToneTracker:
    """Keeps recent frames; a tone is 'stable' when frequency (±1 %) and levels (±0.3 dB) hold for `hold_s`."""

    def __init__(self, hold_s: float = 0.6, keep_s: float = 3.0):
        self.hold_s = hold_s
        self.keep_s = keep_s
        self.frames: list[ToneFrame] = []

    def reset(self):
        self.frames.clear()

    def push(self, fr: ToneFrame):
        self.frames.append(fr)
        while self.frames and fr.t - self.frames[0].t > self.keep_s:
            self.frames.pop(0)

    @property
    def last(self) -> ToneFrame | None:
        return self.frames[-1] if self.frames else None

    def stable_run(self) -> list[ToneFrame]:
        """Frames at the end that belong to the same steady tone."""
        if not self.frames or not self.frames[-1].valid:
            return []
        last = self.frames[-1]
        run = []
        for fr in reversed(self.frames):
            if not fr.valid or abs(fr.freq / last.freq - 1) > 0.01 or len(fr.ch) != len(last.ch):
                break
            if any(abs(a.level_dbfs - b.level_dbfs) > 0.6 for a, b in zip(fr.ch, last.ch)):
                break
            run.append(fr)
        return run[::-1]

    def stable(self) -> bool:
        run = self.stable_run()
        if len(run) < 3:
            return False
        if run[-1].t - run[0].t < self.hold_s:
            return False
        lv = np.array([[c.level_dbfs for c in f.ch] for f in run])
        return bool(np.all(lv.max(axis=0) - lv.min(axis=0) <= 0.3 * 2))

    def averaged(self) -> ToneFrame | None:
        """Median of the current stable run (or the last frame)."""
        run = self.stable_run() or ([self.frames[-1]] if self.frames else [])
        if not run:
            return None
        nch = len(run[-1].ch)
        chans = []
        for c in range(nch):
            vals = lambda attr: float(np.median([getattr(f.ch[c], attr) for f in run]))  # noqa: E731
            ph = np.radians([f.ch[c].phase_deg for f in run])
            mph = float(np.degrees(np.angle(np.mean(np.exp(1j * ph)))))
            chans.append(ChannelTone(vals("level_dbfs"), vals("rms_dbfs"), vals("thd_pct"), vals("h3_pct"), mph,
                                     vals("snr_db")))
        return ToneFrame(run[-1].t, float(np.median([f.freq for f in run])), chans, run[-1].valid)


# --------------------------------------------------------------------------- frequency-response collection (tones)
@dataclass
class RespPoint:
    freq: float
    level_dbfs: list[float]
    phase_deg: list[float]      # per channel re the reference channel


class ResponseCollector:
    """Builds a response curve from clean tones (MRL spot frequencies, slow sweeps or stepped sines).
    Points are kept per 1/48-octave bucket (median of contributions). A spot tone that falls into neighbouring
    buckets (tape speed right at a bucket edge, wow) is one point: runs of adjacent buckets no wider than
    `merge_oct` are merged. A slow sweep fills a long run of buckets and is left as it is."""

    KEEP = 40

    def __init__(self, per_oct: int = 48, merge_oct: float = 1 / 12):
        self.per_oct = per_oct
        self.merge = max(1, int(round(merge_oct * per_oct)))      # buckets
        self.buckets: dict[int, list[ToneFrame]] = {}

    def clear(self):
        self.buckets.clear()

    def add(self, fr: ToneFrame | None, min_snr: float = 20.0):
        if fr is None or not fr.valid or fr.freq <= 0:
            return
        if max(c.snr_db for c in fr.ch) < min_snr:
            return
        key = int(round(math.log2(fr.freq / 1000.0) * self.per_oct))
        lst = self.buckets.setdefault(key, [])
        lst.append(fr)
        if len(lst) > self.KEEP:
            lst.pop(0)

    def add_point(self, freq: float, levels: list[float], phases: list[float]):
        key = int(round(math.log2(freq / 1000.0) * self.per_oct))
        self.buckets[key] = [ToneFrame(0.0, freq, [ChannelTone(l, l, 0, 0, p, 60) for l, p in zip(levels, phases)], True)]

    def _groups(self) -> list[list[ToneFrame]]:
        keys = sorted(self.buckets)
        runs: list[list[int]] = []
        for k in keys:
            if runs and k - runs[-1][-1] <= 1:
                runs[-1].append(k)
            else:
                runs.append([k])
        groups = []
        for run in runs:
            if run[-1] - run[0] <= self.merge:              # one spot tone → one point
                groups.append([f for k in run for f in self.buckets[k]])
            else:                                            # a sweep → keep its resolution
                groups.extend(self.buckets[k] for k in run)
        return groups

    def points(self) -> list[RespPoint]:
        out = []
        for fr in self._groups():
            nch = min(len(x.ch) for x in fr)
            f = float(np.median([x.freq for x in fr]))
            lv, ph = [], []
            for c in range(nch):
                vals = [x.ch[c] for x in fr if len(x.ch) > c]
                lv.append(float(np.median([v.level_dbfs for v in vals])))
                ph.append(float(np.degrees(np.angle(np.mean(np.exp(1j * np.radians([v.phase_deg for v in vals])))))))
            out.append(RespPoint(f, lv, ph))
        return out

    def level_at(self, freq: float, ch: int, tol_oct: float = 1 / 12) -> float | None:
        best = None
        for p in self.points():
            d = abs(math.log2(p.freq / freq))
            if d <= tol_oct and ch < len(p.level_dbfs) and (best is None or d < best[0]):
                best = (d, p.level_dbfs[ch])
        return None if best is None else best[1]


# --------------------------------------------------------------------------- periodic pink noise transfer function
def periodic_pink(n: int, fs: float, f1: float = 20.0, f2: float = 20000.0, seed: int = 11) -> np.ndarray:
    """Periodic noise of period n with a pink (−3 dB/oct) magnitude between f1 and f2, random phases.
    Normalised to RMS 1/√2 (= a 0 dBFS sine's RMS)."""
    rng = np.random.default_rng(seed)
    f = np.fft.rfftfreq(n, 1 / fs)
    mag = np.zeros_like(f)
    band = (f >= f1) & (f <= min(f2, fs * 0.45))
    mag[band] = 1.0 / np.sqrt(f[band])
    spec = mag * np.exp(2j * np.pi * rng.random(len(f)))
    x = np.fft.irfft(spec, n)
    return x / (np.sqrt(np.mean(x ** 2)) + EPS) / np.sqrt(2)


@dataclass
class TransferResult:
    freqs: np.ndarray
    H: np.ndarray               # (bins, channels) complex, delay removed per channel
    coh: np.ndarray             # (bins, channels) 0…1
    delay_s: np.ndarray         # (channels,)
    inter_phase: np.ndarray     # (bins, channels) degrees re reference channel (includes inter-track delay)
    inter_dt_s: np.ndarray      # (channels,) time offset re reference channel (from the IR peaks, sub-sample)


def transfer_periodic(y: np.ndarray, ref_signal: np.ndarray, fs: float, ref_ch: int = 0, periods: int | None = None,
                      f1: float = 20.0, f2: float = 20000.0, latest: bool = False) -> TransferResult:
    """y: (k·P, ch) recording of a periodic excitation with period P = len(ref_signal), arbitrary start.
    H = mean_period(Y) / X (circular), the common delay is found from the IR peak and removed (per channel).
    latest=True: H from the last period only (live view: reacts in one period), coherence still from all k."""
    P = len(ref_signal)
    y = np.asarray(y, float)
    if y.ndim == 1:
        y = y[:, None]
    k = periods or max(1, len(y) // P)
    y = y[:k * P]
    X = np.fft.rfft(ref_signal)
    Ys = np.stack([np.fft.rfft(y[i * P:(i + 1) * P], axis=0) for i in range(k)])  # (k, bins, ch)
    Ym = Ys.mean(axis=0)
    freqs = np.fft.rfftfreq(P, 1 / fs)
    band = (freqs >= f1) & (freqs <= min(f2, fs * 0.45))
    Xs = np.where(band, X, 1.0)
    H = np.where(band[:, None], (Ys[-1] if latest else Ym) / Xs[:, None], 0)
    # coherence across periods (1 = identical periods)
    if k > 1:
        num = np.abs(Ym) ** 2
        den = np.mean(np.abs(Ys) ** 2, axis=0) + EPS
        coh = np.clip(num / den, 0, 1)
    else:
        coh = np.ones_like(np.abs(H))
    coh = np.where(band[:, None], coh, 0.0)        # outside the excited band: no data (weights for smoothing)
    nch = H.shape[1]
    delays = np.zeros(nch)
    for c in range(nch):
        ir = np.fft.irfft(H[:, c], P)
        env = np.abs(ir)
        pk = int(np.argmax(env))
        if 0 < pk < P - 1:
            a, b, cc = env[pk - 1], env[pk], env[pk + 1]
            den = a - 2 * b + cc
            frac = 0.5 * (a - cc) / den if abs(den) > EPS else 0.0
        else:
            frac = 0.0
        d = pk + frac
        if d > P / 2:
            d -= P
        delays[c] = d / fs
    Hc = H * np.exp(2j * np.pi * freqs[:, None] * delays[None, :])
    rc = min(ref_ch, nch - 1)
    cross = H * np.conj(H[:, rc:rc + 1])
    inter = np.degrees(np.angle(cross))
    # inter-track time offset from the phase slope (300 Hz…12 kHz, coherence-weighted), much finer than the IR peak
    dt = delays - delays[rc]
    sel = (freqs >= 300) & (freqs <= min(12000, fs * 0.4))
    for c in range(nch):
        if c == rc or not np.any(sel):
            continue
        d0 = dt[c]
        resid = np.angle(cross[sel, c] * np.exp(2j * np.pi * freqs[sel] * d0))
        w = coh[sel, c] * np.abs(H[sel, c]) * np.abs(H[sel, rc])
        fsel = freqs[sel]
        if np.sum(w) > 0:
            slope = np.sum(w * fsel * resid) / np.sum(w * fsel * fsel)
            dt[c] = d0 - slope / (2 * np.pi)
    return TransferResult(freqs, Hc, coh, delays, inter, dt)


_SMOOTH_CACHE: dict = {}


def _smooth_index(freqs: np.ndarray, frac: int, grid_n: int, f1: float, f2: float):
    key = (len(freqs), float(freqs[1] - freqs[0]) if len(freqs) > 1 else 0.0, frac, grid_n, f1, f2)
    hit = _SMOOTH_CACHE.get(key)
    if hit is not None:
        return hit
    grid = np.geomspace(f1, f2, grid_n)
    half = 2 ** (1 / (2 * frac))
    lo = np.searchsorted(freqs, grid / half)
    hi = np.searchsorted(freqs, grid * half)
    j = np.clip(np.searchsorted(freqs, grid), 1, len(freqs) - 1)
    empty = hi <= lo
    lo = np.where(empty, j - 1, lo)
    hi = np.where(empty, j + 1, hi)
    hit = (grid, lo, np.minimum(hi, len(freqs)))
    if len(_SMOOTH_CACHE) > 32:
        _SMOOTH_CACHE.clear()
    _SMOOTH_CACHE[key] = hit
    return hit


def smooth_log(freqs: np.ndarray, vals: np.ndarray, frac: int = 12, grid_n: int = 400, f1: float = 20.0,
               f2: float = 20000.0, weights: np.ndarray | None = None, circular: bool = False):
    """Fractional-octave smoothing onto a log grid (vectorised: cumulative sums over cached bin ranges).
    circular=True averages angles (degrees)."""
    freqs = np.asarray(freqs, float)
    grid, lo, hi = _smooth_index(freqs, frac, grid_n, f1, f2)
    v = np.asarray(vals, float)
    w = np.ones(len(v)) if weights is None else np.asarray(weights, float)
    good = np.isfinite(v) & np.isfinite(w)
    v = np.where(good, v, 0.0)
    w = np.where(good, w, 0.0)          # missing bins carry no weight (they used to count as 0)
    cw = np.concatenate([[0.0], np.cumsum(w)])
    sw = cw[hi] - cw[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        if circular:
            r = np.radians(v)
            cc = np.concatenate([[0.0], np.cumsum(w * np.cos(r))])
            cs = np.concatenate([[0.0], np.cumsum(w * np.sin(r))])
            out = np.degrees(np.arctan2(cs[hi] - cs[lo], cc[hi] - cc[lo]))
        else:
            cv = np.concatenate([[0.0], np.cumsum(w * v)])
            out = (cv[hi] - cv[lo]) / sw
    out = np.where(sw > 0, out, np.nan)
    return grid, out


# --------------------------------------------------------------------------- speed & flutter
@dataclass
class FlutterResult:
    carrier: float
    nominal: float
    speed_pct: float            # (carrier/nominal − 1)·100
    drift_pct: float            # max − min of the 1 s moving average of the deviation
    w_peak_pct: float           # weighted, ≈ quasi-peak (99.5th percentile)
    w_rms_pct: float            # weighted RMS (WRMS)
    unw_peak_pct: float
    spec_f: np.ndarray = field(default_factory=lambda: np.zeros(0))
    spec_pct: np.ndarray = field(default_factory=lambda: np.zeros(0))   # weighted peak-equivalent per bin
    dev_t: np.ndarray = field(default_factory=lambda: np.zeros(0))
    dev_pct: np.ndarray = field(default_factory=lambda: np.zeros(0))    # weighted deviation vs time


def flutter(x: np.ndarray, fs: float, nominal: float = 3150.0) -> FlutterResult | None:
    """FM-demodulate a ~3150 Hz test tone (≥ 3 s recommended)."""
    x = np.asarray(x, float)
    n = len(x)
    if n < fs * 1.0:
        return None
    fr = analyze_block(x[: min(n, 8192)], fs)
    if not fr.valid or abs(fr.freq / nominal - 1) > 0.1:
        return None
    fc = fr.freq
    t = np.arange(n) / fs
    z = x * np.exp(-2j * np.pi * fc * t)
    # low-pass 400 Hz in the frequency domain, decimate to ≈2 kHz
    Z = np.fft.fft(z)
    f = np.fft.fftfreq(n, 1 / fs)
    Z[np.abs(f) > 400.0] = 0
    z = np.fft.ifft(Z)
    dec = max(1, int(fs // 2000))
    z = z[::dec]
    fsd = fs / dec
    ph = np.unwrap(np.angle(z))
    inst = np.diff(ph) * fsd / (2 * np.pi) + fc          # Hz
    trim = int(0.15 * fsd)
    inst = inst[trim:-trim] if len(inst) > 4 * trim else inst
    mean_f = float(np.mean(inst))
    dev = inst / mean_f - 1.0
    # drift: 1 s moving average
    w1 = max(1, int(fsd))
    if len(dev) > w1:
        mov = np.convolve(dev, np.ones(w1) / w1, mode="valid")
        drift = float(mov.max() - mov.min()) * 100
    else:
        drift = 0.0
    m = len(dev)
    D = np.fft.rfft(dev - dev.mean())
    fd = np.fft.rfftfreq(m, 1 / fsd)
    W = S.flutter_weight(np.maximum(fd, 1e-3))
    W[0] = 0
    dw = np.fft.irfft(D * W, m)
    du = np.fft.irfft(D * (fd >= 0.5) * (fd <= 200), m)
    w_peak = float(np.percentile(np.abs(dw), 99.5)) * 100
    w_rms = float(np.sqrt(np.mean(dw ** 2))) * 100
    unw = float(np.percentile(np.abs(du), 99.5)) * 100
    amp = np.abs(D * W) * 2 / m * 100
    sel = (fd >= 0.2) & (fd <= 200)
    return FlutterResult(mean_f, nominal, (mean_f / nominal - 1) * 100, drift, w_peak, w_rms, unw, fd[sel], amp[sel],
                         np.arange(m) / fsd, dw * 100)


# --------------------------------------------------------------------------- MOL / noise
def mol_from_sweep(levels_db: list[float], h3_pct: list[float], limit_pct: float = 3.0) -> float | None:
    """Output level where the 3rd harmonic reaches `limit_pct` (linear interpolation on dB of distortion)."""
    for i in range(1, len(levels_db)):
        a, b = h3_pct[i - 1], h3_pct[i]
        if a < limit_pct <= b:
            la, lb = 20 * math.log10(max(a, 1e-6)), 20 * math.log10(b)
            r = (20 * math.log10(limit_pct) - la) / (lb - la) if lb != la else 0
            return levels_db[i - 1] + r * (levels_db[i] - levels_db[i - 1])
    return None


def noise_dbfs(x: np.ndarray, fs: float, weighting: str = "none", f1: float = 20.0, f2: float = 20000.0) -> float:
    """Noise level (sine-referenced dBFS, RMS detector) unweighted (20 Hz–20 kHz) or A-weighted."""
    x = np.asarray(x, float) - np.mean(x)
    n = len(x)
    X = np.fft.rfft(x * np.hanning(n))
    f = np.fft.rfftfreq(n, 1 / fs)
    p = np.abs(X) ** 2
    band = (f >= f1) & (f <= min(f2, fs / 2))
    if weighting == "A":
        p = p * S.a_weight(np.maximum(f, 1)) ** 2
    pw = np.sum(p[band]) * 2 / (n * np.sum(np.hanning(n) ** 2))
    return 10 * math.log10(2 * pw + EPS)


# --------------------------------------------------------------------------- tone segmentation (record-then-play)
@dataclass
class Segment:
    t0: float
    t1: float
    freq: float
    level_dbfs: list[float]
    phase_deg: list[float]
    h3_pct: list[float]


def track_tones(x: np.ndarray, fs: float, hop_s: float = 0.05, win: int = 4096, ref: int = 0) -> list[ToneFrame]:
    x = np.asarray(x, float)
    if x.ndim == 1:
        x = x[:, None]
    hop = int(hop_s * fs)
    out = []
    for s in range(0, len(x) - win, hop):
        fr = analyze_block(x[s:s + win], fs, ref, t=(s + win) / fs)
        out.append(fr)
    return out


def segment_tones(x: np.ndarray, fs: float, min_len_s: float = 0.5, ref: int = 0, silence_dbfs: float = -60.0,
                  win: int = 8192) -> list[Segment]:
    """Split a recording into steady tones (frequency within ±2 %, any level) separated by changes or gaps.
    Each segment is measured over its middle 60 % with a long FFT."""
    x = np.asarray(x, float)
    if x.ndim == 1:
        x = x[:, None]
    frames = track_tones(x, fs, 0.05, 4096, ref)
    segs: list[tuple[int, int, float]] = []
    cur = None
    for i, fr in enumerate(frames):
        ok = fr.valid and max(c.level_dbfs for c in fr.ch) > silence_dbfs
        if ok and cur is not None and abs(fr.freq / cur[2] - 1) < 0.02:
            cur = (cur[0], i, cur[2])
        else:
            if cur is not None:
                segs.append(cur)
            cur = (i, i, fr.freq) if ok else None
    if cur is not None:
        segs.append(cur)
    out = []
    for a, b, f in segs:
        t0, t1 = frames[a].t - 4096 / fs, frames[b].t
        if t1 - t0 < min_len_s:
            continue
        m0 = int((t0 + 0.2 * (t1 - t0)) * fs)
        m1 = int((t1 - 0.2 * (t1 - t0)) * fs)
        blk = x[m0:m1]
        n = len(blk)
        if n < 1024:
            continue
        nn = min(n, 1 << int(math.log2(n)))
        fr = analyze_block(blk[:nn], fs, ref)
        if not fr.valid:
            continue
        out.append(Segment(t0, t1, fr.freq, [c.level_dbfs for c in fr.ch], [c.phase_deg for c in fr.ch],
                           [c.h3_pct for c in fr.ch]))
    return out


def match_program(segments: list[Segment], program_freqs: list[float], tol: float = 0.04) -> list[Segment | None]:
    """Greedy in-order match of detected segments to the expected list of tone frequencies."""
    res: list[Segment | None] = []
    j = 0
    for f in program_freqs:
        found = None
        k = j
        while k < len(segments):
            if abs(segments[k].freq / f - 1) <= tol:
                found = segments[k]
                j = k + 1
                break
            k += 1
        res.append(found)
    return res


# --------------------------------------------------------------------------- azimuth helpers
def phase_to_dt(phase_deg: float, freq: float) -> float:
    """Time lag (s) of a track whose phase re the reference is phase_deg (negative phase = lagging = positive)."""
    return -phase_deg / 360.0 / freq if freq > 0 else 0.0


def cycle_slip_warning(dt_lf_s: float, f_hf: float) -> bool:
    """True when the LF-measured time offset exceeds half a period at the HF azimuth frequency
    (the HF phase reading is then ambiguous by whole cycles)."""
    return abs(dt_lf_s) > 0.5 / f_hf


# --------------------------------------------------------------------------- channel match (Y-split calibration)
@dataclass
class MatchResult:
    """Per input (column of the recording) vs the reference column. gain_db is what must be ADDED to the input so it
    reads like the reference; lag_us is how late the input is (removed by apply_match)."""
    gain_db: list[float]
    lag_us: list[float]
    flat_db: list[float]          # worst difference of the gain-corrected responses, 30 Hz – 18 kHz (1/3 oct smoothed)
    coherence: list[float]        # mean coherence 200 Hz – 10 kHz (≈ 1 when the same signal reaches both inputs)
    level_dbfs: list[float]
    ok: list[bool]


def channel_match(x: np.ndarray, fs: float, ref: int = 0, nfft: int = 8192) -> MatchResult:
    """x: (n, ch) recording of ONE signal (pink noise) split to every input with a Y-cable.
    Welch cross-spectra against the reference column → H(f) per input: gain = mean |H| over 300 Hz – 3 kHz,
    lag = weighted least-squares slope of the phase over 100 Hz – 15 kHz."""
    x = np.asarray(x, float)
    if x.ndim == 1:
        x = x[:, None]
    n, nch = x.shape
    nfft = min(nfft, 1 << int(np.floor(np.log2(max(256, n // 4)))))
    hop = nfft // 2
    win = np.hanning(nfft)
    segs = max(1, (n - nfft) // hop + 1)
    Sxx = np.zeros(nfft // 2 + 1)
    Sxy = np.zeros((nfft // 2 + 1, nch), complex)
    Syy = np.zeros((nfft // 2 + 1, nch))
    for k in range(segs):
        b = x[k * hop:k * hop + nfft] - x[k * hop:k * hop + nfft].mean(axis=0)
        Y = np.fft.rfft(b * win[:, None], axis=0)
        R = Y[:, ref]
        Sxx += np.abs(R) ** 2
        Sxy += Y * np.conj(R)[:, None]
        Syy += np.abs(Y) ** 2
    f = np.fft.rfftfreq(nfft, 1 / fs)
    H = Sxy / (Sxx[:, None] + EPS)
    coh = np.abs(Sxy) ** 2 / (Sxx[:, None] * Syy + EPS)
    lvl = [float(10 * np.log10(np.mean(x[:, c] ** 2) * 2 + EPS)) for c in range(nch)]
    g_band = (f >= 300) & (f <= 3000)
    p_band = (f >= 100) & (f <= min(15000, 0.45 * fs))
    c_band = (f >= 200) & (f <= 10000)
    gains, lags, flats, cohs, oks = [], [], [], [], []
    for c in range(nch):
        if c == ref:
            gains.append(0.0), lags.append(0.0), flats.append(0.0), cohs.append(1.0), oks.append(True)
            continue
        mag = np.abs(H[:, c])
        g = -20 * math.log10(max(float(np.mean(mag[g_band])), 1e-9))
        ph = np.unwrap(np.angle(H[p_band, c]))
        w = coh[p_band, c]
        fb = f[p_band]
        # phase = −2π f τ  (input later than the reference → negative slope)
        if np.sum(w) > 1e-6:
            tau = -float(np.sum(w * fb * ph) / (np.sum(w * fb * fb) + EPS)) / (2 * np.pi)
        else:
            tau = 0.0
        sm = smooth_log(f[1:], 20 * np.log10(mag[1:] + 1e-12), frac=3, grid_n=120, f1=30.0, f2=min(18000.0, 0.45 * fs))
        dev = sm[1] + g
        dev = dev[np.isfinite(dev)]
        flat = float(np.max(np.abs(dev))) if len(dev) else 0.0
        ch_coh = float(np.mean(coh[c_band, c]))
        gains.append(g), lags.append(tau * 1e6), flats.append(flat), cohs.append(ch_coh)
        oks.append(ch_coh > 0.97 and lvl[c] > -70 and abs(g) < 12)
    return MatchResult(gains, lags, flats, cohs, lvl, oks)


def apply_match(x: np.ndarray, gain_db: list[float], lag_samples: list[float]) -> np.ndarray:
    """Correct each column: × gain, advance by its lag (fractional, done in the frequency domain on the block).
    Circular at the block edges — harmless for windowed analysis blocks and for whole captures."""
    x = np.asarray(x, float)
    if x.ndim == 1 or not len(x):
        return x
    g = np.asarray([10 ** (v / 20) for v in gain_db], float)
    out = x * g[None, : x.shape[1]] if len(g) == x.shape[1] else x.copy()
    lag = np.asarray(lag_samples, float)
    if len(lag) == x.shape[1] and np.any(np.abs(lag) > 0):
        n = len(x)
        fr = np.fft.rfftfreq(n)                                   # cycles per sample
        for c in np.nonzero(np.abs(lag) > 0)[0]:
            X = np.fft.rfft(out[:, c])
            out[:, c] = np.fft.irfft(X * np.exp(2j * np.pi * fr * lag[c]), n)
    return out
