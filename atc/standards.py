"""Tape standards and constants: reference fluxivities, equalisation, speeds, track geometry, frequencies, weighting.

All values marked ⚠ in the architecture doc are editable defaults, not gospel."""
from __future__ import annotations

import math

import numpy as np

# --------------------------------------------------------------------------- reference fluxivity
# dB relative to the NAB/Ampex "185 nWb/m" operating level (measured at 700 Hz ≈ 177.8 nWb/m at 1 kHz):
# 200 → +1, 250 → +3, G320 → +4, 355 → +6, 500 → +9 dB.  G320 (old German measurement) ≈ 290 nWb/m ANSI.
FLUX_BASE_1K = 177.8
G320_ANSI = 290.0

FLUXIVITIES = ["185", "200", "250", "G320", "355", "500"]


def flux_value(name: str | float) -> float:
    """nWb/m (ANSI) for a fluxivity label: 'G320' → 290, '250' → 250 …"""
    s = str(name).strip().upper().replace("NWB/M", "").strip()
    if s.startswith("G"):
        return G320_ANSI if s[1:] in ("320", "") else float(s[1:]) * G320_ANSI / 320.0
    return float(s)


def flux_db(name: str | float) -> float:
    """Level of a fluxivity in dB re the classic '0 VU = 185 nWb/m' operating level."""
    s = str(name).strip().upper()
    if s in ("185", "185.0"):
        return 0.0
    return 20.0 * math.log10(flux_value(name) / FLUX_BASE_1K)


def flux_label(name: str) -> str:
    return f"{name} nWb/m (+{flux_db(name):.0f} dB)" if name != "185" else "185 nWb/m (0 dB)"


# operating level presets: (label, fluxivity that reads 0 VU)
OPERATING_LEVELS = [("0 dB · 185 nWb/m (NAB)", "185"), ("+1 dB · 200 nWb/m", "200"), ("+3 dB · 250 nWb/m", "250"),
                    ("+4 dB · G320 nWb/m (DIN)", "G320"), ("+6 dB · 355 nWb/m", "355"), ("+9 dB · 500 nWb/m", "500")]

# --------------------------------------------------------------------------- speeds & equalisation
SPEEDS = [1.875, 3.75, 7.5, 15.0, 30.0]           # inches per second
IPS_TO_MS = 0.0254


def speed_label(ips: float) -> str:
    cm = ips * 2.54
    s = f"{ips:g}".replace("3.75", "3¾").replace("7.5", "7½").replace("1.875", "1⅞")
    return f"{s} ips · {cm:.3g} cm/s"


# time constants in µs: (t1 = HF, t2 = LF or 0)
EQ_TIME_CONSTANTS = {
    ("NAB", 3.75): (90.0, 3180.0),
    ("NAB", 7.5): (50.0, 3180.0),
    ("NAB", 15.0): (50.0, 3180.0),
    ("IEC1", 7.5): (70.0, 0.0),
    ("IEC1", 15.0): (35.0, 0.0),
    ("IEC1", 3.75): (90.0, 3180.0),      # ⚠ IEC 3¾ = 90/3180
    ("AES", 30.0): (17.5, 0.0),
    ("IEC2", 7.5): (50.0, 3180.0),       # IEC2 = NAB
    ("IEC2", 15.0): (50.0, 3180.0),
}
EQ_NAMES = {"NAB": "NAB (IEC2)", "IEC1": "IEC1 / CCIR", "AES": "AES (30 ips)"}


def eq_options(ips: float) -> list[str]:
    if ips >= 30:
        return ["AES"]
    if ips <= 3.75:
        return ["NAB", "IEC1"]
    return ["NAB", "IEC1"]


def eq_label(eq: str, ips: float) -> str:
    t = EQ_TIME_CONSTANTS.get((eq, ips))
    base = EQ_NAMES.get(eq, eq)
    if not t:
        return base
    return f"{base} · {t[0]:g} µs" + (f" + {t[1]:g} µs" if t[1] else "")


# --------------------------------------------------------------------------- track geometry
# (key, label, tape width mm, number of tracks, centre distance between track 1 and the LAST track in mm) ⚠
FORMATS = [
    ("q_full", '¼" full-track (mono)', 6.3, 1, 0.0),
    ("q_2t_din", '¼" 2-track (DIN / butterfly)', 6.3, 2, 3.50),
    ("q_2t_nab", '¼" 2-track (NAB)', 6.3, 2, 4.06),
    ("q_4t", '¼" 4-track stereo (consumer)', 6.3, 2, 3.45),    # stereo pair = tracks 1 & 3
    ("q_4t_pro", '¼" 4-track (pro)', 6.3, 4, 5.20),
    ("h_2t", '½" 2-track', 12.7, 2, 8.00),
    ("h_4t", '½" 4-track', 12.7, 4, 10.2),
    ("h_8t", '½" 8-track', 12.7, 8, 11.1),
    ("i_8t", '1" 8-track', 25.4, 8, 22.2),
    ("i_16t", '1" 16-track', 25.4, 16, 23.8),
    ("t_16t", '2" 16-track', 50.8, 16, 47.6),
    ("t_24t", '2" 24-track', 50.8, 24, 48.2),
]
FORMAT_BY_KEY = {f[0]: f for f in FORMATS}


def format_tracks(key: str) -> int:
    return FORMAT_BY_KEY.get(key, FORMATS[2])[3]


def track_span_mm(key: str) -> float:
    return FORMAT_BY_KEY.get(key, FORMATS[2])[4]


def width_label(key: str) -> str:
    w = FORMAT_BY_KEY.get(key, FORMATS[2])[2]
    return {6.3: '¼"', 12.7: '½"', 25.4: '1"', 50.8: '2"'}.get(w, f"{w} mm")


def azimuth_arcmin(dt_s: float, ips: float, span_mm: float) -> float | None:
    """Head tilt implied by a time offset dt between the outer tracks (positive dt = last track late)."""
    if span_mm <= 0:
        return None
    dx = dt_s * ips * IPS_TO_MS * 1000.0           # mm along the tape
    return math.degrees(math.atan2(dx, span_mm)) * 60.0


# --------------------------------------------------------------------------- frequencies
ISO_THIRDS = [20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000,
              2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000]
SPECIAL = [700, 3000, 3150, 5000, 7000, 15000, 18000, 32]
KNOWN_FREQS = sorted(set(ISO_THIRDS + SPECIAL))


def snap_freq(f: float, tol: float = 0.03) -> float | None:
    """Nearest standard frequency within ±tol (tape speed errors shift tones slightly)."""
    if not f or f <= 0:
        return None
    best = min(KNOWN_FREQS, key=lambda k: abs(math.log(f / k)))
    return float(best) if abs(f / best - 1) <= tol else None


EXT_FS = 88200.0          # from this interface rate on, responses are measured past 20 kHz
EXT_TOP = 35000.0


def extended(fs: float | None) -> bool:
    return bool(fs) and fs >= EXT_FS


def band_top(fs: float | None) -> float:
    """Top of the measured / displayed response band: 35 kHz at 88.2 / 96 kHz and up, else 20 kHz."""
    return EXT_TOP if extended(fs) else 20000.0


def response_freqs(ips: float, two_head: bool = False, fs: float | None = None) -> list[float]:
    """Stepped record-response frequencies for a speed (top end limited at slow speeds). At 88.2 / 96 kHz the
    15 and 30 ips steps go on to 25 and 31.5 kHz (beyond the pass / fail range — head and gap behaviour)."""
    top = {1.875: 10000, 3.75: 12500, 7.5: 16000, 15.0: 20000, 30.0: 20000}.get(ips, 20000)
    base = [31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 500, 1000, 2000, 4000, 6300, 8000, 10000, 12500, 16000, 20000]
    out = [f for f in base if f <= top]
    if extended(fs) and ips >= 15.0:
        out += [25000.0, 31500.0]
    return out


def pass_top(ips: float) -> float:
    """Top of the pass / fail range of a response (the standard band for the speed)."""
    return response_freqs(ips)[-1]


# --------------------------------------------------------------------------- flutter weighting (IEC 60386 / DIN 45507) ⚠
FLUTTER_WEIGHT = [(0.1, -48.0), (0.2, -30.6), (0.315, -19.7), (0.4, -15.0), (0.63, -8.4), (0.8, -6.0), (1.0, -4.2),
                  (1.6, -1.8), (2.0, -0.9), (4.0, 0.0), (6.3, -0.9), (10.0, -2.1), (20.0, -5.9), (40.0, -10.4),
                  (63.0, -14.2), (100.0, -17.3), (200.0, -23.0), (500.0, -31.0)]


def flutter_weight(f: np.ndarray) -> np.ndarray:
    """Linear gain of the flutter weighting filter at frequencies f (Hz)."""
    fx = np.array([p[0] for p in FLUTTER_WEIGHT])
    gx = np.array([p[1] for p in FLUTTER_WEIGHT])
    ff = np.clip(np.asarray(f, float), fx[0], fx[-1])
    g = np.interp(np.log10(ff), np.log10(fx), gx)
    g = np.where(np.asarray(f) < fx[0], -60.0, g)
    return 10 ** (g / 20.0)


def a_weight(f: np.ndarray) -> np.ndarray:
    f = np.asarray(f, float)
    f2 = f * f
    ra = (12194.0 ** 2 * f2 * f2) / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) * (f2 + 12194.0 ** 2))
    with np.errstate(divide="ignore"):
        return ra * 10 ** (2.0 / 20.0)


# --------------------------------------------------------------------------- tolerances (defaults, editable)
TOL = {
    "level": 0.25,          # dB (target ±0.1 shown as "perfect")
    "level_fine": 0.1,
    "azimuth_deg": 10.0,    # phase between outer tracks at the azimuth frequency
    "hf": 0.5,              # dB
    "response": 1.0,        # dB in the main band
    "response_edge": 2.0,   # dB at the band edges
    "speed_pct": 0.2,
    "bias": 0.25,           # dB from the target overbias drop
}


def overbias_for_speed(ob15: float, ips: float) -> float:
    """Overbias at 10 kHz scaled from the 15 ips value: halved at 30 ips, doubled at 7½ (⚠ slower: manual)."""
    if ips >= 30:
        return ob15 / 2.0
    if ips >= 15:
        return ob15
    if ips >= 7.5:
        return ob15 * 2.0
    return ob15 * 2.0


def bias_test_level_db(ips: float) -> float:
    """Level (dB re OL) of the 10 kHz bias tone: full OL at ≥15 ips, −10 dB at 7½ ips and below."""
    return 0.0 if ips >= 15 else -10.0


def hf_test_level_db(ips: float) -> float:
    return -10.0 if ips >= 7.5 else -20.0
