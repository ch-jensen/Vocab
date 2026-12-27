"""The Keyboard shortcuts window (Help menu): the keys while studying, and the
keys that type the special letters of a transliteration."""

from __future__ import annotations

import html

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTabWidget, QVBoxLayout

from .about import STYLE, page
from .common import GREEK_FONTS
from .script_keys import GREEK_KEYS, HEBREW_KEYS, keys_for

STUDYING = STYLE + """
<h2>The front page</h2>
<table>
  <tr><th>↑ ↓</th><td>Choose a deck</td></tr>
  <tr><th>Enter</th><td>Study the chosen deck</td></tr>
</table>
<h2>While studying</h2>
<table>
  <tr><th>Enter</th><td>Check the typed answer, or show the answer; then go to the next card</td></tr>
  <tr><th>1</th><td>Again (when you rate yourself)</td></tr>
  <tr><th>2</th><td>Hard</td></tr>
  <tr><th>3</th><td>Good (also Enter)</td></tr>
  <tr><th>4</th><td>Easy</td></tr>
  <tr><th>Esc</th><td>Back to the decks</td></tr>
</table>
"""


def _letters(language: str, keys: list, example: str) -> str:
    """The special letters with their keys, from the same table that types them."""
    fonts = ", ".join(f"'{f}'" for f in GREEK_FONTS)
    big = f"style=\"font-family: {fonts}; font-size: 15pt;\""
    rows = "".join(
        f"<tr><td {big}>{sign}</td><td {big}><b>{html.escape(keys_for(language, sign))}</b></td>"
        f"<td>{html.escape(name)}</td></tr>" for sign, name in filter(None, keys))
    return STYLE + f"""
<p>In a Reading deck, type the plain letter and then the sign key: {example}. Backspace removes
a letter together with its sign.</p>
<table><tr><th>Letter</th><th>Keys</th><th></th></tr>{rows}</table>
"""


class ShortcutsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keyboard shortcuts")
        self.resize(560, 640)
        self.tabs = QTabWidget()
        self.tabs.addTab(page(STUDYING), "Studying")
        self.tabs.addTab(page(_letters("Hebrew", HEBREW_KEYS, "<b>a</b> and <b>-</b> give ā")
                              + "<p>The key = works as +. A long hireq or qibbuts may be typed "
                              "ī (<b>i -</b>) or ū (<b>u -</b>), but i and u are enough.</p>"), "Hebrew transliteration")
        self.tabs.addTab(page(_letters("Greek", GREEK_KEYS, "<b>o</b> and <b>-</b> give ō")),
                         "Greek transliteration")
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(buttons)
