"""Make marketing screenshots of AnalogTapeCalibrator with the Demo machine (real Qt window, Retina grab).

    python tools/make_screenshots.py [out_dir]
Uses a temporary settings file, never the user's own settings. Clarity Productions — Engineered for Clarity."""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "screenshots")
os.makedirs(OUT, exist_ok=True)
os.environ["ATC_SETTINGS_INI"] = os.path.join(tempfile.mkdtemp(prefix="atc-shots-"), "s.ini")
LANG = os.environ.get("ATC_SHOT_LANG", "en")

from atc import i18n  # noqa: E402

i18n.set_lang(LANG)

from atc import audio  # noqa: E402
from atc.gui.app import MainWindow, setup_app  # noqa: E402

app = setup_app([sys.argv[0]])
w = MainWindow(start_engine=False)
st = w.state
st.cfg = audio.AudioConfig(api=audio.DEMO_API, in_name=audio.DEMO_DEVICE, out_name=audio.DEMO_DEVICE, n_in=2, n_out=2)
st.start_engine()
w.resize(1680, 1000)
w.show()
w.raise_()
w.dock.setVisible(False)          # clean shots: hide the demo-pot panel
w.nav.setCurrentRow(0)
wiz = w.p_wizard
sim = st.sim
n = [0]


def pump(sec):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        time.sleep(0.01)


def shot(name):
    pump(0.4)
    pm = w.grab()
    p = os.path.join(OUT, f"{n[0] + 1:02d}-{name}.png")
    pm.save(p, "PNG")
    n[0] += 1
    print("saved", p, pm.width(), "x", pm.height())


def goto(k):
    wiz._select(k)
    pump(0.5)


# machine set-up: Studer A810, 15 ips IEC1, MRL 250 on a +6 machine
mp = wiz.panel("machine")
mp.machine.setCurrentIndex(mp.machine.findData("studer_a810"))
pump(0.2)
mp.speed.setCurrentIndex(mp.speed.findData(15.0))
mp.eq.setCurrentIndex(mp.eq.findData("IEC1"))
mp.op.setCurrentIndex(mp.op.findData("355"))
mp.flux.setCurrentIndex(mp.flux.findData("250"))
mp.serial.setText("A810 #1")
mp._changed()
goto("machine")
shot("machine-and-tapes")

for cb in wiz.panel("prepare").checks:
    cb.setChecked(True)

# repro level, before alignment
goto("rep_level")
pump(3.0)
shot("repro-level")

# repro azimuth (XY), misaligned
goto("rep_az")
pump(2.5)
shot("repro-azimuth-xy")

# repro response: short sections so the whole frequency section is read quickly
orig = sim._mrl_plan
sim._mrl_plan = lambda: [(f, lv, 1.0) for f, lv, _d in orig()]
for k in range(2):
    sim.set_pot("rep_level", k, sim.ok["rep_level"][k])
    sim.set_pot("rep_hf", k, sim.ok["rep_hf"][k] + (8 if k == 0 else -6))
goto("rep_resp")
sim.t = sum(p[2] + 0.4 for p in sim._mrl_plan()[:3])
pump(22.0)
shot("repro-response-xy")
wiz.panel("rep_resp").view.phase_pane.set_mode("resp")
pump(0.5)
shot("repro-response-phase")
wiz.panel("rep_resp").view.phase_pane.set_mode("xy")
sim._mrl_plan = orig

# speed & flutter
goto("flutter")
fp = wiz.panel("flutter")
fp.secs.setCurrentIndex(fp.secs.findData(5.0))
fp._measure()
pump(6.5)
shot("speed-flutter")

# record side
goto("blank")
wiz.panel("blank").confirm.setChecked(True)
goto("bias")
for k in range(2):
    sim.set_pot("bias", k, sim.ok["bias"][k] - 32)
pump(1.5)
wiz.panel("bias").bt.reset(2)
for step in range(18):
    for k in range(2):
        sim.set_pot("bias", k, sim.ok["bias"][k] - 32 + step * 2.0)
    pump(0.6)
shot("bias")
for k in range(2):
    sim.set_pot("bias", k, sim.ok["bias"][k])

goto("rec_resp")
rr = wiz.panel("rec_resp")
rr.mode.setCurrentIndex(rr.mode.findData("noise"))
rr.b_run.setChecked(True)
pump(5.0)
shot("record-response-pink-noise")
rr.b_run.setChecked(False)

# library
w.nav.setCurrentRow(5)
pump(0.5)
shot("machine-library")

# demo machine panel visible once
w.nav.setCurrentRow(0)
goto("rep_level")
w.dock.setVisible(True)
pump(2.5)
shot("demo-machine")

w.close()
st.shutdown()
print("done", n[0], "screenshots in", OUT)
