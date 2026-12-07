"""Tiny bilingual helper: L("tiếng Việt", "English").

The language is chosen once at start-up (header → language). Module-level constants are
translated at import time, so set_lang() must run before the GUI modules are imported (main.py)."""
LANG = "en"
LANGUAGES = {"en": "English", "vi": "Tiếng Việt"}


def set_lang(code: str) -> None:
    """English is the default (fresh install / unknown value); "vi" selects Vietnamese."""
    global LANG
    LANG = "vi" if str(code).lower().startswith("vi") else "en"


def L(vi: str, en: str) -> str:
    return en if LANG == "en" else vi
