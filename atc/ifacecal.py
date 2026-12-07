"""Interface calibration with a DMM: outputs measured with a true-RMS meter under their real load, inputs
calibrated from those outputs by loopback, and a loopback self-check (flatness, noise, distortion).
The result is a certificate tied to one audio device, printed in every alignment report.

Why a DMM: a tape machine is aligned to ±0.1 dB; a 5½-digit true-RMS meter is typically good to ~±0.1 % (≈ ±0.01 dB)
at 1 kHz near the top of a range. So the test level is chosen to land near 0.9 V (top of the 1 V range) — at +4 dBu
(1.23 V) many meters switch to the 10 V range and lose resolution.
Clarity Productions — Engineered for Clarity.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

import numpy as np

from . import analysis as A
from .setup import dbu_to_volts, volts_to_dbu

TARGET_V = 0.9                 # DMM reading aimed for: top of the common 1 V AC range
LIN_STEP_DB = -10.0            # second reading for the linearity check
LIN_TOL_DB = 0.05
FLAT_TOL_DB = 0.1              # loopback flatness 20 Hz – 20 kHz that counts as "flat"
RECHECK_DAYS = 180


def test_dbfs_for(target_v: float, est_dbu_at_0dbfs: float) -> float:
    """Output level (dBFS) that should give `target_v` at the output, from the current (spec) estimate.
    Never above −1 dBFS."""
    return min(-1.0, volts_to_dbu(target_v) - est_dbu_at_0dbfs)


def output_cal(dbfs: float, volts: float) -> float:
    """dBu at 0 dBFS of an output from one meter reading."""
    if volts <= 0:
        raise ValueError("meter reading must be > 0 V")
    return volts_to_dbu(volts) - dbfs


def linearity_db(dbfs1: float, v1: float, dbfs2: float, v2: float) -> float:
    """Gain difference between two levels (0 = perfectly linear)."""
    return (volts_to_dbu(v2) - volts_to_dbu(v1)) - (dbfs2 - dbfs1)


def expected_volts(dbfs: float, dbu_at_0dbfs: float) -> float:
    return dbu_to_volts(dbfs + dbu_at_0dbfs)


# --------------------------------------------------------------------------- loopback self-check
def loop_response(y: np.ndarray, ref: np.ndarray, fs: float) -> tuple[list[float], list[list[float]], list[float]]:
    """y: (k·P, ch) recording of a looped-back periodic pink noise `ref` (period P), any start. Returns the 1/3-octave
    grid (20 Hz – 20 kHz), each channel's magnitude response relative to its 1 kHz value, and the worst deviation.
    Magnitude only, so the loop delay does not matter."""
    P = len(ref)
    y = np.asarray(y, float)
    if y.ndim == 1:
        y = y[:, None]
    k = max(1, len(y) // P)
    Y = np.mean([np.abs(np.fft.rfft(y[i * P:(i + 1) * P], axis=0)) for i in range(k)], axis=0)
    X = np.abs(np.fft.rfft(ref))
    f = np.fft.rfftfreq(P, 1 / fs)
    top = min(20000.0, 0.45 * fs)
    use = (X > 1e-3 * X.max()) & (f >= 15.0) & (f <= top * 1.12)
    devs, flats, grid = [], [], None
    for c in range(Y.shape[1]):
        mag = np.where(use, 20 * np.log10(np.maximum(Y[:, c], 1e-15) / np.maximum(X, 1e-15)), np.nan)
        g, m = A.smooth_log(f, mag, 3, 31, 20.0, top)
        kk = int(np.argmin(np.abs(g - 1000.0)))
        m = m - m[kk]
        grid = g
        devs.append([float(v) if np.isfinite(v) else 0.0 for v in m])
        fin = m[np.isfinite(m)]
        flats.append(float(np.max(np.abs(fin))) if len(fin) else 0.0)
    return [float(v) for v in grid], devs, flats


def thd_pct(x: np.ndarray, fs: float) -> list[float]:
    """THD of a 1 kHz loopback tone per channel."""
    fr = A.analyze_block(np.asarray(x, float)[-32768:], fs)
    return [float(c.thd_pct) for c in fr.ch] if fr.valid else [float("nan")] * (x.shape[1] if x.ndim > 1 else 1)


def noise_dbfs(x: np.ndarray, fs: float) -> list[float]:
    x = np.asarray(x, float)
    if x.ndim == 1:
        x = x[:, None]
    return [A.noise_dbfs(x[:, c], fs) for c in range(x.shape[1])]


# --------------------------------------------------------------------------- certificate
@dataclass
class Certificate:
    device: str = ""
    meter: str = ""
    serial: str = ""
    date: str = ""                                   # YYYY-MM-DD HH:MM
    t: float = 0.0                                   # epoch seconds
    outputs: dict = field(default_factory=dict)      # {"ch": {"dbu": dBu@0dBFS, "lin_db": .., "volts": .., "dbfs": ..}}
    inputs: dict = field(default_factory=dict)       # {"ch": dBu@0dBFS (interface only, no pad)}
    loop_freqs: list = field(default_factory=list)
    loop_dev: dict = field(default_factory=dict)     # {"in ch": [dB …]} out→in response re 1 kHz
    flat_db: dict = field(default_factory=dict)
    noise_dbu: dict = field(default_factory=dict)
    thd_pct: dict = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        return bool(self.outputs) and bool(self.inputs)

    def age_days(self, now: float | None = None) -> float:
        return ((now or time.time()) - self.t) / 86400 if self.t else 1e9

    def due(self, now: float | None = None) -> bool:
        return self.age_days(now) > RECHECK_DAYS

    def stamp(self):
        self.t = time.time()
        self.date = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.t))

    def summary(self) -> str:
        meter = " ".join(x for x in (self.meter, f"#{self.serial}" if self.serial else "") if x) or "DMM"
        parts = [f"{meter} · {self.date}"]
        if self.outputs:
            lin = max(abs(float(v.get("lin_db", 0.0))) for v in self.outputs.values())
            parts.append(f"{len(self.outputs)} out (lin ±{lin:.2f} dB)")
        if self.inputs:
            parts.append(f"{len(self.inputs)} in")
        if self.flat_db:
            parts.append(f"flat ±{max(self.flat_db.values()):.2f} dB")
        if self.noise_dbu:
            parts.append(f"noise {max(self.noise_dbu.values()):.0f} dBu")
        return " · ".join(parts)

    def loop_correction(self, in_ch: int, freqs: np.ndarray) -> np.ndarray | None:
        dev = self.loop_dev.get(str(in_ch))
        if not dev or not self.loop_freqs:
            return None
        lf = np.log10(np.asarray(self.loop_freqs, float))
        return np.interp(np.log10(np.maximum(np.asarray(freqs, float), 1.0)), lf, np.asarray(dev, float))

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Certificate":
        c = Certificate()
        for k, v in (d or {}).items():
            if hasattr(c, k):
                setattr(c, k, v)
        return c


def fmt_volts(v: float) -> str:
    return f"{v:.5f} V" if v < 1 else f"{v:.4f} V"


def db_to_ratio(db: float) -> float:
    return 10 ** (db / 20)

