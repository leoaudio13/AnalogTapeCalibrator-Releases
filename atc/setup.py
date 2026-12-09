"""The alignment set-up (machine, format, speed, EQ, tapes, levels, channel map) and level conversions."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from . import machines, standards as S, tapes


@dataclass
class AlignSetup:
    machine_key: str = "generic_3h"
    machine_name: str = ""
    serial: str = ""
    fmt: str = "q_2t_nab"
    ips: float = 15.0
    eq: str = "IEC1"
    heads: str = "3"                 # "3" | "2" | "play"
    op_flux: str = "355"             # fluxivity that reads 0 VU (operating level)
    ol_dbu: float = 4.0              # machine output / input level at 0 VU (+4 dBu pro, −7.8 dBu = −10 dBV consumer)
    cal_tape: tapes.CalTape = field(default_factory=lambda: tapes.default_cal_tape('¼"', 15.0, "IEC1", "250"))
    blank_key: str = "atr_master"
    overbias_15: float = 3.0         # dB at 10 kHz / 15 ips (scaled for other speeds)
    tracks: int = 2
    in_map: list[int] = field(default_factory=lambda: [0, 1])     # tape track i → interface input channel
    out_map: list[int] = field(default_factory=lambda: [0, 1])    # tape track i → interface output channel
    ref_track: int = 0
    operator: str = ""
    notes: str = ""
    no_adjust: list[str] = field(default_factory=list)   # adjustments this machine lacks (machines.ADJUSTMENTS keys)
    follow_tape: bool = True                             # repro steps follow the calibration tape's sections

    # ------------------------------------------------------------------ derived
    @property
    def machine(self) -> machines.Machine:
        return machines.by_key(self.machine_key)

    @property
    def can_record(self) -> bool:
        return self.heads != "play"

    @property
    def two_head(self) -> bool:
        return self.heads == "2"

    @property
    def op_db(self) -> float:
        return S.flux_db(self.op_flux)

    @property
    def mrl_db(self) -> float:
        return S.flux_db(self.cal_tape.flux)

    def repro_target_dbu(self) -> float:
        """Machine output while playing the MRL reference-fluxivity tone."""
        return self.ol_dbu + (self.mrl_db - self.op_db)

    def freq_section_target_dbu(self) -> float:
        return self.repro_target_dbu() + self.cal_tape.freq_section_db

    def target_vu(self) -> float:
        return self.mrl_db - self.op_db

    @property
    def overbias(self) -> float:
        return S.overbias_for_speed(self.overbias_15, self.ips)

    @property
    def span_mm(self) -> float:
        return S.track_span_mm(self.fmt)

    def has(self, adj: str) -> bool:
        """The machine has this adjustment (e.g. "rep_lf")."""
        return adj not in self.no_adjust

    def track_names(self) -> list[str]:
        if self.tracks == 2:
            return ["L", "R"]
        if self.tracks == 1:
            return ["Mono"]
        return [str(i + 1) for i in range(self.tracks)]

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @staticmethod
    def from_dict(d: dict) -> "AlignSetup":
        s = AlignSetup()
        for k, v in d.items():
            if k == "cal_tape" and isinstance(v, dict):
                ct = tapes.CalTape()
                for kk, vv in v.items():
                    if hasattr(ct, kk):
                        setattr(ct, kk, vv)
                s.cal_tape = ct
            elif hasattr(s, k):
                setattr(s, k, v)
        return s


# --------------------------------------------------------------------------- interface level calibration
@dataclass
class LevelCal:
    """How interface readings become machine levels.

    in_dbu / out_dbu: dBu that corresponds to 0 dBFS (sine peak 1.0) on each interface input / output channel
    (the interface alone, without any pad).
    pad_db: attenuation of a pad between the machine outputs and the interface inputs (20 = a −20 dB pad).
    match_*: channel-match calibration (Y-split): per input channel gain (dB, added) and lag (µs, removed) relative to
        input `match_ref`, so every matched input reads exactly like the reference input.
    mode: "abs" = calibrated dBu (spec / AC meter / loopback); "rel" = levels referenced to the MRL tape: the dBu of
        0 dBFS on every input is derived from one track playing the MRL reference tone at the right level
        (`rel_offset`, includes the pad), so no meter is needed for the inputs.
    """
    in_dbu: list[float] = field(default_factory=lambda: [18.0] * 64)
    out_dbu: list[float] = field(default_factory=lambda: [18.0] * 64)
    in_trusted: bool = False
    out_trusted: bool = False
    pad_db: float = 0.0
    match_ref: int = -1                      # −1 = no channel match
    match_db: dict = field(default_factory=dict)      # {input channel: gain dB to add}
    match_us: dict = field(default_factory=dict)      # {input channel: lag in µs to remove}
    match_flat_db: dict = field(default_factory=dict)  # {input channel: worst response difference 30 Hz–18 kHz}
    match_date: str = ""
    mode: str = "abs"
    rel_offset: float | None = None
    rel_note: str = ""
    device: str = ""                         # audio device the match / tape reference were measured on
    certs: dict = field(default_factory=dict)  # {device: DMM certificate dict (atc.ifacecal.Certificate)}

    # ---- inputs
    def matched(self, ch: int) -> bool:
        return self.match_ref >= 0 and (ch == self.match_ref or str(ch) in self.match_db or ch in self.match_db)

    def _get(self, d: dict, ch: int, default=0.0) -> float:
        v = d.get(str(ch), d.get(ch, default))
        return float(v) if v is not None else default

    def match_gain_db(self, ch: int) -> float:
        return self._get(self.match_db, ch) if self.match_ref >= 0 and ch != self.match_ref else 0.0

    def match_lag_us(self, ch: int) -> float:
        return self._get(self.match_us, ch) if self.match_ref >= 0 and ch != self.match_ref else 0.0

    def iface_in(self, ch: int) -> float:
        """dBu at 0 dBFS of the interface input alone (no pad). Matched inputs share the reference input's value."""
        c = self.match_ref if self.matched(ch) else ch
        return self.in_dbu[c] if 0 <= c < len(self.in_dbu) else 18.0

    @property
    def relative(self) -> bool:
        return self.mode == "rel"

    @property
    def rel_ready(self) -> bool:
        return self.relative and self.rel_offset is not None

    def in_cal(self, ch: int) -> float:
        """dBu at the machine output that reads 0 dBFS on interface input `ch` (pad included)."""
        if self.rel_ready:
            return float(self.rel_offset)
        return self.iface_in(ch) + self.pad_db

    def out_cal(self, ch: int) -> float:
        return self.out_dbu[ch] if 0 <= ch < len(self.out_dbu) else 18.0

    def to_dbu(self, dbfs: float, ch: int) -> float:
        return dbfs + self.in_cal(ch)

    def out_dbfs_for(self, dbu: float, ch: int) -> float:
        return dbu - self.out_cal(ch)

    def set_in(self, ch: int, v: float):
        while len(self.in_dbu) <= ch:
            self.in_dbu.append(18.0)
        self.in_dbu[ch] = v

    def set_out(self, ch: int, v: float):
        while len(self.out_dbu) <= ch:
            self.out_dbu.append(18.0)
        self.out_dbu[ch] = v

    def clear_match(self):
        self.match_ref = -1
        self.match_db, self.match_us, self.match_flat_db = {}, {}, {}
        self.match_date = ""

    # ---- persistence
    def to_dict(self) -> dict:
        return {"in_dbu": self.in_dbu[:64], "out_dbu": self.out_dbu[:64], "in_trusted": self.in_trusted,
                "out_trusted": self.out_trusted, "pad_db": self.pad_db, "match_ref": self.match_ref,
                "match_db": {str(k): v for k, v in self.match_db.items()},
                "match_us": {str(k): v for k, v in self.match_us.items()},
                "match_flat_db": {str(k): v for k, v in self.match_flat_db.items()},
                "match_date": self.match_date, "mode": self.mode, "rel_offset": self.rel_offset,
                "rel_note": self.rel_note, "device": self.device, "certs": self.certs}

    def update_from(self, d: dict) -> "LevelCal":
        for k in ("in_dbu", "out_dbu"):
            if k in d:
                getattr(self, k)[: len(d[k])] = d[k]
        for k in ("in_trusted", "out_trusted"):
            if k in d:
                setattr(self, k, bool(d[k]))
        if "pad_db" in d:
            self.pad_db = float(d["pad_db"] or 0.0)
        if "match_ref" in d:
            self.match_ref = int(d["match_ref"])
        for k in ("match_db", "match_us", "match_flat_db"):
            if isinstance(d.get(k), dict):
                setattr(self, k, {str(kk): float(vv) for kk, vv in d[k].items()})
        self.match_date = str(d.get("match_date", self.match_date) or "")
        if d.get("mode") in ("abs", "rel"):
            self.mode = d["mode"]
        if "rel_offset" in d:
            self.rel_offset = None if d["rel_offset"] is None else float(d["rel_offset"])
        self.rel_note = str(d.get("rel_note", self.rel_note) or "")
        self.device = str(d.get("device", self.device) or "")
        if isinstance(d.get("certs"), dict):
            self.certs = dict(d["certs"])
        return self

    # ---- DMM certificate of the current device
    def cert(self):
        from .ifacecal import Certificate
        d = self.certs.get(self.device)
        return Certificate.from_dict(d) if d else None

    def set_cert(self, cert):
        """Store a certificate for the current device and use its values (interface only, no pad)."""
        cert.device = self.device
        self.certs[self.device] = cert.to_dict()
        self.apply_cert(cert)

    def apply_cert(self, cert):
        for ch, v in cert.outputs.items():
            self.set_out(int(ch), float(v["dbu"]))
        for ch, v in cert.inputs.items():
            self.set_in(int(ch), float(v))
        if cert.outputs:
            self.out_trusted = True
        if cert.inputs:
            self.in_trusted = True

    def device_changed(self, device: str) -> bool:
        """A channel match and a tape reference belong to one interface: drop them when the device changes."""
        if device == self.device:
            return False
        had = self.match_ref >= 0 or self.rel_offset is not None
        self.clear_match()
        self.rel_offset = None
        self.rel_note = ""
        self.device = device
        c = self.cert()
        if c is not None:                 # this interface was calibrated with a DMM before: use its values again
            self.apply_cert(c)
        return had


def volts_to_dbu(v_rms: float) -> float:
    return 20 * math.log10(max(v_rms, 1e-12) / 0.7746)


def dbu_to_volts(dbu: float) -> float:
    return 0.7746 * 10 ** (dbu / 20)


DBV_M10 = -10 + 20 * math.log10(1 / 0.7746)        # −10 dBV in dBu ≈ −7.78
