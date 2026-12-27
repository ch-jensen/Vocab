"""Buttons with the special letters of a transliteration (ḇ, ʾ, ə, ā), below the
answer box of a writing card, and the keys that type them: a plain letter and
then a sign key (a and - give ā), so that any keyboard will do."""

from __future__ import annotations

import html
import unicodedata

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QLineEdit, QPushButton, QWidget

from .common import text_font
from .theme import C

# SBL academic transliteration: what isn't on an ordinary keyboard, with names.
HEBREW_KEYS = [
    ("ʾ", "aleph"), ("ʿ", "ayin"), ("ḥ", "het"), ("ṭ", "tet"), ("ṣ", "tsade"), ("š", "shin"),
    ("ś", "sin"), ("ḇ", "bet without dagesh"), ("ḡ", "gimel without dagesh"),
    ("ḏ", "dalet without dagesh"), ("ḵ", "kaf without dagesh"), ("p̄", "pe without dagesh"),
    ("ṯ", "tav without dagesh"),
    None,                                       # (next row)
    ("ā", "qamets"), ("ē", "tsere"), ("ō", "holem"), ("ə", "vocal shewa"), ("ă", "hatef patah"),
    ("ĕ", "hatef segol"), ("ŏ", "hatef qamets"), ("î", "hireq yod"),
    ("ê", "tsere yod, segol yod, final tsere he"), ("ô", "holem vav, final holem he"), ("û", "shureq"),
    ("â", "qamets he"),
]
GREEK_KEYS = [
    ("ē", "eta"), ("ō", "omega"), ("ï", "iota with diaeresis"), ("ÿ", "upsilon with diaeresis"),
    ("ą", "alpha with iota subscript"), ("ę̄", "eta with iota subscript"),
    ("ǭ", "omega with iota subscript"), ("’", "apostrophe (elision)"),
]
# (what is before the cursor, the key) -> what they become together. No sign key is
# needed for itself in a transliteration, except a - after the word (maqaf: kol-).
HEBREW_TYPED = {
    ("", "'"): "ʾ", ("", "c"): "ʿ",                 # (ʿ looks like a c, which SBL doesn't use)
    ("h", "."): "ḥ", ("t", "."): "ṭ", ("s", "."): "ṣ", ("s", "+"): "š", ("s", ","): "ś",
    ("b", "-"): "ḇ", ("g", "-"): "ḡ", ("d", "-"): "ḏ", ("k", "-"): "ḵ", ("p", "-"): "p̄",
    ("t", "-"): "ṯ", ("a", "-"): "ā", ("e", "-"): "ē", ("o", "-"): "ō",
    ("i", "-"): "ī", ("u", "-"): "ū",               # (accepted for i and u; no buttons)
    ("a", ","): "ă", ("e", ","): "ĕ", ("o", ","): "ŏ", ("u", ","): "ə",
    ("i", "+"): "î", ("e", "+"): "ê", ("o", "+"): "ô", ("u", "+"): "û", ("a", "+"): "â",
}
GREEK_TYPED = {
    ("", "'"): "’", ("e", "-"): "ē", ("o", "-"): "ō", ("i", ":"): "ï", ("y", ":"): "ÿ",
    ("a", ","): "ą", ("ē", ","): "ę̄", ("ō", ","): "ǭ",
}
SAME_KEY = {"=": "+", "’": "'"}                 # = is + without Shift on an American keyboard


def typed(language: str, before: str, key: str) -> tuple[str, str] | None:
    """What a key does after the text `before`: (the letter it replaces, the new
    one), or None for an ordinary key."""
    table = GREEK_TYPED if language == "Greek" else HEBREW_TYPED
    key = SAME_KEY.get(key, key)
    last = before[-1:]
    if last and (last.lower(), key) in table:
        new = table[last.lower(), key]
        return last, new if last == last.lower() else unicodedata.normalize("NFC", new.upper())
    return ("", table["", key]) if ("", key) in table else None


def keys_for(language: str, sign: str) -> str:
    """The keys that type a sign: 'a -'; 'o - ,' (Greek ǭ)."""
    table = GREEK_TYPED if language == "Greek" else HEBREW_TYPED
    before, key = next(k for k, v in table.items() if v == sign)
    if before and before in table.values():
        before = keys_for(language, before)
    return f"{before} {key}".strip()


ROW_NAMES = {"Hebrew": ["consonants", "vowels"], "Greek": [""]}
SIZE = 46                                       # a button; its letter is large, for the dots and lines
SMALL_SIGNS = {"ʾ", "ʿ", "’"}                    # half rings and apostrophe: larger still


class ScriptKeys(QWidget):
    """Rows of buttons that type into `target`, each row with a small name."""

    def __init__(self, language: str, target: QLineEdit, parent: QWidget | None = None):
        super().__init__(parent)
        self.target = target
        self.language = "Greek" if language == "Greek" else "Hebrew"
        target.installEventFilter(self)
        keys = GREEK_KEYS if language == "Greek" else HEBREW_KEYS
        names = ROW_NAMES["Greek" if language == "Greek" else "Hebrew"]
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(5)
        grid.setVerticalSpacing(5)
        font = text_font("Greek", 22)                   # Gentium / SBL Greek: ḥ, ḇ, ə, ǭ
        large = text_font("Greek", 34)
        self.buttons: dict[str, QPushButton] = {}
        row, column = 0, 1
        for key in keys:
            if key is None:
                row, column = row + 1, 1
                continue
            text, name = key
            button = QPushButton(text)
            button.setFont(large if text in SMALL_SIGNS else font)
            button.setFixedSize(SIZE, SIZE + 4)
            button.setFocusPolicy(Qt.NoFocus)          # the answer box keeps the focus (Enter)
            # The keys that type it, large enough to tell . from ,
            button.setToolTip(f'{name}<br><span style="font-size: 16pt;"><b>'
                              f'{html.escape(keys_for(self.language, text))}</b></span>')
            button.clicked.connect(lambda _=False, t=text: self.type(t))
            grid.addWidget(button, row, column)
            self.buttons[text] = button
            column += 1
        for n, name in enumerate(names):
            label = QLabel(name)
            label.setStyleSheet(f"color: {C.muted}; font-size: 9pt;")
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(label, n, 0)

    def eventFilter(self, watched, event) -> bool:
        """The sign keys, while these buttons are shown (not for names or glosses)."""
        if watched is not self.target or event.type() != QEvent.KeyPress or self.isHidden():
            return False
        box = self.target
        modifiers = event.modifiers()
        if modifiers & (Qt.AltModifier | Qt.MetaModifier | Qt.ControlModifier):
            return False                                # shortcuts
        before = "" if box.hasSelectedText() else box.text()[:box.cursorPosition()]
        if event.key() == Qt.Key_Backspace:
            # A letter with its sign goes as one, also where the sign is a character
            # of its own (p̄).
            n = 0
            while n < len(before) and unicodedata.combining(before[-1 - n]):
                n += 1
            if not n:
                return False
            self._replace(n + 1, "")
            return True
        change = typed(self.language, before, event.text())
        if change is None:
            return False
        self._replace(len(change[0]), change[1])
        return True

    def _replace(self, length: int, text: str) -> None:
        """Put `text` in place of the `length` characters before the cursor."""
        box = self.target
        if length:
            box.setSelection(box.cursorPosition() - length, length)
        box.insert(text)

    def type(self, text: str) -> None:
        self.target.insert(text)
        self.target.setFocus()
