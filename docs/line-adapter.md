# ATC Line Adapter: passive pad, 600 Ω load and Y-split for AnalogTapeCalibrator

Clarity Productions — *Engineered for Clarity.*

A small passive box that sits between the tape machine outputs and the audio interface inputs. It has no
electronics and needs no power. It solves the two hardware problems a software calibrator has:

1. **Input range.** Studio machines put out +24…+28 dBu at MOL; many interfaces clip at +10…+20 dBu. The PAD
   switch (0 / −10 / −20 dB) brings that inside the interface's range.
2. **Every interface is different.** The CAL input feeds one signal into both channels (Y-split) *through the same
   pads*. AnalogTapeCalibrator 0.4+ measures the two paths against each other (Channel match) and calibrates the
   whole path through the pad (loopback through CAL), so the resistor tolerances and the interface's own input
   impedance **do not need to be known**. A DMM-calibrated interface (or, without a DMM, the calibration tape)
   stays the reference.

It also gives transformer-output machines (Studer A80 / A810, Ampex ATR-102, MCI JH-110 …) the 600 Ω load they are
specified into (LOAD switch).

---

## 1. Front panel

```
 MACHINE IN            CAL IN          TO INTERFACE
 (XLR-F)               (XLR-F)         (XLR-M)
  [L]  [R]               [C]            [L]  [R]

  LOAD 600 Ω   SOURCE            PAD
  ( off / on ) ( MACHINE / CAL ) ( 0 · −10 · −20 dB )
```

## 2. Schematic (one channel shown; the other is identical; switches are ganged for both channels)

```
 MACHINE IN L (XLR-F)                     S2 SOURCE (4PDT, poles a+b = L, c+d = R)
  pin 2 (+) ──────┬───────────────────────── o MACHINE
                  │                            \
                 [R3 604 Ω 2 W]                  o──────────── A+
                  │                            /
                 S1 LOAD (DPDT, pole a)      o CAL ◄───────── CAL IN pin 2 (+)  (shared by L and R)
                  │
  pin 3 (−) ──────┴───────────────────────── o MACHINE
                                               \
                                                 o──────────── A−
                                               /
                                             o CAL ◄───────── CAL IN pin 3 (−)  (shared by L and R)

  pin 1 ───────────────────────── chassis / pin 1 of every connector


 PAD = balanced U-pad (−20 dB position shown)

  A+ ──── R1 4.53 k ────┬──── OUT L pin 2 (+)
                        │
                     R2 1.00 k
                        │
  A− ──── R1 4.53 k ────┴──── OUT L pin 3 (−)

 S3 = 6-pole 3-position rotary (3 poles per channel), positions 0 dB / −10 / −20:
   pole 1 (+ leg): common = A+ ; pos 0 → link to OUT+ ; pos −10 → R1 3.40 k → OUT+ ; pos −20 → R1 4.53 k → OUT+
   pole 2 (− leg): common = A− ; same as pole 1, to OUT−
   pole 3 (shunt): common = OUT− ; pos 0 → open ; pos −10 → R2 3.16 k → OUT+ ; pos −20 → R2 1.00 k → OUT+
 Unselected resistors have one end open, so they carry no current.
```

Wire it as a balanced **U-pad** (series R1 in each leg, R2 across the output pair):

| PAD | R1 (each leg) | R2 (across output) | Ratio, unloaded | Input impedance | Output impedance |
|---|---|---|---|---|---|
| 0 dB | link | — | 0 dB | interface input | source |
| −10 dB | 3.40 kΩ | 3.16 kΩ | −9.97 dB | ≈ 10 kΩ | ≈ 2.2 kΩ |
| −20 dB | 4.53 kΩ | 1.00 kΩ | −20.05 dB | ≈ 10 kΩ | ≈ 0.9 kΩ |

All the R1 outputs of one leg are joined at that output pin. One switch for both channels keeps L and R on the same
pad.

**Why ≈ 10 kΩ input:** it is a bridging load for every machine, consumer outputs included. The 600 Ω LOAD resistor
is switched in separately, only for machines that expect it.

**Interface loading:** the interface's own input impedance (2–20 kΩ) sits across R2 and makes the real attenuation
a little larger. For example, a 10 kΩ input turns the −20 dB pad into ≈ −20.8 dB. This does not matter, because the
app calibrates the path through the pad (section 4).

**LOAD resistor:** 604 Ω (1 %) across pins 2–3 at the machine input. At +28 dBu (19.4 V rms) it dissipates 0.62 W,
so use a 2 W (or 3 W) non-inductive metal-film or metal-oxide part. The LOAD is on the machine side of the
SOURCE switch, so it is never across the interface output in CAL mode.

**Unbalanced machines (RCA):** use an RCA→XLR cable with the signal on pin 2 and the shield on both pin 3 and
pin 1. The U-pad ratio is the same.

## 3. Parts list (one 2-channel box)

| Qty | Part | Notes |
|---|---|---|
| 3 | XLR female panel connector | 2 × MACHINE IN, 1 × CAL IN |
| 2 | XLR male panel connector | TO INTERFACE |
| 1 | 6-pole 3-position rotary switch (two wafers), break-before-make | PAD (0 / −10 / −20), 3 poles per channel |
| 1 | 4PDT toggle switch | SOURCE: MACHINE / CAL |
| 1 | DPDT toggle switch | LOAD 600 Ω, both channels |
| 4 | 3.40 kΩ 0.1 % metal film 0.25 W | R1, −10 dB |
| 2 | 3.16 kΩ 0.1 % metal film 0.25 W | R2, −10 dB |
| 4 | 4.53 kΩ 0.1 % metal film 0.25 W | R1, −20 dB |
| 2 | 1.00 kΩ 0.1 % metal film 0.25 W | R2, −20 dB |
| 2 | 604 Ω 1 % 2 W non-inductive | LOAD |
| 1 | Die-cast aluminium box, about 120 × 95 × 35 mm (Hammond 1590BB size) | ground the box to pin 1 at one point |
| — | Shielded twisted-pair wire, knobs, labels | |

The 0.1 % resistors are not required for accuracy, since the app calibrates the path. They keep L and R almost
identical, so the channel-match correction stays tiny. Parts cost is roughly US$40–70.

## 4. Using it with AnalogTapeCalibrator (0.4.0 or newer)

1. **Choose the pad.** Use −20 dB for a pro +4 dBu machine (MOL up to +28 dBu) into a +18…+20 dBu interface.
   Use −10 or 0 dB for −10 dBV consumer machines, and for S/N measurements on interfaces with a high noise floor.
   The app's **headroom check** (Level calibration → A) shows whether the inputs would clip at the MOL test.
2. **Set LOAD.** Turn it on for transformer-output machines specified into 600 Ω. Leave it off otherwise.
3. **SOURCE = CAL.** Run a cable from interface **Out 1** to **CAL IN**.
   - In the app, under Level calibration → B, press **Measure & match**. Both paths are now matched, pads
     included.
   - Set the app's **Pad** to the same position (−10 / −20).
4. **SOURCE = MACHINE.** Play the calibration tape and go to **Repro level**.
   - In relative mode (no DMM), set the reference track by your console meter, then press **Use as reference**.
   - Every other track then follows from the calibration tape.
5. **Output calibration** (so the app sends exactly OL into the machine):
   - Best, with a 5½-digit true-RMS DMM: in the app, open Level calibration → C2 **Calibrate with a DMM**. Measure
     each interface output while it is connected to the machine input (its real load), then calibrate the inputs by
     loopback through CAL. The app saves a certificate for the interface.
   - Without a DMM: set SOURCE = CAL again. In the app, go to Level calibration → C3, choose **Calibrate the output
     from the input**, and tick *Loopback goes through the pad*.
   - Set SOURCE = MACHINE before the record steps.
6. **If you change the PAD switch later,** redo steps 3 and 4. It takes about a minute, and it keeps the real pad
   value (including interface loading) inside the calibration.

## 5. Limits

- The adapter is for the machine → interface direction only. If the interface outputs cannot reach OL + 15 dB,
  the MOL test is limited. Most pro interfaces reach +18…+24 dBu, which is enough for a +4 dBu operating level.
- Bias and erase frequency are not measured through it. The app measures bias by its effect on the 10 kHz level.
- Very old valve machines with unusual output stages may need a different load. Check the service manual.

## 6. Later: the one-box unit

If there is demand, the same functions can go into an active box with:
- relay-switched ranges up to +30 dBu
- a built-in reference
- calibrated converters
- either USB-C for the existing app, or a touchscreen running the same software

This passive adapter is the first step and proves the workflow.

Clarity Productions — *Engineered for Clarity.*
