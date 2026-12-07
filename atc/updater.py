"""Self-update from GitHub Releases.

Releases are published (by GitHub Actions, see .github/workflows/release.yml) to a PUBLIC repo that holds
only the installers, so the app needs no password or token to update:

    https://github.com/leoaudio13/AnalogTapeCalibrator-Releases/releases

Each release (tag vX.Y.Z) carries:
    AnalogTapeCalibrator-X.Y.Z-macOS-Universal.zip    the .app (Apple Silicon + Intel), zipped with ditto — the updater uses it
    AnalogTapeCalibrator-X.Y.Z-macOS-Universal.dmg    for a manual install
    AnalogTapeCalibrator-X.Y.Z-Windows-Setup.exe      Inno Setup installer — the updater runs it silently
    SHA256SUMS.txt                               checksums of the files above

Flow: check() -> Release | None ; download(release) -> verified file ; install(file) starts a helper that
waits for this app to quit, swaps in the new version and starts it again.
Clarity Productions — Engineered for Clarity.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import APP_NAME, VERSION

# Public repo with the installers (owner/name). Change here if the repo moves.
RELEASES_REPO = os.environ.get("ATC_RELEASES_REPO", "leoaudio13/AnalogTapeCalibrator-Releases")
API_BASE = os.environ.get("ATC_UPDATE_API", "https://api.github.com")
ALLOWED_HOSTS = ("github.com", "api.github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com", "githubusercontent.com")
UA = f"{APP_NAME.replace(' ', '')}/{VERSION} (+updater)"
TMP_PREFIX = "AnalogTapeCalibrator-update-"


class UpdateError(Exception):
    pass


def parse_version(s: str) -> tuple:
    """'v1.10.2' -> (1, 10, 2); pre-release suffixes sort before the release ('0.3.0-beta1' < '0.3.0')."""
    s = (s or "").strip().lstrip("vV")
    m = re.match(r"^(\d+(?:\.\d+)*)(?:[-+.]?([A-Za-z].*))?$", s)
    if not m:
        return (0,)
    nums = tuple(int(x) for x in m.group(1).split("."))
    nums = nums + (0,) * (3 - len(nums)) if len(nums) < 3 else nums
    pre = m.group(2)
    return nums + ((0, pre) if pre else (1, ""))


def is_newer(remote: str, local: str = VERSION) -> bool:
    return parse_version(remote) > parse_version(local)


def platform_key() -> str:
    if sys.platform == "darwin":
        return "macOS-Universal"      # one app for Apple Silicon and Intel
    if sys.platform == "win32":
        return "Windows-Setup"
    return "linux"


@dataclass
class Asset:
    name: str
    url: str
    size: int = 0


@dataclass
class Release:
    version: str
    tag: str
    notes: str
    page: str
    published: str
    assets: list[Asset] = field(default_factory=list)
    prerelease: bool = False

    def asset_for(self, key: Optional[str] = None) -> Optional[Asset]:
        key = key or platform_key()
        ext = ".exe" if key.startswith("Windows") else ".zip"
        for a in self.assets:
            if key in a.name and a.name.endswith(ext):
                return a
        return None

    def manual_asset(self, key: Optional[str] = None) -> Optional[Asset]:
        """The file a person installs by hand (Mac: the .dmg; Windows: the Setup)."""
        key = key or platform_key()
        if key.startswith("macOS"):
            dmg = next((a for a in self.assets if key in a.name and a.name.endswith(".dmg")), None)
            if dmg is not None:
                return dmg
        return self.asset_for(key)

    def asset_named(self, name: str) -> Optional[Asset]:
        return next((a for a in self.assets if a.name == name), None)


def release_from_json(d: dict) -> Release:
    tag = str(d.get("tag_name") or "")
    return Release(version=tag.lstrip("vV"), tag=tag, notes=str(d.get("body") or ""),
                   page=str(d.get("html_url") or ""), published=str(d.get("published_at") or "")[:10],
                   prerelease=bool(d.get("prerelease")),
                   assets=[Asset(str(a.get("name")), str(a.get("browser_download_url")), int(a.get("size") or 0))
                           for a in d.get("assets", []) if a.get("browser_download_url")])


def _ssl_context():
    """HTTPS trust store. A packaged app cannot rely on the build machine's OpenSSL paths, so use certifi's
    CA bundle (bundled into the app), plus the system store where Python can load it (Windows)."""
    import ssl
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
    except Exception:  # noqa: BLE001 — fall back to the system store only
        pass
    return ctx


def _opener():
    # honour the system proxy, but never send credentials anywhere
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=_ssl_context()))


def _get(url: str, timeout: float = 10.0, accept: str = "application/vnd.github+json", tries: int = 3) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    for attempt in range(tries):
        try:
            with _opener().open(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise UpdateError("no release published yet") from e
            if e.code == 403:
                raise UpdateError("GitHub rate limit reached — try again later") from e
            if e.code < 500 or attempt == tries - 1:
                raise UpdateError(f"HTTP {e.code}") from e
        except (urllib.error.URLError, OSError) as e:
            # flaky connections: retry a couple of times before giving up
            if attempt == tries - 1:
                raise UpdateError(f"no connection ({getattr(e, 'reason', e)})") from e
        time.sleep(0.7 * (attempt + 1))
    raise UpdateError("no connection")


def latest_release(repo: str = "", include_prerelease: bool = False) -> Release:
    repo = repo or RELEASES_REPO
    if include_prerelease:
        d = json.loads(_get(f"{API_BASE}/repos/{repo}/releases?per_page=10"))
        rels = [release_from_json(x) for x in d if not x.get("draft")]
        if not rels:
            raise UpdateError("no release published yet")
        return max(rels, key=lambda r: parse_version(r.version))
    return release_from_json(json.loads(_get(f"{API_BASE}/repos/{repo}/releases/latest")))


def check(repo: str = "", include_prerelease: bool = False) -> Optional[Release]:
    """The newer release for this computer, or None when up to date."""
    rel = latest_release(repo, include_prerelease)
    if is_newer(rel.version) and rel.asset_for() is not None:
        return rel
    return None


def _check_host(url: str):
    from urllib.parse import urlparse
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if API_BASE.startswith("http://127.0.0.1") or API_BASE.startswith("http://localhost"):
        return                      # tests
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS):
        raise UpdateError(f"refusing to download from {host}")


def parse_sums(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line.strip())
        if m:
            out[m.group(2)] = m.group(1).lower()
    return out


def download(rel: Release, dest_dir: Optional[Path] = None,
             progress: Optional[Callable[[int, int], None]] = None,
             cancel: Optional[Callable[[], bool]] = None) -> Path:
    """Download this computer's file and verify its SHA-256 against SHA256SUMS.txt."""
    asset = rel.asset_for()
    if asset is None:
        raise UpdateError("this release has no file for this computer")
    sums_asset = rel.asset_named("SHA256SUMS.txt")
    if sums_asset is None:
        raise UpdateError("release has no SHA256SUMS.txt — not installing an unverified file")
    _check_host(asset.url)
    _check_host(sums_asset.url)
    sums = parse_sums(_get(sums_asset.url, accept="application/octet-stream").decode("utf-8", "replace"))
    want = sums.get(asset.name)
    if not want:
        raise UpdateError(f"{asset.name} is missing from SHA256SUMS.txt")
    dest_dir = Path(dest_dir or tempfile.mkdtemp(prefix=TMP_PREFIX))
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / asset.name
    part = out.with_suffix(out.suffix + ".part")
    req = urllib.request.Request(asset.url, headers={"User-Agent": UA, "Accept": "application/octet-stream"})
    h = hashlib.sha256()
    try:
        with _opener().open(req, timeout=30) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or asset.size or 0)
            done = 0
            while True:
                if cancel and cancel():
                    raise UpdateError("cancelled")
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except (urllib.error.URLError, OSError) as e:
        part.unlink(missing_ok=True)
        raise UpdateError(f"download failed ({getattr(e, 'reason', e)})") from e
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    if h.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise UpdateError("checksum mismatch — the download is damaged, nothing was installed")
    part.replace(out)
    return out


# ------------------------------------------------------------------ install
def running_bundle() -> Optional[Path]:
    """The .app this process runs from (macOS, frozen build) or None."""
    if not getattr(sys, "frozen", False):
        return None
    return next((p for p in Path(sys.executable).resolve().parents if p.suffix == ".app"), None)


def can_self_install() -> tuple[bool, str]:
    if not getattr(sys, "frozen", False):
        return False, "running from source — update with git pull (or download the new source)"
    if sys.platform == "darwin":
        b = running_bundle()
        if b is None:
            return False, "app bundle not found"
        if str(b).startswith("/Volumes/"):
            return False, "running from the disk image — copy it to Applications first"
        if "AppTranslocation" in str(b):
            return False, "macOS is running the app from a temporary location — move it to Applications first"
        if not os.access(b.parent, os.W_OK):
            return False, f"no permission to write to {b.parent}"
        return True, ""
    if sys.platform == "win32":
        return True, ""
    return False, "this platform updates by hand — download the new version from the release page"


def mac_helper_script(zip_path: Path, old_app: Path, pid: int, log: Path) -> str:
    """Shell script: wait for the app to quit, unpack the new .app next to the old one, swap, relaunch.
    The old app is kept as a backup until the new copy is complete, and restored if anything fails."""
    q = shlex.quote
    work = zip_path.parent / "unpacked"
    return f"""#!/bin/bash
# AnalogTapeCalibrator updater helper — Clarity Productions, Engineered for Clarity.
exec >>{q(str(log))} 2>&1
echo "=== $(date) update from {q(zip_path.name)} ==="
for i in $(seq 1 120); do kill -0 {pid} 2>/dev/null || break; sleep 0.5; done
rm -rf {q(str(work))}; mkdir -p {q(str(work))}
/usr/bin/ditto -x -k {q(str(zip_path))} {q(str(work))} || {{ echo "unzip failed"; open {q(str(old_app))}; exit 1; }}
NEW="$(/usr/bin/find {q(str(work))} -maxdepth 1 -name '*.app' -print -quit)"
[ -n "$NEW" ] || {{ echo "no .app in zip"; open {q(str(old_app))}; exit 1; }}
DEST={q(str(old_app.parent))}/"$(basename "$NEW")"
BACKUP={q(str(old_app))}.old-$$
mv {q(str(old_app))} "$BACKUP" || {{ echo "cannot move old app"; open {q(str(old_app))}; exit 1; }}
if [ -e "$DEST" ] && [ "$DEST" != "$BACKUP" ]; then rm -rf "$DEST"; fi
if /usr/bin/ditto "$NEW" "$DEST"; then
  /usr/bin/xattr -dr com.apple.quarantine "$DEST" 2>/dev/null
  rm -rf "$BACKUP" {q(str(work))} {q(str(zip_path))}
  echo "installed $DEST"
  open "$DEST"
else
  echo "copy failed — restoring the old version"
  rm -rf "$DEST"; mv "$BACKUP" {q(str(old_app))}; open {q(str(old_app))}
fi
"""


def install(path: Path) -> None:
    """Start the platform installer/helper. The caller must quit the app right after."""
    ok, why = can_self_install()
    if not ok:
        raise UpdateError(why)
    if sys.platform == "darwin":
        bundle = running_bundle()
        log = Path.home() / "Library" / "Logs" / f"{APP_NAME} updater.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        script = path.parent / "update.sh"
        script.write_text(mac_helper_script(path, bundle, os.getpid(), log), encoding="utf-8")
        script.chmod(0o755)
        subprocess.Popen(["/bin/bash", str(script)], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif sys.platform == "win32":
        # Inno Setup, silent: closes this app if it is still open, installs, then starts the new version
        flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                          "/SP-", f"/LOG={path.with_suffix('.log')}"], creationflags=flags, close_fds=True)
    else:
        raise UpdateError("unsupported platform")


def cleanup_old_downloads(max_age_days: float = 3.0) -> None:
    tmp = Path(tempfile.gettempdir())
    now = time.time()
    for p in tmp.glob(TMP_PREFIX + "*"):
        try:
            if now - p.stat().st_mtime > max_age_days * 86400:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass
