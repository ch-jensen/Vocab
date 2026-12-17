"""Study screen: one attested occurrence in its clause, answer, feedback, next."""

from __future__ import annotations

import html

from fsrs import Rating
from PySide6.QtCore import QElapsedTimer, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from ..decks import Deck
from ..answers import split_glosses
from ..session import Outcome, StudyItem, StudySession, expected_gloss
from ..store import Store
from .counts import CountsBar
from .gloss_dialog import GlossDialog
from .theme import C
from .common import (GREEK_LABELS, POS_LABELS, TENSE_LABELS,
                     hebrew_font, text_font,
                     interval_text, stem_label)

RATING_LABELS = {Rating.Again: "Again", Rating.Hard: "Hard", Rating.Good: "Good", Rating.Easy: "Easy"}


def clause_html(item: StudyItem) -> str:
    parts = []
    for w in item.clause:
        form = html.escape(w.form)
        if w.node == item.node:
            form = f'<span style="color:{C.accent}; font-weight:bold;">{form}</span>'
        parts.append(form + html.escape(w.trailer))
    direction = "rtl" if item.rtl else "ltr"
    return f'<div dir="{direction}" align="center">{"".join(parts)}</div>'


def translation_html(text: str, spans: list[tuple[int, int]]) -> str:
    """The English translation, with the parts that render the word in bold."""
    parts, at = [], 0
    for start, end in spans:
        parts.append(html.escape(text[at:start]))
        parts.append(f'<span style="color:{C.accent}; font-weight:bold;">{html.escape(text[start:end])}</span>')
        at = end
    parts.append(html.escape(text[at:]))
    return (f'<span style="font-size:13pt;">{"".join(parts)}</span>'
            f' <span style="color:{C.muted}; font-size:9pt;">(BSB)</span>')


class StudyPage(QWidget):
    finished = Signal()

    def __init__(self, store: Store, parent=None):
        super().__init__(parent)
        self.store = store
        self.session: StudySession | None = None
        self.item: StudyItem | None = None
        self.timer = QElapsedTimer()
        self.answered = False

        # Header
        back = QPushButton("← Decks")
        back.setFlat(True)
        back.clicked.connect(self.finished.emit)
        self.deck_label = QLabel()
        self.deck_label.setObjectName("subtitle")
        self.counts = CountsBar()
        header = QHBoxLayout()
        header.addWidget(back)
        header.addWidget(self.deck_label)
        header.addStretch()
        header.addWidget(self.counts)

        # Question
        self.clause = QLabel()
        self.clause.setFont(hebrew_font(30))
        self.clause.setTextFormat(Qt.RichText)
        self.clause.setWordWrap(True)
        self.clause.setAlignment(Qt.AlignCenter)
        self.clause.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.clause.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.reference = QLabel()
        self.reference.setAlignment(Qt.AlignCenter)
        self.reference.setObjectName("muted")
        self.lexeme_hint = QLabel()
        self.lexeme_hint.setFont(hebrew_font(28))
        self.lexeme_hint.setAlignment(Qt.AlignCenter)

        # Answer area: typed or self-graded
        self.answer = QLineEdit()
        self.answer.setPlaceholderText("Type the gloss and press Enter (empty = I don't know)")
        self.answer.setMinimumWidth(380)
        typed_row = QHBoxLayout()
        typed_row.addStretch()
        typed_row.addWidget(self.answer)
        typed_row.addStretch()
        self.typed = QWidget()
        self.typed.setLayout(typed_row)

        self.show_btn = QPushButton("Show answer  (Space)")
        self.show_btn.clicked.connect(self.reveal)
        show_row = QHBoxLayout()
        show_row.addStretch()
        show_row.addWidget(self.show_btn)
        show_row.addStretch()
        show = QWidget()
        show.setLayout(show_row)

        self.rate_buttons: dict[Rating, QPushButton] = {}
        rate_row = QHBoxLayout()
        rate_row.addStretch()
        for rating in Rating:
            b = QPushButton()
            b.setMinimumWidth(110)
            b.clicked.connect(lambda _=False, r=rating: self.rate(r))
            self.rate_buttons[rating] = b
            rate_row.addWidget(b)
        rate_row.addStretch()
        rate = QWidget()
        rate.setLayout(rate_row)

        self.next_btn = QPushButton("Next  (Enter)")
        self.next_btn.clicked.connect(self.next_card)
        next_row = QHBoxLayout()
        next_row.addStretch()
        next_row.addWidget(self.next_btn)
        next_row.addStretch()
        nxt = QWidget()
        nxt.setLayout(next_row)

        # The buttons, always at the bottom: nothing to press while typing (the answer box
        # is below the text), show the answer, rate it, or go on.
        self.controls = QStackedWidget()
        for w in (QWidget(), show, rate, nxt):
            self.controls.addWidget(w)
        self.controls.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        # Feedback
        self.feedback = QLabel()
        self.feedback.setAlignment(Qt.AlignCenter)
        self.feedback.setTextFormat(Qt.RichText)
        self.feedback.setWordWrap(True)
        self.feedback.setObjectName("feedback")
        self.translation = QLabel()
        self.translation.setAlignment(Qt.AlignCenter)
        self.translation.setTextFormat(Qt.RichText)
        self.translation.setWordWrap(True)
        self.translation.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.translation.setToolTip("Berean Standard Bible")
        self.translation.setContentsMargins(0, 4, 0, 8)
        self.translation.setMaximumWidth(760)           # short lines are easier to read
        self.translation.hide()
        translation_row = QHBoxLayout()
        translation_row.addStretch(1)
        translation_row.addWidget(self.translation, 6)
        translation_row.addStretch(1)
        self.facts = QLabel()
        self.facts.setAlignment(Qt.AlignCenter)
        self.facts.setTextFormat(Qt.RichText)
        self.facts.linkActivated.connect(self._link)
        self.facts.setWordWrap(True)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setObjectName("rule")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 16, 24, 12)
        outer.addLayout(header)
        outer.addWidget(line)
        # Scrolls when a long clause and its translation don't fit in the window.
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 12)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.NoFocus)          # keys go to this page
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)
        outer.addWidget(self.controls)
        layout.addStretch(2)
        layout.addWidget(self.clause)
        layout.addWidget(self.reference)
        layout.addLayout(translation_row)
        layout.addWidget(self.lexeme_hint)
        layout.addSpacing(24)
        layout.addWidget(self.typed)
        layout.addWidget(self.feedback)
        layout.addSpacing(14)
        layout.addWidget(self.facts)
        layout.addStretch(3)

        # "Finished for now" panel
        self.done_title = QLabel()
        self.done_title.setAlignment(Qt.AlignCenter)
        self.done_title.setObjectName("title")
        self.done_text = QLabel()
        self.done_text.setAlignment(Qt.AlignCenter)
        self.done_text.setWordWrap(True)
        self.continue_btn = QPushButton()
        self.continue_btn.clicked.connect(self.next_card)
        done_back = QPushButton("Back to decks")
        done_back.clicked.connect(self.finished.emit)
        done_row = QHBoxLayout()
        done_row.addStretch()
        done_row.addWidget(self.continue_btn)
        done_row.addWidget(done_back)
        done_row.addStretch()
        # Not waiting: kept small and quiet, since the pause is part of learning.
        self.ahead_link = QLabel()
        self.ahead_link.setObjectName("muted")
        self.ahead_link.setAlignment(Qt.AlignCenter)
        self.ahead_link.setTextFormat(Qt.RichText)
        self.ahead_link.setToolTip(
            "Show the words in learning now instead of later today. Not recommended: "
            "the pause before seeing a word again is what helps you remember it.")
        self.ahead_link.linkActivated.connect(lambda _: self.study_ahead())
        self.done = QWidget()
        done_layout = QVBoxLayout(self.done)
        done_layout.addWidget(self.done_title)
        done_layout.addWidget(self.done_text)
        done_layout.addSpacing(16)
        done_layout.addLayout(done_row)
        done_layout.addSpacing(10)
        done_layout.addWidget(self.ahead_link)
        layout.insertWidget(layout.indexOf(self.clause), self.done)
        self.done.hide()
        # When words in learning become due, the Continue button is enabled.
        self.wait_timer = QTimer(self, singleShot=True)
        self.wait_timer.timeout.connect(self._learning_due)
        self.finished.connect(self.wait_timer.stop)

        # Keyboard
        # All keys are handled in keyPressEvent. The answer box and the buttons
        # pass Return/Enter on to this page, so it must be handled in one place
        # only: handling it in QLineEdit.returnPressed as well would submit the
        # answer and then skip straight to the next word.

    # --- flow ----------------------------------------------------------------
    def start(self, deck: Deck) -> None:
        self.session = StudySession(self.store, deck)
        self.deck_label.setText(deck.name)
        self.next_card()

    def _set_counts(self, current: str | None = None) -> None:
        self.counts.set_counts(self.session.counts(), current)

    def next_card(self) -> None:
        self.item = self.session.next_item()
        # Underline the group the word comes from (none on the "finished" screen).
        self._set_counts(self.item.group if self.item else None)
        self.answered = False
        self.feedback.clear()
        self.facts.clear()
        self.translation.clear()
        self.translation.hide()
        self.wait_timer.stop()
        if self.item is None:
            self._show_done()
            return
        self.done.hide()
        for w in (self.clause, self.reference, self.controls):
            w.show()
        item = self.item
        # Hebrew is shown right to left in a Hebrew font, Greek left to right in a Greek font.
        # The same size for every clause: long ones take more lines, and the page scrolls.
        self.clause.setFont(text_font(item.language, 30 if item.rtl else 26))
        self.lexeme_hint.setFont(text_font(item.language, 28 if item.rtl else 24))
        self.clause.setText(clause_html(item))
        new = f' · <span style="color:{C.good}">new word</span>' if item.is_new else ""
        self.reference.setTextFormat(Qt.RichText)
        self.reference.setText(html.escape(item.reference) + new)
        self.lexeme_hint.setText(item.voc_lex_utf8)
        self.lexeme_hint.setVisible(self.session.cfg.show_lexeme)
        if self.session.cfg.answer_mode == "self":
            self._set_controls(1)
            self.show_btn.setFocus()
        else:
            self._set_controls(0)
            self.answer.clear()
            self.answer.setFocus()
        self.timer.start()
        self._bring_into_view(self.typed if self.session.cfg.answer_mode == "typed" else self.clause)

    def _set_controls(self, page: int) -> None:
        """0: type the answer, 1: show the answer, 2: rate it, 3: next."""
        self.controls.setCurrentIndex(page)
        self.typed.setVisible(page == 0)
        self.controls.setVisible(page != 0)          # no empty space below while typing

    def _bring_into_view(self, widget: QWidget) -> None:
        """If the page doesn't fit in the window: from the top, but with `widget` in view."""
        def scroll() -> None:
            self.scroll.widget().layout().activate()
            self.scroll.verticalScrollBar().setValue(0)
            self.scroll.ensureWidgetVisible(widget, 0, 8)
            if widget is self.typed:
                # In a small window, rather the word asked for than the whole answer box.
                bar = self.scroll.verticalScrollBar()
                bar.setValue(min(bar.value(), self._word_top()))
        QTimer.singleShot(0, self, scroll)           # once the new texts have their size

    def _word_top(self) -> int:
        """About where the line with the highlighted word starts on the page (one
        line early, to be sure)."""
        lengths = [len(w.form) + len(w.trailer) for w in self.item.clause]
        before = sum(n for n, w in zip(lengths, self.item.clause) if w.node < self.item.node)
        line = self.clause.fontMetrics().lineSpacing()
        return max(int(self.clause.y() + self.clause.height() * before / max(sum(lengths), 1) - line), 0)

    def _show_done(self) -> None:
        for w in (self.clause, self.reference, self.lexeme_hint, self.typed, self.controls):
            w.hide()
        self.done.show()
        self.ahead_link.hide()
        waiting = self.session.next_learning_due()
        if waiting is None:
            self.done_title.setText("Congratulations!")
            self.done_text.setText("You have finished this deck for today.")
            self.continue_btn.hide()
            return
        due, n = waiting
        words = "1 word" if n == 1 else f"{n} words"
        self.done_title.setText("Finished for now")
        self.done_text.setText(
            f"{words} in learning will be due again later today, the first in "
            f"{interval_text(due)} (at {due.astimezone().strftime('%H:%M')}).<br>"
            f'<span style="color:{C.muted}">You can come back then, or wait here.</span>')
        self.continue_btn.setText("Continue")
        self.continue_btn.setEnabled(False)
        self.continue_btn.show()
        self.ahead_link.setText(
            f'<a href="ahead" style="color:{C.muted};">Study {"it" if n == 1 else "them"} now anyway</a>')
        self.ahead_link.show()
        wait_ms = max(int((due - self.session.clock()).total_seconds() * 1000), 0) + 500
        self.wait_timer.start(wait_ms)

    def study_ahead(self) -> None:
        """Skip the wait: words in learning that are due later today come now."""
        self.session.learn_ahead = True
        self.next_card()

    def _learning_due(self) -> None:
        self._set_counts()
        self.ahead_link.hide()
        self.continue_btn.setEnabled(True)
        self.continue_btn.setText("Continue  (Enter)")
        self.continue_btn.setFocus()
        self.done_text.setText("Words in learning are due again.")

    def _elapsed(self) -> int:
        return int(self.timer.elapsed())

    def submit(self) -> None:
        if self.item is None or self.answered:
            return
        outcome = self.session.answer(self.item, self.answer.text(), self._elapsed())
        r = outcome.result
        given = html.escape(self.answer.text().strip())
        if r.correct:
            status = f'<span style="color:{C.good};">✓ Correct{" (small typo)" if r.typo else ""}</span>'
        elif given:
            status = (f'<span style="color:{C.bad};">✗ Wrong</span>'
                      f'<span style="color:{C.muted};"> · you wrote: {given}</span>')
        else:
            status = f'<span style="color:{C.bad};">✗ No answer</span>'
        self._show_gloss(status)
        self._after_answer(outcome)

    def reveal(self) -> None:
        if self.item is None or self.controls.currentIndex() != 1:
            return
        self._show_gloss()
        self._show_facts()
        preview = self.session.preview(self.item)
        for rating, button in self.rate_buttons.items():
            button.setText(f"{RATING_LABELS[rating]}  ({rating.value})\n{interval_text(preview[rating])}")
        self._set_controls(2)
        self.rate_buttons[Rating.Good].setFocus()

    def rate(self, rating: Rating) -> None:
        if self.item is None or self.answered or self.controls.currentIndex() != 2:
            return
        # As in Anki: the gloss was already shown, so rating goes straight on.
        self.session.rate(self.item, rating, self._elapsed())
        self.next_card()

    def _after_answer(self, outcome: Outcome) -> None:
        self.answered = True
        self._show_facts(outcome)
        self._set_controls(3)
        self.next_btn.setFocus()
        self._set_counts()

    def _show_gloss(self, status: str = "") -> None:
        """The dictionary form and its gloss, as in a dictionary, with a small line
        above them saying how the answer went."""
        item = self.item
        gloss = item.gloss or "(no gloss)"
        long = len(gloss) > 45                            # some Greek glosses are long
        above = f'<span style="font-size:12pt;">{status}</span><br>' if status else ""
        family = ", ".join(f"'{f}'" for f in text_font(item.language, 20).families())
        # The marks (U+200E) keep the Hebrew to the left of the gloss, whatever it starts with.
        self.feedback.setText(
            f'{above}&lrm;<span style="font-family:{family}; font-size:{28 if item.rtl else 24}pt;">'
            f'{html.escape(item.voc_lex_utf8)}</span>&lrm;'
            + ("<br>" if long else f'<span style="color:{C.muted}; font-size:20pt;"> – </span>')
            + f'<span style="font-size:{15 if long else 20}pt;">{html.escape(gloss)}</span>')

    def _show_facts(self, outcome: Outcome | None = None) -> None:
        item = self.item
        self.lexeme_hint.hide()              # now with the gloss
        if item.translation is not None:
            self.translation.setText(translation_html(*item.translation))
            self.translation.show()
        # One quiet line about the word and this form, one about what happens next.
        about = [POS_LABELS.get(item.sp, item.sp)]
        if item.language == "Greek":
            about.append(" ".join(GREEK_LABELS.get(v, v) for v in
                                  (item.tense, item.voice, item.mood, item.noun_case) if v and v != "NA"))
        elif item.stem != "NA":
            about.append(f"{stem_label(item.stem)} {TENSE_LABELS.get(item.tense, item.tense)}")
        where = "New Testament" if item.language == "Greek" else "Hebrew Bible"
        about.append(f"{item.freq}× in the {where}")
        after = [f"next time in {interval_text(outcome.due)}"] if outcome is not None else []
        after.append('<a href="edit-gloss">Edit gloss</a>')
        lines = "<br>".join(" · ".join(part for part in line if part) for line in (about, after))
        self.facts.setText(f'<div style="color:{C.muted}; font-size:10pt; line-height:140%;">{lines}</div>')
        self.facts.setToolTip(f"Frequency rank {item.rank + 1}")
        self._outcome = outcome
        self._bring_into_view(self.feedback)

    def _link(self, href: str) -> None:
        if href == "edit-gloss" and self.item is not None:
            self.edit_gloss()

    def edit_gloss(self) -> None:
        item = self.item
        language = self.session.cfg.gloss_language
        cfg = self.session.cfg
        general = cfg.general_gloss and not cfg.split_stems
        if not GlossDialog(self.store, item.key.lex_id, language, self, general=general).exec():
            return
        item.gloss = expected_gloss(self.store.glosses(item.key.lex_id, language),
                                    item.stem, item.key.stem, cfg.general_gloss)
        item.expected = split_glosses(item.gloss)
        # A typed answer has already been graded.
        self._show_gloss(f'<span style="color:{C.muted};">Gloss updated</span>'
                         if self.controls.currentIndex() == 3 else "")
        self._show_facts(self._outcome)

    # --- keys ------------------------------------------------------------------
    def _enter(self) -> None:
        if self.item is None:
            if self.continue_btn.isVisible() and self.continue_btn.isEnabled():
                self.next_card()
            return
        page = self.controls.currentIndex()
        if page == 0:
            self.submit()
        elif page == 1:
            self.reveal()
        elif page == 2:
            self.rate(Rating.Good)
        else:
            self.next_card()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in (Qt.Key_Return, Qt.Key_Enter):
            if not event.isAutoRepeat():
                self._enter()
        elif key == Qt.Key_Escape:
            self.finished.emit()
        elif Qt.Key_1 <= key <= Qt.Key_4 and self.controls.currentIndex() == 2:
            self.rate(Rating(key - Qt.Key_1 + 1))   # digits typed in the answer box never get here
        else:
            super().keyPressEvent(event)

