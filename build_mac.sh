#!/bin/bash
# =====================================================================
#  AnalogTapeCalibrator — build "AnalogTapeCalibrator.app" for macOS (Apple Silicon, arm64)
#  Run:     double-click "Build AnalogTapeCalibrator (Mac).command"   (or: bash build_mac.sh)
#  Result:  /Applications/AnalogTapeCalibrator.app  +  AnalogTapeCalibrator-<version>.dmg next to this script
#  Clarity Productions — Engineered for Clarity.
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")"
APP="AnalogTapeCalibrator"
FILE="AnalogTapeCalibrator"
BUNDLE_ID="com.clarityproductions.analogtapecalibrator"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' atc/__init__.py)"   # single source: atc/__init__.py
[ -n "$VERSION" ] || VERSION="0.0.0"

bold() { printf "\n\033[1m%s\033[0m\n" "$1"; }
fail() { printf "\n\033[31m[ERROR]\033[0m %s\n\n" "$1"; exit 1; }

[ "$(uname -s)" = "Darwin" ] || fail "This script must run on macOS."
[ "$(uname -m)" = "arm64" ] || echo "⚠  This Mac is $(uname -m); building for Apple Silicon (arm64) anyway."
bold "AnalogTapeCalibrator $VERSION — macOS build"

# --- 1. Python 3.13 / 3.12 (arm64)
bold "[1/7] Looking for Python 3.13 / 3.12…"
PY=""
for v in 3.13 3.12; do
  for c in "python$v" "/opt/homebrew/bin/python$v" "/Library/Frameworks/Python.framework/Versions/$v/bin/python3"; do
    if command -v "$c" >/dev/null 2>&1; then
      if [ "$("$c" -c 'import platform;print(platform.machine())' 2>/dev/null)" = "arm64" ]; then PY="$c"; break 2; fi
    fi
  done
done
[ -n "$PY" ] || fail "Python 3.13 (Apple Silicon) not found.
   Install it from https://www.python.org/downloads/macos/  (macOS 64-bit universal2 installer)
   or with Homebrew:  brew install python@3.13
   then run this script again."
echo "    $PY ($("$PY" --version))"

# --- 2. virtual environment
bold "[2/7] Virtual environment…"
if [ -d .venv-mac ] && ! .venv-mac/bin/python -c 'import sys; sys.exit(0 if sys.version_info[:2] in [(3,12),(3,13)] else 1)' 2>/dev/null; then
  rm -rf .venv-mac
fi
[ -d .venv-mac ] || "$PY" -m venv .venv-mac
VPY=".venv-mac/bin/python"

# --- 3. libraries (prebuilt wheels only — no compiler needed)
bold "[3/7] Installing libraries (first time takes a few minutes)…"
"$VPY" -m pip install -q --upgrade pip
"$VPY" -m pip install -q --only-binary=numpy,PySide6-Essentials,shiboken6 -r requirements.txt pyinstaller \
  || fail "Library install failed (see messages above)."

# --- 4. self-tests (the build stops if anything fails)
bold "[4/7] Self-test…"
"$VPY" tests/test_core.py >/tmp/atc_selftest.log 2>&1 \
  && echo "    core tests passed ($(tail -1 /tmp/atc_selftest.log))" \
  || { tail -25 /tmp/atc_selftest.log; fail "Self-test failed — build stopped (log: /tmp/atc_selftest.log)."; }
QT_QPA_PLATFORM=offscreen "$VPY" tests/test_gui_smoke.py >/tmp/atc_guitest.log 2>&1 \
  && echo "    GUI test passed (English + Vietnamese)" \
  || { tail -40 /tmp/atc_guitest.log; fail "GUI test failed — build stopped (log: /tmp/atc_guitest.log)."; }

# --- 5. build the .app
bold "[5/7] Building $APP.app $VERSION (1–3 minutes)…"
rm -rf build dist "$APP.spec"
"$VPY" -m PyInstaller --noconfirm --clean --windowed --name "$APP" \
    --icon assets/icon.icns --osx-bundle-identifier "$BUNDLE_ID" --target-arch arm64 \
    --add-data "assets:assets" \
    --collect-binaries _sounddevice_data --collect-data _sounddevice_data \
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml \
    --exclude-module PySide6.QtPdf --exclude-module tkinter --log-level WARN \
    main.py || fail "PyInstaller build failed."
APPDIR="dist/$APP.app"
PL="$APPDIR/Contents/Info.plist"
pb(){ /usr/libexec/PlistBuddy -c "Set :$1 $3" "$PL" 2>/dev/null || /usr/libexec/PlistBuddy -c "Add :$1 $2 $3" "$PL"; }
pb CFBundleShortVersionString string "$VERSION"
pb CFBundleVersion string "$VERSION"
pb NSHumanReadableCopyright string "© 2026 Leo Ngo · Clarity Productions. Engineered for Clarity."
# required: without it macOS records silence from the measurement mic
pb NSMicrophoneUsageDescription string "AnalogTapeCalibrator records the tape machine outputs through your audio interface to measure level, phase, response and flutter."
/usr/libexec/PlistBuddy -c "Add :NSRequiresAquaSystemAppearance bool false" "$PL" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :LSApplicationCategoryType string public.app-category.music" "$PL" 2>/dev/null || true
codesign --force --deep --sign - "$APPDIR" >/dev/null 2>&1 || echo "    (codesign warning — app should still run)"

# --- 6. install + DMG
bold "[6/7] Installing…"
DEST="/Applications"
[ -w "$DEST" ] || { DEST="$HOME/Applications"; mkdir -p "$DEST"; }
rm -rf "$DEST/$APP.app"
ditto "$APPDIR" "$DEST/$APP.app"
xattr -dr com.apple.quarantine "$DEST/$APP.app" 2>/dev/null || true
echo "    → $DEST/$APP.app"
STAGE="$(mktemp -d)"
ditto "$APPDIR" "$STAGE/$APP.app"
ln -s /Applications "$STAGE/Applications"
DMG="$FILE-$VERSION.dmg"
rm -f "$DMG"
hdiutil create -quiet -volname "$APP $VERSION" -srcfolder "$STAGE" -ov -format UDZO "$DMG" && echo "    → $(pwd)/$DMG"
rm -rf "$STAGE"

# --- 7. done
bold "[7/7] Done!  Engineered for Clarity."
rm -rf build dist "$APP.spec"
echo "    First start: macOS asks for microphone (audio input) access — click Allow."
open "$DEST/$APP.app"
