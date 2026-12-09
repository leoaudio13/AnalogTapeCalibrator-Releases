"""GUI smoke test with real Qt (offscreen) and the realtime demo machine, in English and Vietnamese.

    QT_QPA_PLATFORM=offscreen python tests/test_gui_smoke.py          (runs both languages in subprocesses)
The user's real settings are never touched (ATC_SETTINGS_INI → temp file)."""
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)


def run(lang: str) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["ATC_SETTINGS_INI"] = os.path.join(tempfile.mkdtemp(prefix="atc-gui-"), "s.ini")
    os.environ["ATC_DOCS_DIR"] = tempfile.mkdtemp(prefix="atc-docs-")      # sessions / maps never in the real Documents
    os.environ["ATC_UPDATE_CHECK"] = "0"
    from atc import i18n
    i18n.set_lang(lang)
    import numpy as np
    from PySide6.QtWidgets import QApplication

    from atc import audio, session as SS
    from atc.gui.app import MainWindow, setup_app
    from atc.tapesim import MRL_FREQ_SECTION

    fake = os.environ.get("ATC_FAKE_QT") == "1"       # dev only: stand-in Qt, simulated time
    clock = [1000.0]
    if fake:
        import types
        from PySide6 import tick_timers
        from atc import audio as _audio
        from atc.gui import page_wizard as _pw, wizard_panels as _wp
        _orig = _audio.make_engine
        _audio.make_engine = lambda cfg, realtime=True: _orig(cfg, realtime=False)
        _wp.time = types.SimpleNamespace(monotonic=lambda: clock[0], strftime=time.strftime)
        _pw.time = types.SimpleNamespace(monotonic=lambda: clock[0])
    app = setup_app([sys.argv[0]])
    w = MainWindow(start_engine=False)
    st = w.state
    logs: list[str] = []
    st.log.connect(logs.append)
    st.cfg = audio.AudioConfig(api=audio.DEMO_API, in_name=audio.DEMO_DEVICE, out_name=audio.DEMO_DEVICE, n_in=2, n_out=2)
    ok_, msg = st.start_engine()
    assert ok_, msg
    w.show()
    w.nav.setCurrentRow(0)
    n = 0

    def pump(sec):
        if fake:
            for _ in range(max(1, int(round(sec * 10)))):
                if st.engine is not None:
                    st.engine.run_frames(4800)
                clock[0] += 0.1
                tick_timers(100)
            return
        t = time.monotonic()
        while time.monotonic() - t < sec:
            app.processEvents()
            time.sleep(0.01)

    def check(c, m):
        nonlocal n
        if not c:
            raise AssertionError(m)
        n += 1

    wiz = w.p_wizard
    sim = st.sim
    st.setup.follow_tape = False                          # steps stay where the test puts them (on only in its own test)
    check(w.dock.isVisible(), "demo dock visible")
    check(len(wiz.steps) == 17, f"3-head: 17 steps ({len(wiz.steps)})")

    def goto(k):
        wiz._select(k)
        pump(0.2)
        check(wiz.cur == k, f"step {k}")

    # ---- set-up steps
    for k in ("machine", "interface", "levelcal", "prepare"):
        goto(k)
    for cb in wiz.panel("prepare").checks:
        cb.setChecked(True)
    check(wiz.panel("prepare").done(), "prepare done")
    # machine panel: choose Studer A810, 15 ips IEC1, +6 op level, MRL 250
    mp = wiz.panel("machine")
    goto("machine")
    mp.machine.setCurrentIndex(mp.machine.findData("studer_a810"))
    pump(0.2)
    mp.speed.setCurrentIndex(mp.speed.findData(15.0))
    mp.eq.setCurrentIndex(mp.eq.findData("IEC1"))
    mp.op.setCurrentIndex(mp.op.findData("355"))
    mp.flux.setCurrentIndex(mp.flux.findData("250"))
    pump(0.3)
    s = st.setup
    check(s.machine_key == "studer_a810" and s.ips == 15.0 and s.eq == "IEC1", "machine set-up saved")
    check(abs(s.repro_target_dbu() - 0.95) < 0.05, "target −3 VU")
    check(sim.tracks == s.tracks == 2, "sim tracks")

    # ---- repro level
    goto("rep_level")
    pump(2.5)
    lp = wiz.panel("rep_level")
    d = [x for x in lp.meters.deltas]
    check(len(d) == 2 and all(v is not None for v in d), f"repro level deltas {d}")
    for k in range(2):
        check(abs(d[k] - sim.err("rep_level", k)) < 0.25, f"repro delta track {k}: {d[k]} vs {sim.err('rep_level', k)}")
        sim.set_pot("rep_level", k, sim.ok["rep_level"][k])
    pump(0.5)
    check(all(abs(v) < 0.25 for v in lp.meters.deltas), f"meters follow a pot change within 0.5 s ({lp.meters.deltas})")
    pump(3.5)
    r = st.session.records.get("rep_level")
    check(r is not None and r.ok and r.before and abs(r.before[0]) > 0.3, f"repro level auto-saved ok ({r})")

    # ---- repro azimuth: phase visible, then XY / phase-response toggle
    goto("rep_az")
    pump(2.0)
    ap = wiz.panel("rep_az")
    check(ap.meters.deltas and ap.meters.deltas[1] is not None and abs(ap.meters.deltas[1]) > 3, "azimuth error shown")
    rb = st.session.records.get("rep_az")
    check(rb is not None and rb.before and abs(rb.before[1]) > 3 and not rb.after and not ap.done(),
          "azimuth 'before' = the machine as found (not a result yet)")
    sim.set_pot("rep_az", 0, sim.ok["rep_az"][0])
    pump(2.0)
    check(abs(ap.meters.deltas[1]) < 3, f"azimuth aligned ({ap.meters.deltas[1]})")
    pane = ap.view
    check(pane.mode == "xy", "phase pane default XY")
    check(len(pane.xy.x) > 100, "XY data (tone ellipse)")
    pane.b_resp.click()
    pump(0.3)
    check(pane.mode == "resp" and str(st.settings.value("ui/phase_mode")) == "resp", "switch to phase response, remembered")
    check("t1" in pane.plot.traces, "phase response trace")
    pane.b_xy.click()
    pump(0.1)
    sim.set_pot("rep_az", 0, sim.ok["rep_az"][0] + 10)
    pump(0.5)
    check(abs(ap.meters.deltas[1]) > 5, f"azimuth display follows the screw within 0.5 s ({ap.meters.deltas[1]})")
    sim.set_pot("rep_az", 0, sim.ok["rep_az"][0])
    pump(0.5)
    check(abs(ap.meters.deltas[1]) < 3, "azimuth back to 0 within 0.5 s")
    ap._save(False)
    check(st.session.records["rep_az"].ok, "azimuth saved ok")

    # ---- repro HF
    goto("rep_hf")
    pump(2.0)
    hp = wiz.panel("rep_hf")
    for k in range(2):
        sim.set_pot("rep_hf", k, sim.ok["rep_hf"][k])
    pump(3.5)
    check(st.session.records.get("rep_hf") is not None and st.session.records["rep_hf"].ok, "repro HF saved ok")
    _ = hp

    # ---- repro response: the demo plays the tape's own program (short tones for the test) with voice-like
    # announcements in the gaps; the tape follower measures every response section at its own frequency
    sim.prog_scale, sim.min_tone, sim.gap = 0.0, 2.0, 0.6
    goto("rep_resp")
    rp = wiz.panel("rep_resp")
    fo = st.follower
    check(fo is not None and sim.program, "calibration tape program known (MRL multifrequency)")
    n_resp = sum(1 for p_ in fo.prog if p_.role == "resp")
    pump(n_resp * 2.6 + 0.3)
    pts = fo.response()
    check(len(pts) >= n_resp - 1, f"response tones measured in tape order: {len(pts)}/{n_resp}")
    check("t0" in rp.view.resp.traces and "t1" in rp.view.resp.traces, "response traces")
    ys = rp.view.resp.traces["t0"].y
    check(np.all(np.abs(np.diff(ys[np.isfinite(ys)])) < 6), "response curve without jumps")
    check(rp.timeline is not None and rp.timeline.isVisible(), "tape timeline shown")
    st.session.records.pop("rep_resp", None)
    rp.leave_by_tape()                                    # what follow-the-tape does before it moves to another step
    check("rep_resp" in st.session.records and "rep_resp" in st.session.curves, "complete tape response kept on leaving")
    t0 = rp.view.resp.traces["t0"]
    check(len(t0.x) >= n_resp and t0.dots, "response drawn per tape tone, with dots")
    rp._save()
    check("rep_resp" in st.session.curves, "response curve saved")
    sim.prog_scale, sim.min_tone, sim.gap = 0.25, 1.5, 1.2

    # ---- flutter
    goto("flutter")
    fp = wiz.panel("flutter")
    check("mrltapes.com/products/" in fp.order.text() and "mrltapes.com/pages/dealer-directory" in fp.order.text(),
          "flutter step: MRL order + dealer links")
    fp.secs.setCurrentIndex(fp.secs.findData(5.0))
    fp._measure()
    pump(6.5)
    fl = st.session.extras.get("flutter")
    check(fl is not None and abs(fl["speed_pct"] - sim.err("speed")) < 0.02, f"flutter / speed {fl}")

    # ---- record side
    goto("blank")
    wiz.panel("blank").confirm.setChecked(True)
    pump(0.2)
    check(sim.tape == "blank" and sim.recording, "demo: blank tape recording")
    goto("bias")
    bp = wiz.panel("bias")
    for k in range(2):
        sim.set_pot("bias", k, 5.0)
    pump(1.0)
    fr0 = st.last_frame
    check(fr0 is not None and fr0.valid and abs(fr0.freq - 10000) < 50, f"10 kHz from the record path ({fr0.freq if fr0 else None}, {[(c.level_dbfs, c.snr_db) for c in fr0.ch]}"
          f"tape={sim.tape} rec={sim.recording} src={st.engine.source})")
    bp.bt.reset(2)
    pos = [5.0, 5.0]
    done_t = [False, False]
    for _step in range(60):
        for k in range(2):
            if not done_t[k]:
                pos[k] += 2.0
                sim.set_pot("bias", k, pos[k])
        pump(0.7)
        dd = bp.meters.deltas
        for k in range(2):
            if dd and k < len(dd) and dd[k] is not None and dd[k] <= 0.0:
                done_t[k] = True
        if all(done_t):
            break
    check(all(dd is not None for dd in bp.meters.deltas), f"bias peak passed ({bp.meters.deltas})")
    for k in range(2):
        check(abs(sim.pots["bias"][k] - sim.ok["bias"][k]) < 9, f"bias ends near the correct pot track {k}: {sim.pots['bias']} vs {sim.ok['bias']} {bp.meters.deltas}")
        sim.set_pot("bias", k, sim.ok["bias"][k])
    bp._save()
    goto("rec_level")
    pump(2.0)
    for k in range(2):
        sim.set_pot("rec_level", k, sim.ok["rec_level"][k])
    pump(4.0)
    check(st.session.records.get("rec_level") is not None and st.session.records["rec_level"].ok, "record level ok")
    goto("rec_az")
    pump(2.0)
    check(wiz.panel("rec_az").meters.deltas[1] is not None, "record azimuth reading")
    goto("rec_hf")
    pump(5.0)
    check(wiz.panel("rec_hf")._d is not None, "record HF 10k − 1k")
    goto("rec_resp")
    rr = wiz.panel("rec_resp")
    rr.mode.setCurrentIndex(rr.mode.findData("noise"))
    rr.b_run.setChecked(True)
    pump(2.0)
    check("t0" in rr.view.resp.traces and "t1" in rr.view.phase.traces, "live noise response + phase within 2 s")

    def hf_db(i):
        t = rr.view.resp.traces["t%d" % i]
        k = int(np.argmin(np.abs(t.x - 10000)))
        return float(t.y[k])
    before = hf_db(0)
    sim.set_pot("rec_hf", 0, sim.ok["rec_hf"][0] + 25)       # record HF error becomes +2 dB at 10 kHz
    pump(1.5)
    check(abs(hf_db(0) - 2.0) < 0.35 and abs(before - 2.0) > 0.5,
          f"live response follows the Record HF pot within 1.5 s ({before:.2f} → {hf_db(0):.2f}, want 2.0)")
    sim.set_pot("rec_hf", 0, sim.ok["rec_hf"][0])
    pump(1.0)
    rr.b_run.setChecked(False)
    rr._save()
    goto("perf")
    pp = wiz.panel("perf")
    pp._noise()
    pump(4.0)
    check("noise" in pp.results, "noise measured")
    goto("report")
    rep = wiz.panel("report")
    check(rep.table.rowCount() >= 8, f"report rows {rep.table.rowCount()}")
    html = SS.report_html(st.session, {})
    check("Engineered for Clarity." in html, "report slogan")

    # ---- language restart keeps the measurements; display details
    nrec = len(st.session.records)
    st.save_restart_session()
    st.session.records.clear()
    check(st.restore_restart_session() and len(st.session.records) == nrec, "session kept across a language restart")
    check(not st.restore_restart_session(), "restart file used once")
    from atc.gui.widgets import sgn as _sgn
    from atc.gui.plots import _ticks as _tk
    check(_sgn(-0.001) == "+0.00" and _sgn(-0.006) == "−0.01", "no −0.00")
    check(0.0 in _tk(-0.1, 0.1, 0.025) and all(abs(v * 40 - round(v * 40)) < 1e-9 for v in _tk(-0.1, 0.1, 0.025)),
          "axis ticks without float drift")
    mp.catalog.setText("99Z123")
    mp._catalog_changed()
    check("⚠" in mp.prog_info.text() and "21J403" in mp.prog_info.text(), "unreadable catalog number flagged")

    # ---- calibration tape by MRL number, machine adjustments, follow the tape, adjustment photo (Ralph Zund)
    goto("machine")
    mp.machine.setCurrentIndex(mp.machine.findData("studer_c37"))
    pump(0.2)
    check(not st.setup.has("rep_lf") and not mp.adj["rep_lf"].isChecked(), "C37: no repro LF EQ")
    check(not any(k[0] == "rep_lf" for k in w.demo.sliders) and ("rep_hf", 0) in w.demo.sliders,
          "demo machine: no repro LF pot on a C37")
    check(all(abs(a - b) < 1e-9 for a, b in zip(sim.pots["rep_lf"], sim.ok["rep_lf"])), "demo: missing control is right as built")
    mp.catalog.setText("21j403")
    mp._catalog_changed()
    pump(0.2)
    ct = st.setup.cal_tape
    check(ct.catalog == "21J403" and ct.flux == "355" and ct.freq_section_db == 0 and st.setup.ips == 15.0
          and st.setup.eq == "IEC1", f"MRL 21J403 fills in the tape and machine speed / EQ ({ct.describe()})")
    check("10 kHz" in mp.prog_info.text(), "short 10 kHz section advice shown")
    check(st.follower is not None and len(st.follower.prog) == 18 and sim.program, "follower + demo use the 21J403 program")
    goto("rep_resp")
    rp = wiz.panel("rep_resp")
    check("repro lf" in rp.instr.text().lower(), "repro response: no-bass-EQ note for the C37")
    hfp = wiz.panel("rep_hf")
    goto("rep_hf")
    check("16 kHz" in hfp.instr.text() and "8 kHz" in hfp.instr.text(), "HF EQ step names the tape's HF tones")
    st.setup.follow_tape = True
    goto("rep_resp")
    pump(3.2)                                             # following waits 3 s after a step is chosen by hand
    sim.hold = 3                                          # rewound to the 16 kHz azimuth tone
    pump(2.0)
    check(wiz.cur == "rep_az", f"follow the tape: azimuth tone → Repro azimuth ({wiz.cur})")
    st.setup.follow_tape = False
    sim.hold = None
    mp.adj["rep_lf"].setChecked(True)
    check(st.setup.has("rep_lf"), "adjustment switch saved")
    if not fake:
        from PySide6.QtGui import QImage
        from atc import adjmap as AMx
        from atc.gui.adjmap_ui import store_for
        img = QImage(400, 300, QImage.Format.Format_RGB32)
        img.fill(0x404040)
        pfile = os.path.join(tempfile.mkdtemp(prefix="atc-img-"), "c37.png")
        img.save(pfile)
        am = AMx.AdjMap("studer_c37", "Studer C37")
        am.set_marker("rep_hf", 0.3, 0.4, 0, "HF L")
        am.set_marker("rep_level", 0.6, 0.4, -1)
        store_for(st).save(am, pfile)
        box = wiz.panel("rep_hf").adjbox
        st.mapsChanged.emit()                             # what the editor sends after Save / Import
        lvb = wiz.panel("rep_level").adjbox
        check(lvb.view.pm is not None and lvb.view.hi == ["rep_level"], "a saved map shows in every step")
        goto("rep_hf")
        pump(0.2)
        check(box.view.isVisible() and box.view.hi == ["rep_hf"] and box.view.pm is not None, "photo with Repro HF highlighted")
        box.view.grab()
        check("HF" in box.title.text(), f"where-to-adjust title ({box.title.text()})")
    goto("machine")
    mp.machine.setCurrentIndex(mp.machine.findData("studer_a810"))
    pump(0.3)
    check(st.setup.tracks == 2, "back to the Studer A810")

    # ---- plot drawing: off-screen segments are skipped, long traces are thinned to the pixel grid
    if not fake:
        from atc.gui.plots import PlotView
        pv = PlotView(True, (20, 20000), (-6, 6), " dB")
        pv.resize(600, 300)
        f = np.geomspace(20, 20000, 5000)
        y = np.where(f > 8000, -60.0, np.sin(f / 300.0))            # far below the ±6 dB view above 8 kHz
        pv.set_trace("t", f, y, "#ffffff")
        polys = pv._polylines(pv.traces["t"], pv.plot_rect())
        npts = sum(p_.size() for p_ in polys)
        check(polys and npts < 1300, f"plot polylines thinned / clipped ({npts} points from 5000)")
        pv.grab()
        check(pv._bg is not None, "plot background cached")

    # ---- other pages
    for i in range(w.nav.count()):
        w.nav.setCurrentRow(i)
        pump(0.4)
    w.nav.setCurrentRow(1)
    pump(1.0)
    check(w.p_meters.table.rowCount() == 2, "meters table")
    w.nav.setCurrentRow(0)
    pump(0.2)

    # ---- 2-head and playback-only machines
    mp.heads.setCurrentIndex(mp.heads.findData("2"))
    pump(0.3)
    check("rec_level" not in wiz.steps and "bias" in wiz.steps, "2-head steps")
    goto("rec_resp")
    check(wiz.stack.currentWidget() is wiz.panels["rec_resp_2h"]._host, "2-head program panel")
    prog = wiz.panels["rec_resp_2h"]
    prog._play()
    pump(1.5)
    check(sim.recording and prog.mode == "play", "program recording")
    prog._stop()
    mp.heads.setCurrentIndex(mp.heads.findData("play"))
    pump(0.3)
    check("bias" not in wiz.steps and "rep_level" in wiz.steps, "playback-only steps")
    mp.heads.setCurrentIndex(mp.heads.findData("3"))
    # ---- multitrack demo (8 tracks)
    mp.tracks.setValue(8)
    pump(1.5)
    check(sim.tracks == 8 or st.sim.tracks == 8, "8-track demo")
    goto("rep_level")
    for _ in range(30):                                   # a slow VM needs longer to reopen the stream with 8 channels
        pump(0.2)
        if len(wiz.panel("rep_level").meters.names) == 8:
            break
    lpx = wiz.panel("rep_level")
    lfr = getattr(lpx, "_last_frame", None)
    check(len(lpx.meters.names) == 8,
          f"8 track meters (names {len(lpx.meters.names)}, step {wiz.cur}, tracks {st.setup.tracks}, sim {sim.tracks}, "
          f"frame ch {len(lfr.ch) if lfr is not None else None}, in_map {st.setup.in_map}, "
          f"rel {st.cal.relative}/{st.cal.rel_ready}, follow {st.setup.follow_tape}, engine {type(st.engine).__name__})")
    # 0.7.0: full-screen meters mirror the step's meters live (8 tracks → one column; >16 → three)
    lpx.meters.open_full()
    pump(0.6)
    big = lpx.meters.win.m
    check(big in lpx.meters.mirrors and big.names == lpx.meters.names and big.deltas == lpx.meters.deltas,
          "full-screen meters follow the step's meters")
    check(big.columns(8) == 1 and big.columns(16) == 2 and big.columns(24) == 3 and lpx.meters.columns(24) == 1,
          "full-screen layout: 24 tracks in three columns")
    lpx.meters.win.close()
    check(big not in lpx.meters.mirrors, "closing the full-screen meters stops the copy")

    # ---- 0.3.0: interface mismatch → channel match (Y-cable) → relative (MRL) reference
    mp.tracks.setValue(2)
    pump(1.0)
    w.demo.mismatch.setChecked(True)
    goto("levelcal")
    lcp = wiz.panel("levelcal")
    lcp._match()
    cal = st.cal
    for _ in range(24):                     # 3 s of noise; under load (e.g. a VM build) it can take longer
        pump(0.5)
        if cal.match_db and "chmatch" in st.session.records:
            break
    pump(0.3)
    check(cal.match_ref == st.in_channels()[0] and abs(cal.match_gain_db(st.in_channels()[1]) + 0.4) < 0.03,
          f"channel match found the 0.4 dB interface error ({cal.match_db})")
    check(abs(cal.match_lag_us(st.in_channels()[1]) - 1e6 / st.engine.fs) < 1.5, f"channel match lag ({cal.match_us})")
    check("chmatch" in st.session.records, "channel match recorded in the session")
    # the matched readings: a Y-split now reads identical on both inputs
    st.engine.ysplit = 0
    st.play_tone(10000.0, -10.0, [0], owner="t")
    pump(1.0)
    fr = st.last_frame
    check(fr is not None and fr.valid and abs(fr.ch[1].level_dbfs - fr.ch[0].level_dbfs) < 0.05
          and abs(fr.ch[1].phase_deg) < 2.0, f"matched inputs read the same ({fr.ch[1].phase_deg if fr else None}°)")
    st.stop_gen()
    st.engine.ysplit = None
    # pad: the reference shifts with it, readings stay right
    lcp.pad.setCurrentIndex(lcp.pad.findData(20.0))
    pump(0.3)
    check(cal.pad_db == 20.0 and st.engine.pad_db == 20.0, "pad set (demo has it fitted)")
    # relative mode: set the reference from track L in Repro level
    lcp.mode.setCurrentIndex(lcp.mode.findData("rel"))
    pump(0.2)
    check(cal.relative and not cal.rel_ready, "relative mode, no reference yet")
    goto("rep_level")
    rp = wiz.panel("rep_level")
    check(rp.relbox.isVisible() or fake, "relative reference controls shown")
    pump(1.5)
    rp._set_reference()
    pump(1.0)
    check(cal.rel_ready, "MRL reference set")
    ev = rp._last
    check(ev is not None and abs(ev[0].delta) < 0.1, f"reference track reads the target ({ev[0].delta if ev else None})")
    # the derived scale: interface (+18) + pad (20) ± the reference track's repro-level error in the demo
    check(abs(cal.rel_offset - (18.0 + 20.0)) < 6.0, f"derived scale ≈ interface + pad ({cal.rel_offset:.2f})")
    goto("levelcal")
    check(lcp.done(), "level step done in relative mode")
    # back to the calibrated set-up for the rest of the test
    lcp.mode.setCurrentIndex(lcp.mode.findData("abs"))
    lcp.pad.setCurrentIndex(lcp.pad.findData(0.0))
    lcp._match_clear()
    w.demo.mismatch.setChecked(False)
    pump(0.3)
    check(not cal.relative and cal.pad_db == 0.0 and cal.match_ref < 0, "set-up restored")

    # ---- 0.4.0: DMM calibration of the interface (demo meter), loopback inputs, self-check, certificate
    from atc.gui.dmm_cal import DmmCalWidget
    from atc import ifacecal as IC
    dm = DmmCalWidget(st)
    dm.meter.setText("Keysight 34461A")
    dm.serial.setText("MY0001")
    check(len(dm.rows) == len(st.out_channels()) >= 2, "one output row per track")
    for r in dm.rows:
        r["b1"].setChecked(True)
        pump(0.2)
        check(abs(r["v1"].value() - IC.TARGET_V) < 0.01, f"test level reads ≈ 0.9 V ({r['v1'].value()})")
        r["b2"].setChecked(True)
        pump(0.2)
        r["b2"].setChecked(False)
        check(abs(r.get("cal", 0) - 18.0) < 0.01 and abs(r.get("lin", 1)) < 0.01, f"output cal + linearity ({r.get('cal')})")
    dm.rows[0]["b1"].setChecked(True)
    dm._inputs()
    check(not dm.rows[0]["b1"].isChecked(), "meter-tone buttons released when the loopback takes over")
    pump(2.5)
    check(len(dm.cert.inputs) == len(st.in_channels()) and all(abs(v - 18.0) < 0.05 for v in dm.cert.inputs.values()),
          f"inputs calibrated by loopback ({dm.cert.inputs})")
    dm._check()
    pump(7.5)
    check(dm.cert.flat_db and max(dm.cert.flat_db.values()) < 0.1, f"loopback flat ({dm.cert.flat_db})")
    check(dm.cert.noise_dbu and max(dm.cert.noise_dbu.values()) < -60, f"noise floor ({dm.cert.noise_dbu})")
    check(dm.cert.thd_pct and max(dm.cert.thd_pct.values()) < 0.05, f"loopback THD ({dm.cert.thd_pct})")
    check(dm._save() and st.cal.cert() is not None and "Keysight" in st.cal.cert().summary(), "certificate saved")
    check("ifacecal" in st.session.records, "certificate in the session")
    html = SS.report_html(st.session, {})
    check(__import__("atc.i18n").i18n.L("đã kiểm tra với ", "verified with ") in html and "34461A" in html, "report shows the DMM certificate")
    corr = st.loop_correction(0, np.array([1000.0, 10000.0]))
    check(corr is not None and np.all(np.abs(corr) < 0.1), "loop correction available for response curves")
    dm.shutdown()
    check(not st.engine.loopback and st.engine.ysplit is None, "demo cabling restored")

    # ---- 0.7.0: Display page — theme, own colours, text size; saved and applied at start-up
    from atc.gui import theme as _th
    from atc.gui.display_page import configure_from as _cfg_from
    dp = w.p_display
    dp.preset.setCurrentIndex(dp.preset.findData("dark_hc"))
    dp.scale.setCurrentIndex(dp.scale.findData(150))
    check("19.8" in dp.contrast.text() or "20" in dp.contrast.text(), f"high contrast preview ({dp.contrast.text()[:80]})")
    dp._set("text", "#FFFF00")
    dp._set("bg", "#000080")
    check(dp.colors()["TEXT"] == "#FFFF00" and dp.colors()["BG"] == "#000080", "own text / background colours")
    dp.save()
    _cfg_from(st.settings)
    check(_th.TEXT == "#FFFF00" and _th.BG == "#000080" and _th.SCALE == 1.5 and _th.px(12) == 18 and
          "font-size:27px" in _th.sz("<b style='font-size:18px'>x</b>") and "font-size: 18px" in _th.main_qss(),
          "display settings applied at start-up (colours, 150 % text)")
    asked = []
    w.restart_with = lambda m: asked.append(m) or False
    dp.restart = w.restart_with
    dp.apply()
    check(asked and str(st.settings.value("ui/theme")) == "dark_hc", "Apply saves and asks to restart")
    dp.reset()
    dp.save()
    _cfg_from(st.settings)
    check(_th.TEXT == _th.PRESETS["dark"]["TEXT"] and _th.SCALE == 1.0, "back to defaults")

    # ---- updates: header button, status, release badge, session kept before an update (no network)
    from atc import updater as _upd
    from atc.i18n import L as _L
    upd = w.updates
    check(upd.button.text() == _L("⟳  Kiểm tra cập nhật", "⟳  Check for updates") and w.p_log.b_update.isEnabled(), "update button in header + Log page")
    upd._checked(None, None, False)
    check(_L(f"Bạn đang dùng bản mới nhất ({_upd.VERSION}).", f"You have the latest version ({_upd.VERSION}).") in w.p_log.upd_lbl.text(), "up-to-date status")
    st.settings.setValue("update/skip", "9.0.0")                      # don't open the modal window in the test
    rel = _upd.Release("9.0.0", "v9.0.0", "- new", "https://github.com/x", "2026-12-07",
                       [_upd.Asset("AnalogTapeCalibrator-9.0.0-macOS-Universal.zip", "https://github.com/x/a.zip"),
                        _upd.Asset("AnalogTapeCalibrator-9.0.0-Windows-Setup.exe", "https://github.com/x/a.exe")])
    upd._checked(rel, None, False)
    check("9.0.0" in upd.button.text() and upd.release is rel, "update badge shows the new version")
    st.session.record("rep_level", "Repro level", "dB", [0.1, 0.2], True)
    sp = upd.save_open_measurements("9.0.0")
    check(sp is not None and sp.exists() and SS.Session.load(sp).records["rep_level"].after == [0.1, 0.2],
          "open session saved before an update")
    sp.unlink()

    bad = [m for m in logs if any(m.startswith(k + ":") for k in wiz.panels)]
    check(not bad, f"no panel errors: {bad[:3]}")
    w.close()
    st.shutdown()
    print(f"GUI {lang}: {n} checks passed")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(run(sys.argv[1]))
    rc = 0
    for lang in ("en", "vi"):
        r = subprocess.run([sys.executable, os.path.abspath(__file__), lang])
        rc |= r.returncode
    sys.exit(rc)
