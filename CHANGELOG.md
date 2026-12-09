# AnalogTapeCalibrator — changelog

## 0.7.1 (2026-12-09)
- **Lower audio latency:** the interface was opened with PortAudio's "high" latency profile — 134 ms in + out on a
  Flex 10 at 96 kHz with Core Audio. It now asks for 12 ms per direction on Core Audio, ASIO and JACK (33 ms in + out on the
  same interface, no dropouts with the app busy) and 30 ms on the Windows system drivers and ALSA. Meters react to a
  pot sooner. A buffer size chosen on the Audio page now runs as low as it allows.
- The Audio page shows input and output latency separately.

## 0.7.0 (2026-12-09)
- **Display settings** (new Display page): dark or light theme, each also in high contrast; your own text and
  background colours; text size 100–200 %. A preview shows the result and the text / background contrast
  ratio before the app restarts (the open session and step are kept). For reading from the machine while turning
  a pot, two metres from the laptop.
- **Full-screen meters:** every step's meters have a ⛶ Full screen button. Large meters fill the screen and follow
  live; 24 tracks are shown in three columns of eight, readable from a distance. Esc closes.
- **Response to 35 kHz at 88.2 / 96 kHz:** with the interface at 88.2 or 96 kHz, record-response measurements
  (pink noise and stepped tones, adding 25 and 31.5 kHz at 15 / 30 ips) and the graphs extend to 35 kHz — head and
  gap behaviour beyond the audio band. Pass / fail still uses the standard band.
- **Sample rate:** the new default ‘Interface rate’ uses whatever the interface is set to, since many USB
  interfaces can only be switched in their own control panel or Audio MIDI Setup. If a chosen rate can't be set,
  the app says so and where to change it — on a Mac it no longer resamples silently (a 96 kHz stream from a 48 kHz
  device has nothing above 24 kHz). Rescan now also picks up a rate changed on the interface.
- **MRL order link:** the Speed & flutter step names the matching MRL flutter & speed tape (catalog number for the
  machine's width and speed) with links to order it from MRL or find a dealer.
- **Fix — response stopped near 10 kHz:** on a real machine, flutter spreads a high tone into sidebands (±16 Hz at
  16 kHz for 0.1 %), so on a worn machine the 10–20 kHz tones looked too "noisy" and were not taken. A tone is now
  measured over a band that grows with its frequency (±1 %): every tone to 20 kHz is read, at its full level, even
  with 0.5 % flutter.
- **Fix — repro response:** without a catalog number, a tone read while the tape runs slightly off speed could
  show as two points (a step in the curve, e.g. at 4 kHz). Each tone is now one point, taken from the steady part
  of the tone; slow sweeps keep their full resolution.
- **Fix — top of the response band:** the last point of a pink-noise response (20 kHz) could read far too low.

## 0.6.0 (2026-12-09)
- **Nine more languages:** 中文 (简体), 日本語, 한국어, Deutsch, Français, Italiano, Español, Polski and Nederlands,
  alongside English and Tiếng Việt. Choose the language in the header; the app restarts in it and keeps the open
  session. The translations are new — corrections from native speakers are welcome.
- **Language switch keeps your work:** the open alignment session and the step you were on come back after the restart.
- **Follow the tape saves the response:** when the tape moves on from the frequency section, the measured response
  is saved automatically (once all but at most one tone are measured).
- **Report "Before" values** are now recorded for azimuth, bias and record HF when the step starts, so the report
  shows the real before → after.
- **Graphs:** unmeasured tones break the line instead of drawing a misleading straight segment; a single measured
  point shows as a dot (azimuth phase response was empty); clean axis labels (no tiny-number artefacts); MOL axis
  in % THD on a log scale; no "−0.00" anywhere.
- **Record response (pink noise):** when the noise doesn't come back (wrong channel, machine not recording) the
  app says so instead of drawing a meaningless curve. The pink noise now reaches 22 kHz, so the curve no longer
  drops at the 20 kHz edge.
- **Meters:** THD, H3 and phase show "—" between tones instead of random values.
- **Generator** shows whether it is playing or stopped.
- **Demo machine:** the panel no longer leaves a gap, and controls the chosen machine doesn't have are hidden.
- **MRL catalog numbers:** a number the app can't read is flagged; the dealer-listed G320 tapes decode with the right
  frequency-section level (½" and wider at 15 ips: −10 dB).
- **Where to adjust:** the step boxes update as soon as a map is saved, imported or exported.
- Smaller fixes: bias label no longer clipped; "time left" no longer sticks at ~0 s; the Follow-the-tape switch only
  shows where it applies; MOL values are kept in the performance record.

## 0.5.1 (2026-12-09)
- **Repro response:** a tone played again — e.g. after setting HF EQ on the 10 kHz tone, or after rewinding — is
  measured again instead of keeping the earlier reading, and a pot turned while a tone plays is followed. Before, the
  curve could keep an old point (a spike at 10 kHz).
- **Where to adjust:** a photo and markers saved in one step now show in every step right away.

## 0.5.0 (2026-12-09)
Thank you to **Ralph Zund** (audio engineer and studio owner, Switzerland) for testing on his Studer machines and
for the suggestions and feedback that shaped this release. Thanks also to **Roel Van Noord** for recommending the
Otari BX-56.

- **Calibration tape by MRL part number:** type an MRL 6-character number (e.g. 21J403) and the app fills in the tape
  width, speed, EQ, reference fluxivity, frequency-section level and fringing compensation, sets the machine to the
  tape's speed and EQ, and knows every tone on the tape in its order (MRL Publication 101). Any other tape: type its
  tone list, e.g. `1k/30, 10k/60, 16k/60, 50/60` (frequency / seconds).
- **The wizard follows the tape:** the repro steps show the tape section by section — what is playing, time left,
  what comes next and what is already measured. With *Follow the tape* on, the wizard moves to the step that uses the
  section now playing (reference tone → Repro level, azimuth tones → Repro azimuth, frequency section → Repro
  response).
- **HF EQ on tapes with a short 10 kHz tone:** on ¼" MRL multifrequency tapes 10 kHz plays for only 10 s, so the HF
  step also accepts the tape's 8 kHz and 16 kHz azimuth-section tones (20 s each) and says so.
- **Repro response measured section by section,** each tone at its own frequency, in the tape's order, with the tape
  speed taken from the reference tone. This fixes incomplete curves and jumps in the graph: voice announcements,
  the 1 kHz reference tone, a tape-speed error (which split one tone into two points) and mains hum under the low
  tones no longer get into the curve. Tones not yet measured are listed.
- **Machine adjustments:** every machine knows which adjustments it has. The Studer C37 has no playback bass EQ, so
  its repro LF is checked, not adjusted. Machine & tapes has switches for repro LF, record LF, record HF and record
  azimuth.
- **Where to adjust:** add a photo of a machine's alignment controls and click each control once; every step then
  highlights the control to turn (click the photo for a large view). A map can be exported and imported as one
  `.atcmap` file to share with others. No pictures ship with the app.
- **New machine:** Otari BX-56 (recommended by Roel Van Noord).
- Repro level warns when the frequency section's 1 kHz (at a different level) is playing instead of the reference
  tone.

## 0.4.2 (2026-12-08)
- **More machines:** Studer A62, B62 and C37; Telefunken M5 / M5A, M5B / M5C, M10 / M10A, M15 and Magnetophon T9;
  Philips EL3500 / EL3501 / EL3503, N4520 and N4522; ABE AG30 / AG31 and WG30 / WG31 (playback only). Speeds and
  EQ vary by version on these older machines: check the plate or the manual (notes in the set-up step).
- **Much smoother live screens**, measured on a full-screen 4K Retina window:
  - Live readouts no longer make the whole window lay itself out again on every update. In the azimuth steps the
    window used to stall ≈ 90 ms per update (≈ 10 updates/s); it now stalls ≈ 2 ms and runs the full 20 updates/s.
    Turning the azimuth screw shows on screen in ≈ 0.13 s. In Record response (pink noise) the stall went from
    ≈ 180 ms to ≈ 1 ms.
  - The XY scope draws noise ≈ 30× faster (79 → 2.7 ms per frame); the response plot 30 → 2.4 ms.
  - Response and phase plots keep their grid in a cached image and only draw the curves; curves are thinned to
    the screen's pixels, and parts far outside the view are skipped. On Retina screens curves are drawn without
    edge smoothing (invisible at that pixel density, ≈ 6× faster).
- **Record response (pink noise) reacts faster:** each update uses the latest noise period, so a turn of the Record
  HF / LF pot shows within about half a second (was over a second).
- Telefunken M15A is listed with the other Telefunken machines.

## 0.4.1 (2026-12-08)
- The source code is public under the GNU GPL v3.0.
- Linux: ready-made packages for x86_64 and aarch64 (`…-Linux-<arch>.tar.gz`) on every release, or build and run from
  source with `build_linux.sh` (JACK / PipeWire and ALSA drivers listed first on Linux).
- The updater explains how to update when the app runs from source.
- The machine list is sorted A–Z by brand and model (numbers in numeric order, Generic entries last), in the set-up
  step and in the reference library.
- Smaller, cleaner icon files (embedded image metadata removed).

## 0.4.0 (2026-12-07)
Trust your interface: calibrate it with a DMM, match its channels, and fit a pad when it can't take studio levels.
- **Calibrate with a DMM** (Level calibration → C2): a guided calibration with a 5½-digit true-RMS meter.
  - Every output is measured under its real load at a level chosen to read ≈ 0.9 V (top of the 1 V range, where the
    meter is most accurate), with a second reading at −10 dB as a linearity check.
  - The inputs are calibrated from those outputs by loopback.
  - A self-check measures flatness 20 Hz – 20 kHz, THD and the noise floor.
  - The result is a **certificate tied to the interface** (meter, serial, date, every channel). It is printed in
    every alignment report, comes back automatically when you reconnect that interface, and is flagged for a
    re-check after 180 days.
  - The interface's own out→in response is removed from record → repro response curves.
- **Any calibration tape**: MRL, STL, JRF, DIN (BASF / Agfa / EMTEC), Ampex, Studer or your own reference — a
  maker field instead of "MRL" everywhere. DIN tapes default to DIN fluxivity (G320).
- **Relative to the calibration tape** (Level calibration → A) for when there is no DMM: in Repro level, set the
  reference track by your console meter (or keep it if it is already right) and press *Use as reference*; every
  other reading follows from the calibration tape.
- **Channel match with a Y-cable** (Level calibration → B): pink noise from one output into every input; the app
  measures each input's level and delay against the reference input and corrects every reading (meters, XY, phase,
  azimuth, response, programs). An interface whose inputs differ by 0.4 dB or one sample no longer shows up as a
  level or azimuth error on the machine (one sample = 75° at 10 kHz).
- **Input pad** setting (−6 / −10 / −20 dB or custom) and a **headroom check**: the app tells you when your
  interface would clip at the levels the MOL test needs (≈ OL + 16 dB) and how much pad to fit. A live
  "input clipping" warning appears in the level steps.
- Loopback works both ways: calibrate an input from an output, or an output from an input (needed in relative
  mode so the app still sends exactly OL into the machine), optionally through the pad / adapter CAL input.
- The report lists the level reference, pad and channel match.
- Demo machine: "Interface channel mismatch" switch to try the channel match.
- Fixed: fractional-octave smoothing counted out-of-band bins as 0 dB, which bent response curves near their
  band edges; a silent input could stop the live analysis.

## 0.2.0 (2026-12-07)
- Check for updates and update automatically: the app checks GitHub Releases 6 s after it starts and then every
  12 h (can be switched off), shows what's new, downloads the new version, verifies its SHA-256 checksum, closes,
  installs it and opens again. Settings, machine, tapes and level calibration are kept; an open alignment session
  is saved to Documents/AnalogTapeCalibrator/Sessions first.
- Where to find it: "⟳ Check for updates" in the header (becomes "⬆ Update X.Y.Z" when a new version exists),
  the "Log · Updates" page, and on macOS Help → Check for Updates….
- macOS release files are now named …-macOS-Universal.dmg / .zip.
- Copies older than 0.2.0 have no updater: install 0.2.0 once by hand.

## 0.1.1 (2026-12-07)
- Faster live graphics: meters, XY and phase now update 20 times per second from a 0.17 s analysis window
  (was 10 per second from 0.34 s); low tones (< 150 Hz) still use the long window for frequency resolution.
- Record → repro live response (pink noise): 0.34 s noise period and 10 updates per second (was 1.4 s and 4 per
  second) with light smoothing between updates, so the curve follows the Record HF / LF pots almost immediately.
- Faster fractional-octave smoothing of response and phase curves.

## 0.1.0 (2026-12-07)
- First public beta: alignment wizard (Repro, Record, report), frequency response + phase (XY or phase response),
  speed & flutter, bias / overbias, record-then-play programs for 2-head machines, multitrack, Demo machine.

Clarity Productions — *Engineered for Clarity.*
