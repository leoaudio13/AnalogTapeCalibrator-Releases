# AnalogTapeCalibrator

Step-by-step alignment of analog tape machines with a reproducer calibration tape (MRL, STL, JRF, DIN …; NAB,
IEC1/CCIR, AES) and any audio interface. Open reel ¼" / ½" 2-track, multitrack 1" / 2", playback-only and 2-head
machines. macOS, Windows and Linux.

By Clarity Productions — *Engineered for Clarity.*

![Repro azimuth with XY display](screenshots/03-repro-azimuth-xy.png)

## Download

**Latest version:** [Releases](../../releases/latest)

| File | For |
|---|---|
| `AnalogTapeCalibrator-X.Y.Z-macOS-Universal.dmg` | macOS 12 or newer — one app for Apple Silicon and Intel Macs |
| `AnalogTapeCalibrator-X.Y.Z-Windows-Setup.exe` | Windows 10 / 11 — installer with uninstaller, no admin rights needed |
| `AnalogTapeCalibrator-X.Y.Z-Linux-x86_64.tar.gz` | Linux on PCs (Ubuntu 22.04+, Debian 12+, Fedora, Arch …) |
| `AnalogTapeCalibrator-X.Y.Z-Linux-aarch64.tar.gz` | Linux on ARM (Raspberry Pi 4 / 5 with a 64-bit OS …) |

The Windows installer is not code-signed yet: if SmartScreen appears, click **More info → Run anyway**.
On a Mac, the first start may need right-click → **Open**. Mac and Windows copies update themselves
(⟳ Check for updates in the header).

**Linux:** install PortAudio and the Qt helpers once
(`sudo apt install libportaudio2 libxcb-cursor0 libxkbcommon-x11-0 libegl1` — Fedora: `portaudio xcb-util-cursor`),
then unpack the `.tar.gz` and run `./AnalogTapeCalibrator/AnalogTapeCalibrator`, or `./AnalogTapeCalibrator/install.sh`
for a menu entry. The app tells you when a new version is out; download it from the release page.

## What it does

- A wizard from machine set-up to report: repro level, azimuth (XY or phase response), HF EQ, repro response,
  speed & flutter (IEC 60386 weighting), bias (peak + overbias), record level / azimuth / HF EQ, record response
  with live pink noise, MOL (3 % THD3), S/N and crosstalk. 2-head machines use record-then-play programs.
- Trustworthy readings with any interface:
  - calibrate the interface with a 5½-digit true-RMS DMM, and keep a certificate per interface;
  - channel-match the inputs with a Y-cable (level and timing);
  - set a pad and get a headroom check for studio levels;
  - or work relative to the calibration tape when no meter is at hand.
- Calibration tapes by part number: type an MRL number (e.g. 21J403) and the app knows the tape's parameters and
  every tone on it in order; any other tape: type its tone list. The repro steps follow the tape section by section
  and measure each tone at its own frequency.
- A machine library (Studer, Telefunken, Ampex, Otari, MCI, Revox, Philips, Technics, Tascam, Nagra …) that knows
  which adjustments each machine has, and blank tape stocks with overbias defaults.
- "Where to adjust" maps: your photo of a machine's alignment controls with a marker per control; each step
  highlights the one to turn. Maps are shared as `.atcmap` files.
- A built-in demo tape machine with virtual adjustment pots, so you can try every step without a machine.
- Display settings: dark / light themes, high contrast, your own text and background colours, text size up to
  200 %; full-screen meters (24 tracks in three columns) to read from the machine.
- At 88.2 / 96 kHz, record responses are measured and shown up to 35 kHz.
- 11 languages: English, Tiếng Việt, 中文 (简体), 日本語, 한국어, Deutsch, Français, Italiano, Español, Polski, Nederlands. Corrections to the translations are welcome.

A passive line adapter (0 / −10 / −20 dB pad, 600 Ω load, CAL Y-split) can be built for about US$40–70:
see [docs/line-adapter.md](docs/line-adapter.md).

## Build from source

The app is Python 3.10–3.13 + Qt for Python (PySide6) + NumPy + PortAudio (python-sounddevice).

### Linux

```bash
# Debian / Ubuntu (Fedora / Arch: see the top of build_linux.sh)
sudo apt install python3-venv libportaudio2 libxcb-cursor0 libxkbcommon-x11-0 libegl1
git clone https://github.com/leoaudio13/AnalogTapeCalibrator-Releases.git AnalogTapeCalibrator
cd AnalogTapeCalibrator

bash build_linux.sh --run     # set up a virtual environment and start the app from source
bash build_linux.sh           # run the tests and build AnalogTapeCalibrator-X.Y.Z-Linux-<arch>.tar.gz
```

The `.tar.gz` holds a self-contained folder: run `./AnalogTapeCalibrator/AnalogTapeCalibrator`, or
`./AnalogTapeCalibrator/install.sh` for a menu entry. Audio goes through PortAudio's **JACK** or **ALSA** host APIs.
With PipeWire, both work through `pipewire-jack` or `pipewire-alsa`. Pick the driver and the interface on the
**Audio** page.

The Linux version is new — reports from Linux users are very welcome.

### macOS

`bash build_mac_universal.sh` makes one app for Apple Silicon and Intel: the zip and dmg are created next to
the script, and the app is installed to /Applications. `bash build_mac.sh` makes an Apple-Silicon-only build.

### Windows

Run `build_windows.bat`. It needs Python 3.12/3.13 and Inno Setup for the installer. It makes
`AnalogTapeCalibrator-X.Y.Z-Windows-Setup.exe`.

### Tests

```bash
python tests/test_core.py                                  # measurement core, demo machine, updater (no Qt)
QT_QPA_PLATFORM=offscreen python tests/test_gui_smoke.py   # whole GUI with the demo machine, EN + VI
```

## Layout

| Path | What |
|---|---|
| `atc/analysis.py` | tone / phase / THD analysis, flutter demodulation, periodic-noise transfer function, channel match |
| `atc/standards.py`, `tapes.py`, `machines.py` | fluxivity and EQ standards, calibration tapes, blank tapes, machine library |
| `atc/tapeprog.py` | calibration-tape programs, MRL part numbers, the tape follower |
| `atc/adjmap.py` | "where to adjust" maps (photo + markers, `.atcmap` files) |
| `atc/wizard.py`, `session.py` | wizard steps, targets, pass / fail, `.atcal` sessions, HTML report |
| `atc/ifacecal.py` | DMM interface calibration and certificate |
| `atc/tapesim.py` | the demo tape machine |
| `atc/audio.py` | PortAudio engine, tone and noise generators |
| `atc/gui/` | Qt interface |
| `atc/updater.py` | self-update from GitHub Releases (macOS / Windows) |

## Feedback

Bug reports, questions and pull requests are welcome here, or via https://www.facebook.com/ClarityProductionsVietnam

## License

Copyright © 2026 Leo Ngo — Clarity Productions.

AnalogTapeCalibrator is free software under the **GNU General Public License v3.0** (see [LICENSE](LICENSE)). You may
use, study, change and share it. If you distribute a changed version, it must stay under the GPL with its source
available. It comes with no warranty. Qt for Python (PySide6) is used under the LGPL v3.

Clarity Productions — *Engineered for Clarity.*
