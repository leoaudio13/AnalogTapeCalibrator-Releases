"""GUI responsiveness benchmark with the demo machine (real Qt, real window unless QT_QPA_PLATFORM=offscreen).

    python tools/bench_gui.py [seconds-per-scenario] > bench.log

For each live screen it reports:
  · event-loop lag: how late a 5 ms timer fires (what the user feels as stutter / sluggish controls)
  · time spent per analysis tick (state._tick incl. every frame handler) and per paint, by widget class
  · screw → display latency: a demo pot is moved and the time until the screen shows the new value is measured
  · the top functions of the GUI thread (cProfile)
The user's settings are never touched (ATC_SETTINGS_INI → temp file)."""
from __future__ import annotations

import cProfile
import io
import os
import pstats
import sys
import tempfile
import time
from collections import defaultdict

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["ATC_SETTINGS_INI"] = os.path.join(tempfile.mkdtemp(prefix="atc-bench-"), "s.ini")
os.environ["ATC_UPDATE_CHECK"] = "0"

import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, QObject, QTimer  # noqa: E402

from atc import audio, i18n  # noqa: E402

i18n.set_lang("en")
from atc.gui import plots, widgets  # noqa: E402
from atc.gui.app import MainWindow, setup_app  # noqa: E402
from atc.gui import common, page_wizard  # noqa: E402
from atc.gui.state import AppState  # noqa: E402

common.ask = page_wizard.ask = lambda *a, **k: True        # never stop on a confirmation dialog
import faulthandler  # noqa: E402

faulthandler.dump_traceback_later(600, exit=True)          # never hang for ever

SECS = float(sys.argv[1]) if len(sys.argv) > 1 else 6.0
FULL = "max" in sys.argv[2:]
paint_t: dict[str, list[float]] = defaultdict(list)
tick_t: list[float] = []


def timed_paint(cls):
    orig = cls.paintEvent

    def pe(self, e):
        t = time.perf_counter()
        orig(self, e)
        paint_t[cls.__name__].append(time.perf_counter() - t)
    cls.paintEvent = pe


for c in (plots.PlotView, plots.LevelMeter, widgets.Lissajous, widgets.DeltaMeters):
    timed_paint(c)
_orig_tick = AppState._tick


def _tick(self):
    t = time.perf_counter()
    _orig_tick(self)
    tick_t.append(time.perf_counter() - t)


AppState._tick = _tick

app = setup_app([sys.argv[0]])
w = MainWindow(start_engine=False)
st = w.state
st.cfg = audio.AudioConfig(api=audio.DEMO_API, in_name=audio.DEMO_DEVICE, out_name=audio.DEMO_DEVICE, n_in=2, n_out=2)
ok, msg = st.start_engine()
assert ok, msg
if FULL:
    w.setGeometry(app.primaryScreen().availableGeometry())
else:
    w.resize(1440, 900)
w.show()
sim = st.sim
wiz = w.p_wizard
print(f"Qt platform: {app.platformName()} · devicePixelRatio {w.devicePixelRatio():g} · "
      f"window {w.width()}×{w.height()}")

class Counter(QObject):
    """Counts paint events (by widget class) and layout passes in the whole window."""

    def __init__(self):
        super().__init__()
        self.paints: dict[str, int] = defaultdict(int)
        self.layouts = 0
        self.layout_src: dict[str, int] = defaultdict(int)
        self.label_txt: dict[str, int] = defaultdict(int)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.Paint:
            self.paints[type(obj).__name__] += 1
            if type(obj).__name__ == "QLabel":
                self.label_txt[(obj.text() or obj.objectName() or "?")[:40]] += 1
        elif t == QEvent.Type.LayoutRequest:
            self.layouts += 1
            chain, o = [], obj
            for _ in range(3):
                if o is None:
                    break
                chain.append(type(o).__name__ + (f"#{o.objectName()}" if o.objectName() else ""))
                o = o.parent()
            self.layout_src[" < ".join(chain)] += 1
        return False


counter = Counter()
app.installEventFilter(counter)
lag: list[float] = []
_last = [time.perf_counter()]
probe = QTimer()
probe.setInterval(5)


def _probe():
    now = time.perf_counter()
    lag.append(now - _last[0] - 0.005)
    _last[0] = now


probe.timeout.connect(_probe)
probe.start()


def pump(sec: float, until=None) -> float | None:
    """Run the event loop for `sec`; with `until`, return the time when until() first became true."""
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < sec:
        app.processEvents()
        if until is not None and until():
            return time.perf_counter() - t0
        time.sleep(0.001)
    return None


def stats(v, scale=1000.0):
    if not v:
        return "—"
    a = np.array(v) * scale
    return f"mean {a.mean():.1f} · p95 {np.percentile(a, 95):.1f} · max {a.max():.1f} ms (n={len(a)})"


def scenario(name: str, setup, latency=None):
    setup()
    pump(1.5)
    lag.clear()
    tick_t.clear()
    paint_t.clear()
    counter.paints.clear()
    counter.layouts = 0
    counter.layout_src.clear()
    counter.label_txt.clear()
    _last[0] = time.perf_counter()
    prof = cProfile.Profile()
    prof.enable()
    t0 = time.perf_counter()
    pump(SECS)
    lat = latency() if latency else None
    wall = time.perf_counter() - t0
    prof.disable()
    print(f"\n===== {name}")
    print(f"event-loop lag   {stats(lag)}")
    print(f"analysis tick    {stats(tick_t)} · {len(tick_t) / wall:.1f}/s")
    busy = sum(tick_t) + sum(sum(v) for v in paint_t.values())
    for k, v in sorted(paint_t.items()):
        print(f"paint {k:12s} {stats(v)} · {len(v) / wall:.1f}/s")
    print(f"GUI thread busy  {busy / wall * 100:.0f} % (ticks + paints)")
    top = sorted(counter.paints.items(), key=lambda kv: -kv[1])[:12]
    print(f"repaints/s       " + ", ".join(f"{k} {v / wall:.0f}" for k, v in top)
          + f" · total {sum(counter.paints.values()) / wall:.0f}/s · layout passes {counter.layouts / wall:.0f}/s")
    if counter.layout_src:
        print("layout requests  " + "; ".join(f"{k} ×{v}" for k, v in sorted(counter.layout_src.items(),
                                                                              key=lambda kv: -kv[1])[:4]))
    if counter.label_txt:
        print("label repaints   " + "; ".join(f"'{k}' ×{v}" for k, v in sorted(counter.label_txt.items(),
                                                                              key=lambda kv: -kv[1])[:4]))
    if lat:
        print("screw → display  " + lat)
    s = io.StringIO()
    pstats.Stats(prof, stream=s).sort_stats("tottime").print_stats(18)
    print("\n".join(s.getvalue().splitlines()[6:30]), flush=True)


def go(k):
    w.nav.setCurrentRow(0)
    wiz._select(k)


def step_latency(move, read, secs=3.0):
    """Move a pot, sample the displayed value until it settles: time to reach 90 % of the final change."""
    t0 = time.perf_counter()
    v0 = read()
    move()
    ser = []
    while time.perf_counter() - t0 < secs:
        app.processEvents()
        v = read()
        if v is not None:
            ser.append((time.perf_counter() - t0, v))
        time.sleep(0.002)
    if v0 is None or len(ser) < 5:
        return None
    vf = float(np.median([v for t, v in ser if t > secs - 0.6]))
    if abs(vf - v0) < 1e-6:
        return None
    for t, v in ser:
        if abs(v - v0) >= 0.9 * abs(vf - v0):
            return t
    return None


def az_latency():
    ap = wiz.panel("rep_az")
    ok0 = sim.ok["rep_az"][0]
    res = []
    for i in range(4):
        off = 10 if i % 2 == 0 else 0
        res.append(step_latency(lambda: sim.set_pot("rep_az", 0, ok0 + off),
                                lambda: ap.meters.deltas[1] if ap.meters.deltas and len(ap.meters.deltas) > 1 else None))
    return "  ".join("—" if t is None else f"{t * 1000:.0f} ms" for t in res)


def noise_latency():
    rr = wiz.panel("rec_resp")
    ok0 = sim.ok["rec_hf"][0]

    def hf():
        t = rr.view.resp.traces.get("t0")
        if t is None:
            return None
        k = int(np.argmin(np.abs(t.x - 10000)))
        return float(t.y[k])
    res = []
    for i in range(4):
        off = 25 if i % 2 == 0 else 0
        res.append(step_latency(lambda: sim.set_pot("rec_hf", 0, ok0 + off), hf, 4.0))
    return "  ".join("—" if t is None else f"{t * 1000:.0f} ms" for t in res)


def setup_az():
    go("rep_az")


def setup_az_resp():
    go("rep_az")
    wiz.panel("rep_az").view.set_mode("resp", save=False)


def setup_rec_az():
    go("rec_az")


def setup_noise():
    go("rec_resp")
    rr = wiz.panel("rec_resp")
    rr.mode.setCurrentIndex(0)
    rr.b_run.setChecked(True)


def setup_meters():
    rr = wiz.panel("rec_resp")
    if rr.b_run.isChecked():
        rr.b_run.setChecked(False)
    w.nav.setCurrentRow(1)
    st.play_tone(1000.0, 0.0, owner="gen")


def setup_measure():
    st.stop_gen()
    w.nav.setCurrentRow(2)


def plot_micro():
    """Same live response curves, drawn in different ways (full-screen sized plot)."""
    rr = wiz.panel("rec_resp")
    src = rr.view.resp
    pv = plots.PlotView(True, (20, 20000), (-6, 6), " dB")
    pv.hlines = list(src.hlines)
    for k in src.order:
        t = src.traces[k]
        pv.set_trace(k, t.x, t.y, t.color.name(), t.width, t.dash, t.name, t.wrap)
    pv.resize(src.width(), src.height())
    pv.show()
    pump(0.3)
    npts = {k: len(t.x) for k, t in pv.traces.items()}
    span = {k: (float(np.nanmin(t.y)), float(np.nanmax(t.y))) for k, t in pv.traces.items()}
    print(f"\n===== plot drawing ({pv.width()}×{pv.height()}, points {npts}, y ranges {span})")
    for mode in ("auto", "normal", "aliased"):
        plots.PEN_MODE = mode
        for clip in (False, True):
            if clip:
                for t in pv.traces.values():
                    t.y = np.clip(t.y, -6.5, 6.5)
            pv.grab()
            ts = []
            for _ in range(30):
                t0 = time.perf_counter()
                pv.repaint()
                ts.append(time.perf_counter() - t0)
            print(f"{mode:9s} {'clipped' if clip else 'raw    '}  {stats(ts)}")
            for k, t in pv.traces.items():
                t.y = src.traces[k].y.copy()
    plots.PEN_MODE = "auto"
    pv.hide()


def run():
    wiz.panel("blank").confirm.setChecked(True)
    scenario("Wizard · Repro azimuth (XY)", setup_az, az_latency)
    scenario("Wizard · Repro azimuth (phase response)", setup_az_resp, az_latency)
    wiz.panel("rep_az").view.set_mode("xy", save=False)
    scenario("Wizard · Record azimuth", setup_rec_az)
    scenario("Wizard · Record response (pink noise)", setup_noise, noise_latency)
    plot_micro()
    scenario("Meters · XY", setup_meters)
    scenario("Response & phase page", setup_measure)


try:
    run()
finally:
    probe.stop()
    st.shutdown()
    print("\n=== done")
