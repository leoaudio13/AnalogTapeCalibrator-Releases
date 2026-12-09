"""UI languages: L("tiếng Việt", "English").

Vietnamese and English are written in the code. Every other language is a catalog (atc/locales/<code>.py) keyed by
the English text: an f-string's English text is matched as a template ({0}, {1}… stand for its values), so live
values keep working. A string without a translation shows in English.

The language is chosen once at start-up (header → language). Module-level constants are translated at import time,
so set_lang() must run before the GUI modules are imported (main.py)."""
import hashlib
import os
import re
import string

LANG = "en"
# native names, in the order of the language menu
LANGUAGES = {"en": "English", "vi": "Tiếng Việt", "zh": "中文 (简体)", "ja": "日本語", "ko": "한국어", "de": "Deutsch",
             "fr": "Français", "it": "Italiano", "es": "Español", "pl": "Polski", "nl": "Nederlands"}

_EXACT: dict[str, str] = {}                      # English text → translation
_TPL: dict[str, list] = {}                       # first literal characters → [(regex, translated template)]
_TPL_ANY: list = []                              # templates that start with a value
_CACHE: dict[str, str] = {}


def template_id(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def _parts(tpl: str):
    """(literal, field) pairs of a template; fields are '0', '1', …"""
    return [(lit, fld) for lit, fld, _spec, _conv in string.Formatter().parse(tpl)]


def _load(code: str):
    _EXACT.clear()
    _TPL.clear()
    _TPL_ANY.clear()
    _CACHE.clear()
    if code in ("en", "vi"):
        return
    try:
        from . import locales
        from .locales.en import STRINGS
        cat = locales.CATALOGS.get(code, {})
    except Exception:  # noqa: BLE001
        return
    for k, tr in cat.items():
        en = STRINGS.get(k)
        if en is None or not tr:
            continue
        parts = _parts(en)
        if all(f is None for _l, f in parts):
            _EXACT[en.replace("{{", "{").replace("}}", "}")] = tr.replace("{{", "{").replace("}}", "}")
            continue
        rx = "".join(re.escape(lit) + ("(.*?)" if f is not None else "") for lit, f in parts)
        try:
            item = (re.compile("^" + rx + "$", re.S), tr)
        except re.error:
            continue
        head = parts[0][0][:4]
        (_TPL.setdefault(head, []) if len(head) == 4 else _TPL_ANY).append(item)


def set_lang(code: str) -> None:
    """English is the default (fresh install / unknown value)."""
    global LANG
    c = str(code or "en").lower().replace("_", "-")
    LANG = next((k for k in LANGUAGES if c == k or c.startswith(k + "-")), "en")
    _load(LANG)


def _tr(en: str) -> str:
    hit = _EXACT.get(en)
    if hit is not None:
        return hit
    hit = _CACHE.get(en)
    if hit is not None:
        return hit
    out = en
    for rx, tr in _TPL.get(en[:4], []) + _TPL_ANY:
        m = rx.match(en)
        if m:
            try:
                out = tr.format(*m.groups())
            except (IndexError, KeyError, ValueError):
                out = en
            break
    if len(_CACHE) > 20000:
        _CACHE.clear()
    _CACHE[en] = out
    return out


_SEEN = set() if os.environ.get("ATC_I18N_RECORD") else None     # dev: every English text shown (coverage check)
if _SEEN is not None:
    import atexit
    atexit.register(lambda: open(os.environ["ATC_I18N_RECORD"], "a", encoding="utf-8").write(
        "".join(repr(t) + "\n" for t in _SEEN)))


def L(vi: str, en: str) -> str:
    if _SEEN is not None:
        _SEEN.add(en)
    if LANG == "en":
        return en
    if LANG == "vi":
        return vi
    return _tr(en)
