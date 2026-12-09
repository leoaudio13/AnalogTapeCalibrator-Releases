"""Core self-test (no GUI, no audio hardware): python tests/test_core.py — the build stops if anything fails."""
import math
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from atc import analysis as A, i18n, session, standards as S, tapes, updater, wizard as W  # noqa: E402
from atc.audio import AudioConfig, NoiseSource, SineSource  # noqa: E402
import json  # noqa: E402
from atc.setup import AlignSetup, LevelCal, dbu_to_volts, volts_to_dbu  # noqa: E402
from atc.tapesim import HOLD_AZ10, SIM_IFACE_DBU, TapeSim, TapeSimEngine  # noqa: E402

i18n.set_lang("en")
FS = 48000.0
N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


def close(a, b, tol, msg):
    ok(a is not None and abs(a - b) <= tol, f"{msg}: {a} vs {b} (±{tol})")


def run(sim, x_or_secs, tracks=2):
    if isinstance(x_or_secs, (int, float)):
        x = np.zeros((int(x_or_secs * FS), tracks))
    else:
        x = x_or_secs
    out = []
    for i in range(0, len(x), 1024):
        blk = x[i:i + 1024]
        out.append(sim.process(blk))
    return np.vstack(out)


def tone(f, dbfs, secs, ch=2, delay_s=None):
    t = np.arange(int(secs * FS)) / FS
    cols = []
    for c in range(ch):
        d = 0 if delay_s is None else delay_s[c]
        cols.append(np.sin(2 * np.pi * f * (t - d)) * 10 ** (dbfs / 20))
    return np.stack(cols, 1)


# ---------------------------------------------------------------- standards
close(S.flux_db("185"), 0.0, 1e-9, "185")
close(S.flux_db("200"), 1.0, 0.05, "200 → +1")
close(S.flux_db("250"), 3.0, 0.05, "250 → +3")
close(S.flux_db("G320"), 4.25, 0.05, "G320 → ≈ +4")
close(S.flux_db("355"), 6.0, 0.02, "355 → +6")
close(S.flux_db("500"), 9.0, 0.05, "500 → +9")
close(S.flux_value("G320"), 290.0, 1e-9, "G320 ANSI")
close(S.overbias_for_speed(3.0, 30), 1.5, 1e-9, "overbias 30 ips halved")
close(S.overbias_for_speed(3.0, 7.5), 6.0, 1e-9, "overbias 7.5 ips doubled")
ok(S.snap_freq(3155.0) == 3150.0 and S.snap_freq(10012) == 10000 and S.snap_freq(1500) is None, "snap_freq")
ok(S.eq_label("IEC1", 15.0).find("35") > 0 and S.eq_label("NAB", 7.5).find("3180") > 0, "eq labels")
close(float(S.flutter_weight(np.array([4.0]))[0]), 1.0, 1e-6, "flutter weighting 0 dB at 4 Hz")
ok(float(S.flutter_weight(np.array([200.0]))[0]) < 0.1, "flutter weighting −23 dB at 200 Hz")
close(20 * math.log10(float(S.a_weight(np.array([1000.0]))[0])), 0.0, 0.05, "A-weighting 0 dB at 1 kHz")
close(volts_to_dbu(1.228), 4.0, 0.01, "1.228 V = +4 dBu")
close(dbu_to_volts(0.0), 0.7746, 1e-4, "0 dBu")
close(S.azimuth_arcmin(10e-6, 15.0, 4.06), 3.23, 0.02, "10 µs @ 15 ips over 4.06 mm ≈ 3.2′")

# ---------------------------------------------------------------- set-up targets
s = AlignSetup(op_flux="355", ol_dbu=4.0)
s.cal_tape = tapes.default_cal_tape('¼"', 15.0, "IEC1", "250")
close(s.repro_target_dbu(), 4.0 + S.flux_db("250") - S.flux_db("355"), 1e-9, "repro target")
close(s.repro_target_dbu(), 0.95, 0.05, "MRL 250 on a +6 machine reads ≈ −3 VU")
s2 = AlignSetup(op_flux="185", ol_dbu=4.0)
s2.cal_tape = tapes.CalTape(flux="250", freq_section_db=-10.0)
close(s2.repro_target_dbu(), 6.96, 0.05, "MRL 250 on a 185 machine reads ≈ +3 VU")
close(s2.freq_section_target_dbu(), -3.04, 0.05, "frequency section −10 dB")
d = s.to_dict()
s3 = AlignSetup.from_dict(d)
ok(s3.cal_tape.flux == "250" and s3.op_flux == "355", "setup round trip")
ok("rec_level" not in W.steps_for(AlignSetup(heads="play")), "playback-only: no record steps")
ok("rec_az" not in W.steps_for(AlignSetup(heads="2")) and "bias" in W.steps_for(AlignSetup(heads="2"))
   and "rec_resp" in W.steps_for(AlignSetup(heads="2")), "2-head steps")
ok(len(W.steps_for(AlignSetup(heads="3"))) == len(W.ALL_STEPS), "3-head steps")

# ---------------------------------------------------------------- tone analysis
x = tone(1000.0, -20.0, 0.4)
fr = A.analyze_block(x[:16384], FS)
close(fr.freq, 1000.0, 0.05, "tone frequency")
close(fr.ch[0].level_dbfs, -20.0, 0.02, "tone level")
ok(fr.valid and fr.ch[0].snr_db > 60, "tone valid")
x = tone(10000.0, -10.0, 0.4, delay_s=[0.0, 5e-6])
fr = A.analyze_block(x[:16384], FS)
close(fr.ch[1].phase_deg, -18.0, 0.2, "phase of a 5 µs delay at 10 kHz")
t = np.arange(16384) / FS
xd = np.sin(2 * np.pi * 1000 * t) + 0.03 * np.sin(2 * np.pi * 3000 * t)
fr = A.analyze_block(xd[:, None], FS)
close(fr.ch[0].h3_pct, 3.0, 0.05, "3rd harmonic")
close(A.mol_from_sweep([0, 2, 4, 6], [0.5, 1.5, 4.0, 9.0], 3.0), 3.4, 0.4, "MOL interpolation")
xn = np.random.default_rng(1).standard_normal(48000) * 10 ** (-60 / 20) / math.sqrt(2) * math.sqrt(2)
close(A.noise_dbfs(xn, FS), -57.0, 1.0, "white noise level")
ok(A.noise_dbfs(xn, FS, "A") < A.noise_dbfs(xn, FS), "A-weighting lowers white noise")

# ---------------------------------------------------------------- flutter (synthetic FM)
n = int(6 * FS)
tt = np.arange(n) / FS
dev, fm = 0.0005, 4.0                     # 0.05 % peak at 4 Hz (weighting 0 dB)
ph = 2 * np.pi * 3150 * 1.002 * tt - 3150 * 1.002 * dev / fm * np.cos(2 * np.pi * fm * tt)
r = A.flutter(np.sin(ph), FS)
ok(r is not None, "flutter result")
close(r.speed_pct, 0.2, 0.002, "speed error")
close(r.w_peak_pct, 0.05, 0.004, "weighted flutter ≈ peak")
close(r.w_rms_pct, 0.05 / math.sqrt(2), 0.003, "WRMS")
k = int(np.argmax(r.spec_pct))
close(r.spec_f[k], 4.0, 0.3, "flutter spectrum peak at 4 Hz")
r2 = A.flutter(np.sin(2 * np.pi * 1000 * tt), FS)
ok(r2 is None, "no 3150 Hz tone → no flutter result")

# ---------------------------------------------------------------- simulator: MRL tape repro
sim = TapeSim(2)
sim.configure(2, 15.0, 4.0, "250", "355", 0.0, True, "q_2t_nab", "3")
y = run(sim, 6.0)
fr = A.analyze_block(y[-16384:], FS)
tgt = s.repro_target_dbu()
for k in range(2):
    close(fr.ch[k].level_dbfs + SIM_IFACE_DBU, tgt + sim.err("rep_level", k), 0.15, f"sim repro level track {k}")
cal = LevelCal()
ev = W.evaluate_level(fr, s, cal, tgt, 0.25)
close(ev[0].delta, sim.err("rep_level", 0), 0.15, "evaluate_level delta")
for k in range(2):
    sim.set_pot("rep_level", k, sim.ok["rep_level"][k])
y = run(sim, 1.0)
fr = A.analyze_block(y[-16384:], FS)
ev = W.evaluate_level(fr, s, cal, tgt, 0.25)
ok(all(e.ok for e in ev), "repro level in tolerance after correcting the pots")
# azimuth section (10 kHz at 12…22 s)
sim.t = 13.0
y = run(sim, 2.0)
fr = A.analyze_block(y[-16384:], FS)
close(fr.freq, 10000 * sim.speed_factor(), 5.0, "azimuth tone")
az = W.azimuth_summary(fr, s)
exp_dt = sim.tau(sim.err("rep_az"))[1]
close(az["dt_us"], exp_dt * 1e6, 0.4, "azimuth time offset")
sim.set_pot("rep_az", 0, sim.ok["rep_az"][0])
y = run(sim, 1.0)
fr = A.analyze_block(y[-16384:], FS)
close(W.azimuth_summary(fr, s)["phase"], 0.0, 1.0, "azimuth aligned")

# repro response collection over the whole tape
sim.t = 0.0
col = A.ResponseCollector()
yy = run(sim, sim.mrl_duration())
for i in range(0, len(yy) - 8192, 2400):
    col.add(A.analyze_block(yy[i:i + 8192], FS, t=i / FS))
pts = col.points()
ok(len(pts) >= 12, f"response points from the MRL tape ({len(pts)})")
ok(col.level_at(31.5, 0) is not None and col.level_at(16000, 1) is not None, "response spans 31.5 Hz … 16 kHz")

# fringing: uncompensated tape reads high at LF
simf = TapeSim(2)
simf.configure(2, 15.0, 4.0, "250", "355", 0.0, False, "q_2t_nab", "3")
for nm in ("rep_level", "rep_lf", "rep_hf"):
    for k in range(2):
        simf.set_pot(nm, k, simf.ok[nm][k])
simf.t = sum(p[2] + 0.4 for p in simf._mrl_plan()[:-1]) + 0.5      # last section: 31.5 Hz
yf = run(simf, 1.5)
fr = A.analyze_block(yf[-32768:], FS)
ok(fr.ch[0].level_dbfs + SIM_IFACE_DBU - tgt > 1.0, "fringing boost on an uncompensated tape at 31.5 Hz")

# ---------------------------------------------------------------- flutter tape
sim.tape = "flutter"
y = run(sim, 7.0)
r = A.flutter(y[int(FS):, 0], FS)
close(r.speed_pct, sim.err("speed"), 0.01, "sim speed error")
ok(0.02 < r.w_peak_pct < 0.08, f"sim weighted flutter plausible ({r.w_peak_pct:.3f} %)")

# ---------------------------------------------------------------- record path (3-head)
sim = TapeSim(2)
sim.configure(2, 15.0, 4.0, "250", "355", 0.0, True, "q_2t_nab", "3")
for nm in ("rep_level", "rep_hf", "rep_lf"):
    for k in range(2):
        sim.set_pot(nm, k, sim.ok[nm][k])
sim.set_pot("rep_az", 0, sim.ok["rep_az"][0])
sim.tape, sim.recording = "blank", True
ol_dbfs = 4.0 - 18.0                       # +4 dBu at the interface output (+18 dBu @ 0 dBFS)


def rec_level(f, lv_db, secs=1.0):
    y = run(sim, tone(f, ol_dbfs + lv_db, secs))
    return A.analyze_block(y[-16384:], FS)


# bias: sweep the pot and find the 10 kHz peak, then the overbias point
bt = W.BiasTracker(2)
best = {}
for p in range(0, 101, 4):
    for k in range(2):
        sim.set_pot("bias", k, p)
    fr = rec_level(10000, 0.0, 0.5)
    lv = [c.level_dbfs for c in fr.ch]
    bt.push(lv)
    for k in range(2):
        d = bt.drop(k, lv[k])
        if bt.passed_peak(k) and d is not None and k not in best and d <= -3.0:
            best[k] = p
ok(set(best) == {0, 1}, "bias peak found and passed on both tracks")
for k in range(2):
    close(best[k], sim.ok["bias"][k], 7.0, f"bias overbias point track {k}")
    sim.set_pot("bias", k, sim.ok["bias"][k])
fr = rec_level(1000, 0.0, 1.0)
ev = W.evaluate_level(fr, s, cal, 4.0, 0.25)
for k in range(2):
    close(ev[k].delta, sim.err("rec_level", k), 0.25, f"record level delta track {k}")
    sim.set_pot("rec_level", k, sim.ok["rec_level"][k])
fr = rec_level(1000, 0.0, 1.0)
ok(all(e.ok for e in W.evaluate_level(fr, s, cal, 4.0, 0.25)), "record level aligned")
# MOL at the correct bias ≈ +10 dB
h3 = [rec_level(1000, lv, 0.5).ch[0].h3_pct for lv in range(4, 16, 2)]
mol = A.mol_from_sweep(list(range(4, 16, 2)), h3)
close(mol, 10.0, 1.2, "MOL ≈ +10 dB")

# periodic noise transfer function: record → repro with head delay, inter-track offset
src = NoiseSource("pink", ol_dbfs - 20.0, [0, 1], FS)
xx = np.tile(src.buf, 4)[:, None].repeat(2, 1)
y = run(sim, xx)
tr = A.transfer_periodic(y[-src.period * 2:], src.buf, FS)
exp = (sim.tau(sim.err("rec_az")) + sim.tau(sim.err("rep_az")))[1]
close(tr.inter_dt_s[1] * 1e6, exp * 1e6, 0.3, "record azimuth from the transfer function")
close(tr.delay_s[0], sim.head_delay_s() + 2048 / FS, 0.003, "record→repro delay found")
i10 = int(np.argmin(np.abs(tr.freqs - 10000)))
ok(tr.coh[i10, 0] > 0.95, "coherence")
g, v = A.smooth_log(tr.freqs, A.db(tr.H[:, 0]), 6)
ok(np.nanmax(v) - np.nanmin(v[(g > 200) & (g < 12000)]) < 30, "smoothed response sane")

# ---------------------------------------------------------------- 2-head record-then-play program
sim2 = TapeSim(2)
sim2.configure(2, 15.0, 4.0, "250", "355", 0.0, True, "q_2t_nab", "2")
for nm in ("rep_level", "rep_hf", "rep_lf", "rec_level", "bias", "rec_hf"):
    for k in range(2):
        sim2.set_pot(nm, k, sim2.ok[nm][k])
s2h = AlignSetup(heads="2", op_flux="355", ol_dbu=4.0)
items = W.full_program(s2h)
sig, starts = W.render_program(items, FS, [ol_dbfs, ol_dbfs])
ok(len(starts) == len(items) and sig.shape[1] == 2, "program rendered")
sim2.tape, sim2.recording = "blank", True
run(sim2, sig)
sim2.recording = False
sim2.rewind()
sim2.playing = True
y = run(sim2, len(sig) / FS + 1.0)
res = W.analyze_program(y, FS, items, s2h, cal)
ok(res.found >= res.expected - 1, f"program segments found {res.found}/{res.expected}")
close(res.level[0], 4.0, 0.3, "2-head record level")
close(res.hf_delta[0], 0.0, 1.0, "2-head HF vs 1 kHz")
ok(len(res.response) >= 15, "2-head response points")
ok(res.mol and res.mol[0] is not None and 7 < res.mol[0] < 13, f"2-head MOL {res.mol}")
ok(res.noise_dbfs and res.noise_dbfs[0] < -50, f"2-head noise {res.noise_dbfs}")
# bias marks
bl = [[-20.0, -20.5], [-18.5, -19.0], [-18.0, -18.2], [-18.6, -18.4], [-19.8, -19.5], [-21.5, -21.2], [-23.0, -22.9]]
m, pk = W.best_bias_mark(bl, 0, 3.0)
ok(pk == 3, "bias peak mark")
close(m, 6.0 + 0.0, 0.6, "bias overbias mark interpolated")

# ---------------------------------------------------------------- engine wiring (non-realtime)
cfg = AudioConfig(n_in=2, n_out=2)
eng = TapeSimEngine(cfg, realtime=False)
eng.sim.configure(2, 15.0, 4.0, "250", "355", 0.0, True, "q_2t_nab", "3")
eng.sim.tape, eng.sim.recording = "blank", True
eng.set_source(SineSource(1000.0, 0, [0, 1], [ol_dbfs, ol_dbfs]))
eng.run_frames(int(1.5 * FS))
blk = eng.read_latest(16384)
fr = A.analyze_block(blk, FS)
close(fr.freq, 1000.0, 0.5, "engine: generator → machine → input")

# ---------------------------------------------------------------- channel match, pad, relative mode (0.3.0)
rng = np.random.default_rng(7)
eng = TapeSimEngine(AudioConfig(n_in=2, n_out=2), realtime=False)
eng.set_mismatch([0.0, 0.4], [0.0, 1.0])           # 2nd input 0.4 dB hot and 1 sample late
eng.ysplit = 0                                      # Y-cable from output 1 into both inputs
eng.set_source(NoiseSource("pink", -20.0, [0], FS))
eng.run_frames(int(3.0 * FS))
yy = eng.read_latest(int(2.5 * FS)).astype(float)
mr = A.channel_match(yy, FS, 0)
close(mr.gain_db[1], -0.4, 0.01, "channel match: gain error found")
close(mr.lag_us[1], 1e6 / FS, 0.3, "channel match: 1-sample lag found (µs)")
ok(all(mr.ok) and mr.flat_db[1] < 0.05, "channel match: coherent and flat")
yc = A.apply_match(yy, mr.gain_db, [v * 1e-6 * FS for v in mr.lag_us])
mr2 = A.channel_match(yc, FS, 0)
close(mr2.gain_db[1], 0.0, 0.005, "after correction: equal level")
close(mr2.lag_us[1], 0.0, 0.2, "after correction: equal timing")
# azimuth reading with and without the match: a 1-sample interface offset fakes ≈ 75° at 10 kHz
eng.ysplit = None
eng.sim.configure(2, 15.0, 4.0, "250", "355", 0.0, True, "q_2t_nab", "3")
eng.sim.tape, eng.sim.recording, eng.sim.playing = "mrl", False, True
eng.sim.hold = HOLD_AZ10
eng.stop_source()
eng.run_frames(int(1.0 * FS))
raw = eng.read_latest(8192).astype(float)
ph_raw = A.analyze_block(raw, FS).ch[1].phase_deg
ph_fix = A.analyze_block(A.apply_match(raw, mr.gain_db, [v * 1e-6 * FS for v in mr.lag_us]), FS).ch[1].phase_deg
close(ph_raw - ph_fix, -360 * 10000 / FS, 3.0, "interface 1-sample offset = −75° at 10 kHz, removed by the match")

lc = LevelCal()
lc.set_in(0, 18.0)
lc.set_in(1, 18.6)
close(lc.to_dbu(-20.0, 1), -1.4, 1e-9, "dBu without pad / match")
lc.pad_db = 20.0
close(lc.to_dbu(-20.0, 0), 18.0, 1e-9, "pad added to readings")
lc.match_ref, lc.match_db, lc.match_us = 0, {"1": -0.4}, {"1": 20.8}
close(lc.in_cal(1), 38.0, 1e-9, "matched input uses the reference input's calibration")
close(lc.match_gain_db(1), -0.4, 1e-9, "match gain")
lc.mode = "rel"
close(lc.in_cal(1), 38.0, 1e-9, "relative mode without reference falls back")
lc.rel_offset = 17.3
close(lc.to_dbu(-10.0, 1), 7.3, 1e-9, "relative mode: MRL-derived scale")
lc2 = LevelCal().update_from(json.loads(json.dumps(lc.to_dict())))
ok(lc2.relative and lc2.rel_offset == 17.3 and lc2.pad_db == 20.0 and lc2.match_gain_db(1) == -0.4
   and abs(lc2.match_lag_us(1) - 20.8) < 1e-9, "level calibration round trip")
lc2.device = "Core Audio|Clara E"
ok(not lc2.device_changed("Core Audio|Clara E") and lc2.match_ref == 0 and lc2.rel_ready, "same interface keeps match + reference")
ok(lc2.device_changed("Demo|Demo") and lc2.match_ref < 0 and lc2.rel_offset is None and lc2.pad_db == 20.0,
   "other interface clears match + reference, keeps the pad")
# relative reference from the MRL tone: the derived scale equals the true interface + pad
s_rel = AlignSetup()
tgt_dbu = s_rel.repro_target_dbu()
true_cal = 18.0 + 20.0                            # interface +18 dBu @ 0 dBFS behind a −20 dB pad
reading = tgt_dbu - true_cal                       # what the reference track shows when set right by a console meter
close(tgt_dbu - reading, true_cal, 1e-9, "MRL reference recovers interface + pad")

# ---------------------------------------------------------------- DMM interface calibration (0.4.0)
from atc import ifacecal as IC  # noqa: E402
lv = IC.test_dbfs_for(IC.TARGET_V, 18.0)
close(IC.expected_volts(lv, 18.0), 0.9, 1e-6, "test level lands on 0.9 V (top of the 1 V range)")
ok(IC.test_dbfs_for(0.9, -10.0) == -1.0, "test level never above −1 dBFS")
true_out = 18.37                                   # the real interface output: +18.37 dBu @ 0 dBFS
v1 = IC.expected_volts(lv, true_out)
close(IC.output_cal(lv, v1), true_out, 1e-9, "output calibration from one meter reading")
v2 = IC.expected_volts(lv - 10, true_out) * 10 ** (0.02 / 20)
close(IC.linearity_db(lv, v1, lv - 10, v2), 0.02, 1e-9, "linearity from two readings")
# loopback self-check: a flat channel and one with an HF roll-off
from atc.analysis import periodic_pink  # noqa: E402
P = 1 << 15
ref = periodic_pink(P, FS)
X = np.fft.rfft(ref)
f = np.fft.rfftfreq(P, 1 / FS)
tilt = np.fft.irfft(X / np.sqrt(1 + (f / 30000.0) ** 2), P)          # −1.6 dB at 20 kHz (≈ −1.45 in the top 1/3 oct)
yl = np.c_[np.tile(ref, 3), np.tile(tilt, 3)] * 0.3
yl = np.roll(yl, 123, axis=0)
fq, dev, flat = IC.loop_response(yl, ref, FS)
ok(flat[0] < 0.02, f"flat channel reads flat ({flat[0]:.3f} dB)")
close(flat[1], 1.45, 0.15, "HF roll-off seen in the loopback check")
cert = IC.Certificate(meter="Keysight 34461A", serial="MY123", outputs={"0": {"dbu": 18.37, "lin_db": 0.02}},
                      inputs={"0": 18.11, "1": 18.25}, loop_freqs=fq, loop_dev={"1": dev[1]}, flat_db={"1": flat[1]})
cert.stamp()
ok(not cert.due() and cert.complete and "Keysight 34461A" in cert.summary(), "certificate summary")
cc = cert.loop_correction(1, np.array([1000.0, 20000.0]))
ok(abs(cc[0]) < 0.02 and cc[1] < -1.2, "loop correction interpolated on any frequency grid")
cert.t -= 200 * 86400
ok(cert.due(), "re-check due after 180 days")
lc3 = LevelCal()
lc3.device = "Core Audio|Clara E"
lc3.set_cert(IC.Certificate.from_dict(cert.to_dict()))
close(lc3.out_cal(0), 18.37, 1e-9, "certificate values used")
close(lc3.iface_in(1), 18.25, 1e-9, "certificate input value")
lc3.device_changed("Demo|Demo")
lc3.set_in(1, 18.0)
lc3.device_changed("Core Audio|Clara E")
close(lc3.iface_in(1), 18.25, 1e-9, "back on the calibrated interface: its certificate values return")
lc4 = LevelCal().update_from(json.loads(json.dumps(lc3.to_dict())))
ok(lc4.cert() is not None and lc4.cert().meter == "Keysight 34461A", "certificate persisted")

# ---------------------------------------------------------------- session / report
ses = session.Session(s)
ses.record("rep_level", "Repro level", "dB", [1.2, -0.8], False, "+0.95 dBu", as_before=True)
ses.record("rep_level", "Repro level", "dB", [0.02, -0.05], True)
ses.extras["flutter"] = {"speed_pct": 0.12, "w_peak_pct": 0.04, "w_rms_pct": 0.025, "unw_peak_pct": 0.05, "drift_pct": 0.01}
html_doc = session.report_html(ses, {"Repro": session.curve_svg([100, 1000, 10000], [[0.1, 0, -0.3]], ["L"])})
ok("Engineered for Clarity." in html_doc and "Repro level" in html_doc and "<svg" in html_doc, "report html")
p = os.path.join(tempfile.mkdtemp(), "x.atcal")
ses.save(p)
s4 = session.Session.load(p)
ok(s4.records["rep_level"].before == [1.2, -0.8] and s4.records["rep_level"].after == [0.02, -0.05], "session round trip")


# ---------------------------------------------------------------- self-update
from pathlib import Path  # noqa: E402


def t_updater():
    import hashlib
    import http.server
    import json
    import os
    import threading
    pv = updater.parse_version
    ok(pv("v1.10.0") > pv("1.9.9") and pv("0.3.0") > pv("0.3.0-beta2") and pv("0.3") == pv("0.3.0"),
          "version ordering")
    ok(updater.is_newer("v9.0.0") and not updater.is_newer("0.1.0"), "is_newer")
    payload = b"fake installer " * 5000
    names = {"mac": "AnalogTapeCalibrator-9.0.0-macOS-Universal.zip", "dmg": "AnalogTapeCalibrator-9.0.0-macOS-Universal.dmg",
             "win": "AnalogTapeCalibrator-9.0.0-Windows-Setup.exe"}
    files = {names["mac"]: payload, names["dmg"]: payload + b"d", names["win"]: payload + b"w"}
    sums = "".join(f"{hashlib.sha256(v).hexdigest()}  {k}\n" for k, v in files.items())
    files["SHA256SUMS.txt"] = sums.encode()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            base = f"http://127.0.0.1:{self.server.server_address[1]}"
            if self.path.startswith("/repos/x/rel/releases/latest"):
                body = json.dumps({"tag_name": "v9.0.0", "body": "## New\n- things", "html_url": base + "/page",
                                   "published_at": "2026-12-07T00:00:00Z",
                                   "assets": [{"name": n, "browser_download_url": f"{base}/dl/{n}", "size": len(b)}
                                              for n, b in files.items()]}).encode()
            elif self.path.startswith("/dl/"):
                body = files[self.path[4:].replace("%20", " ")]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1,localhost"     # never send the fake API through a proxy
    tmp = Path(tempfile.mkdtemp(prefix="atc-upd-"))
    old, old_pk = updater.API_BASE, updater.platform_key
    updater.API_BASE = f"http://127.0.0.1:{srv.server_address[1]}"
    updater.platform_key = lambda: "macOS-Universal"
    try:
        rel = updater.check("x/rel")
        ok(rel is not None and rel.version == "9.0.0" and "things" in rel.notes, "update found with notes")
        ok(rel.asset_for("macOS-Universal").name == names["mac"], "Mac updater file = universal zip")
        ok(rel.manual_asset("macOS-Universal").name == names["dmg"], "Mac manual download = dmg")
        ok(rel.asset_for("Windows-Setup").name == names["win"], "Windows file = Setup.exe")
        seen = []
        out = updater.download(rel, tmp / "upd", progress=lambda d, t: seen.append(d))
        ok(out.name == names["mac"] and out.read_bytes() == payload and seen[-1] == len(payload),
              "download + SHA-256 verified")
        files[names["mac"]] = b"tampered"                       # a damaged file must be refused
        try:
            updater.download(rel, tmp / "upd2")
            ok(False, "tampered download accepted")
        except updater.UpdateError as e:
            ok("checksum" in str(e), "tampered download refused")
        ok(not list((tmp / "upd2").glob("*")), "no file left after a refused download")
        try:
            updater.latest_release("x/none")
            ok(False, "missing release not reported")
        except updater.UpdateError:
            ok(True, "missing release reported")
    finally:
        updater.API_BASE, updater.platform_key = old, old_pk
        srv.shutdown()
    from pathlib import PurePosixPath as P      # the helper only runs on macOS: test it with Mac paths on any OS
    sh = updater.mac_helper_script(P("/tmp/u/AnalogTapeCalibrator-9.0.0-macOS-Universal.zip"),
                                   P("/Applications/AnalogTapeCalibrator.app"), 123, P("/tmp/u.log"))
    ok("kill -0 123" in sh and "mv /Applications/AnalogTapeCalibrator.app" in sh and "ditto -x -k" in sh
          and "BACKUP" in sh, "Mac helper script")
    ok(updater.parse_sums("ab" * 32 + "  *a b.zip\n")["a b.zip"] == "ab" * 32, "SHA256SUMS parsing")
    try:
        updater._check_host("https://evil.example.com/x.zip")
        ok(updater.API_BASE.startswith("http://127.0.0.1"), "foreign host refused")
    except updater.UpdateError:
        ok(True, "foreign host refused")
    ok(updater.can_self_install()[0] is False, "running from source never self-installs")
    import certifi  # packaged apps need a CA bundle of their own for HTTPS (see updater._ssl_context)
    ok(Path(certifi.where()).exists() and updater._ssl_context() is not None, "certifi CA bundle")


t_updater()
ok(updater.RELEASES_REPO == "leoaudio13/AnalogTapeCalibrator-Releases", "releases repo")

from atc import machines  # noqa: E402
_names = [m.name for m in machines.MACHINES]
ok(machines.MACHINES == sorted(machines.MACHINES, key=machines.sort_key) and _names[0].startswith("3M")
   and all(m.category == "custom" for m in machines.MACHINES[-3:]), "machine list A–Z, Generic last")
ok(_names.index("Otari MTR-90 (I–III)") < _names.index("Otari MTR-100"), "machine numbers sort numerically")
_new = ["studer_a62", "studer_b62", "studer_c37", "telefunken_m5a", "telefunken_m5b", "telefunken_m10", "telefunken_m15",
        "telefunken_t9", "philips_el3501", "philips_n4520", "philips_n4522", "abe_ag30", "abe_wg30"]
ok(all(k in machines.BY_KEY for k in _new) and len(machines.BY_KEY) == len(machines.MACHINES),
   "vintage machines added (Studer, Telefunken, Philips, ABE), unique keys")
ok(machines.by_key("abe_wg30").heads == "play" and not machines.by_key("abe_wg30").can_record, "ABE WG30/31: playback only")
ok(all(f in S.FORMAT_BY_KEY for m in machines.MACHINES for f in m.formats), "every machine format exists")

# ---- calibration-tape programs (MRL Pub. 101), part numbers, tape follower (Ralph Zund's feedback)
from atc import tapeprog as TP  # noqa: E402
from atc.setup import AlignSetup  # noqa: E402

d = TP.decode_mrl("21J403")
ok(d is not None and (d.width, d.ips, d.eq, d.flux, d.section_db, d.fringing_comp, d.listed) ==
   ('¼"', 15.0, "IEC1", "355", 0.0, False, True), "MRL 21J403 = ¼\" 15 ips IEC 355 nWb/m, 0 dB section")
d = TP.decode_mrl("21t204")
ok(d is not None and (d.ips, d.eq, d.flux, d.section_db) == (7.5, "NAB", "250", -10.0), "MRL 21T204 decoded")
d = TP.decode_mrl("31J219")
ok(d is not None and d.width == '½"' and d.eq == "NAB" and d.fringing_comp, "MRL 31J219 (½\", fringing-compensated)")
ok(TP.decode_mrl("21J305") is None and TP.decode_mrl("25-262") is None and TP.decode_mrl("21T221") is None,
   "non-MRL / inconsistent numbers rejected")
ok(TP.decode_mrl("21T402") is not None and not TP.decode_mrl("21T402").listed, "pattern-built number flagged as unlisted")
ok(TP.decode_mrl("31J329").section_db == -10.0 and TP.decode_mrl("21J303").section_db == 0.0
   and TP.decode_mrl("41J326").section_db == -10.0, "G320 at 15 ips: ½\" and wider −10 dB, ¼\" 0 dB (dealer list)")
pq = TP.mrl_multifrequency('¼"', 0.0)
ok([p.freq for p in pq][:4] == [1000, 500, 8000, 16000] and len(pq) == 18 and pq[-1].role == "ref_end"
   and [p.dur for p in pq if p.role == "resp"] == [10] * 13, "¼\" multifrequency program: 18 sections, 13 × 10 s")
ph = TP.mrl_multifrequency('½"', -10.0)
ok(len(ph) == 20 and ph[5].freq == 10000 and ph[5].dur == 50 and ph[0].dur == 57, "½\" program adds 500 Hz + 10 kHz")
ok("10 kHz" in TP.advice(pq) and "8 kHz" in TP.advice(pq), "short 10 kHz section → HF EQ on 8 / 16 kHz advice")
pp = TP.parse_program("1k/30, 500/20, 8k/20, 16k/20, 31.5 63 125 250 500 1k 2k 4k 8k 10k 12.5k 16k, 1k/30", -10)
ok([p.role for p in pp][:4] == ["ref", "az_gain", "az_coarse", "az_fine"] and pp[-1].role == "ref_end"
   and sum(p.role == "resp" for p in pp) == 12 and pp[4].level_db == -10 and pp[0].level_db == 0, "typed program parsed")
ok([p.role for p in TP.parse_program("1k/60 10k/60 16k/60 50/60", -10)] == ["ref", "az_coarse", "az_fine", "resp"],
   "typed short tape (1k, 10k, 16k, 50 Hz)")
ok(tapes.CalTape(maker="STL", kind="multi").program() == [], "unknown maker without a tone list: no program")


def follow_tape(hum=None, speed_pct=0.0, voice=True, rewind_at=None):
    eng = TapeSimEngine(_cfg2, realtime=False)
    sm = eng.sim
    sm.configure(2, 15.0, 4.0, "355", "355", 0.0, False, "q_full", "3")
    sm.program, sm.voice, sm.hum_db = pq, voice, hum
    for k in ("rep_level", "rep_hf", "rep_lf"):
        for i in range(2):
            sm.pots[k][i] = sm.ok[k][i]
    sm.pots["rep_az"] = [sm.ok["rep_az"][0]]
    sm.pots["speed"] = [sm.ok["speed"][0] + speed_pct / 0.01]
    sm.hold, sm.tape, sm.playing, sm.t = None, "mrl", True, 0.0
    eng.run_frames(20000)
    fo = TP.TapeFollower(pq)
    col = A.ResponseCollector(48)
    t, seq, dur = 0.0, [], sm.mrl_duration()
    while t < dur - 0.3:
        eng.run_frames(2400)
        t += 0.05
        if rewind_at is not None and abs(t - rewind_at) < 0.026:
            sm.t = sm.section_start(3)                        # rewind to the 16 kHz azimuth tone
        col.add(A.analyze_block(eng.read_latest(8192).astype(float), FS, t=t), 25)
        if fo.feed(eng.read_latest(8192).astype(float), FS, t, 0, eng.read_latest(fo.block_n(FS)).astype(float)):
            seq.append(fo.cur)
    return fo, col, seq


_cfg2 = AudioConfig()
_cfg2.n_in = _cfg2.n_out = 2
fo, col, seq = follow_tape()
resp = fo.response()
ok(len(resp) == 13 and seq == list(range(18)), f"follower: all 13 tones, sections in tape order ({len(resp)}, {seq[:6]}…)")
lv = np.array([r[1][0] for r in resp])
ok(np.max(np.abs(lv - lv[5])) < 0.05, f"aligned machine: flat response ({np.max(np.abs(lv - lv[5])):.3f} dB)")
fo, col, seq = follow_tape(hum=-38.0, speed_pct=1.5)
resp = fo.response()
ok(len(resp) == 13 and abs(fo.speed - 1.015) < 0.001, f"C37-like (voice, hum, +1.5 % speed): 13/13, speed {fo.speed:.4f}")
lv = np.array([r[1][0] for r in resp])
ok(np.max(np.abs(lv - lv[5])) < 0.05, "… response still flat (no hum, no split points)")
old = [p_.freq for p_ in col.points()]
ok(len(old) == 13, f"tone-reading mode (no catalog number): one point per tone at +1.5 % speed ({len(old)} points)")
fo, _c, seq = follow_tape(rewind_at=40.0)
ok(3 in seq[seq.index(3) + 1:] if 3 in seq else False, "rewind to the azimuth section recognised")
_x = np.c_[np.sin(2 * np.pi * 32 * np.arange(32768) / FS) * 0.01, np.zeros(32768)]
_x[:, 0] += 0.05 * np.sin(2 * np.pi * 50 * np.arange(32768) / FS)
_m = A.measure_at(_x, FS, 32.0, tol=0.05)
ok(_m.valid and abs(_m.ch[0].level_dbfs + 40) < 0.1, "32 Hz measured under 14 dB stronger 50 Hz hum")

# ---- machine adjustments, new machines
ok(machines.by_key("studer_c37").no_adjust == ("rep_lf",), "Studer C37: no playback bass EQ")
_s = AlignSetup(machine_key="studer_c37", no_adjust=["rep_lf"])
ok(not _s.has("rep_lf") and _s.has("rep_hf"), "setup knows the missing adjustment")
_s2 = AlignSetup.from_dict(_s.to_dict())
ok(_s2.no_adjust == ["rep_lf"] and _s2.follow_tape, "adjustments + follow-the-tape persisted")
bx = machines.by_key("otari_bx56")
ok(bx.name == "Otari BX-56" and bx.formats == ["q_2t_din"] and 15 in bx.speeds and "German" in bx.note_en,
   "Otari BX-56 added (German winding note)")
_ct = tapes.CalTape(maker="MRL", kind="multi", program_text="1k/30, 10k/60")
_ct2 = AlignSetup.from_dict(AlignSetup(cal_tape=_ct).to_dict()).cal_tape
ok(_ct2.program_text == "1k/30, 10k/60" and len(_ct2.program()) == 2, "typed tone list persisted")

# ---- adjustment maps (photo + markers), export / import
import tempfile  # noqa: E402,F811
import zipfile  # noqa: E402
from atc import adjmap as AM  # noqa: E402

_tmp = Path(tempfile.mkdtemp(prefix="atc-maps-"))
_img = _tmp / "pic.png"
_img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
st_ = AM.Store(_tmp / "maps")
m_ = AM.AdjMap("studer_c37", "Studer C37")
m_.set_marker("rep_hf", 0.2, 0.3, 0, "HF L")
m_.set_marker("rep_hf", 0.25, 0.3, 1, "HF R")
m_.set_marker("rep_level", 1.4, -0.2)
st_.save(m_, _img)
l_ = st_.load("studer_c37")
ok(l_ is not None and l_.image == "photo.png" and len(l_.markers) == 3 and l_.markers[2].x == 1.0 and l_.markers[2].y == 0.0,
   "map saved and loaded (positions clamped)")
ok([m.label for m in l_.for_keys(["rep_hf"], 1)] == ["HF R"] and len(l_.for_keys(["rep_hf"])) == 2, "markers per track")
st_.export(l_, _tmp / "c37.atcmap")
st2 = AM.Store(_tmp / "maps2")
imp = st2.import_file(_tmp / "c37.atcmap")
ok(imp.machine_key == "studer_c37" and st2.load("studer_c37") is not None and len(imp.markers) == 3, "map export / import")
with zipfile.ZipFile(_tmp / "bad.atcmap", "w") as z:
    z.writestr("map.json", '{"machine_key": "x", "image": "../../evil.sh"}')
    z.writestr("evil.sh", "x")
try:
    st2.import_file(_tmp / "bad.atcmap")
    ok(False, "bad map refused")
except ValueError:
    ok(not (_tmp / "evil.sh").exists(), "map with a non-image / path refused")
ok(AM.STEP_ADJ["rep_resp"] == ["rep_hf", "rep_lf"], "steps name their adjustments")


# a replayed section is measured again, and a pot turned while a section plays is followed (not left out as an outlier)
def _hf_run():
    eng = TapeSimEngine(_cfg2, realtime=False)
    sm = eng.sim
    sm.configure(2, 15.0, 4.0, "355", "355", 0.0, False, "q_full", "3")
    sm.program, sm.voice, sm.hum_db = pq, True, None
    for k in ("rep_level", "rep_hf", "rep_lf"):
        for i in range(2):
            sm.pots[k][i] = sm.ok[k][i]
    sm.pots["rep_az"] = [sm.ok["rep_az"][0]]
    sm.pots["speed"] = [sm.ok["speed"][0]]
    sm.hold, sm.tape, sm.playing, sm.t = None, "mrl", True, 0.0
    eng.run_frames(20000)
    return eng, sm, TP.TapeFollower(pq)


def _play(eng, fo, t, until, at=None):
    while eng.sim.t < until:
        eng.run_frames(2400)
        t += 0.05
        if at is not None:
            at(eng.sim)
        fo.feed(eng.read_latest(8192).astype(float), FS, t, 0, eng.read_latest(fo.block_n(FS)).astype(float))
    return t


eng, sm, fo = _hf_run()
i10 = next(i for i, s_ in enumerate(pq) if s_.role == "resp" and s_.freq == 10000)
i1k = next(i for i, s_ in enumerate(pq) if s_.role == "resp" and s_.freq == 1000)
sm.pots["rep_hf"][0] = sm.ok["rep_hf"][0] + 20
t_ = _play(eng, fo, 0.0, sm.section_start(i10 + 1) + 0.5)


def _rel10():
    return fo.results[i10].level()[0] - fo.results[i1k].level()[0]


bad = _rel10()
sm.pots["rep_hf"][0] = sm.ok["rep_hf"][0]
sm.t = sm.section_start(i10) - 0.4                                  # rewind to just before the 10 kHz tone
t_ = _play(eng, fo, t_ + 1.0, sm.section_start(i10 + 1) + 0.5)
ok(abs(bad) > 1.0 and abs(_rel10()) < 0.2, f"replayed section measured again ({bad:+.2f} → {_rel10():+.2f} dB)")
sm.pots["rep_hf"][0] = sm.ok["rep_hf"][0] + 20
sm.t = sm.section_start(i10) - 0.4
mid = sm.section_start(i10) + 0.4 * (sm.section_start(i10 + 1) - sm.section_start(i10))


def _turn(s_):
    if s_.t >= mid:
        s_.pots["rep_hf"][0] = s_.ok["rep_hf"][0]


t_ = _play(eng, fo, t_ + 1.0, sm.section_start(i10 + 1) - 0.1, _turn)
ok(abs(_rel10()) < 0.2, f"pot turned while the section plays: new level taken ({_rel10():+.2f} dB)")


# ---- languages: every catalog complete; plain text and f-string templates translate
import subprocess as _sp
from atc import i18n as _i18n
_r = _sp.run([sys.executable, str(Path(__file__).resolve().parent.parent / "tools" / "i18n_check.py")], capture_output=True, text=True)
ok(_r.returncode == 0, "all language catalogs complete and consistent")
for _c, _want in [("de", "Version 0.6.0 ist verfügbar"), ("ja", "バージョン 0.6.0 が利用できます"), ("fr", "La version 0.6.0 est disponible")]:
    _i18n.set_lang(_c)
    _v = "0.6.0"
    ok(_i18n.L(f"Có bản {_v}", f"Version {_v} is available") == _want, f"{_c}: template translated")
_i18n.set_lang("zh")
ok(_i18n.L("Lưu", "Save") == "保存" and _i18n.L("x", "untranslated text") == "untranslated text", "zh: lookup + English fallback")
_i18n.set_lang("vi")
ok(_i18n.L("Lưu", "Save") == "Lưu", "vi inline text still used")
_i18n.set_lang("en")


# ---- 0.7.0: a spot tone read at a bucket edge is one point; a slow sweep keeps its resolution
from atc.analysis import ResponseCollector as _RC, ToneFrame as _TF, ChannelTone as _CT
_col = _RC(48)
_fr = lambda f, lv: _TF(0.0, f, [_CT(lv, lv, 0, 0, 0.0, 60), _CT(lv - 0.2, lv - 0.2, 0, 0, 0.0, 60)], True)  # noqa: E731
for _ in range(4):
    _col.add(_fr(3962.0, -0.8))                        # settling frames, one bucket down
for _ in range(30):
    _col.add(_fr(4028.0, -0.3))                        # the steady tone (tape 0.7 % fast)
for _ in range(20):
    _col.add(_fr(8056.0, -0.5))
_p = _col.points()
ok(len(_p) == 2 and abs(_p[0].freq - 4028) < 30 and abs(_p[0].level_dbfs[0] + 0.3) < 0.01,
   f"4 kHz split over two buckets gives one point at the steady level ({[(round(q.freq), round(q.level_dbfs[0], 2)) for q in _p]})")
_sw = _RC(48)
for _f in np.geomspace(200, 20000, 400):
    _sw.add(_fr(float(_f), -1.0))
ok(len(_sw.points()) > 250, f"slow sweep keeps its resolution ({len(_sw.points())} points)")


# ---- 0.7.0: sample rate — 'Interface rate' follows the device; a rate it can't switch to gives a clear message
import atc.audio as _au


class _FakeStream:
    last_latency = None

    def __init__(self, samplerate=0, extra_settings=None, **kw):
        _FakeStream.last_latency = kw.get("latency")
        if abs(samplerate - 48000) > 1 and extra_settings is not None:
            raise RuntimeError("PortAudio: Invalid sample rate")       # device locked at 48 kHz
        self.latency = 0.01

    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        pass


class _FakeSD:
    query_hostapis = staticmethod(lambda: [{"name": "Core Audio", "devices": [0]}])
    query_devices = staticmethod(lambda: [{"name": "USB Interface", "hostapi": 0, "max_input_channels": 2,
                                           "max_output_channels": 2, "default_samplerate": 48000.0}])
    Stream = _FakeStream
    CoreAudioSettings = staticmethod(lambda **kw: kw)


_old_sd, _au.sd = _au.sd, _FakeSD
try:
    _e = _au.PortAudioEngine(_au.AudioConfig(api="Core Audio", in_name="USB Interface", out_name="USB Interface", fs=0))
    _e.start()
    ok(_e.fs == 48000 and _e.device_fs == 48000, f"interface rate: opens at the device's 48 kHz ({_e.fs})")
    ok(_FakeStream.last_latency == 0.012, f"Core Audio: short latency requested ({_FakeStream.last_latency}; 'high' gave 134 ms)")
    _e.stop()
    _e = _au.PortAudioEngine(_au.AudioConfig(api="Core Audio", in_name="USB Interface", out_name="USB Interface", fs=96000))
    try:
        _e.start()
        _msg = ""
    except _au.RateError as _x:
        _msg = str(_x)
    ok("48 kHz" in _msg and "96 kHz" in _msg and "USB Interface" in _msg, f"locked device: clear rate message ({_msg[:60]}…)")
finally:
    _au.sd = _old_sd


# ---- 0.7.0: 88.2 / 96 kHz → response measured to 35 kHz; the top band edge reads right (no −148 dB point)
from atc import standards as _S
from atc.tapesim import TapeSimEngine as _TSE
for _fs, _fx in ((0, (16000, 20000)), (96000, (31500, 35000))):
    _c = AudioConfig()
    _c.fs, _c.n_in, _c.n_out = _fs, 2, 2
    _e = _TSE(_c, realtime=False)
    _e.sim.tape, _e.sim.recording = "blank", True
    _src = _au.NoiseSource("pink", -20.0, [0, 1], _e.fs)
    _e.set_source(_src)
    _e.run_frames(_src.period * 4)
    _top = _S.band_top(_e.fs)
    _tr = A.transfer_periodic(_e.read_latest(_src.period * 2).astype(float), _src.buf, _e.fs, 0, 2, latest=True, f2=_top)
    _g, _m = A.smooth_log(_tr.freqs, A.db(_tr.H[:, 0]), 12, 300, 20, _top, weights=_tr.coh[:, 0])
    _a, _b = (float(_m[np.argmin(abs(_g - f))]) for f in _fx)
    ok(np.isfinite(_a) and np.isfinite(_b) and abs(_a - _b) < 1.5,
       f"{int(_e.fs)} Hz: band reaches {_top / 1000:g} kHz, top edge sane ({_a:.2f} / {_b:.2f} dB)")
ok(_S.response_freqs(15.0, fs=96000)[-2:] == [25000.0, 31500.0] and _S.response_freqs(15.0, fs=48000)[-1] == 20000,
   "stepped record response: 25 and 31.5 kHz added at 96 kHz only")


# ---- 0.7.0: HF tones under machine flutter (FM sidebands) are still tones — the response no longer stops near 10 kHz
_rng = np.random.default_rng(1)
for _f in (12500.0, 16000.0, 20000.0):
    _t = np.arange(48000) / 48000.0
    _dev = sum(_a * np.sin(2 * np.pi * _fm * _t + _rng.random() * 6) for _fm, _a in ((0.8, .5), (4, 1), (9, .6), (25, .3), (45, .25)))
    _dev = _dev / np.max(np.abs(_dev)) * 0.0015                      # 0.15 % peak flutter (an older machine)
    _x = 0.3 * np.sin(2 * np.pi * _f * np.cumsum(1 + _dev) / 48000.0) + 10 ** (-70 / 20) * _rng.standard_normal(len(_t))
    _fr = A.analyze_block(_x[-8192:, None], 48000.0)
    _m = A.measure_at(_x[-8192:, None], 48000.0, _f)
    ok(_fr.valid and _fr.ch[0].snr_db > 40 and abs(_fr.ch[0].level_dbfs - 20 * np.log10(0.3)) < 0.1 and _m.valid,
       f"{_f / 1000:g} kHz with 0.15 % flutter: read as a tone (SNR {_fr.ch[0].snr_db:.0f} dB, level "
       f"{_fr.ch[0].level_dbfs - 20 * np.log10(0.3):+.2f} dB)")


# ---- 0.7.0: a worn machine (0.3 % peak flutter incl. 60–180 Hz components) — every HF tone of the tape is read
# (0.6.0 stopped near 10 kHz: the tester's report)
_rng = np.random.default_rng(3)
_fs = 48000
_parts = []
for _f in (1000.0, 8000.0, 10000.0, 12500.0, 16000.0, 20000.0):
    _t = np.arange(int(_fs * 2.5)) / _fs
    _dev = sum(_a * np.sin(2 * np.pi * _fm * _t + _rng.random() * 6)
               for _fm, _a in ((0.6, .4), (3.5, 1), (8, .6), (22, .3), (48, .25), (63, .3), (120, .25), (180, .2)))
    _dev = _dev / np.max(np.abs(_dev)) * 0.003
    _parts += [0.2 * np.sin(2 * np.pi * _f * 1.007 * np.cumsum(1 + _dev) / _fs), np.zeros(int(_fs * 0.3))]
_sig = np.concatenate(_parts) + 10 ** (-65 / 20) * _rng.standard_normal(sum(len(q) for q in _parts))
_col, _prev = A.ResponseCollector(48), None
for _i in range(8192, len(_sig), 2400):
    _fr = A.analyze_block(_sig[_i - 8192:_i, None], _fs)
    if _fr.valid and _prev is not None and abs(_fr.freq / _prev.freq - 1) < 0.01 and \
            abs(_fr.ch[0].level_dbfs - _prev.ch[0].level_dbfs) < 2.0:
        _col.add(_fr, 25)
    _prev = _fr if _fr.valid else None
_pts = _col.points()
_ref = next(q.level_dbfs[0] for q in _pts if abs(q.freq - 1007) < 20)
_hf = {round(q.freq / 1.007, -2): round(q.level_dbfs[0] - _ref, 2) for q in _pts if q.freq > 7000}
ok(sorted(_hf) == [8000.0, 10000.0, 12500.0, 16000.0, 20000.0] and all(abs(v) < 0.2 for v in _hf.values()),
   f"worn machine (0.3 % flutter): all HF tones read, at the right level ({_hf})")

print(f"OK — {N} checks passed")
