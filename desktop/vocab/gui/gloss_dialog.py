"""Dialog for editing a word's glosses in one gloss language."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QVBoxLayout, QWidget)

from .. import glosses
from ..store import Store
from .common import stem_label, text_font
from .theme import C


class GlossDialog(QDialog):
    """Each field holds the gloss in use, so it can be revised or added to. Reset
    brings back the built-in gloss; an empty field also means the built-in one."""

    def __init__(self, store: Store, lex_id: str, gloss_language: str, parent=None,
                 general: bool = False):
        super().__init__(parent)
        self.store, self.lex_id, self.language = store, lex_id, gloss_language
        lex = store.lexeme(lex_id)
        self.setWindowTitle(f"Glosses ({gloss_language})")
        self.setMinimumWidth(500)

        word = QLabel(lex["voc_lex_utf8"])
        greek = lex["language"] == "Greek"
        word.setFont(text_font(lex["language"], 24 if greek else 28))     # as on the study page
        word.setAlignment(Qt.AlignCenter)
        self.builtin = glosses.builtin_glosses(store, lex_id, gloss_language)
        stems = [s for s, _ in store.stem_counts(lex_id) if s != "NA"]
        text = ("Edit the gloss as you like: separate alternative answers with commas or "
                "semicolons. Reset brings back the built-in gloss.")
        if general and stems:
            text += (" This deck uses the General gloss for all stems; the others are used in decks "
                     "without that setting.")
        elif stems:
            text += " A stem without a gloss of its own uses the General gloss."
        if stems and "default" not in self.builtin:
            order = ", ".join(stem_label(s) for s in glosses.GENERAL_ORDER)
            text += (" Until you write your own, the General gloss is that of the first stem that "
                     f"has one: {order}.")
        note = QLabel(text)
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {C.muted};")

        current = store.glosses(lex_id, gloss_language)
        # Without a General gloss, the field shows the one taken from the stems.
        self._derived = glosses.general_from_stems(current)
        if not current.get("default"):
            current["default"] = self._derived
        self.fields: dict[str, QLineEdit] = {}
        self.resets: dict[str, QPushButton] = {}
        form = QFormLayout()
        for stem in ["default", *stems]:
            edit = QLineEdit(current.get(stem, ""))       # the gloss in use, own or built-in
            reset = QPushButton("Reset")
            reset.clicked.connect(lambda _=False, s=stem: self.reset(s))
            edit.textChanged.connect(self._update)
            self.fields[stem], self.resets[stem] = edit, reset
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(edit, 1)
            line.addWidget(reset)
            label = "General" if stem == "default" else stem_label(stem)
            form.addRow(label, row)

        self._update()

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(word)
        layout.addWidget(note)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _base(self, stem: str) -> str:
        """The gloss used when the user has none: built in, or for General from the stems."""
        return self.builtin.get(stem) or (self._derived if stem == "default" else "")

    def _update(self) -> None:
        """Keep General in step with the stems it is taken from, and update the hints:
        an empty field shows the gloss that is used instead."""
        texts = {s: edit.text().strip() for s, edit in self.fields.items()}
        before, self._derived = self._derived, glosses.general_from_stems(
            self.builtin | {s: text for s, text in texts.items() if text})
        general = self.fields["default"]
        if not self.builtin.get("default") and before != self._derived and texts["default"] == before:
            general.setText(self._derived)      # not the user's own: follow (calls _update again)
            return
        in_general = texts["default"] or self._base("default")
        for stem, edit in self.fields.items():
            base = self._base(stem)
            edit.setPlaceholderText(base or (f"same as General: {in_general}" if in_general else ""))
            self.resets[stem].setToolTip(f"Use the built-in gloss: {base or '(none)'}")
            self.resets[stem].setEnabled(texts[stem] != base)      # only needed when it differs

    def reset(self, stem: str) -> None:
        self.fields[stem].setText(self._base(stem))

    def save(self) -> None:
        for stem, edit in self.fields.items():
            text = edit.text().strip()
            if text == self._base(stem):
                text = ""                       # nothing of the user's own to keep
            glosses.set_gloss(self.store, self.lex_id, self.language, stem, text)
        self.accept()
