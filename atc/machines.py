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

    @property
    def name(self) -> str:
        return f"{self.brand} {self.model}"

    @property
    def can_record(self) -> bool:
        return self.heads != "play"


def M(key, brand, model, cat, formats, speeds, eqs, heads="3", io="+4", en="", vi="") -> Machine:
    return Machine(key, brand, model, cat, list(formats), list(speeds), list(eqs), heads, io, en, vi)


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
    M("telefunken_m15a", "Telefunken / AEG", "M15A", "studio", ["q_full", "q_2t_din"], [7.5, 15, 30], ["IEC1", "AES"]),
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
