#!/usr/bin/env bash
# AnalogTapeCalibrator — Linux build (Clarity Productions — Engineered for Clarity.)
#
#   bash build_linux.sh            run the tests, then build dist/AnalogTapeCalibrator/ and a .tar.gz
#   bash build_linux.sh --run      just set up the virtual environment and start the app from source
#
# Needs Python 3.10–3.13 with venv, PortAudio and the Qt xcb helpers:
#   Debian / Ubuntu:  sudo apt install python3-venv libportaudio2 libxcb-cursor0 libxkbcommon-x11-0 libegl1
#   Fedora:           sudo dnf install python3 portaudio xcb-util-cursor libxkbcommon-x11
#   Arch:             sudo pacman -S python portaudio xcb-util-cursor libxkbcommon-x11
# Audio: PortAudio offers ALSA and JACK. With PipeWire, JACK (pipewire-jack) or ALSA (pipewire-alsa) both work.
set -euo pipefail
cd "$(dirname "$0")"

APP="AnalogTapeCalibrator"
PY="${PYTHON:-python3}"
VENV=".venv-linux"
bold(){ printf '\n\033[1m%s\033[0m\n' "$*"; }
fail(){ printf '\n\033[31mBUILD FAILED: %s\033[0m\n' "$*"; exit 1; }

VERSION="$("$PY" -c "import re;print(re.search(r'VERSION = \"(.+?)\"', open('atc/__init__.py').read()).group(1))")"
ARCH="$(uname -m)"
bold "[1/5] $APP $VERSION · Linux $ARCH · $("$PY" --version)"

# --- virtual environment + libraries
if [ ! -x "$VENV/bin/python" ]; then
  "$PY" -m venv "$VENV" || fail "python3 -m venv failed (Debian/Ubuntu: sudo apt install python3-venv)."
fi
VPY="$VENV/bin/python"
bold "[2/5] Installing libraries (first time takes a few minutes)…"
"$VPY" -m pip install -q --upgrade pip
"$VPY" -m pip install -q -r requirements.txt pyinstaller || fail "pip install failed."
"$VPY" -c "import sounddevice" 2>/dev/null || fail "PortAudio not found — install libportaudio2 (or portaudio)."

if [ "${1:-}" = "--run" ]; then
  exec "$VPY" main.py
fi

# --- tests (the GUI test uses the built-in demo tape machine: no audio hardware needed)
bold "[3/5] Self-test…"
"$VPY" tests/test_core.py >/tmp/atc_selftest.log 2>&1 \
  && echo "    core tests passed ($(tail -1 /tmp/atc_selftest.log))" \
  || { tail -25 /tmp/atc_selftest.log; fail "Core tests failed (log: /tmp/atc_selftest.log)."; }
QT_QPA_PLATFORM=offscreen "$VPY" tests/test_gui_smoke.py >/tmp/atc_guitest.log 2>&1 \
  && echo "    GUI test passed (English + Vietnamese)" \
  || { tail -40 /tmp/atc_guitest.log; fail "GUI test failed (log: /tmp/atc_guitest.log)."; }

# --- build
bold "[4/5] Building $APP $VERSION (1–3 minutes)…"
rm -rf build dist "$APP.spec"
"$VPY" -m PyInstaller --noconfirm --clean --windowed --name "$APP" \
    --add-data "assets:assets" --collect-data certifi \
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml \
    --exclude-module PySide6.QtPdf --exclude-module tkinter --log-level WARN \
    main.py || fail "PyInstaller build failed."
QT_QPA_PLATFORM=offscreen "dist/$APP/$APP" --selftest || fail "The built app does not start."

# desktop entry + icon, so the folder can be "installed" with install.sh
cp assets/icon_256.png "dist/$APP/$APP.png"
cat > "dist/$APP/$APP.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=$APP
Comment=Analog tape machine alignment — Clarity Productions
Exec=$APP
Icon=$APP
Categories=AudioVideo;Audio;
Terminal=false
EOF
cat > "dist/$APP/install.sh" <<'EOF'
#!/usr/bin/env bash
# Install for the current user: ~/.local/opt/AnalogTapeCalibrator + menu entry + ~/.local/bin link
set -e
here="$(cd "$(dirname "$0")" && pwd)"
dest="$HOME/.local/opt/AnalogTapeCalibrator"
mkdir -p "$HOME/.local/opt" "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/256x256/apps"
rm -rf "$dest"; cp -a "$here" "$dest"
ln -sf "$dest/AnalogTapeCalibrator" "$HOME/.local/bin/AnalogTapeCalibrator"
cp "$dest/AnalogTapeCalibrator.png" "$HOME/.local/share/icons/hicolor/256x256/apps/"
sed "s|^Exec=.*|Exec=$dest/AnalogTapeCalibrator|" "$dest/AnalogTapeCalibrator.desktop" \
  > "$HOME/.local/share/applications/AnalogTapeCalibrator.desktop"
echo "Installed to $dest — find AnalogTapeCalibrator in your applications menu."
EOF
chmod +x "dist/$APP/install.sh"

bold "[5/5] Packing…"
OUT="$APP-$VERSION-Linux-$ARCH.tar.gz"
tar -C dist -czf "$OUT" "$APP"
echo "    → $(pwd)/$OUT  ($(du -h "$OUT" | cut -f1))"
echo "    Unpack it anywhere and run ./$APP/$APP, or ./$APP/install.sh for a menu entry."
bold "Done!  Engineered for Clarity."
