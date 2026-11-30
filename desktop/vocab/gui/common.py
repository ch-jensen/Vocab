"""Shared helpers for the desktop UI: fonts, labels, formatting."""

from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtGui import QFont

from ..store import day_start

# Fonts with full support for Hebrew vowels and cantillation, best first.
# A font is only used if it is installed; Times New Roman is the last resort.
HEBREW_FONTS = ["SBL Hebrew", "Ezra SIL", "Taamey Frank CLM", "Noto Serif Hebrew",
                "Times New Roman"]
# Fonts with polytonic Greek (accents and breathings), best first.
GREEK_FONTS = ["SBL Greek", "Gentium Plus", "Gentium Book Plus", "Cardo", "Noto Serif",
               "Times New Roman"]

# Readable names for Greek grammar values in N1904.
GREEK_LABELS = {"middlepassive": "middle/passive", "p1": "1st person", "p2": "2nd person",
                "p3": "3rd person"}

POS_LABELS = {
    "subs": "noun", "verb": "verb", "adjv": "adjective", "advb": "adverb",
    "prep": "preposition", "conj": "conjunction", "nmpr": "proper noun",
    "art": "article", "prps": "personal pronoun", "prde": "demonstrative pronoun",
    "prin": "interrogative pronoun", "inrg": "interrogative particle",
    "nega": "negative", "intj": "interjection",
    "pron": "pronoun", "num": "numeral",          # Greek (N1904)
}

TENSE_LABELS = {
    "perf": "qatal (perfect)", "impf": "yiqtol (imperfect)", "wayq": "wayyiqtol",
    "impv": "imperative", "infc": "infinitive construct", "infa": "infinitive absolute",
    "ptca": "active participle", "ptcp": "passive participle",
}

STEM_LABELS = {
    "qal": "qal", "nif": "nifal", "piel": "piel", "pual": "pual", "hit": "hitpael",
    "hif": "hifil", "hof": "hofal", "hsht": "hishtafal", "pasq": "passive qal",
    "poel": "poel", "poal": "poal", "htpo": "hitpoel", "hotp": "hotpaal", "nit": "nitpael",
    "tif": "tifil", "peal": "peal", "peil": "peil", "pael": "pael", "haf": "hafel",
    "afel": "afel", "shaf": "shafel", "htpe": "hitpeel", "htpa": "hitpaal",
    "etpa": "etpaal", "etpe": "etpeel",
}

ACCENT = "#b7791f"      # highlight colour for the word being asked
GOOD = "#2f855a"
BAD = "#c53030"
MUTED = "#718096"


def text_font(language: str, point_size: int) -> QFont:
    """The font for words in a language: Hebrew/Aramaic or Greek."""
    font = QFont()
    font.setFamilies(GREEK_FONTS if language == "Greek" else HEBREW_FONTS)
    font.setPointSize(point_size)
    return font


def hebrew_font(point_size: int) -> QFont:
    font = QFont()
    font.setFamilies(HEBREW_FONTS)
    font.setPointSize(point_size)
    return font


def interval_text(due: datetime, now: datetime | None = None, tz=None) -> str:
    """How long until `due`: minutes or hours within today's study day, otherwise
    study days. A learned word is due from 04:00 on its day, so tomorrow is "1 day",
    not the hours until 04:00."""
    now = now or datetime.now(timezone.utc)
    days = (day_start(due, tz) - day_start(now, tz)).days
    if days < 1:
        seconds = max((due - now).total_seconds(), 0)
        if seconds < 3600:
            return f"{max(round(seconds / 60), 1)} min"
        return f"{round(seconds / 3600)} h"
    if days < 31:
        return "1 day" if days == 1 else f"{days} days"
    if days < 365:
        return _amount(days / 30.4, "month")
    return _amount(days / 365, "year")


def _amount(value: float, unit: str) -> str:
    """'1 month', '1.5 months', '3 months' (one decimal, none when it is .0)."""
    text = f"{value:.1f}".removesuffix(".0")
    return f"{text} {unit}" if text == "1" else f"{text} {unit}s"


def stem_label(stem: str) -> str:
    return STEM_LABELS.get(stem, stem)
