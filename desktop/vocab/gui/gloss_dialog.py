"""Dialog for editing a word's glosses in one gloss language."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QVBoxLayout, QWidget)

from .. import glosses
from ..store import Store
from .common import hebrew_font, stem_label
from .theme import C


class GlossDialog(QDialog):
    """Each field holds the gloss in use, so it can be revised or added to. Reset
    brings back the built-in gloss; an empty field also means the built-in one."""

    def __init__(self, store: Store, lex_id: str, gloss_language: str, parent=None):
        super().__init__(parent)
        self.store, self.lex_id, self.language = store, lex_id, gloss_language
        lex = store.lexeme(lex_id)
        self.setWindowTitle(f"Glosses ({gloss_language})")
        self.setMinimumWidth(500)

        word = QLabel(lex["voc_lex_utf8"])
        word.setFont(hebrew_font(24))
        word.setAlignment(Qt.AlignCenter)
        note = QLabel("Edit the gloss as you like: separate alternative answers with commas or "
                      "semicolons. Reset brings back the built-in gloss.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {C.muted};")

        self.builtin = glosses.builtin_glosses(store, lex_id, gloss_language)
        current = store.glosses(lex_id, gloss_language)
        stems = ["default"] + [s for s, _ in store.stem_counts(lex_id) if s != "NA"]
        self.fields: dict[str, QLineEdit] = {}
        self.resets: dict[str, QPushButton] = {}
        form = QFormLayout()
        for stem in stems:
            edit = QLineEdit(current.get(stem, ""))       # the gloss in use, own or built-in
            edit.setPlaceholderText(self.builtin.get(stem) or
                                    ("" if stem == "default" else "same as General"))
            reset = QPushButton("Reset")
            reset.setToolTip(f"Use the built-in gloss: {self.builtin.get(stem) or '(none)'}")
            reset.clicked.connect(lambda _=False, s=stem: self.reset(s))
            edit.textChanged.connect(lambda _text, s=stem: self._update_reset(s))
            self.fields[stem], self.resets[stem] = edit, reset
            self._update_reset(stem)
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(edit, 1)
            line.addWidget(reset)
            label = "General" if stem == "default" else stem_label(stem)
            form.addRow(label, row)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(word)
        layout.addWidget(note)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def reset(self, stem: str) -> None:
        self.fields[stem].setText(self.builtin.get(stem, ""))

    def _update_reset(self, stem: str) -> None:
        """Reset is only needed when the field differs from the built-in gloss."""
        self.resets[stem].setEnabled(self.fields[stem].text().strip() != self.builtin.get(stem, ""))

    def save(self) -> None:
        for stem, edit in self.fields.items():
            text = edit.text().strip()
            if text == self.builtin.get(stem):
                text = ""                       # same as built-in: no own entry needed
            glosses.set_gloss(self.store, self.lex_id, self.language, stem, text)
        self.accept()
