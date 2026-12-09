"""Check translation catalogs: every English string present, same {n} placeholders, same HTML tags, '&&' kept."""
import os
import re
import string
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from atc import locales  # noqa: E402
from atc.locales.en import STRINGS  # noqa: E402


def fields(t):
    return sorted(f for _l, f, _s, _c in string.Formatter().parse(t) if f is not None)


def tags(t):
    return sorted(re.findall(r"</?[a-z]+", t))


bad = 0
for code, cat in sorted(locales.CATALOGS.items()):
    miss = [k for k in STRINGS if k not in cat]
    probs = []
    for k, tr in cat.items():
        en = STRINGS.get(k)
        if en is None:
            probs.append(f"unknown id {k}")
            continue
        try:
            if fields(tr) != fields(en):
                probs.append(f"{k}: placeholders {fields(en)} vs {fields(tr)}")
        except ValueError as e:
            probs.append(f"{k}: bad braces ({e})")
        if tags(tr) != tags(en):
            probs.append(f"{k}: tags differ")
        if "&&" in en and re.search(r"(?<!&)&(?![&a-z#])", tr.replace("&&", "")):
            probs.append(f"{k}: single '&' in a Qt label (write '&&')")
    bad += len(probs) + len(miss)
    print(f"{code}: {len(cat)}/{len(STRINGS)} · missing {len(miss)} · problems {len(probs)}")
    for p in probs[:10]:
        print("   ", p)
    for k in miss[:10]:
        print("    missing", k, repr(STRINGS[k][:60]))
sys.exit(1 if bad else 0)
