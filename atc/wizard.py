"""Wizard logic (GUI-independent): steps, targets, evaluation, record-then-play programs."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import analysis as A, standards as S
from .i18n import L
from .setup import AlignSetup, LevelCal
from .numfmt import nz

# --------------------------------------------------------------------------- steps
REPRO = ["rep_level", "rep_az", "rep_hf", "rep_resp", "flutter"]
RECORD = ["blank", "bias", "rec_level", "rec_az", "rec_hf", "rec_resp", "perf"]
ALL_STEPS = ["machine", "interface", "levelcal", "prepare"] + REPRO + RECORD + ["report"]


def step_title(key: str) -> str:
    return {
        "machine": L("Máy & băng", "Machine & tapes"),
        "interface": L("Interface & kênh", "Interface & channels"),
        "levelcal": L("Hiệu chuẩn mức (dBu)", "Level calibration (dBu)"),
        "prepare": L("Chuẩn bị", "Preparation"),
        "rep_level": L("Repro level", "Repro level"),
        "rep_az": L("Repro azimuth", "Repro azimuth"),
        "rep_hf": L("Repro HF EQ", "Repro HF EQ"),
        "rep_resp": L("Đáp tuyến repro", "Repro response"),
        "flutter": L("Tốc độ & flutter", "Speed & flutter"),
        "blank": L("Lắp băng trắng", "Load blank tape"),
        "bias": L("Bias", "Bias"),
        "rec_level": L("Record level", "Record level"),
        "rec_az": L("Record azimuth", "Record azimuth"),
        "rec_hf": L("Record HF EQ", "Record HF EQ"),
        "rec_resp": L("Đáp tuyến record", "Record response"),
        "perf": L("Thông số (MOL, S/N)", "Performance (MOL, S/N)"),
        "report": L("Báo cáo", "Report"),
    }[key]


def steps_for(setup: AlignSetup) -> list[str]:
    if not setup.can_record:
        return [s for s in ALL_STEPS if s not in RECORD]
    if setup.two_head:
        # 2-head: record level / azimuth / HF / response / MOL / noise come out of one record-then-play program
        return [s for s in ALL_STEPS if s not in ("rec_level", "rec_az", "rec_hf", "perf")]
    return list(ALL_STEPS)


# --------------------------------------------------------------------------- targets
@dataclass
class Target:
    kind: str                     # "level" | "phase" | "relative" | "bias"
    freq: float
    dbu: float = 0.0              # absolute target (level)
    tol: float = 0.25
    note: str = ""


def target_for(step: str, s: AlignSetup) -> Target | None:
    ct = s.cal_tape
    if step == "rep_level":
        return Target("level", ct.ref_freq, s.repro_target_dbu(), S.TOL["level"])
    if step in ("rep_az", "rec_az"):
        return Target("phase", 10000.0, 0.0, S.TOL["azimuth_deg"])
    if step == "rep_hf":
        return Target("level", 10000.0, s.freq_section_target_dbu(), S.TOL["hf"],
                      L("so với mức phần đáp tuyến", "re the frequency-section level"))
    if step == "rec_level":
        return Target("level", 1000.0, s.ol_dbu, S.TOL["level"])
    if step == "rec_hf":
        return Target("relative", 10000.0, 0.0, S.TOL["hf"])
    if step == "bias":
        return Target("bias", 10000.0, -s.overbias, S.TOL["bias"])
    return None


def gen_level_db(step: str, s: AlignSetup) -> float:
    """Generator level in dB re OL for record steps."""
    if step == "bias":
        return S.bias_test_level_db(s.ips)
    if step in ("rec_hf", "rec_resp", "rec_az"):
        return S.hf_test_level_db(s.ips)
    return 0.0


# --------------------------------------------------------------------------- evaluation
@dataclass
class TrackReading:
    dbu: float
    delta: float                  # dB from target (level) or degrees (phase)
    ok: bool
    phase: float = 0.0
    extra: dict = field(default_factory=dict)


def evaluate_level(fr: A.ToneFrame, s: AlignSetup, cal: LevelCal, target_dbu: float, tol: float) -> list[TrackReading]:
    out = []
    for i, ch in enumerate(s.in_map[: s.tracks]):
        if i >= len(fr.ch):
            break
        c = fr.ch[i]
        dbu = cal.to_dbu(c.level_dbfs, ch)
        d = dbu - target_dbu
        out.append(TrackReading(dbu, d, abs(d) <= tol, c.phase_deg))
    return out


def evaluate_phase(fr: A.ToneFrame, s: AlignSetup, cal: LevelCal, tol: float) -> list[TrackReading]:
    out = []
    for i, ch in enumerate(s.in_map[: s.tracks]):
        if i >= len(fr.ch):
            break
        c = fr.ch[i]
        dbu = cal.to_dbu(c.level_dbfs, ch)
        ph = c.phase_deg
        dt = A.phase_to_dt(ph, fr.freq)
        out.append(TrackReading(dbu, ph, abs(ph) <= tol, ph, {"dt_us": dt * 1e6,
                                                              "arcmin": S.azimuth_arcmin(dt, s.ips, s.span_mm * i /
                                                                                         max(1, s.tracks - 1))}))
    return out


def azimuth_summary(fr: A.ToneFrame, s: AlignSetup) -> dict:
    """Outer-track phase, time offset and head tilt."""
    if not fr.ch or len(fr.ch) < 2:
        return {}
    last = min(len(fr.ch), s.tracks) - 1
    ph = fr.ch[last].phase_deg - fr.ch[s.ref_track].phase_deg
    ph = float(A.wrap_deg(ph))
    dt = A.phase_to_dt(ph, fr.freq)
    return {"phase": ph, "dt_us": dt * 1e6, "arcmin": S.azimuth_arcmin(dt, s.ips, s.span_mm), "freq": fr.freq,
            "sum_loss_db": 20 * math.log10(max(1e-6, abs(math.cos(math.radians(ph / 2)))))}


# --------------------------------------------------------------------------- bias tracking
class BiasTracker:
    """Follows the 10 kHz repro level while the bias pot is turned: remembers the peak per track and reports the
    drop from it. target = −overbias (dB)."""

    def __init__(self, n: int):
        self.peak = [None] * n
        self.history: list[list[float]] = [[] for _ in range(n)]

    def reset(self, n: int | None = None):
        n = n or len(self.peak)
        self.peak = [None] * n
        self.history = [[] for _ in range(n)]

    def push(self, levels: list[float]):
        for i, v in enumerate(levels[: len(self.peak)]):
            if self.peak[i] is None or v > self.peak[i]:
                self.peak[i] = v
            h = self.history[i]
            h.append(v)
            if len(h) > 600:
                h.pop(0)

    def drop(self, i: int, level: float) -> float | None:
        p = self.peak[i] if i < len(self.peak) else None
        return None if p is None else level - p

    def passed_peak(self, i: int, margin: float = 0.3) -> bool:
        h = self.history[i] if i < len(self.history) else []
        if len(h) < 5 or self.peak[i] is None:
            return False
        k = int(np.argmax(h))
        return k < len(h) - 1 and h[-1] < self.peak[i] - margin


# --------------------------------------------------------------------------- record-then-play programs (2-head machines)
@dataclass
class ProgItem:
    kind: str                     # "ident" | "level" | "hf" | "hf_ref" | "resp" | "mol" | "bias" | "noise"
    freq: float
    level_db: float               # re OL
    dur: float
    label: str = ""


GAP = 0.8
IDENT = 440.0


def full_program(s: AlignSetup) -> list[ProgItem]:
    hf = S.hf_test_level_db(s.ips)
    items = [ProgItem("ident", IDENT, -10.0, 2.0, "ident"),
             ProgItem("level", 1000.0, 0.0, 6.0, "1 kHz @ OL"),
             ProgItem("hf_ref", 1000.0, hf, 4.0, f"1 kHz @ {nz(hf, 0):+.0f} dB"),
             ProgItem("hf", 10000.0, hf, 5.0, f"10 kHz @ {nz(hf, 0):+.0f} dB")]
    for f in S.response_freqs(s.ips):
        items.append(ProgItem("resp", f, hf, 2.5, f"{f:g} Hz"))
    for lv in range(-4, 16, 2):
        items.append(ProgItem("mol", 1000.0, float(lv), 1.6, f"1 kHz @ {lv:+d} dB"))
    items.append(ProgItem("ident", IDENT, -10.0, 1.5, "end"))
    items.append(ProgItem("noise", 0.0, -200.0, 6.0, L("im lặng (noise)", "silence (noise)")))
    return items


def bias_program(s: AlignSetup, n_marks: int = 7, seg_s: float = 6.0, gap_s: float = 3.0) -> list[ProgItem]:
    lv = S.bias_test_level_db(s.ips)
    items = [ProgItem("ident", IDENT, -10.0, 2.0, "ident")]
    for i in range(n_marks):
        items.append(ProgItem("bias", 10000.0, lv, seg_s, f"{L('vạch', 'mark')} {i + 1}"))
    return items


def program_gap(items: list[ProgItem], i: int, gap_s: float = GAP) -> float:
    return gap_s if items[i].kind != "bias" else 3.0


def render_program(items: list[ProgItem], fs: float, out_dbfs_at_ol: list[float]) -> tuple[np.ndarray, list[float]]:
    """Render to (n, channels); returns the signal and each item's start time (s)."""
    nch = len(out_dbfs_at_ol)
    parts, starts = [], []
    t = 0.0
    for i, it in enumerate(items):
        gap = 3.0 if it.kind == "bias" else GAP
        if parts or it.kind == "bias":
            parts.append(np.zeros((int(gap * fs), nch)))
            t += gap
        starts.append(t)
        n = int(it.dur * fs)
        if it.kind == "noise" or it.freq <= 0:
            parts.append(np.zeros((n, nch)))
        else:
            tt = np.arange(n) / fs
            env = np.minimum(1, np.minimum(tt, it.dur - tt) / 0.01)
            x = np.sin(2 * np.pi * it.freq * tt) * env
            amps = np.array([10 ** ((o + it.level_db) / 20) for o in out_dbfs_at_ol])
            parts.append(np.clip(x[:, None] * amps[None, :], -1, 1))
        t += it.dur
    parts.append(np.zeros((int(1.0 * fs), nch)))
    return np.vstack(parts), starts


@dataclass
class ProgramResult:
    level: list[float] | None = None          # dBu at 1 kHz OL
    hf_delta: list[float] | None = None       # 10k − 1k (dB)
    hf_phase: list[float] | None = None       # degrees at 10 kHz re reference track
    response: list[tuple[float, list[float], list[float]]] = field(default_factory=list)   # (f, dB re 1k, phase)
    mol: list[float | None] | None = None     # dB re OL
    noise_dbfs: list[float] | None = None
    noise_a_dbfs: list[float] | None = None
    bias_levels: list[list[float]] = field(default_factory=list)   # [mark][track] dBFS
    found: int = 0
    expected: int = 0


def analyze_program(x: np.ndarray, fs: float, items: list[ProgItem], s: AlignSetup, cal: LevelCal) -> ProgramResult:
    x = np.asarray(x, float)
    if x.ndim == 1:
        x = x[:, None]
    segs = A.segment_tones(x, fs, min_len_s=0.6, ref=s.ref_track)
    # start after the first ident tone
    start = next((i for i, g in enumerate(segs) if abs(g.freq / IDENT - 1) < 0.04), -1)
    segs = segs[start + 1:] if start >= 0 else segs
    tone_items = [it for it in items if it.kind not in ("ident", "noise")]
    if items and items[0].kind == "ident":
        pass
    matched = A.match_program(segs, [it.freq for it in tone_items])
    res = ProgramResult(expected=len(tone_items), found=sum(m is not None for m in matched))
    nt = min(s.tracks, x.shape[1])

    def dbu(seg, i):
        return cal.to_dbu(seg.level_dbfs[i], s.in_map[i] if i < len(s.in_map) else i)

    hf_ref = None
    mol_lv, mol_h3 = [], [[] for _ in range(nt)]
    for it, sg in zip(tone_items, matched):
        if sg is None:
            continue
        if it.kind == "level":
            res.level = [dbu(sg, i) for i in range(nt)]
        elif it.kind == "hf_ref":
            hf_ref = sg
        elif it.kind == "hf" and hf_ref is not None:
            res.hf_delta = [sg.level_dbfs[i] - hf_ref.level_dbfs[i] for i in range(nt)]
            res.hf_phase = [float(A.wrap_deg(sg.phase_deg[i])) for i in range(nt)]
        elif it.kind == "resp":
            ref = hf_ref.level_dbfs if hf_ref is not None else [0.0] * nt
            res.response.append((it.freq, [sg.level_dbfs[i] - ref[i] for i in range(nt)],
                                 [float(A.wrap_deg(sg.phase_deg[i])) for i in range(nt)]))
        elif it.kind == "mol":
            mol_lv.append(it.level_db)
            for i in range(nt):
                mol_h3[i].append(sg.h3_pct[i])
        elif it.kind == "bias":
            res.bias_levels.append([sg.level_dbfs[i] for i in range(nt)])
    if mol_lv:
        res.mol = [A.mol_from_sweep(mol_lv, mol_h3[i]) for i in range(nt)]
    # noise: after the closing ident
    if any(it.kind == "noise" for it in items):
        ends = [g for g in A.segment_tones(x, fs, 0.6, s.ref_track) if abs(g.freq / IDENT - 1) < 0.04]
        if len(ends) >= 2:
            t0 = ends[-1].t1 + GAP + 0.8
            a, b = int(t0 * fs), int((t0 + 4.0) * fs)
            if b <= len(x):
                blk = x[a:b]
                res.noise_dbfs = [A.noise_dbfs(blk[:, i], fs) for i in range(nt)]
                res.noise_a_dbfs = [A.noise_dbfs(blk[:, i], fs, "A") for i in range(nt)]
    return res


def best_bias_mark(levels: list[list[float]], track: int, overbias: float) -> tuple[float | None, int | None]:
    """From the per-mark 10 kHz levels, the (fractional) mark where the level is `overbias` dB below the peak on the
    high-bias side; also returns the peak mark (1-based)."""
    if not levels:
        return None, None
    v = np.array([m[track] for m in levels])
    k = int(np.argmax(v))
    tgt = v[k] - overbias
    for j in range(k + 1, len(v)):
        if v[j] <= tgt:
            r = (v[j - 1] - tgt) / (v[j - 1] - v[j]) if v[j - 1] != v[j] else 0
            return j + r + 0.0, k + 1          # marks are 1-based: index j-1 → mark j
    return None, k + 1
