"""'Where to adjust' maps: a photo of a machine's alignment controls with one marker per adjustment.

No pictures ship with the app. The user (or another engineer) takes a photo of the machine's alignment panel / channel
cards, clicks once on each control, and the wizard then highlights the control each step asks for. A map is stored
per machine model in Documents/AnalogTapeCalibrator/Machine maps/<machine key>/ (map.json + the photo) and can be
exported / imported as one .atcmap file (a zip), so maps can be shared — or served from an online library later.
No Qt here."""
from __future__ import annotations

import json
import shutil
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .i18n import L

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
MAX_IMAGE_BYTES = 25 * 1024 * 1024
FORMAT = 1

# which adjustments each wizard step asks for (keys of machines.ADJUSTMENTS, plus "speed")
STEP_ADJ = {
    "rep_level": ["rep_level"], "rep_az": ["rep_az"], "rep_hf": ["rep_hf"], "rep_resp": ["rep_hf", "rep_lf"],
    "flutter": ["speed"], "bias": ["bias"], "rec_level": ["rec_level"], "rec_az": ["rec_az"], "rec_hf": ["rec_hf"],
    "rec_resp": ["rec_hf", "rec_lf"],
}
EXTRA_ADJ = [("speed", ("Capstan speed", "Tốc độ capstan"))]


@dataclass
class Marker:
    key: str                         # adjustment key, e.g. "rep_hf"
    x: float                         # 0…1 across the photo
    y: float                         # 0…1 down the photo
    track: int = -1                  # -1 = this control for every track (or the only one)
    label: str = ""                  # as printed on the machine, e.g. "R12 HF" (optional)


@dataclass
class AdjMap:
    machine_key: str
    machine_name: str = ""
    image: str = ""                  # file name inside the map folder
    markers: list[Marker] = field(default_factory=list)
    author: str = ""
    note: str = ""
    format: int = FORMAT

    def for_keys(self, keys: list[str], track: int | None = None) -> list[Marker]:
        out = [m for m in self.markers if m.key in keys]
        if track is not None:
            per = [m for m in out if m.track == track]
            out = per + [m for m in out if m.track == -1] if per else out
        return out

    def set_marker(self, key: str, x: float, y: float, track: int = -1, label: str = ""):
        self.markers = [m for m in self.markers if not (m.key == key and m.track == track)]
        self.markers.append(Marker(key, min(1.0, max(0.0, x)), min(1.0, max(0.0, y)), track, label))

    def remove(self, key: str, track: int = -1):
        self.markers = [m for m in self.markers if not (m.key == key and m.track == track)]

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "AdjMap":
        m = AdjMap(str(d.get("machine_key", "")))
        for k in ("machine_name", "image", "author", "note"):
            setattr(m, k, str(d.get(k, "") or ""))
        m.format = int(d.get("format", FORMAT) or FORMAT)
        for x in d.get("markers", []) or []:
            try:
                m.markers.append(Marker(str(x["key"]), float(x["x"]), float(x["y"]), int(x.get("track", -1)),
                                        str(x.get("label", "") or "")))
            except (KeyError, TypeError, ValueError):
                continue
        return m


def _safe(key: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in key)[:80] or "machine"


class Store:
    """Maps on disk: <root>/<machine key>/map.json + photo."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def folder(self, machine_key: str) -> Path:
        return self.root / _safe(machine_key)

    def load(self, machine_key: str) -> AdjMap | None:
        f = self.folder(machine_key) / "map.json"
        try:
            m = AdjMap.from_dict(json.loads(f.read_text("utf-8")))
        except (OSError, ValueError):
            return None
        if not m.image or not (self.folder(machine_key) / m.image).is_file():
            return None
        m.machine_key = machine_key
        return m

    def image_path(self, m: AdjMap) -> Path:
        return self.folder(m.machine_key) / m.image

    def save(self, m: AdjMap, image_src: str | Path | None = None):
        d = self.folder(m.machine_key)
        d.mkdir(parents=True, exist_ok=True)
        if image_src is not None:
            src = Path(image_src)
            ext = src.suffix.lower()
            if ext not in IMAGE_EXT:
                raise ValueError(L("Ảnh phải là PNG / JPEG / WebP / BMP", "The photo must be PNG / JPEG / WebP / BMP"))
            if src.stat().st_size > MAX_IMAGE_BYTES:
                raise ValueError(L("Ảnh quá lớn (tối đa 25 MB)", "The photo is too large (25 MB max)"))
            name = "photo" + ext
            if src.resolve() != (d / name).resolve():
                for old in d.glob("photo.*"):
                    old.unlink(missing_ok=True)
                shutil.copyfile(src, d / name)
            m.image = name
        (d / "map.json").write_text(json.dumps(m.to_dict(), indent=1, ensure_ascii=False), "utf-8")

    def export(self, m: AdjMap, dest: str | Path):
        """One shareable file: map.json + the photo."""
        img = self.image_path(m)
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("map.json", json.dumps(m.to_dict(), indent=1, ensure_ascii=False))
            z.write(img, m.image)

    def import_file(self, src: str | Path, machine_key: str | None = None) -> AdjMap:
        """Reads an .atcmap; stores it for its own machine (or `machine_key`). Only map.json and one photo are read."""
        with zipfile.ZipFile(src) as z:
            names = z.namelist()
            if "map.json" not in names:
                raise ValueError(L("Không phải file map của AnalogTapeCalibrator", "Not an AnalogTapeCalibrator map file"))
            m = AdjMap.from_dict(json.loads(z.read("map.json").decode("utf-8")))
            img = Path(m.image).name
            if Path(img).suffix.lower() not in IMAGE_EXT or img not in names:
                raise ValueError(L("File map thiếu ảnh", "The map file has no photo"))
            if z.getinfo(img).file_size > MAX_IMAGE_BYTES:
                raise ValueError(L("Ảnh quá lớn (tối đa 25 MB)", "The photo is too large (25 MB max)"))
            if machine_key:
                m.machine_key = machine_key
            if not m.machine_key:
                raise ValueError(L("File map không ghi máy nào", "The map file names no machine"))
            d = self.folder(m.machine_key)
            d.mkdir(parents=True, exist_ok=True)
            for old in d.glob("photo.*"):
                old.unlink(missing_ok=True)
            name = "photo" + Path(img).suffix.lower()
            (d / name).write_bytes(z.read(img))
            m.image = name
        self.save(m)
        return m

    def delete(self, machine_key: str):
        d = self.folder(machine_key)
        if d.is_dir():
            shutil.rmtree(d, ignore_errors=True)
