#!/bin/bash
# =====================================================================
#  AnalogTapeCalibrator — ONE macOS app for Apple Silicon AND Intel Macs (Universal 2: arm64 + x86_64)
#  Run:     double-click "Build AnalogTapeCalibrator (Mac).command"   (or: bash build_mac_universal.sh)
#  Result:  /Applications/AnalogTapeCalibrator.app  +  AnalogTapeCalibrator-<version>-macOS-Universal.dmg / .zip next to this script
#
#  How: two identical private Pythons (arm64 + x86_64, python-build-standalone, no admin needed) are fused into
#  one universal Python with lipo; every compiled library gets its Intel slice the same way; PyInstaller then
#  builds a universal2 app. The finished app is self-tested natively (arm64) and under Rosetta (x86_64).
#  Clarity Productions — Engineered for Clarity.
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")"
APP="AnalogTapeCalibrator"
FILE="AnalogTapeCalibrator"
BUNDLE_ID="com.clarityproductions.analogtapecalibrator"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' atc/__init__.py)"
[ -n "$VERSION" ] || VERSION="0.0.0"
PYMINOR="3.12"
REPO="https://github.com/astral-sh/python-build-standalone"

bold() { printf "\n\033[1m%s\033[0m\n" "$1"; }
fail() { printf "\n\033[31m[ERROR]\033[0m %s\n\n" "$1"; exit 1; }

[ "$(uname -s)" = "Darwin" ] || fail "This script must run on macOS."
bold "AnalogTapeCalibrator $VERSION — macOS Universal build (Apple Silicon + Intel)"

# --- 0. tools: lipo (Xcode Command Line Tools) + Rosetta 2 for the Intel self-test
bold "[0/9] Checking lipo and Rosetta 2…"
lipo -info /bin/ls >/dev/null 2>&1 || fail "lipo not found — install the Xcode Command Line Tools:  xcode-select --install"
ROSETTA=1
if [ "$(uname -m)" = "arm64" ] && ! arch -x86_64 /usr/bin/true 2>/dev/null; then
  if [ -n "${CI:-}" ]; then
    ROSETTA=0                         # GitHub Actions: the workflow installs Rosetta beforehand (with sudo)
  else
    echo "    Rosetta 2 is not installed — installing (macOS may ask for your password)…"
    softwareupdate --install-rosetta --agree-to-license >/dev/null 2>&1 || ROSETTA=0
  fi
fi
[ "$ROSETTA" = 1 ] && echo "    OK (lipo + Rosetta 2)" || echo "    ⚠ no Rosetta 2: the Intel half will be built but not test-run"

# --- 1. two private Pythons from the same release (arm64 + x86_64)
bold "[1/9] Python $PYMINOR for arm64 and x86_64 (cached in .python-*)…"
have_py() { [ -x "$1/python/bin/python3" ] && [ -f "$1/.release" ]; }
if ! have_py .python-arm64 || ! have_py .python-x86_64 || [ "$(cat .python-arm64/.release)" != "$(cat .python-x86_64/.release)" ]; then
  TAG="$(curl -sSIL -o /dev/null -w '%{url_effective}' "$REPO/releases/latest" | sed 's#.*/tag/##' || true)"
  [ -n "$TAG" ] || fail "Cannot reach GitHub to download Python (no internet?)."
  SUMS="$(curl -sSL "$REPO/releases/download/$TAG/SHA256SUMS" || true)"
  A_ARM="$(echo "$SUMS" | grep -oE "cpython-${PYMINOR//./\\.}\.[0-9]+\+[0-9]+-aarch64-apple-darwin-install_only\.tar\.gz" | head -1 || true)"
  A_X86="$(echo "$SUMS" | grep -oE "cpython-${PYMINOR//./\\.}\.[0-9]+\+[0-9]+-x86_64-apple-darwin-install_only\.tar\.gz" | head -1 || true)"
  [ -n "$A_ARM" ] && [ -n "$A_X86" ] || fail "Could not find Python $PYMINOR downloads in release $TAG."
  for pair in "arm64:$A_ARM" "x86_64:$A_X86"; do
    a="${pair%%:*}"; asset="${pair#*:}"
    echo "    $asset"
    rm -rf ".python-$a" && mkdir -p ".python-$a"
    curl -fL --progress-bar "$REPO/releases/download/$TAG/$asset" -o ".python-$a/py.tgz" || fail "Python download failed."
    tar -xzf ".python-$a/py.tgz" -C ".python-$a" && rm -f ".python-$a/py.tgz"
    echo "$TAG" > ".python-$a/.release"
  done
fi
PYA=".python-arm64/python/bin/python3"
echo "    $("$PYA" --version) · release $(cat .python-arm64/.release)"

# --- 2. fuse them into one universal Python
bold "[2/9] Fusing a universal Python (lipo)…"
if [ ! -x .python-universal/python/bin/python3 ] || [ "$(cat .python-universal/.release 2>/dev/null)" != "$(cat .python-arm64/.release)" ]; then
  rm -rf .python-universal .venv-universal
  mkdir -p .python-universal
  "$PYA" tools/universal.py merge .python-arm64/python .python-x86_64/python .python-universal/python \
    || fail "Could not fuse the two Pythons."
  cp .python-arm64/.release .python-universal/.release
fi
PYU="$(pwd)/.python-universal/python/bin/python3"
arch -arm64 "$PYU" -c 'import platform,ssl,ctypes; assert platform.machine()=="arm64"' || fail "Universal Python does not run as arm64."
if [ "$ROSETTA" = 1 ]; then
  arch -x86_64 "$PYU" -c 'import platform,ssl,ctypes; assert platform.machine()=="x86_64"' || fail "Universal Python does not run as x86_64."
fi
echo "    $(lipo -archs "$(dirname "$PYU")/../lib/libpython${PYMINOR}.dylib" 2>/dev/null || echo '?') · runs as arm64 and x86_64"

# --- 3. virtual environment + libraries
bold "[3/9] Virtual environment + libraries (first time takes a few minutes)…"
[ -x .venv-universal/bin/python ] || "$PYU" -m venv .venv-universal
VPY="$(pwd)/.venv-universal/bin/python"
arch -arm64 "$VPY" -m pip install -q --upgrade pip
# NumPy: the OpenBLAS build (macOS 11+) rather than the macOS-14-only Accelerate build, so older Intel Macs run it;
# the version is the newest one that ships BOTH an Intel and an Apple Silicon OpenBLAS wheel
NPV="$(arch -arm64 "$VPY" - <<'PY'
import os, subprocess, sys, tempfile
pv = "%d%d" % sys.version_info[:2]
def dl(plats, spec):
    d = tempfile.mkdtemp()
    cmd = [sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "--implementation", "cp",
           "--python-version", pv, "-d", d, spec]
    for p in plats:
        cmd += ["--platform", p]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    return os.path.join(d, [f for f in os.listdir(d) if f.endswith(".whl")][0])
x = dl(["macosx_13_0_x86_64"], "numpy>=1.26")                  # pip also accepts older macOS tags (10.13…13.0)
ver = os.path.basename(x).split("-")[1]
print(dl(["macosx_13_0_arm64"], "numpy==" + ver))
PY
)" || fail "Could not download NumPy."
echo "    $(basename "$NPV")"
arch -arm64 "$VPY" -m pip install -q --no-deps --force-reinstall "$NPV" || fail "NumPy install failed."
# Qt 6.8 LTS runs on macOS 12 Monterey+ (newer Qt needs macOS 14.4), so older Intel Macs (2015–2017) are supported too
if arch -arm64 "$VPY" -m pip install -q --only-binary=:all: "PySide6-Essentials>=6.8.2,<6.9"; then
  echo "    Qt 6.8 LTS (macOS 12+)"
else
  echo "    ⚠ Qt 6.8 LTS not available — using the newest Qt (needs a newer macOS)"
fi
arch -arm64 "$VPY" -m pip install -q --only-binary=numpy,PySide6-Essentials,shiboken6 -r requirements.txt pyinstaller \
  || fail "Library install failed (see messages above)."
arch -arm64 "$VPY" -c "import PySide6, numpy; print('    PySide6', PySide6.__version__, '· numpy', numpy.__version__)"
echo "    adding the Intel half to compiled libraries…"
arch -arm64 "$VPY" tools/universal.py site "$VPY" .wheels-x86_64 || fail "Could not make the libraries universal."

# --- 4. self-tests as arm64 and as x86_64 (the build stops if anything fails)
bold "[4/9] Self-test (Apple Silicon)…"
arch -arm64 "$VPY" tests/test_core.py >/tmp/atc_selftest.log 2>&1 \
  && echo "    core tests passed ($(tail -1 /tmp/atc_selftest.log))" \
  || { tail -25 /tmp/atc_selftest.log; fail "Self-test failed (arm64) — build stopped."; }
QT_QPA_PLATFORM=offscreen arch -arm64 "$VPY" tests/test_gui_smoke.py >/tmp/atc_guitest.log 2>&1 \
  && echo "    GUI test passed (English + Vietnamese)" \
  || { tail -40 /tmp/atc_guitest.log; fail "GUI test failed — build stopped (log: /tmp/atc_guitest.log)."; }
if [ "$ROSETTA" = 1 ]; then
  bold "[5/9] Self-test (Intel, under Rosetta)…"
  arch -x86_64 "$VPY" tests/test_core.py >/tmp/atc_selftest_x86.log 2>&1 \
    && echo "    core tests passed on x86_64 ($(tail -1 /tmp/atc_selftest_x86.log))" \
    || { tail -25 /tmp/atc_selftest_x86.log; fail "Self-test failed (x86_64) — build stopped."; }
else
  bold "[5/9] Intel self-test skipped (no Rosetta 2)."
fi

# --- 6. build the universal .app
bold "[6/9] Building $APP.app $VERSION — Universal 2 (2–4 minutes)…"
rm -rf build dist "$APP.spec"
arch -arm64 "$VPY" -m PyInstaller --noconfirm --clean --windowed --name "$APP" \
    --icon assets/icon.icns --osx-bundle-identifier "$BUNDLE_ID" --target-arch universal2 \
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
pb NSMicrophoneUsageDescription string "AnalogTapeCalibrator records the tape machine outputs through your audio interface to measure level, phase, response and flutter."
/usr/libexec/PlistBuddy -c "Add :NSRequiresAquaSystemAppearance bool false" "$PL" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :LSApplicationCategoryType string public.app-category.music" "$PL" 2>/dev/null || true
MIN_A="$("$VPY" tools/min_macos.py "$APPDIR" arm64 2>/dev/null || echo 11.0)"
MIN_X="$("$VPY" tools/min_macos.py "$APPDIR" x86_64 2>/dev/null || echo 10.13)"
MINOS="$(printf '%s\n%s\n' "$MIN_A" "$MIN_X" | sort -V | tail -1)"
pb LSMinimumSystemVersion string "$MINOS"
codesign --force --deep --sign - "$APPDIR" >/dev/null 2>&1 || echo "    (codesign warning — app should still run)"

# --- 7. verify: every binary has both halves, and both halves start
bold "[7/9] Verifying the universal app…"
"$VPY" tools/universal.py check "$APPDIR" || fail "Some binaries inside the app are not universal (listed above)."
echo "    executable: $(lipo -archs "$APPDIR/Contents/MacOS/$APP")"
OUT_A="$(arch -arm64 "$APPDIR/Contents/MacOS/$APP" --selftest 2>/tmp/atc_app_arm64.log | tail -1)" \
  || { tail -20 /tmp/atc_app_arm64.log; fail "The app does not start on Apple Silicon."; }
echo "    $OUT_A"
if [ "$ROSETTA" = 1 ]; then
  OUT_X="$(arch -x86_64 "$APPDIR/Contents/MacOS/$APP" --selftest 2>/tmp/atc_app_x86.log | tail -1)" \
    || { tail -20 /tmp/atc_app_x86.log; fail "The app does not start on Intel (x86_64)."; }
  echo "    $OUT_X"
fi

# --- CI (GitHub Actions): package the release files and stop — nothing is installed on the build machine
if [ -n "${CI:-}" ]; then
  bold "[CI] Packaging release files…"
  mkdir -p release
  # zip = what the in-app updater installs; dmg = manual install
  ditto -c -k --sequesterRsrc --keepParent "$APPDIR" "release/$FILE-$VERSION-macOS-Universal.zip"
  STAGE="$(mktemp -d)"; ditto "$APPDIR" "$STAGE/$APP.app"; ln -s /Applications "$STAGE/Applications"
  hdiutil create -quiet -volname "$APP $VERSION" -srcfolder "$STAGE" -ov -format UDZO \
    "release/$FILE-$VERSION-macOS-Universal.dmg"
  rm -rf "$STAGE"
  ls -la release
  exit 0
fi

# --- 8. install + DMG
bold "[8/9] Installing…"
# a running copy would keep the old version alive (and `open` would just bring it to the front)
if pgrep -f "$APP.app/Contents/MacOS/$APP" >/dev/null 2>&1; then
  osascript -e "tell application \"$APP\" to quit" >/dev/null 2>&1 || true
  sleep 2
  pkill -f "$APP.app/Contents/MacOS/$APP" >/dev/null 2>&1 || true
  sleep 1
fi
DEST="/Applications"
[ -w "$DEST" ] || { DEST="$HOME/Applications"; mkdir -p "$DEST"; }
rm -rf "$DEST/$APP.app"
ditto "$APPDIR" "$DEST/$APP.app"
xattr -dr com.apple.quarantine "$DEST/$APP.app" 2>/dev/null || true
echo "    → $DEST/$APP.app"
STAGE="$(mktemp -d)"
ditto "$APPDIR" "$STAGE/$APP.app"
ln -s /Applications "$STAGE/Applications"
DMG="$FILE-$VERSION-macOS-Universal.dmg"
rm -f "$DMG"
hdiutil create -quiet -volname "$APP $VERSION" -srcfolder "$STAGE" -ov -format UDZO "$DMG" \
  && echo "    → $(pwd)/$DMG  ($(du -h "$DMG" | cut -f1))"
rm -rf "$STAGE"
# zip = what the in-app updater downloads and installs (release asset next to the dmg)
ZIP="$FILE-$VERSION-macOS-Universal.zip"
rm -f "$ZIP"
ditto -c -k --sequesterRsrc --keepParent "$APPDIR" "$ZIP" && echo "    → $(pwd)/$ZIP  ($(du -h "$ZIP" | cut -f1))"

# --- 9. done
bold "[9/9] Done!  Engineered for Clarity."
rm -rf build dist "$APP.spec"
echo "    One app for Apple Silicon and Intel Macs · macOS $MINOS or newer."
echo "    First start: macOS asks for microphone (audio input) access — click Allow."
open "$DEST/$APP.app"
