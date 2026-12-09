"""Screenshots of the 0.5.0 features with the Demo machine (real Qt window, Retina grab).

    python tools/make_screenshots_050.py [out_dir]
Studer C37 + MRL 21J403: part number, machine adjustments, tape timeline, follow the tape, response section by
section, "where to adjust" photo. The photo is a drawn, generic channel-card illustration (no real machine photo).
Uses temporary settings and a temporary Documents folder. Clarity Productions — Engineered for Clarity."""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "screenshots", "0.5.0")
os.makedirs(OUT, exist_ok=True)
os.environ["ATC_SETTINGS_INI"] = os.path.join(tempfile.mkdtemp(prefix="atc-shots-"), "s.ini")
os.environ["ATC_DOCS_DIR"] = tempfile.mkdtemp(prefix="atc-shots-docs-")
LANG = os.environ.get("ATC_SHOT_LANG", "en")

from atc import i18n  # noqa: E402

i18n.set_lang(LANG)

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen  # noqa: E402

from atc import adjmap as AM  # noqa: E402
from atc import audio  # noqa: E402
from atc.gui.adjmap_ui import AdjMapDialog, store_for  # noqa: E402
from atc.gui.app import MainWindow, setup_app  # noqa: E402

app = setup_app([sys.argv[0]])
w = MainWindow(start_engine=False)
st = w.state
st.cfg = audio.AudioConfig(api=audio.DEMO_API, in_name=audio.DEMO_DEVICE, out_name=audio.DEMO_DEVICE, n_in=2, n_out=2)
st.start_engine()
w.resize(1680, 1000)
w.show()
w.raise_()
w.dock.setVisible(False)
w.nav.setCurrentRow(0)
wiz = w.p_wizard
sim = st.sim
n = [10]


def pump(sec):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        time.sleep(0.01)


def save(pm, name):
    n[0] += 1
    p = os.path.join(OUT, f"{n[0]:02d}-{name}.png")
    pm.save(p, "PNG")
    print("saved", p, pm.width(), "x", pm.height(), flush=True)


def shot(name):
    pump(0.4)
    save(w.grab(), name)


def goto(k):
    wiz._select(k)
    pump(0.5)


def channel_card(path):
    """A generic, drawn channel card (illustration only): six trimmers with silk-screen labels."""
    W, H = 1600, 900
    img = QImage(W, H, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    g = QLinearGradient(0, 0, 0, H)
    g.setColorAt(0, QColor("#1d4a34"))
    g.setColorAt(1, QColor("#143526"))
    p.fillRect(0, 0, W, H, g)
    p.setPen(QPen(QColor("#2f6b4c"), 3))
    for y in range(120, H, 140):                      # copper traces
        p.drawLine(60, y, W - 60, y + 20)
    p.setPen(QPen(QColor("#c9a43a"), 10))
    p.drawLine(40, H - 60, W - 40, H - 60)            # edge connector
    for x in range(60, W - 40, 34):
        p.fillRect(x, H - 52, 20, 40, QColor("#d8b54a"))
    f = QFont("Helvetica", 30, QFont.Weight.Bold)
    p.setFont(f)
    p.setPen(QColor("#e8efe9"))
    p.drawText(QRectF(60, 40, W - 120, 60), Qt.AlignmentFlag.AlignLeft, "CHANNEL 1 · ALIGNMENT")
    pots = [("REP LEV", 0.14, 0.34), ("REP HF", 0.31, 0.34), ("REP LF", 0.48, 0.34),
            ("REC LEV", 0.14, 0.68), ("REC HF", 0.31, 0.68), ("BIAS", 0.48, 0.68)]
    f.setPointSize(22)
    p.setFont(f)
    for lab, x, y in pots:
        c = QPointF(x * W, y * H)
        p.setPen(QPen(QColor("#111"), 3))
        p.setBrush(QColor("#3a6fc4"))
        p.drawRoundedRect(QRectF(c.x() - 48, c.y() - 48, 96, 96), 10, 10)   # trimmer body
        p.setBrush(QColor("#e6e6e6"))
        p.drawEllipse(c, 30, 30)
        p.setPen(QPen(QColor("#555"), 7))
        p.drawLine(QPointF(c.x() - 20, c.y() + 12), QPointF(c.x() + 20, c.y() - 12))  # screw slot
        p.setPen(QColor("#e8efe9"))
        p.drawText(QRectF(c.x() - 120, c.y() + 60, 240, 40), Qt.AlignmentFlag.AlignHCenter, lab)
    for i in range(5):                                # other parts
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#222"))
        p.drawRoundedRect(QRectF(0.66 * W + i * 90, 0.25 * H, 60, 180), 6, 6)
        p.setBrush(QColor("#b5813a"))
        p.drawEllipse(QPointF(0.68 * W + i * 90, 0.62 * H), 34, 34)
    p.end()
    img.save(path)
    return {k: (x, y) for k, (_lab, x, y) in zip(["rep_level", "rep_hf", "rep_lf", "rec_level", "rec_hf", "bias"],
                                                [(a, b, c) for a, b, c in pots])}


# ---- machine: Studer C37, 2-track, calibration tape by MRL number 21J403
mp = wiz.panel("machine")
goto("machine")
mp.machine.setCurrentIndex(mp.machine.findData("studer_c37"))
pump(0.3)
i = mp.fmt.findData("q_2t_din")
if i >= 0:
    mp.fmt.setCurrentIndex(i)
mp.tracks.setValue(2)
mp.serial.setText("C37 #2")
mp._changed()
pump(0.3)
mp.catalog.setText("21J403")
mp._catalog_changed()
pump(0.5)
for cb in wiz.panel("prepare").checks:
    cb.setChecked(True)
shot("mrl-part-number-and-machine-adjustments")

# ---- "where to adjust": an illustrated channel card with markers (same card for both tracks here)
img = os.path.join(tempfile.mkdtemp(prefix="atc-card-"), "card.png")
pos = channel_card(img)
am = AM.AdjMap("studer_c37", "Studer C37 (tube)")
for k, (x, y) in pos.items():
    if k != "rep_lf":                                 # the C37 has no repro bass EQ
        am.set_marker(k, x, y, -1, {"rep_level": "REP LEV", "rep_hf": "REP HF", "rec_level": "REC LEV",
                                    "rec_hf": "REC HF", "bias": "BIAS"}[k])
store_for(st).save(am, img)
st.mapsChanged.emit()                                 # every step shows the new map

# ---- repro level with the tape timeline: the reference tone is playing
st.setup.follow_tape = False
sim.hold = None
sim.t = sim.section_start(0) + 1.0
goto("rep_level")
pump(3.0)
shot("repro-level-tape-timeline-and-photo")

# ---- repro HF: the tape's own HF tones (short 10 kHz section)
goto("rep_hf")
pump(2.5)
shot("repro-hf-short-10k-section")

# ---- follow the tape: the azimuth tones start → the wizard moves to Repro azimuth by itself
st.setup.follow_tape = True
goto("rep_level")
sim.hold = None                                       # the demo plays the whole tape
pump(3.3)                                             # following waits 3 s after a step is chosen by hand
fo = st.follower
az = next(j for j, s in enumerate(fo.prog) if s.role == "az_fine")
sim.t = sim.section_start(az) + 0.2
pump(3.0)
shot("follow-the-tape-azimuth")
st.setup.follow_tape = False

# ---- repro response measured section by section (short tones so the whole section plays quickly)
sim.prog_scale, sim.min_tone, sim.gap = 0.0, 2.0, 0.6
for k in range(2):
    sim.set_pot("rep_level", k, sim.ok["rep_level"][k])
    sim.set_pot("rep_hf", k, sim.ok["rep_hf"][k] + (1.5 if k == 0 else -1.0))
goto("rep_resp")
sim.hold = None
first = next(j for j, s in enumerate(fo.prog) if s.role == "resp")
sim.t = sim.section_start(first) - 0.3
n_resp = sum(1 for s in fo.prog if s.role == "resp")
pump(n_resp * 2.6 + 1.0)
shot("repro-response-section-by-section")
sim.prog_scale, sim.min_tone, sim.gap = 0.25, 1.5, 1.2

# ---- the map editor
d = AdjMapDialog(st, w)
d.show()
pump(0.5)
for r in range(d.list.count()):
    if "HF" in d.list.item(r).text() and ("Repro" in d.list.item(r).text() or "phát" in d.list.item(r).text()):
        d.list.setCurrentRow(r)
        break
pump(0.6)
save(d.grab(), "where-to-adjust-editor")
d.close()

w.close()
st.shutdown()
print("done", n[0] - 10, "screenshots in", OUT)
