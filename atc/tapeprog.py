"""Calibration-tape programs: which tones are on the tape, in which order, and a follower that knows which section is
playing (so each wizard step uses exactly the tape's own sections, and the response is measured per section).

MRL multifrequency tapes follow MRL Publication 101 ("Multifrequency Reproducer Calibration Tapes for Open-Reel
Applications"): a 1 kHz reference-fluxivity section at the start and the end, an azimuth / phase / preliminary
response section (500 Hz, 8 kHz, 16 kHz; on ½" and wider also 500 Hz and 10 kHz), and 13 response tones from 32 Hz to
20 kHz in ascending order. Durations depend on the tape width. MRL's 6-digit catalogue numbers encode width, speed,
reference fluxivity and equalisation; `decode_mrl` reads them. Every other tape: the user types its tone list.
No Qt here."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

from . import analysis as A
from .i18n import L

# --------------------------------------------------------------------------- sections
ROLES = {
    "ref": ("Reference fluxivity", "Mức tham chiếu (reference fluxivity)"),
    "az_gain": ("Set gain for azimuth + response", "Đặt gain cho azimuth + đáp tuyến"),
    "az_coarse": ("Coarse azimuth / preliminary HF", "Azimuth thô / HF sơ bộ"),
    "az_fine": ("Fine azimuth / preliminary HF", "Azimuth tinh / HF sơ bộ"),
    "az_gain2": ("Set gain (2nd)", "Đặt gain (lần 2)"),
    "az_10k": ("Azimuth / HF 10 kHz", "Azimuth / HF 10 kHz"),
    "resp": ("Frequency response", "Đáp tuyến"),
    "ref_end": ("Reference fluxivity (end)", "Mức tham chiếu (cuối băng)"),
    "tone": ("Tone", "Tone"),
}
# which wizard step a section belongs to (the "Follow the tape" switch uses this)
ROLE_STEP = {"ref": "rep_level", "az_gain": "rep_az", "az_coarse": "rep_az", "az_fine": "rep_az", "az_gain2": "rep_az",
             "az_10k": "rep_az", "resp": "rep_resp", "ref_end": None, "tone": None}
AZ_ROLES = ("az_coarse", "az_fine", "az_10k")


@dataclass
class Section:
    role: str
    freq: float
    dur: float                       # nominal seconds (tape sheet)
    level_db: float = 0.0            # re the reference fluxivity

    def label(self) -> str:
        return f_label(self.freq)

    def role_name(self) -> str:
        en, vi = ROLES.get(self.role, ROLES["tone"])
        return L(vi, en)

    @property
    def hf(self) -> bool:
        """Usable for the HF EQ step (≥ 8 kHz, at the frequency-section level)."""
        return self.freq >= 7900 and self.role not in ("ref", "ref_end")


def f_label(f: float) -> str:
    if f >= 1000:
        v = f / 1000
        return f"{v:g} kHz"
    return f"{f:g} Hz"


# MRL Pub. 101, Table 2: (ref, 500, 8k, 16k, 500 (½"+), 10k (½"+), each response tone) seconds, by tape width
_MRL_DUR = {'¼"': (30, 20, 20, 20, 0, 0, 10), '½"': (57, 25, 20, 20, 22, 50, 11), '1"': (78, 37, 28, 28, 31, 68, 15),
            '2"': (120, 60, 45, 45, 47, 105, 25)}
MRL_RESP = [32.0, 63.0, 125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, 10000.0, 12500.0, 16000.0, 20000.0]


def mrl_multifrequency(width: str, section_db: float) -> list[Section]:
    d = _MRL_DUR.get(width, _MRL_DUR['¼"'])
    s = [Section("ref", 1000.0, d[0], 0.0), Section("az_gain", 500.0, d[1], section_db),
         Section("az_coarse", 8000.0, d[2], section_db), Section("az_fine", 16000.0, d[3], section_db)]
    if d[4]:
        s += [Section("az_gain2", 500.0, d[4], section_db), Section("az_10k", 10000.0, d[5], section_db)]
    s += [Section("resp", f, d[6], section_db) for f in MRL_RESP]
    s.append(Section("ref_end", 1000.0, d[0], 0.0))
    return s


# MRL short tapes (2–4 tones, about 1 minute each ⚠ — check the sheet; type the list for anything else)
SHORT_PROGRAMS = {
    "2": [1000.0, 10000.0],
    "3": [1000.0, 10000.0, 50.0],
    "4": [1000.0, 10000.0, 16000.0, 50.0],
}


def short_program(tones: list[float], section_db: float, dur: float = 60.0) -> list[Section]:
    out = []
    for i, f in enumerate(tones):
        if i == 0 and abs(f - 1000) < 1:
            out.append(Section("ref", f, dur, 0.0))
        elif f >= 5000:
            out.append(Section("az_coarse" if not any(s.role == "az_coarse" for s in out) else "az_fine", f, dur,
                               section_db))
        else:
            out.append(Section("resp", f, dur, section_db))
    return out


# --------------------------------------------------------------------------- typed programs
_TOK = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*(k|khz|hz)?\s*(?:/\s*([0-9]+(?:[.,][0-9]+)?)\s*s?)?\s*$", re.I)


def parse_program(text: str, section_db: float, default_dur: float = 10.0) -> list[Section]:
    """'1k/30, 500/20, 8k/20, 16k/20, 32/10 … 20k/10, 1k/30' → sections. Seconds after '/' are optional. Roles: a
    leading 1 kHz is the reference (a trailing one, its repeat); the longest rising (or falling) run of ≥ 4 tones is
    the frequency-response section; tones before it are azimuth (≥ 5 kHz) or gain (lower) tones."""
    toks = [t for t in re.split(r"[,;\s]+(?=[0-9])", text.strip()) if t.strip()]
    fs, ds = [], []
    for t in toks:
        m = _TOK.match(t.replace(" ", ""))
        if not m:
            raise ValueError(t)
        v = float(m.group(1).replace(",", "."))
        unit = (m.group(2) or "").lower()
        if unit.startswith("k"):
            v *= 1000
        fs.append(v)
        ds.append(float(m.group(3).replace(",", ".")) if m.group(3) else default_dur)
    if not fs:
        return []
    n = len(fs)
    roles = ["tone"] * n
    first = 1 if abs(fs[0] - 1000) < 1 else 0
    if first:
        roles[0] = "ref"
    last = n - 1 if n > 2 and abs(fs[-1] - 1000) < 1 and first else n
    if last < n:
        roles[-1] = "ref_end"
    # longest monotonic run → response section
    best = (0, 0)
    for direction in (1, -1):
        i = first
        while i < last:
            j = i
            while j + 1 < last and (fs[j + 1] - fs[j]) * direction > 0:
                j += 1
            if j - i + 1 > best[1] - best[0]:
                best = (i, j + 1)
            i = j + 1
    if best[1] - best[0] >= 4:
        for k in range(*best):
            roles[k] = "resp"
        head = range(first, best[0])
    else:
        head = range(first, last)
    seen_az = False
    for k in head:
        if roles[k] != "tone":
            continue
        if fs[k] >= 5000:
            roles[k] = "az_fine" if seen_az else "az_coarse"
            seen_az = True
        elif best[1] - best[0] >= 4:
            roles[k] = "az_gain"
        else:
            roles[k] = "resp"              # short tape: LF / mid tones are response checks
    return [Section(r, f, d, 0.0 if r in ("ref", "ref_end") else section_db) for r, f, d in zip(roles, fs, ds)]


def program_text(prog: list[Section]) -> str:
    def fl(f):
        return f"{f / 1000:g}k" if f >= 1000 else f"{f:g}"
    return ", ".join(f"{fl(s.freq)}/{s.dur:g}" for s in prog)


# --------------------------------------------------------------------------- MRL catalogue numbers (6 digits)
_W = {"2": '¼"', "3": '½"', "4": '1"', "5": '2"'}
_SPD = {"F": 3.75, "T": 7.5, "J": 15.0, "L": 30.0}
_FLUX = {"1": "200", "2": "250", "3": "G320", "4": "355"}
# (width digit, last two digits) → (speed, EQ): the multifrequency rows of MRL Pub. 101, Table 1
_CODE = {
    ("2", "01"): (3.75, "NAB"), ("2", "02"): (7.5, "IEC1"), ("2", "04"): (7.5, "NAB"), ("2", "03"): (15.0, "IEC1"),
    ("2", "05"): (15.0, "NAB"), ("2", "21"): (30.0, "AES"),
    ("3", "56"): (3.75, "NAB"), ("3", "28"): (7.5, "IEC1"), ("3", "18"): (7.5, "NAB"), ("3", "29"): (15.0, "IEC1"),
    ("3", "19"): (15.0, "NAB"), ("3", "20"): (30.0, "AES"),
    ("4", "57"): (3.75, "NAB"), ("4", "25"): (7.5, "IEC1"), ("4", "15"): (7.5, "NAB"), ("4", "26"): (15.0, "IEC1"),
    ("4", "16"): (15.0, "NAB"), ("4", "17"): (30.0, "AES"),
    ("5", "22"): (7.5, "IEC1"), ("5", "12"): (7.5, "NAB"), ("5", "23"): (15.0, "IEC1"), ("5", "13"): (15.0, "NAB"),
    ("5", "14"): (30.0, "AES"),
}
# numbers printed in MRL Pub. 101 (others are built from the same pattern: check them against your tape's sheet)
LISTED = set("""21F101 21F201 21T102 21T202 21T204 21T404 21J103 21J203 21J403 21J405 21L121 21L221 21L421
31F156 31F256 31T128 31T228 31T118 31T418 31J129 31J229 31J429 31J119 31J219 31J419 31L120 31L220 31L420
41F157 41F257 41T125 41T225 41T115 41T415 41J126 41J226 41J426 41J116 41J416 41L117 41L217 41L417
51T122 51T222 51T322 51T112 51T212 51T412 51J123 51J223 51J423 51J113 51J413 51L114 51L414""".split()) | {
    # G320 (DIN) tapes in a dealer's MRL list (Canford): ½" and wider at 15 ips carry the frequency section at −10 dB
    "21T302", "21J303", "31T328", "31J329", "41T325", "41J326", "51J323", "21T104", "21J105", "21J205", "31T218",
    "41T215", "41J216", "51J213", "51L214"}
_RX = re.compile(r"^\s*([2-5])1([FTJL])([1-4])(\d{2})(?:-?A)?\s*$", re.I)


@dataclass
class MrlPart:
    part: str
    width: str
    ips: float
    eq: str
    flux: str
    section_db: float
    fringing_comp: bool
    listed: bool

    def describe(self) -> str:
        eq = "IEC & NAB" if self.ips == 3.75 else {"IEC1": "IEC (CCIR)", "NAB": "NAB", "AES": "AES"}[self.eq]
        return (f"MRL {self.part}: {self.width} · {self.ips:g} ips · {eq} · {self.flux} nWb/m · "
                + L(f"phần đáp tuyến {self.section_db:+.0f} dB", f"frequency section {self.section_db:+.0f} dB")
                + (L(" · có bù fringing", " · fringing-compensated") if self.fringing_comp else ""))


def decode_mrl(part: str) -> MrlPart | None:
    """MRL 6-digit multifrequency number → its parameters (MRL Pub. 101); None if it is not one."""
    m = _RX.match(part or "")
    if not m:
        return None
    w, sp, fl, code = m.group(1), m.group(2).upper(), m.group(3), m.group(4)
    spec = _CODE.get((w, code))
    if spec is None or spec[0] != _SPD[sp]:
        return None
    ips, eq = spec
    if fl == "3" and eq != "IEC1":
        return None                                  # G320 (DIN fluxivity) tapes are IEC only
    base = f"{w}1{sp}{fl}{code}"
    sec = -10.0 if ips <= 7.5 or (fl == "3" and w != "2" and ips == 15.0) else 0.0
    return MrlPart(base, _W[w], ips, eq, _FLUX[fl], sec, w != "2", base in LISTED)


# --------------------------------------------------------------------------- follower
@dataclass
class SectionResult:
    t: list[float] = field(default_factory=list)
    freqs: list[float] = field(default_factory=list)
    levels: list[list[float]] = field(default_factory=list)      # per frame, per channel (dBFS)
    phases: list[list[float]] = field(default_factory=list)
    pend: list = field(default_factory=list)                     # recent frames away from the median (t, f, lv, ph)

    KEEP = 60                                                    # newest frames kept (≈ 3 s): follows a turned pot

    def clear(self):
        self.t.clear()
        self.freqs.clear()
        self.levels.clear()
        self.phases.clear()
        self.pend.clear()

    def add(self, t: float, f: float, lv: list[float], ph: list[float]):
        self.t.append(t)
        self.freqs.append(f)
        self.levels.append(lv)
        self.phases.append(ph)
        if len(self.t) > self.KEEP:
            for a in (self.t, self.freqs, self.levels, self.phases):
                del a[0]

    @property
    def n(self) -> int:
        return len(self.t)

    @property
    def span(self) -> float:
        return self.t[-1] - self.t[0] if len(self.t) > 1 else 0.0

    def level(self) -> list[float] | None:
        if not self.levels:
            return None
        return [float(v) for v in np.median(np.array(self.levels), axis=0)]

    def phase(self) -> list[float] | None:
        if not self.phases:
            return None
        a = np.radians(np.array(self.phases))
        return [float(v) for v in np.degrees(np.angle(np.mean(np.exp(1j * a), axis=0)))]

    def freq(self) -> float | None:
        return float(np.median(self.freqs)) if self.freqs else None


class TapeFollower:
    """Knows which section of the calibration tape is playing and measures each one at its own frequency.

    A section is recognised from the strongest tone (frequency within ±tol of the section, corrected for the measured
    tape speed) together with the program order (the next sections are preferred; going back means the tape was
    rewound) and, on tapes with a lower frequency section, the level re the reference tone. When hum or noise is
    stronger than a low tone, the current and the next section are looked for at their own frequency. Voice
    announcements and gaps are ignored (a section must hold for a few frames). Each section is measured at its own
    frequency (`analysis.measure_at`), after it has settled; frames that jump away from the section's median are
    left out."""

    SETTLE_S = 0.25
    HOLD_FRAMES = 3

    def __init__(self, program: list[Section]):
        self.prog = list(program)
        self.results = [SectionResult() for _ in self.prog]
        self.cur: int | None = None
        self.active = False
        self.t_start = 0.0
        self.t_now = 0.0
        self.speed = 1.0
        self.speed_known = False
        self.ref_level: float | None = None          # mean dBFS of the reference section
        self._cand: int | None = None
        self._cand_n = 0
        self.changes = 0

    # ------------------------------------------------------------ helpers
    def reset(self):
        for r in self.results:
            r.clear()
        self.cur = None
        self.active = False
        self.speed, self.speed_known, self.ref_level = 1.0, False, None
        self._cand, self._cand_n = None, 0

    def tol(self) -> float:
        return 0.015 if self.speed_known else 0.05

    def block_n(self, fs: float) -> int:
        """Analysis length for the current / next section: long enough to separate 32 Hz from 50 Hz hum."""
        fl = [self.prog[i].freq for i in (self.cur, (self.cur or 0) + 1) if i is not None and i < len(self.prog)]
        f = min(fl) if fl else 1000.0
        base = 32768 if f < 80 else 16384 if f < 300 else 8192    # 1.5 Hz bins below 80 Hz: 32 Hz clear of 50 Hz hum
        return int(base * fs / 48000.0)

    def matches(self, f: float) -> list[int]:
        tol = self.tol()
        return [i for i, s in enumerate(self.prog) if abs(f / (s.freq * self.speed) - 1) <= tol]

    def _choose(self, idx: list[int], lvl: float | None) -> int:
        if self.cur in idx:
            return self.cur
        if lvl is not None and self.ref_level is not None:
            near = [i for i in idx if abs((lvl - self.ref_level) - self.prog[i].level_db) <= 4.0]
            if near:
                idx = near
        if self.cur is None:
            return idx[0]
        fwd = [i for i in idx if 0 < i - self.cur <= 6]
        if fwd:
            return fwd[0]
        back = [i for i in idx if i < self.cur]
        if back:
            return back[0]                           # rewound (to the earliest place that plays it)
        return idx[0]

    def _pick(self, x, x_long, i, fs):
        """The block to measure section i with: long only for low tones (and only as long as that tone needs)."""
        f = self.prog[i].freq
        want = 32768 if f < 80 else 16384 if f < 300 else 8192
        want = int(want * fs / 48000.0)
        if x_long is not None and len(x_long) >= want and f < 300:
            return x_long[-want:]
        return x if len(x) <= want or f >= 300 else x[-want:]

    def _measure(self, x, fs, i, ref, t) -> A.ToneFrame:
        return A.measure_at(x, fs, self.prog[i].freq * self.speed, ref, t, tol=max(0.012, self.tol()))

    # ------------------------------------------------------------ main
    def feed(self, x: np.ndarray, fs: float, t: float, ref: int = 0, x_long: np.ndarray | None = None) -> bool:
        """One analysis block (n, tracks): `x` (short, ≈ 0.17 s) recognises the section; `x_long` (block_n long,
        default x) measures it — long windows resolve low tones from hum, but flutter smears high tones in them.
        Returns True when the playing section changed."""
        self.t_now = t
        if x is None or len(x) < 256:
            return False
        if x_long is None:
            x_long = x
        fr = A.analyze_block(x, fs, ref, t, fmin=20.0)
        cand = None
        if fr.valid and fr.ch:
            idx = self.matches(fr.freq)
            if idx:
                lvl = float(np.mean([c.level_dbfs for c in fr.ch]))
                cand = self._choose(idx, lvl)
        if cand is None and self.cur is not None:
            # a low tone under hum / noise: look for the current, then the next section at its own frequency
            for i in (self.cur, self.cur + 1):
                if i < len(self.prog) and self._measure(self._pick(x, x_long, i, fs), fs, i, ref, t).valid:
                    cand = i
                    break
        changed = False
        if cand is None:
            self.active = False
            self._cand, self._cand_n = None, 0
            return False
        if cand != self.cur:
            self._cand_n = self._cand_n + 1 if cand == self._cand else 1
            self._cand = cand
            if self._cand_n < self.HOLD_FRAMES:
                self.active = False
                return False
            self.cur = cand
            self.t_start = t
            self.changes += 1
            self.results[cand].clear()              # a new pass of this section replaces the last one
            changed = True
        self._cand, self._cand_n = None, 0
        self.active = True
        # measure the section at its own frequency once it has settled
        xm = self._pick(x, x_long, self.cur, fs)
        if t - self.t_start >= self.SETTLE_S + len(xm) / fs:
            m = self._measure(xm, fs, self.cur, ref, t)
            if m.valid:
                self._accept(self.cur, m, t)
        return changed

    def _accept(self, i: int, m: A.ToneFrame, t: float):
        r = self.results[i]
        lv = [c.level_dbfs for c in m.ch]
        if r.levels and len(r.levels[0]) != len(lv):
            r.clear()                                # the number of tracks changed: start this section again
        med = r.level()
        ph = [c.phase_deg for c in m.ch]
        if med is not None and r.n >= 5 and max(abs(a - b) for a, b in zip(lv, med)) > 1.5:
            # an edge / dropout / overlap is left out; a new level that holds steady (a pot was turned) is taken
            r.pend = (r.pend + [(t, m.freq, lv, ph)])[-4:]
            if len(r.pend) < 4 or np.ptp(np.array([p[2] for p in r.pend]), axis=0).max() > 0.6:
                return
            pend = list(r.pend)
            r.clear()
            for p in pend:
                r.add(*p)
            return
        r.pend.clear()
        r.add(t, m.freq, lv, ph)
        s = self.prog[i]
        if s.role in ("ref", "ref_end") and r.n >= 5:
            self.ref_level = float(np.mean(r.level()))
            f = r.freq()
            if f:
                sp = f / s.freq
                if abs(sp - 1) < 0.06:
                    self.speed, self.speed_known = sp, True

    # ------------------------------------------------------------ results
    def measured(self, i: int) -> bool:
        r = self.results[i]
        return r.n >= 6 and r.span >= 0.4

    def elapsed(self) -> float:
        return max(0.0, self.t_now - self.t_start) if self.cur is not None else 0.0

    def remaining(self) -> float | None:
        if self.cur is None:
            return None
        return max(0.0, self.prog[self.cur].dur - self.elapsed())

    def current(self) -> Section | None:
        return self.prog[self.cur] if self.cur is not None else None

    def next_section(self) -> Section | None:
        if self.cur is None:
            return self.prog[0] if self.prog else None
        return self.prog[self.cur + 1] if self.cur + 1 < len(self.prog) else None

    def response(self) -> list[tuple[float, list[float], list[float]]]:
        """(nominal freq, levels dBFS, phases) of every measured response section, in frequency order."""
        out = []
        for s, r in zip(self.prog, self.results):
            if s.role == "resp" and r.n >= 6 and r.span >= 0.4:
                out.append((s.freq, r.level(), r.phase()))
        return sorted(out, key=lambda p: p[0])

    def missing(self, role: str = "resp") -> list[Section]:
        return [s for i, s in enumerate(self.prog) if s.role == role and not self.measured(i)]

    def section_level(self, i: int) -> list[float] | None:
        return self.results[i].level() if self.measured(i) else None


def nearest_hf(prog: list[Section]) -> list[int]:
    """Sections usable for HF EQ (≥ 8 kHz at the frequency-section level), longest first."""
    idx = [i for i, s in enumerate(prog) if s.hf]
    return sorted(idx, key=lambda i: -prog[i].dur)


def advice(prog: list[Section]) -> str:
    """Notes for a tape: where to set HF EQ if the 10 kHz section is short, etc."""
    tips = []
    ten = [s for s in prog if abs(s.freq - 10000) < 1]
    hf = [s for s in prog if s.role in ("az_coarse", "az_fine") and s.freq >= 7900]
    if ten and max(s.dur for s in ten) <= 12 and hf:
        tips.append(L(f"10 kHz trên băng này chỉ {max(s.dur for s in ten):g} s: chỉnh HF EQ ở tone "
                      f"{' / '.join(f_label(s.freq) for s in hf)} của phần azimuth ({' / '.join(f'{s.dur:g} s' for s in hf)}), "
                      "rồi kiểm tra ở phần đáp tuyến.",
                      f"10 kHz is only {max(s.dur for s in ten):g} s on this tape: set HF EQ on the "
                      f"{' / '.join(f_label(s.freq) for s in hf)} azimuth-section tones "
                      f"({' / '.join(f'{s.dur:g} s' for s in hf)}), then check it in the frequency section."))
    return " ".join(tips)


def duration(prog: list[Section], gap: float = 2.0) -> float:
    return sum(s.dur + gap for s in prog)


def isfinite(v) -> bool:
    return v is not None and math.isfinite(v)
