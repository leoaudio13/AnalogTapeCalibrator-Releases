"""Reproducer calibration tape templates (any maker) and blank tape stocks (bias recommendations)."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import standards as S
from .i18n import L


# Makers of reproducer calibration (alignment / test) tapes. Only the tape's own sheet is authoritative: reference
# fluxivity, section levels and fringing compensation are entered from it. DIN tapes state fluxivity the DIN way
# (320 nWb/m DIN ≈ 290 nWb/m ANSI — the "G320" choice).
MAKERS = [
    ("MRL", "MRL — Magnetic Reference Laboratory"),
    ("STL", "STL — Standard Tape Laboratory"),
    ("JRF", "JRF Magnetic Sciences"),
    ("DIN", L("DIN (BASF / Agfa / EMTEC …), DIN-fluxivity", "DIN reference tape (BASF / Agfa / EMTEC …)")),
    ("Ampex", "Ampex"),
    ("Studer", "Studer / Revox"),
    ("Other", L("Khác / tự làm (băng chuẩn của xưởng)", "Other / shop-made reference tape")),
]


@dataclass
class CalTape:
    """A reproducer calibration tape (MRL, STL, JRF, DIN …). The printed sheet that comes with the tape is
    authoritative."""
    maker: str = "MRL"
    kind: str = "multi"              # "multi" (≈13 tones) | "short" (2–6 tones) | "flutter" (3150 Hz) | "sweep"
    width: str = '¼"'
    ips: float = 15.0
    eq: str = "IEC1"
    flux: str = "250"                # reference fluxivity label
    freq_section_db: float = -10.0   # level of the frequency-response section re the reference fluxivity
    fringing_comp: bool = False      # compensated for full-track → narrow-track fringing
    catalog: str = ""
    ref_freq: float = 1000.0
    az_freqs: list[float] = field(default_factory=lambda: [10000.0, 16000.0])
    flutter_freq: float = 3150.0
    program_text: str = ""           # the tape's tones in order ("1k/30, 500/20, …"); empty = known program or none

    def program(self):
        """Sections on this tape, in order (tapeprog.Section), or [] when unknown (sweep / unknown maker without a
        typed list). MRL multifrequency tapes follow MRL Pub. 101 for the tape width."""
        from . import tapeprog as TP
        if self.program_text.strip():
            try:
                return TP.parse_program(self.program_text, self.freq_section_db)
            except ValueError:
                return []
        if self.kind == "multi" and self.maker == "MRL":
            return TP.mrl_multifrequency(self.width, self.freq_section_db)
        if self.kind == "short" and self.maker == "MRL":
            return TP.short_program(TP.SHORT_PROGRAMS["4"], self.freq_section_db)
        return []

    def describe(self) -> str:
        k = {"multi": L("Multifrequency", "Multifrequency"), "short": L("Ngắn (2–6 tone)", "Short (2–6 tones)"),
             "flutter": L("Flutter & speed 3150 Hz", "Flutter & speed 3150 Hz"), "sweep": L("Slow sweep", "Slow sweep")}[self.kind]
        cat = f" · {self.catalog}" if self.catalog else ""
        return (f"{self.maker} {self.width} · {S.speed_label(self.ips)} · {S.EQ_NAMES.get(self.eq, self.eq)} · {self.flux} nWb/m · "
                f"{k}{cat}")


def default_cal_tape(width: str, ips: float, eq: str, flux: str = "250") -> CalTape:
    """Sensible template: freq section −10 dB at 7½ ips and below, 0 dB at 15/30 ips ⚠ (check the tape's sheet);
    fringing compensation on for ½" and wider."""
    return CalTape(kind="multi", width=width, ips=ips, eq=eq if ips < 30 else "AES", flux=flux,
                   freq_section_db=-10.0 if ips <= 7.5 else 0.0, fringing_comp=width != '¼"')


# MRL examples seen in MRL / dealer catalogues (for orientation; levels per the tape's own sheet)
EXAMPLES = [
    ("21T204", '¼"', 7.5, "NAB", "250", "multi", -10.0, False),
    ("21T104", '¼"', 7.5, "NAB", "200", "multi", -10.0, False),
    ("21J403", '¼"', 15.0, "IEC1", "355", "multi", 0.0, False),
    ("41J326", '1"', 15.0, "IEC1", "G320", "multi", -10.0, True),
    ("31J219", '½"', 15.0, "NAB", "250", "multi", 0.0, True),
    ("31J229", '½"', 15.0, "IEC1", "250", "multi", 0.0, True),
    ("31J329", '½"', 15.0, "IEC1", "G320", "multi", -10.0, True),
    ("299-005-482-111", '¼"', 15.0, "IEC1", "355", "short", 0.0, False),
    ("231-570-480-110", '¼"', 7.5, "NAB", "250", "flutter", 0.0, False),
]


@dataclass
class BlankTape:
    key: str
    name: str
    overbias_15: float               # dB drop at 10 kHz, 15 ips
    source: str
    op_flux: str = "250"             # typical operating level


BLANKS = [
    BlankTape("atr_master", "ATR Magnetics · ATR Master Tape", 3.0, "ATR Service alignment guide", "355"),
    BlankTape("rtm_sm900", "RTM / Recording The Masters · SM900", 3.0, "ATR Service alignment guide", "355"),
    BlankTape("rtm_sm911", "RTM / Recording The Masters · SM911", 3.0, "ATR Service alignment guide", "250"),
    BlankTape("ampex_456", "Ampex / Quantegy 456 (and Scotch 250/226/227)", 3.0, "3M recommended bias card", "250"),
    BlankTape("ampex_499", "Quantegy 499 / GP9 (and Scotch 996)", 4.0, "3M recommended bias card", "355"),
    BlankTape("agfa_468", "AGFA / BASF / Emtec 468 · 900 · 911", 3.0, "⚠ check RTM bias chart / machine manual", "250"),
    BlankTape("custom", "Custom", 3.0, L("Tự nhập", "User value"), "250"),
]
BLANK_BY_KEY = {b.key: b for b in BLANKS}


# --------------------------------------------------------------------------- where to buy (MRL web shop)
MRL_SHOP = "https://mrltapes.com/collections/all"
MRL_DEALERS = "https://mrltapes.com/pages/dealer-directory"
_MRL_FLUTTER_URL = {6.3: "https://mrltapes.com/products/flutter-and-speed-test-tape",
                    12.7: "https://mrltapes.com/products/flutter-and-speed-test-tape-1",
                    25.4: "https://mrltapes.com/products/1-flutter-and-speed-test-tape",
                    50.8: "https://mrltapes.com/products/2-flutter-and-speed-test-tape"}
# 3150 Hz flutter & speed test tapes, MRL Publication 570: (width mm, ips) → catalog number
_MRL_FLUTTER_PART = {(6.3, 3.75): "221-570-480-100", (6.3, 7.5): "231-570-480-107", (6.3, 15.0): "241-570-480-104",
                     (6.3, 30.0): "251-570-480-101", (12.7, 3.75): "321-570-480-109", (12.7, 7.5): "331-570-480-106",
                     (12.7, 15.0): "341-570-480-103", (12.7, 30.0): "351-570-480-100", (25.4, 3.75): "421-570-480-108",
                     (25.4, 7.5): "431-570-480-105", (25.4, 15.0): "441-570-480-102", (25.4, 30.0): "451-570-480-109",
                     (50.8, 7.5): "531-570-480-104", (50.8, 15.0): "541-570-480-101"}


def mrl_flutter(fmt: str, ips: float) -> tuple[str | None, str]:
    """The MRL flutter & speed tape for a format and speed: (catalog number or None, product page)."""
    from . import standards as S
    w = S.FORMAT_BY_KEY.get(fmt, S.FORMATS[2])[2]
    return _MRL_FLUTTER_PART.get((w, float(ips))), _MRL_FLUTTER_URL.get(w, MRL_SHOP)
