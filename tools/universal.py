"""Universal 2 (arm64 + x86_64) helpers for the macOS build — no third-party packages needed.

  python tools/universal.py merge ARM_DIR X86_DIR OUT_DIR   merge two thin trees (e.g. two standalone Pythons)
  python tools/universal.py check PATH                      list Mach-O files that are not arm64+x86_64 (exit 1 if any)
  python tools/universal.py site VENV_PY WHEEL_DIR          give every arm64-only binary in a venv its x86_64 slice,
                                                            downloading the matching x86_64 wheels into WHEEL_DIR
Clarity Productions — Engineered for Clarity.
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

CPU = {0x0100000C: "arm64", 0x01000007: "x86_64"}
X86_PLATFORMS = ["macosx_10_9_x86_64", "macosx_10_13_x86_64", "macosx_10_15_x86_64", "macosx_11_0_x86_64",
                 "macosx_12_0_x86_64", "macosx_13_0_x86_64"]


def archs(path: str):
    """None if not Mach-O, else the set of architectures."""
    try:
        with open(path, "rb") as f:
            h = f.read(8)
            if len(h) < 8:
                return None
            le = struct.unpack("<I", h[:4])[0]
            if le in (0xFEEDFACF, 0xFEEDFACE):
                return {CPU.get(struct.unpack("<I", h[4:8])[0], "other")}
            be = struct.unpack(">I", h[:4])[0]
            if be in (0xCAFEBABE, 0xCAFEBABF):
                n = struct.unpack(">I", h[4:8])[0]
                if n > 20:                      # Java class files share the magic
                    return None
                out = set()
                step = 20 if be == 0xCAFEBABE else 32
                for i in range(n):
                    f.seek(8 + i * step)
                    out.add(CPU.get(struct.unpack(">I", f.read(4))[0], "other"))
                return out
    except OSError:
        return None
    return None


def lipo(a: str, b: str, out: str):
    tmp = out + ".lipo-tmp"
    subprocess.run(["lipo", "-create", a, b, "-output", tmp], check=True)
    shutil.copymode(a, tmp)
    os.replace(tmp, out)
    subprocess.run(["codesign", "--force", "--sign", "-", out], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def merge(arm: str, x86: str, out: str) -> int:
    n = 0
    if os.path.exists(out):
        shutil.rmtree(out)
    for root, dirs, files in os.walk(arm):
        rel = os.path.relpath(root, arm)
        dst_dir = os.path.join(out, rel)
        os.makedirs(dst_dir, exist_ok=True)
        for d in list(dirs):
            s = os.path.join(root, d)
            if os.path.islink(s):
                os.symlink(os.readlink(s), os.path.join(dst_dir, d))
                dirs.remove(d)
        for fn in files:
            a = os.path.join(root, fn)
            x = os.path.join(x86, rel, fn)
            dst = os.path.join(dst_dir, fn)
            if os.path.islink(a):
                os.symlink(os.readlink(a), dst)
                continue
            aa, xa = archs(a), (archs(x) if os.path.isfile(x) and not os.path.islink(x) else None)
            if aa == {"arm64"} and xa == {"x86_64"}:
                shutil.copy2(a, dst)
                lipo(a, x, dst)
                n += 1
            else:
                shutil.copy2(a, dst)
    # files that only exist in the x86_64 tree
    for root, _dirs, files in os.walk(x86):
        rel = os.path.relpath(root, x86)
        for fn in files:
            dst = os.path.join(out, rel, fn)
            if not os.path.lexists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(os.path.join(root, fn), dst, follow_symlinks=False)
    return n


def thin_files(path: str):
    bad = []
    for root, _dirs, files in os.walk(path):
        for fn in files:
            p = os.path.join(root, fn)
            if os.path.islink(p):
                continue
            a = archs(p)
            if a is not None and not {"arm64", "x86_64"} <= a:
                bad.append((p, sorted(a)))
    return bad


def owner_dists(venv_py: str, files):
    """Map binary files to (distribution, version) using each distribution's RECORD."""
    code = r'''
import json, os, sys
from importlib import metadata
want = set(os.path.realpath(p) for p in json.load(sys.stdin))
out = {}
for d in metadata.distributions():
    for f in (d.files or []):
        p = os.path.realpath(str(d.locate_file(f)))
        if p in want:
            out[p] = [d.metadata["Name"], d.version]
print(json.dumps(out))
'''
    import json
    r = subprocess.run([venv_py, "-c", code], input=json.dumps([p for p, _ in files]), capture_output=True,
                       text=True, check=True)
    return json.loads(r.stdout)


def site(venv_py: str, wheel_dir: str) -> int:
    sp = subprocess.run([venv_py, "-c", "import sysconfig;print(sysconfig.get_paths()['platlib'])"],
                        capture_output=True, text=True, check=True).stdout.strip()
    pyver = subprocess.run([venv_py, "-c", "import sys;print(f'{sys.version_info[0]}{sys.version_info[1]}')"],
                           capture_output=True, text=True, check=True).stdout.strip()
    thin = thin_files(sp)
    if not thin:
        print("    all binaries already universal")
        return 0
    owners = owner_dists(venv_py, thin)
    dists = {}
    for p, a in thin:
        o = owners.get(os.path.realpath(p))
        if o is None:
            raise SystemExit(f"cannot tell which package owns {p}")
        dists[(o[0], o[1])] = True
    os.makedirs(wheel_dir, exist_ok=True)
    merged = 0
    for (name, ver) in dists:
        print(f"    {name} {ver}: adding the Intel (x86_64) slice")
        cmd = [venv_py, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "--implementation", "cp",
               "--python-version", pyver, "-d", wheel_dir, f"{name}=={ver}"]
        for plat in X86_PLATFORMS:
            cmd += ["--platform", plat]
        subprocess.run(cmd, check=True)
        norm = name.lower().replace("-", "_")
        whl = [w for w in os.listdir(wheel_dir) if w.lower().startswith(f"{norm}-{ver}-")
               and ("x86_64" in w or "universal2" in w) and w.endswith(".whl")]
        if not whl:
            raise SystemExit(f"no x86_64 wheel for {name} {ver}")
        with tempfile.TemporaryDirectory() as td:
            zipfile.ZipFile(os.path.join(wheel_dir, whl[0])).extractall(td)
            for root, _dirs, files in os.walk(td):
                for fn in files:
                    x = os.path.join(root, fn)
                    xa = archs(x)
                    if not xa or "x86_64" not in xa:
                        continue
                    rel = os.path.relpath(x, td)
                    a = os.path.join(sp, rel)
                    if os.path.isfile(a) and archs(a) == {"arm64"}:
                        if xa == {"x86_64"}:
                            lipo(a, x, a)
                        else:                                   # the wheel already has both halves
                            shutil.copy2(x, a)
                        merged += 1
                    elif not os.path.exists(a):
                        os.makedirs(os.path.dirname(a), exist_ok=True)
                        shutil.copy2(x, a)
    left = thin_files(sp)
    if left:
        for p, a in left[:20]:
            print("    still thin:", p, a)
        raise SystemExit("some binaries are still single-architecture")
    print(f"    {merged} binaries are now universal")
    return merged


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "merge":
        print(f"    merged {merge(sys.argv[2], sys.argv[3], sys.argv[4])} binaries")
    elif cmd == "check":
        bad = thin_files(sys.argv[2])
        for p, a in bad[:30]:
            print("    NOT universal:", os.path.relpath(p, sys.argv[2]), a)
        print(f"    {len(bad)} single-architecture binaries")
        sys.exit(1 if bad else 0)
    elif cmd == "site":
        site(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
        sys.exit(2)
