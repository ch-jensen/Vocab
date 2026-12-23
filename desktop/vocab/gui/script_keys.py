"""Buttons with the special letters of a transliteration (ḇ, ʾ, ə, ā), below the
answer box of a writing card, for students whose keyboard doesn't have them."""

from __future__ import annotations

from PySide6.QtCore import Qt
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
ROW_NAMES = {"Hebrew": ["consonants", "vowels"], "Greek": [""]}
SIZE = 46                                       # a button; its letter is large, for the dots and lines
SMALL_SIGNS = {"ʾ", "ʿ", "’"}                    # half rings and apostrophe: larger still


class ScriptKeys(QWidget):
    """Rows of buttons that type into `target`, each row with a small name."""

    def __init__(self, language: str, target: QLineEdit, parent: QWidget | None = None):
        super().__init__(parent)
        self.target = target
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
            button.setToolTip(name)
            button.clicked.connect(lambda _=False, t=text: self.type(t))
            grid.addWidget(button, row, column)
            self.buttons[text] = button
            column += 1
        for n, name in enumerate(names):
            label = QLabel(name)
            label.setStyleSheet(f"color: {C.muted}; font-size: 9pt;")
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(label, n, 0)

    def type(self, text: str) -> None:
        self.target.insert(text)
        self.target.setFocus()
