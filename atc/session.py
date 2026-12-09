"""Alignment session: what was measured (before / after), saved as .atcal (JSON) and exported as an HTML report."""
from __future__ import annotations

import datetime as _dt
import html
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import APP_NAME, COMPANY, SLOGAN, VERSION, standards as S
from .i18n import L
from .setup import AlignSetup, LevelCal
from .numfmt import nz


@dataclass
class StepRecord:
    step: str
    title: str
    unit: str                                   # "dBu" | "dB" | "°" | "%"
    target: str = ""
    tracks: list[str] = field(default_factory=list)
    before: list[float | None] = field(default_factory=list)
    after: list[float | None] = field(default_factory=list)
    ok: bool | None = None
    note: str = ""
    time: str = ""


@dataclass
class Session:
    setup: AlignSetup = field(default_factory=AlignSetup)
    cal: LevelCal = field(default_factory=LevelCal)
    records: dict[str, StepRecord] = field(default_factory=dict)
    curves: dict[str, dict] = field(default_factory=dict)   # name → {"freqs": [...], "tracks": [[dB…]…], "phase": …}
    extras: dict[str, dict] = field(default_factory=dict)   # flutter, mol, noise …
    created: str = field(default_factory=lambda: _dt.datetime.now().isoformat(timespec="seconds"))

    def record(self, step: str, title: str, unit: str, values: list[float | None], ok: bool | None, target: str = "",
               note: str = "", tracks: list[str] | None = None, as_before: bool = False):
        r = self.records.get(step)
        if r is None:
            r = StepRecord(step, title, unit, target, tracks or self.setup.track_names())
            self.records[step] = r
        now = _dt.datetime.now().strftime("%H:%M:%S")
        if as_before or not r.before:
            r.before = list(values)
        if not as_before:
            r.after = list(values)
        r.ok, r.target, r.note, r.time = ok, target or r.target, note or r.note, now
        return r

    # ------------------------------------------------------------------ files
    def to_json(self) -> str:
        d = {"app": APP_NAME, "version": VERSION, "created": self.created, "setup": self.setup.to_dict(),
             "cal": dict(self.cal.to_dict(), **{"in": self.cal.in_dbu[:32], "out": self.cal.out_dbu[:32]}),
             "records": {k: vars(v) for k, v in self.records.items()}, "curves": self.curves, "extras": self.extras}
        return json.dumps(d, indent=1, default=float)

    def save(self, path: str | Path):
        Path(path).write_text(self.to_json(), encoding="utf-8")

    @staticmethod
    def load(path: str | Path) -> "Session":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        s = Session(AlignSetup.from_dict(d.get("setup", {})))
        c = d.get("cal", {})
        s.cal.in_dbu[: len(c.get("in", []))] = c.get("in", [])
        s.cal.out_dbu[: len(c.get("out", []))] = c.get("out", [])
        s.cal.update_from({k: v for k, v in c.items() if k not in ("in", "out", "in_dbu", "out_dbu")})
        for k, v in d.get("records", {}).items():
            s.records[k] = StepRecord(**v)
        s.curves = d.get("curves", {})
        s.extras = d.get("extras", {})
        s.created = d.get("created", s.created)
        return s


def _fmt(v, dec=2):
    if v is None:
        return "—"
    return f"{nz(v, dec):+.{dec}f}".replace("-", "−")


def report_html(sess: Session, svg_curves: dict[str, str] | None = None) -> str:
    s = sess.setup
    e = html.escape
    rows = []
    for r in sess.records.values():
        tr = ", ".join(f"{e(n)}: {_fmt(b)} → <b>{_fmt(a)}</b>" for n, b, a in zip(r.tracks, r.before, r.after))
        st = "✓" if r.ok else ("✗" if r.ok is False else "")
        cls = "ok" if r.ok else ("bad" if r.ok is False else "")
        rows.append(f"<tr><td>{e(r.title)}</td><td>{e(r.target)}</td><td>{tr} {e(r.unit)}</td>"
                    f"<td class='{cls}'>{st}</td><td>{e(r.note)}</td></tr>")
    ex = []
    fl = sess.extras.get("flutter")
    if fl:
        ex.append(f"<p><b>{L('Tốc độ & flutter', 'Speed & flutter')}:</b> {L('sai tốc độ', 'speed error')} "
                  f"{_fmt(fl.get('speed_pct'), 3)} % · {L('flutter có trọng số (≈ đỉnh)', 'weighted flutter (≈ peak)')} "
                  f"{fl.get('w_peak_pct', 0):.3f} % · WRMS {fl.get('w_rms_pct', 0):.3f} % · "
                  f"{L('không trọng số', 'unweighted')} {fl.get('unw_peak_pct', 0):.3f} % · drift {fl.get('drift_pct', 0):.3f} %</p>")
    perf = sess.extras.get("perf")
    if perf:
        ex.append("<p><b>MOL / S/N:</b> " + e(perf.get("text", "")) + "</p>")
    svgs = "".join(f"<h3>{e(k)}</h3>{v}" for k, v in (svg_curves or {}).items())
    ct = s.cal_tape
    c = sess.cal
    pad = f" · pad −{c.pad_db:g} dB" if c.pad_db else ""
    if c.relative:
        levelref = (L("Tương đối theo băng hiệu chuẩn", "Relative to the calibration tape") +
                    (f" ({c.rel_note})" if c.rel_ready else L(" (chưa đặt)", " (not set)")) + pad)
    else:
        levelref = L("dBu đã hiệu chuẩn", "Calibrated dBu") + pad
    if c.match_ref >= 0:
        match = c.match_date + " · " + ", ".join(f"In {int(k) + 1}: {nz(float(v), 2):+.2f} dB / {nz(c._get(c.match_us, int(k)), 1):+.1f} µs"
                                                 for k, v in c.match_db.items())
    else:
        match = L("không", "none")
    cert = c.cert()
    if cert is None:
        certtxt = L("chưa hiệu chuẩn bằng DMM", "not calibrated with a DMM")
    else:
        certtxt = L("đã kiểm tra với ", "verified with ") + cert.summary() + (L(" — nên đo lại", " — re-check due") if cert.due() else "")
    when = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{APP_NAME} — {e(s.machine.name)}</title>
<style>
body{{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;margin:32px;color:#1d1f23;max-width:1100px}}
h1{{margin:0;font-size:24px}} .slogan{{color:#b8730f;font-style:italic;margin:2px 0 18px}}
table{{border-collapse:collapse;width:100%;font-size:13px}} td,th{{border-bottom:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:#f4f4f6}} .ok{{color:#1a8f3c;font-weight:700}} .bad{{color:#c62828;font-weight:700}}
.meta td{{border:none;padding:2px 12px 2px 0}} footer{{margin-top:28px;color:#777;font-size:12px}}
</style></head><body>
<h1>{APP_NAME} — {L('Báo cáo cân chỉnh máy băng', 'Tape machine alignment report')}</h1>
<div class="slogan">{COMPANY} — {SLOGAN}</div>
<table class="meta">
<tr><td><b>{L('Máy', 'Machine')}</b></td><td>{e(s.machine_name or s.machine.name)} {e(s.serial)}</td>
<td><b>{L('Định dạng', 'Format')}</b></td><td>{e(S.FORMAT_BY_KEY.get(s.fmt, S.FORMATS[2])[1])}</td></tr>
<tr><td><b>{L('Tốc độ / EQ', 'Speed / EQ')}</b></td><td>{e(S.speed_label(s.ips))} · {e(S.eq_label(s.eq, s.ips))}</td>
<td><b>Operating level</b></td><td>{e(s.op_flux)} nWb/m = 0 VU = {nz(s.ol_dbu, 1):+.1f} dBu</td></tr>
<tr><td><b>{L('Băng hiệu chuẩn', 'Calibration tape')}</b></td><td colspan="3">{e(ct.describe())}</td></tr>
<tr><td><b>{L('Băng trắng', 'Blank tape')}</b></td><td>{e(s.blank_key)} · overbias {s.overbias:.1f} dB @ 10 kHz</td>
<td><b>{L('Người đo / ngày', 'Operator / date')}</b></td><td>{e(s.operator)} · {when}</td></tr>
<tr><td><b>{L('Chuẩn mức', 'Level reference')}</b></td><td>{e(levelref)}</td>
<td><b>{L('Khớp kênh', 'Channel match')}</b></td><td>{e(match)}</td></tr>
<tr><td><b>{L('Interface (DMM)', 'Interface (DMM)')}</b></td><td colspan="3">{e(certtxt)}</td></tr>
</table>
<h2>{L('Kết quả', 'Results')} ({L('trước → sau', 'before → after')})</h2>
<table><tr><th>{L('Bước', 'Step')}</th><th>{L('Mục tiêu', 'Target')}</th><th>{L('Các track', 'Tracks')}</th><th></th><th>{L('Ghi chú', 'Note')}</th></tr>
{''.join(rows)}</table>
{''.join(ex)}
{svgs}
<footer>{APP_NAME} {VERSION} · {COMPANY} · {SLOGAN}</footer>
</body></html>"""


def curve_svg(freqs: list[float], tracks: list[list[float]], names: list[str], ylabel: str = "dB",
              yr: tuple[float, float] = (-6, 6), w: int = 760, h: int = 240) -> str:
    """Small static SVG of response curves for the HTML report."""
    import math
    cols = ["#2EA8FF", "#FF5C8A", "#3DDC84", "#C86BFA", "#FFB020", "#4DD0E1", "#FF7043", "#90CAF9"]
    f1, f2 = 20.0, 20000.0
    X = lambda f: 50 + (w - 70) * (math.log10(max(f, f1)) - math.log10(f1)) / (math.log10(f2) - math.log10(f1))  # noqa: E731
    Y = lambda v: 10 + (h - 40) * (yr[1] - max(yr[0], min(yr[1], v))) / (yr[1] - yr[0])  # noqa: E731
    g = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" style="background:#fafafa;border:1px solid #ddd">']
    for f in (20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000):
        g.append(f'<line x1="{X(f):.1f}" y1="10" x2="{X(f):.1f}" y2="{h - 30}" stroke="#e2e2e2"/>'
                 f'<text x="{X(f):.1f}" y="{h - 14}" font-size="10" text-anchor="middle" fill="#666">'
                 f'{f / 1000:g}k</text>' if f >= 1000 else
                 f'<line x1="{X(f):.1f}" y1="10" x2="{X(f):.1f}" y2="{h - 30}" stroke="#e2e2e2"/>'
                 f'<text x="{X(f):.1f}" y="{h - 14}" font-size="10" text-anchor="middle" fill="#666">{f}</text>')
    step = (yr[1] - yr[0]) / 6
    for i in range(7):
        v = yr[0] + i * step
        g.append(f'<line x1="50" y1="{Y(v):.1f}" x2="{w - 20}" y2="{Y(v):.1f}" stroke="#e2e2e2"/>'
                 f'<text x="44" y="{Y(v) + 3:.1f}" font-size="10" text-anchor="end" fill="#666">{v:g}</text>')
    for k, (tr, nm) in enumerate(zip(tracks, names)):
        pts = " ".join(f"{X(f):.1f},{Y(v):.1f}" for f, v in zip(freqs, tr) if v is not None and v == v)
        c = cols[k % len(cols)]
        g.append(f'<polyline fill="none" stroke="{c}" stroke-width="1.6" points="{pts}"/>')
        g.append(f'<text x="{60 + 60 * k}" y="22" font-size="11" fill="{c}">{html.escape(nm)}</text>')
    g.append(f'<text x="8" y="14" font-size="10" fill="#666">{html.escape(ylabel)}</text></svg>')
    return "".join(g)
