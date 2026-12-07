"""Print the CHANGELOG.md section for one version (used by the release workflow and shown in the app's
update window).   python tools/release_notes.py 0.3.0 > notes.md
Clarity Productions — Engineered for Clarity."""
import re
import sys
from pathlib import Path

ver = sys.argv[1].lstrip("vV")
text = Path(__file__).resolve().parents[1].joinpath("CHANGELOG.md").read_text(encoding="utf-8")
m = re.search(rf"^##\s*\[?v?{re.escape(ver)}\]?.*?$(.*?)(?=^##\s|\Z)", text, flags=re.M | re.S)
body = m.group(1).strip() if m else f"AnalogTapeCalibrator {ver}"
print(body + "\n\n---\n*Clarity Productions — Engineered for Clarity.*")
