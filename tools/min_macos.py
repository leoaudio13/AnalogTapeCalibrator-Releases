"""Print the newest minimum macOS version required by any Mach-O binary inside an .app (e.g. 13.0).

    python tools/min_macos.py "dist/AnalogTapeCalibrator.app" [arch]
Used by the build scripts to set LSMinimumSystemVersion, so older macOS shows a clear message instead of crashing.
"""
import os
import struct
import sys

CPU = {"x86_64": 0x01000007, "arm64": 0x0100000C}


def _thin(b: bytes):
    if len(b) < 32 or struct.unpack("<I", b[:4])[0] not in (0xFEEDFACF, 0xFEEDFACE):
        return None
    ncmds = struct.unpack("<I", b[16:20])[0]
    off = 32 if struct.unpack("<I", b[:4])[0] == 0xFEEDFACF else 28
    for _ in range(ncmds):
        cmd, sz = struct.unpack("<II", b[off:off + 8])
        if cmd == 0x32:                                   # LC_BUILD_VERSION
            v = struct.unpack("<I", b[off + 12:off + 16])[0]
            return (v >> 16, (v >> 8) & 255)
        if cmd == 0x24:                                   # LC_VERSION_MIN_MACOSX
            v = struct.unpack("<I", b[off + 8:off + 12])[0]
            return (v >> 16, (v >> 8) & 255)
        off += sz
    return None


def minos(path: str, arch: str):
    with open(path, "rb") as f:
        head = f.read(8)
        if len(head) < 8:
            return None
        if struct.unpack(">I", head[:4])[0] == 0xCAFEBABE:       # universal binary
            n = struct.unpack(">I", head[4:8])[0]
            if n > 20:
                return None
            for i in range(n):
                f.seek(8 + i * 20)
                cpu, _sub, off, size, _al = struct.unpack(">5I", f.read(20))
                if cpu == CPU.get(arch, cpu):
                    f.seek(off)
                    return _thin(f.read(min(size, 1 << 16)))
            return None
        f.seek(0)
        return _thin(f.read(1 << 16))


def main():
    app = sys.argv[1]
    arch = sys.argv[2] if len(sys.argv) > 2 else "x86_64"
    best = (10, 13)
    for root, _dirs, files in os.walk(app):
        for fn in files:
            p = os.path.join(root, fn)
            if os.path.islink(p):
                continue
            rel = p.replace(os.sep, "/")
            # PySide6/shiboken binding modules carry the SDK build host's version (not enforced by dyld);
            # Qt's own frameworks declare the real requirement
            if ("/shiboken6/" in rel or "/PySide6/" in rel) and "/Qt/lib/" not in rel:
                continue
            try:
                v = minos(p, arch)
            except Exception:
                v = None
            if v and v > best:
                best = v
    print(f"{best[0]}.{best[1]}")


if __name__ == "__main__":
    main()
