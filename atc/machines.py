"""Library of tape machines that are still in use (studios, mastering, audiophiles) — defaults are editable (⚠)."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Machine:
    key: str
    brand: str
    model: str
    category: str                    # "new" | "studio" | "multitrack" | "audiophile" | "custom"
    formats: list[str]               # standards.FORMATS keys
    speeds: list[float]              # ips
    eqs: list[str]                   # "NAB" | "IEC1" | "AES"
    heads: str = "3"                 # "3" (separate repro) | "2" (record/play head) | "play" (playback only)
    io: str = "+4"                   # "+4" balanced pro | "-10" consumer
    note_en: str = ""
    note_vi: str = ""
    verified: bool = False           # True only when the values were checked against the manual
    no_adjust: tuple = ()            # adjustments this machine does not have (keys of ADJUSTMENTS)

    @property
    def name(self) -> str:
        return f"{self.brand} {self.model}"

    @property
    def can_record(self) -> bool:
        return self.heads != "play"


def M(key, brand, model, cat, formats, speeds, eqs, heads="3", io="+4", en="", vi="", no_adjust=()) -> Machine:
    return Machine(key, brand, model, cat, list(formats), list(speeds), list(eqs), heads, io, en, vi,
                   no_adjust=tuple(no_adjust))


# Adjustments the wizard can ask for. Most machines have all of them; some do not (e.g. the Studer C37 has no
# playback bass EQ). The user can switch them in Machine & tapes.
ADJUSTMENTS = [
    ("rep_level", ("Repro level", "Repro level")),
    ("rep_az", ("Repro azimuth", "Repro azimuth")),
    ("rep_hf", ("Repro HF EQ", "Repro HF EQ")),
    ("rep_lf", ("Repro LF (bass) EQ", "Repro LF EQ (bass)")),
    ("bias", ("Bias", "Bias")),
    ("rec_level", ("Record level", "Record level")),
    ("rec_az", ("Record azimuth", "Record azimuth")),
    ("rec_hf", ("Record HF EQ", "Record HF EQ")),
    ("rec_lf", ("Record LF (bass) EQ", "Record LF EQ (bass)")),
]
OPTIONAL_ADJUST = ["rep_lf", "rec_lf", "rec_hf", "rec_az"]     # the ones shown as switches


Q2 = ["q_2t_nab", "q_2t_din"]
PRO_EQ = ["NAB", "IEC1", "AES"]

MACHINES: list[Machine] = [
    # ---- currently manufactured
    M("revox_b77_mk3", "Revox", "B77 MK III", "new", ["q_2t_din"], [7.5, 15], ["IEC1", "NAB"],
      en="New production since 2025 (Villingen). 3-head, 2-track.", vi="Sản xuất mới từ 2025 (Villingen). 3 đầu, 2-track."),
    M("ballfinger_m063", "Ballfinger", "M 063", "new", Q2, [3.75, 7.5, 15], ["NAB", "IEC1"],
      en="Three speeds, NAB and IEC1/CCIR.", vi="3 tốc độ, NAB và IEC1/CCIR."),
    M("thorens_tm1600", "Thorens", "TM 1600", "new", ["q_2t_din"], [7.5, 15], ["IEC1", "NAB"], heads="play",
      en="Playback-only machine (built with Ballfinger): only the Repro steps apply.",
      vi="Máy chỉ phát (làm cùng Ballfinger): chỉ chạy các bước Repro."),
    M("metaxas", "Metaxas & Sins", "Tourbillon / Papillon", "new", Q2, [7.5, 15], ["NAB", "IEC1"],
      en="Check speeds/EQ in the manual.", vi="Kiểm tra tốc độ / EQ theo manual."),
    M("aad_tp1000", "Analog Audio Design", "TP-1000", "new", Q2, [7.5, 15], ["NAB", "IEC1"],
      en="Check speeds/EQ in the manual.", vi="Kiểm tra tốc độ / EQ theo manual."),
    # ---- studio 2-track / mastering
    M("studer_a80", "Studer", "A80 (RC / VU / MkII–IV)", "studio", Q2 + ["h_2t"], [7.5, 15, 30], PRO_EQ),
    M("studer_a810", "Studer", "A810 / A812", "studio", Q2 + ["h_2t"], [3.75, 7.5, 15, 30], PRO_EQ,
      en="Two speed ranges exist (3¾–15 or 7½–30). Alignment values are stored digitally per speed.",
      vi="Có 2 dải tốc độ (3¾–15 hoặc 7½–30). Thông số chỉnh lưu dạng số theo từng tốc độ."),
    M("studer_a820_2t", "Studer", "A820 (2-track)", "studio", Q2 + ["h_2t"], [7.5, 15, 30], PRO_EQ),
    M("studer_a807", "Studer", "A807", "studio", Q2, [3.75, 7.5, 15], PRO_EQ),
    M("studer_b67", "Studer", "B67", "studio", Q2, [3.75, 7.5, 15], ["NAB", "IEC1"]),
    M("ampex_atr102", "Ampex", "ATR-102 / ATR-104", "studio", ["q_2t_nab", "h_2t", "h_4t"], [3.75, 7.5, 15, 30], PRO_EQ,
      en="Bias oscillator 432 kHz. Separate pots per speed and EQ.",
      vi="Bias 432 kHz. Chiết áp riêng cho từng tốc độ và EQ."),
    M("ampex_ag440", "Ampex", "AG-440", "studio", ["q_full", "q_2t_nab", "h_4t", "i_8t"], [7.5, 15, 30], ["NAB", "IEC1", "AES"]),
    M("ampex_351", "Ampex", "351 (tube)", "studio", ["q_full", "q_2t_nab"], [7.5, 15], ["NAB"]),
    M("otari_mtr10", "Otari", "MTR-10 / MTR-12", "studio", Q2 + ["h_2t", "h_4t"], [3.75, 7.5, 15, 30], PRO_EQ),
    M("otari_mtr15", "Otari", "MTR-15 / MTR-20", "studio", Q2 + ["h_2t"], [7.5, 15, 30], PRO_EQ),
    M("otari_mx55", "Otari", "MX-55", "studio", Q2, [3.75, 7.5, 15], ["NAB", "IEC1"]),
    M("otari_mx5050", "Otari", "MX-5050 B / BII / BIII", "audiophile", Q2 + ["q_4t"], [3.75, 7.5, 15], ["NAB", "IEC1"],
      en="Very common semi-pro / audiophile deck; the BII used ICs that are now obsolete.",
      vi="Máy semi-pro / audiophile rất phổ biến."),
    M("mci_jh110", "MCI", "JH-110 (A/B/C)", "studio", Q2 + ["h_2t", "h_4t", "i_8t"], [7.5, 15, 30], PRO_EQ),
    M("3m_m79", "3M", "M79 / M56 / M23 / M64", "studio", ["q_2t_nab", "h_4t", "i_8t", "t_16t", "t_24t"], [7.5, 15, 30], PRO_EQ),
    M("scully_280", "Scully", "280 / 280B", "studio", ["q_full", "q_2t_nab", "h_4t"], [7.5, 15], ["NAB"]),
    M("telefunken_m15a", "Telefunken", "M15A", "studio", ["q_full", "q_2t_din"], [7.5, 15, 30], ["IEC1", "AES"],
      en="AEG-Telefunken. CCIR as standard; NAB amplifier boards existed.",
      vi="AEG-Telefunken. Chuẩn CCIR; có bo mạch NAB."),
    M("telefunken_m15", "Telefunken", "M15", "studio", ["q_full", "q_2t_din"], [7.5, 15, 30], ["IEC1", "AES"],
      en="1971 predecessor of the M15A. Speed pair 7½/15 or 15/30 by version; CCIR as standard (NAB boards existed).",
      vi="Đời trước M15A (1971). Cặp tốc độ 7½/15 hoặc 15/30 tùy bản; chuẩn CCIR (có bo NAB)."),
    M("telefunken_m10", "Telefunken", "M10 / M10A", "studio", ["q_full", "q_2t_din"], [7.5, 15, 30], ["IEC1", "AES"],
      en="Speed pair 7½/15 (R89) or 15/30 (R89a); tube electronics on early units, later solid-state. Tapes made "
         "before 1966 at 7½ ips may use the old 100 µs CCIR curve.",
      vi="Cặp tốc độ 7½/15 (R89) hoặc 15/30 (R89a); bản đầu dùng đèn, sau bán dẫn. Băng ghi trước 1966 ở 7½ ips "
         "có thể dùng đường CCIR cũ 100 µs."),
    M("telefunken_m5a", "Telefunken", "M5 / M5A (tube)", "studio", ["q_full", "q_2t_din"], [7.5, 15, 30], ["IEC1", "AES"],
      en="Tube broadcast machine (1954–). M5: three speeds; M5A: a pair, 15/30 or 7½/15. Check the head block "
         "(full-track or 2-track).",
      vi="Máy phát thanh dùng đèn (1954–). M5: 3 tốc độ; M5A: một cặp 15/30 hoặc 7½/15. Kiểm tra khối đầu "
         "(full-track hay 2-track)."),
    M("telefunken_m5b", "Telefunken", "M5B / M5C", "studio", ["q_full", "q_2t_din"], [7.5, 15, 30], ["IEC1", "AES"],
      en="Solid-state successors of the M5A; same transport. Speed pair 7½/15 or 15/30 by version.",
      vi="Bản bán dẫn kế tiếp M5A; cùng cơ cấu. Cặp tốc độ 7½/15 hoặc 15/30 tùy bản."),
    M("telefunken_t9", "Telefunken", "Magnetophon T9 (T9A / T9U)", "studio", ["q_full"], [7.5, 15, 30], ["IEC1", "AES"],
      en="1950s tube machine. T9A: 7½/15 ips; T9U: 15/30 ips. Original tapes may follow pre-1966 CCIR curves "
         "(100 µs at 7½ ips).",
      vi="Máy đèn thập niên 1950. T9A: 7½/15 ips; T9U: 15/30 ips. Băng gốc có thể theo đường CCIR trước 1966 "
         "(100 µs ở 7½ ips)."),
    M("studer_c37", "Studer", "C37 (tube)", "studio", ["q_full", "q_2t_din", "q_2t_nab"], [7.5, 15, 30], PRO_EQ,
      en="Tube studio machine (1960–). Speed pair 7½/15 on most units (15/30 versions exist); CCIR or NAB by the "
         "installed equalisers. No playback bass EQ: the repro LF response is checked, not adjusted.",
      vi="Máy studio dùng đèn (1960–). Đa số cặp 7½/15 (có bản 15/30); CCIR hoặc NAB theo bộ EQ lắp trong máy. Không có "
         "chỉnh bass phát lại: đáp tuyến LF repro chỉ kiểm tra, không chỉnh.", no_adjust=("rep_lf",)),
    M("otari_bx56", "Otari", "BX-56", "studio", ["q_2t_din"], [3.75, 7.5, 15], ["IEC1", "NAB"],
      en="MX-55 version for German broadcasters (≈ 1990s): German tape winding (oxide outside, heads below the tape) — "
         "it needs a calibration tape wound for it. 7½/15 ips (3¾/7½ by an internal switch); CCIR as standard, NAB "
         "modules exist. No VU meters, balanced XLR. Operating-level switch at the back: auto (320 nWb/m at 7½, 520 at "
         "15 ips) or 250 / 320 / 520 nWb/m.",
      vi="Bản MX-55 cho đài phát thanh Đức (≈ thập niên 1990): quấn băng kiểu Đức (mặt từ ra ngoài, đầu từ ở dưới) — "
         "cần băng hiệu chuẩn quấn kiểu này. 7½/15 ips (3¾/7½ bằng công tắc trong máy); chuẩn CCIR, có module NAB. "
         "Không có VU, XLR cân bằng. Công tắc operating level phía sau: auto (320 nWb/m ở 7½, 520 ở 15 ips) hoặc "
         "250 / 320 / 520 nWb/m."),
    M("studer_a62", "Studer", "A62", "studio", ["q_full", "q_2t_din", "q_2t_nab"], [3.75, 7.5, 15], ["IEC1", "NAB"],
      en="Transistorised (1964–72) with plug-in equalisers: CCIR or NAB depends on the cards fitted. Two speeds, "
         "usually 7½/15.",
      vi="Bán dẫn (1964–72), EQ dạng card cắm: CCIR hay NAB tùy card lắp. 2 tốc độ, thường 7½/15."),
    M("studer_b62", "Studer", "B62", "studio", ["q_full", "q_2t_din", "q_2t_nab"], [3.75, 7.5, 15], ["IEC1", "NAB"],
      en="Compact studio machine (1972–82), two speeds (usually 7½/15). CCIR or NAB by version.",
      vi="Máy studio gọn (1972–82), 2 tốc độ (thường 7½/15). CCIR hoặc NAB tùy bản."),
    M("philips_el3501", "Philips", "EL3500 / EL3501 / EL3503", "studio", ["q_full", "q_2t_din"], [7.5, 15],
      ["IEC1", "NAB"],
      en="Tube studio machines (late 1950s–60s), 7½/15 ips. The EL3501 has a NAB/IEC switch for record and playback.",
      vi="Máy studio dùng đèn (cuối 1950–1960), 7½/15 ips. EL3501 có công tắc NAB/IEC cho ghi và phát."),
    M("philips_n4520", "Philips", "N4520", "audiophile", ["q_4t"], [3.75, 7.5, 15], ["NAB", "IEC1"], io="-10",
      en="4-track, three speeds. The NAB/IEC switch only changes the curve at 15 ips; 3¾ and 7½ ips use "
         "3180 + 90 / 50 µs in both positions.",
      vi="4-track, 3 tốc độ. Công tắc NAB/IEC chỉ đổi đường cong ở 15 ips; 3¾ và 7½ ips dùng 3180 + 90 / 50 µs "
         "ở cả hai vị trí."),
    M("philips_n4522", "Philips", "N4522", "audiophile", ["q_2t_din"], [3.75, 7.5, 15], ["NAB", "IEC1"], io="-10",
      en="2-track version of the N4520. The NAB/IEC switch only changes the curve at 15 ips; 3¾ and 7½ ips use "
         "3180 + 90 / 50 µs in both positions.",
      vi="Bản 2-track của N4520. Công tắc NAB/IEC chỉ đổi đường cong ở 15 ips; 3¾ và 7½ ips dùng 3180 + 90 / 50 µs "
         "ở cả hai vị trí."),
    M("abe_ag30", "ABE", "AG30 / AG31", "studio", ["q_full", "q_2t_din"], [7.5, 15], ["IEC1"],
      en="Telefunken-group broadcast recorder, 7½/15 ips, CCIR. Electronics related to the M15.",
      vi="Máy ghi phát thanh của nhóm Telefunken, 7½/15 ips, CCIR. Mạch gần với M15."),
    M("abe_wg30", "ABE", "WG30 / WG31", "studio", ["q_full", "q_2t_din"], [7.5, 15], ["IEC1"], heads="play",
      en="Portable playback machine (Telefunken group), 7½/15 ips, CCIR; same playback board and heads as the M15. "
         "Mono and stereo versions: only the Repro steps apply.",
      vi="Máy phát xách tay (nhóm Telefunken), 7½/15 ips, CCIR; cùng bo phát và đầu từ với M15. Có bản mono và "
         "stereo: chỉ chạy các bước Repro."),
    M("nagra_ivs", "Nagra", "IV-S / T-Audio", "studio", ["q_2t_din"], [3.75, 7.5, 15], ["NAB", "IEC1"]),
    M("tascam_br20", "Tascam", "BR-20", "studio", ["q_2t_nab"], [7.5, 15], ["NAB", "IEC1"]),
    M("tascam_32", "Tascam", "32 / 22-2", "audiophile", ["q_2t_nab"], [7.5, 15], ["NAB"], io="-10"),
    # ---- multitrack
    M("studer_a827", "Studer", "A827", "multitrack", ["t_24t", "t_16t"], [7.5, 15, 30], PRO_EQ),
    M("studer_a820_mt", "Studer", "A820 (multitrack)", "multitrack", ["t_24t", "t_16t"], [7.5, 15, 30], PRO_EQ),
    M("studer_a800", "Studer", "A800 MkI–III", "multitrack", ["t_24t", "t_16t"], [7.5, 15, 30], PRO_EQ),
    M("studer_a80_mt", "Studer", "A80 (multitrack)", "multitrack", ["t_24t", "t_16t", "i_8t"], [15, 30], PRO_EQ),
    M("ampex_atr124", "Ampex", "ATR-116 / ATR-124", "multitrack", ["t_24t", "t_16t"], [15, 30], PRO_EQ),
    M("ampex_mm1200", "Ampex", "MM1100 / MM1200", "multitrack", ["t_24t", "t_16t"], [15, 30], PRO_EQ),
    M("otari_mtr90", "Otari", "MTR-90 (I–III)", "multitrack", ["t_24t", "t_16t"], [7.5, 15, 30], PRO_EQ),
    M("otari_mtr100", "Otari", "MTR-100", "multitrack", ["t_24t", "t_16t"], [15, 30], PRO_EQ),
    M("otari_mx80", "Otari", "MX-80 / MX-70", "multitrack", ["t_24t", "i_16t", "i_8t"], [15, 30], PRO_EQ),
    M("mci_jh24", "MCI", "JH-24", "multitrack", ["t_24t", "t_16t"], [15, 30], PRO_EQ),
    M("mci_jh16", "MCI", "JH-16", "multitrack", ["t_24t", "t_16t"], [15, 30], PRO_EQ),
    M("tascam_msr24", "Tascam", "MSR-24 / MSR-16", "multitrack", ["i_16t", "h_8t"], [15], ["IEC1"], heads="2", io="-10",
      en="Many narrow-format machines use a combined record/sync head: use Record-then-play mode.",
      vi="Nhiều máy khổ hẹp dùng chung đầu ghi/sync: dùng chế độ Ghi rồi phát."),
    M("tascam_38", "Tascam", "38 / 48 / 58", "multitrack", ["h_8t"], [15], ["IEC1"], io="-10"),
    M("tascam_atr60", "Tascam", "ATR-60 / MS-16", "multitrack", ["i_16t", "h_8t"], [15, 30], ["IEC1", "AES"]),
    M("fostex_g16", "Fostex", "B-16 / E-16 / G-16 / G-24S", "multitrack", ["h_8t", "i_16t"], [15], ["IEC1", "NAB"],
      heads="2", io="-10"),
    # ---- audiophile / consumer
    M("technics_rs1500", "Technics", "RS-1500 / 1506 / 1520 / 1700", "audiophile", ["q_2t_nab", "q_4t"], [3.75, 7.5, 15], ["NAB"],
      io="-10", en="Direct drive, isolated-loop tape path. Many versions fixed to NAB.",
      vi="Direct drive, đường băng isolated loop. Nhiều bản chỉ có NAB."),
    M("revox_a77", "Revox", "A77", "audiophile", ["q_2t_din", "q_4t"], [3.75, 7.5, 15], ["IEC1", "NAB"], io="-10"),
    M("revox_b77", "Revox", "B77 MkI / MkII", "audiophile", ["q_2t_din", "q_4t"], [3.75, 7.5, 15], ["IEC1", "NAB"], io="-10",
      en="High-speed (7½/15) and low-speed (3¾/7½) versions exist.", vi="Có bản tốc độ cao (7½/15) và thấp (3¾/7½)."),
    M("revox_pr99", "Revox", "PR99 MkI–III", "audiophile", ["q_2t_din"], [3.75, 7.5, 15], ["IEC1", "NAB"]),
    M("akai_gx747", "Akai", "GX-747 / GX-635D / GX-77", "audiophile", ["q_4t", "q_2t_nab"], [3.75, 7.5], ["NAB"], io="-10"),
    M("akai_gx4000", "Akai", "GX-4000D", "audiophile", ["q_4t"], [3.75, 7.5], ["NAB"], io="-10"),
    M("teac_x2000", "TEAC", "X-2000R / X-2000M / X-1000R", "audiophile", ["q_4t", "q_2t_nab"], [3.75, 7.5, 15], ["NAB"], io="-10"),
    M("teac_a3340", "TEAC", "A-3340S", "audiophile", ["q_4t_pro"], [7.5, 15], ["NAB"], io="-10"),
    M("pioneer_rt909", "Pioneer", "RT-707 / RT-909 / RT-2044", "audiophile", ["q_4t", "q_2t_nab"], [3.75, 7.5, 15], ["NAB", "IEC1"],
      io="-10"),
    M("sony_tc880", "Sony", "TC-765 / TC-766 / TC-880-2", "audiophile", ["q_2t_nab", "q_4t"], [7.5, 15], ["NAB"], io="-10"),
    M("tandberg_td20a", "Tandberg", "TD-20A", "audiophile", ["q_4t", "q_2t_din"], [3.75, 7.5, 15], ["NAB", "IEC1"], io="-10"),
    # ---- generic
    M("generic_3h", "Generic", "3-head recorder", "custom", ["q_2t_nab"], [3.75, 7.5, 15, 30], PRO_EQ),
    M("generic_2h", "Generic", "2-head recorder (record/play head)", "custom", ["q_2t_nab"], [3.75, 7.5, 15], ["NAB", "IEC1"],
      heads="2"),
    M("generic_play", "Generic", "Playback-only deck", "custom", ["q_2t_nab"], [3.75, 7.5, 15, 30], PRO_EQ, heads="play"),
]


def sort_key(m: Machine) -> tuple:
    """A–Z by brand and model, numbers in numeric order (MTR-10 < MTR-15 < MTR-90 < MTR-100); Generic entries last."""
    return (m.category == "custom", [int(t) if t.isdigit() else t.casefold() for t in re.split(r"(\d+)", m.name)])


MACHINES.sort(key=sort_key)
BY_KEY = {m.key: m for m in MACHINES}
CATEGORIES = {"new": ("Máy mới đang sản xuất", "Currently manufactured"),
              "studio": ("Studio · mastering 2-track", "Studio · 2-track mastering"),
              "multitrack": ("Multitrack", "Multitrack"),
              "audiophile": ("Audiophile · dân dụng", "Audiophile · consumer"),
              "custom": ("Chung", "Generic")}


def by_key(key: str) -> Machine:
    return BY_KEY.get(key, BY_KEY["generic_3h"])
