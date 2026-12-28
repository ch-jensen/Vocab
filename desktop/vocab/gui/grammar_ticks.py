"""The answers of a grammar card: a row for each feature asked, e.g. Person with the boxes
1st, 2nd, 3rd and unknown. A click marks a box."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QWidget

from ..grammar import Answers, Question
from .common import text_font
from .theme import C


class Row:
    def __init__(self, question: Question, label: QLabel, boxes: dict[str, QPushButton]):
        self.question, self.label, self.boxes = question, label, boxes

    def ticked(self) -> frozenset[str]:
        return frozenset(v for v, box in self.boxes.items() if box.isChecked())


GAP, ROW_GAP = 7, 13               # between boxes, and between features


class GrammarTicks(QWidget):
    """Mouse: click. Keyboard: a digit marks a box in the marked row and goes on to the
    next row; the arrows move between rows. (Enter is handled by the study page.)"""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[Row] = []
        self.at = 0
        self.locked = False
        self.setFocusPolicy(Qt.StrongFocus)
        # As wide as there is room for: the boxes wrap (see _arrange).
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.hint = QLabel()
        self.hint.setObjectName("muted")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)

    # --- a new card --------------------------------------------------------------
    def set_questions(self, questions: list[Question], language: str,
                      alternatives: dict[str, list[Question]] | None = None) -> None:
        """If the part of speech is asked, the rest is only shown once one is ticked:
        what that part of speech has, right or wrong (`alternatives`)."""
        self.questions, self.language, self.alternatives = questions, language, alternatives or {}
        self.at, self.locked = 0, False
        first_only = bool(questions) and questions[0].feature == "pos"
        self._build(questions[:1] if first_only else questions)

    def _part_of_speech(self) -> None:
        """Show the rows of the part of speech ticked, keeping what is ticked already."""
        ticked = self.rows[0].ticked()
        sp = next(iter(ticked), None)
        rest = ([] if sp is None else self.alternatives[sp] if sp in self.alternatives
                else self.questions[1:])
        if [q.feature for q in rest] != [r.question.feature for r in self.rows[1:]] or ticked:
            self._rebuild([self.questions[0], *rest])

    def _rebuild(self, questions: list[Question]) -> None:
        before = self.answers()
        self._build(questions)
        for row in self.rows:
            for value in before.get(row.question.feature, ()):
                if value in row.boxes:
                    row.boxes[value].setChecked(True)

    def _build(self, questions: list[Question]) -> None:
        language = self.language
        for row in self.rows:
            for widget in (row.label, *row.boxes.values()):
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.rows = []
        for i, q in enumerate(questions):
            label = QLabel(q.label, self)
            boxes = {}
            for value, text in q.options:
                box = QPushButton(text, self)
                box.setObjectName("form")
                box.setCheckable(True)
                box.setAutoDefault(False)
                box.setFocusPolicy(Qt.NoFocus)          # keys go to this widget
                box.setCursor(Qt.PointingHandCursor)
                if q.feature == "lexeme":
                    box.setFont(text_font(language, 14 if language == "Greek" else 18))
                if value == "NA":
                    box.setToolTip("The form doesn't show it, e.g. the person of an infinitive")
                box.clicked.connect(lambda on, r=i, v=value: self._clicked(r, v, on))
                boxes[value] = box
                box.show()
            if q.multiple:
                label.setToolTip("Mark all that apply")
            label.show()
            self.rows.append(Row(q, label, boxes))
        self.at = min(self.at, max(len(self.rows) - 1, 0))
        multiple = any(q.multiple for q in questions)
        self.hint.setText(("Mark all verb classes that apply. " if multiple else "")
                          + "Keys: 1–9 (0 = the tenth) for the coloured row, ↑ ↓ change row, Enter checks")
        self._mark()                    # first: the names are bold
        self._arrange()

    def answers(self) -> Answers:
        return {row.question.feature: row.ticked() for row in self.rows}

    def _clicked(self, row: int, value: str, on: bool) -> None:
        self.at = row
        self._tick(row, value, on)
        self.setFocus()

    def _tick(self, row: int, value: str, on: bool) -> None:
        """Tick or clear a box; where only one can be right, the others are cleared."""
        r = self.rows[row]
        for v, box in r.boxes.items():
            if v == value:
                box.setChecked(on)
            elif on and not r.question.multiple:
                box.setChecked(False)
        if r.question.feature == "pos":
            self._part_of_speech()
        self._mark()
        self.changed.emit()

    def give(self, feature: str, value: str) -> bool:
        """Mark the box of a clue, if the feature is among the rows."""
        for i, row in enumerate(self.rows):
            if row.question.feature == feature and value in row.boxes:
                self._tick(i, value, True)
                return True
        return False

    def _mark(self) -> None:
        """The row the digits belong to has its name in the accent colour."""
        if self.locked:
            return
        for i, row in enumerate(self.rows):
            colour = C.accent if i == self.at and self.hasFocus() else C.muted
            row.label.setStyleSheet(f"color: {colour}; font-weight: 600;")

    # --- the answer ----------------------------------------------------------------
    def show_result(self) -> int:
        """Right answers in green (only outlined if they weren't marked), wrong ones in red; returns the number of rows right."""
        if [r.question for r in self.rows] != self.questions:
            self._rebuild(self.questions)           # the wrong part of speech, or none
        self.locked, right = True, 0
        for row in self.rows:
            ticked, answer = row.ticked(), row.question.answer
            right += ticked == answer
            for value, box in row.boxes.items():
                box.setAttribute(Qt.WA_TransparentForMouseEvents)
                box.setProperty("result", ("right" if value in ticked else "missed") if value in answer
                                else "wrong" if value in ticked else "other")
                box.style().unpolish(box)
                box.style().polish(box)
            ok = ticked == answer
            row.label.setText(f"{'✓' if ok else '✗'} {row.question.label}")
            row.label.setStyleSheet(f"color: {C.good if ok else C.bad}; font-weight: 600;")
        self._arrange()
        self.hint.setText("")
        return right

    # --- layout ----------------------------------------------------------------------
    def _arrange(self) -> None:
        """Each row: its name, then its boxes side by side, on more lines if needed. The
        whole is centred."""
        name = max((r.label.sizeHint().width() for r in self.rows), default=0) + 34     # room for ✓
        room = max(self.width() - name, 150)
        places, x, y, widest = [], 0, 0, 0
        for row in self.rows:
            sizes = [box.sizeHint() for box in row.boxes.values()]
            height = max(s.height() for s in sizes)
            places.append((row.label, None, y, row.label.sizeHint().width(), height))
            x = 0
            for box, size in zip(row.boxes.values(), sizes):
                if x and x + size.width() > room:
                    x, y = 0, y + height + GAP
                places.append((box, x, y, size.width(), height))
                x += size.width() + GAP
                widest = max(widest, x - GAP)
            y += height + ROW_GAP
        left = max((self.width() - name - widest) // 2, 0)
        for widget, x, top, width, height in places:
            at = left + name - 14 - width if x is None else left + name + x
            widget.setGeometry(at, top, width, height)
        self.setFixedHeight(max(y - ROW_GAP, 0))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._arrange()

    # --- keys --------------------------------------------------------------------------
    def event(self, event) -> bool:
        if event.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self._mark()
        return super().event(event)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if self.locked or not self.rows:
            event.ignore()
        elif Qt.Key_0 <= key <= Qt.Key_9:
            row = self.rows[self.at]
            place = (key - Qt.Key_0 - 1) % 10                  # 0 is the tenth
            if place < len(row.boxes):
                value = list(row.boxes)[place]
                on = not row.boxes[value].isChecked()
                here = self.at
                self._tick(here, value, on)
                if on and not row.question.multiple and here + 1 < len(self.rows):
                    self.at = here + 1
                    self._mark()
        elif key in (Qt.Key_Down, Qt.Key_Up):
            self.at = min(max(self.at + (1 if key == Qt.Key_Down else -1), 0), len(self.rows) - 1)
            self._mark()
        else:
            event.ignore()                          # Enter and Esc: the study page
