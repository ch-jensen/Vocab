"""Study screen: one attested occurrence in its clause, answer, feedback, next."""

from __future__ import annotations

import html

from fsrs import Rating
from PySide6.QtCore import QElapsedTimer, QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QActionGroup, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton,
                               QScrollArea, QSizePolicy, QSplitter, QStackedWidget, QToolButton,
                               QVBoxLayout, QWidget)

from ..decks import Deck
from ..answers import split_glosses
from ..session import Outcome, StudyItem, StudySession, expected_gloss
from .. import ai, grammar, script
from ..store import Store
from .ai_chat import AiSettings, ChatPanel, bulb_icon
from .ask_ai import CHAT_KEY, CHATS, parsing, question
from .counts import CountsBar
from .gloss_dialog import GlossDialog
from .grammar_ticks import GrammarTicks
from .script_keys import ScriptKeys
from .script_word import ScriptWord
from .theme import C
from .common import (GREEK_LABELS, POS_LABELS, TENSE_LABELS,
                     hebrew_font, text_font,
                     interval_text, stem_label)

RATING_LABELS = {Rating.Again: "Again", Rating.Hard: "Hard", Rating.Good: "Good", Rating.Easy: "Easy"}


# Script cards answered with a transliteration (the others with a name).
TRANSLITERATED = ("syllable", "word")

# What to type, for each kind of script card.
PROMPTS = {
    "letter": "Type the name of the coloured letter and press Enter",
    "syllable": "Type the SBL transliteration of the coloured syllable and press Enter",
    "word": "Type the SBL transliteration of the word and press Enter",
}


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
        # Grammar cards: that the form can be parsed in more than one way.
        self.context_hint = QLabel()
        self.context_hint.setAlignment(Qt.AlignCenter)
        self.context_hint.setTextFormat(Qt.RichText)
        self.context_hint.setWordWrap(True)
        self.context_hint.linkActivated.connect(lambda _: self._give_clue())
        self.context_hint.hide()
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
        typed_box = QVBoxLayout(self.typed)
        typed_box.setContentsMargins(0, 0, 0, 0)
        typed_box.addLayout(typed_row)
        # Writing cards: buttons with the letters and signs, made when first needed.
        self.keys_row = QHBoxLayout()
        self.keys_row.addStretch()
        self.keys_row.addStretch()
        typed_box.addLayout(self.keys_row)
        self.script_keys: dict[str, ScriptKeys] = {}
        self.answer_font = self.answer.font()

        # Grammar cards: boxes to mark, which stay to show what was right.
        self.ticks = GrammarTicks()
        self.check_btn = QPushButton("Check  (Enter)")
        self.check_btn.setFocusPolicy(Qt.NoFocus)
        self.check_btn.clicked.connect(self.submit)
        ticks_row = QHBoxLayout()
        ticks_row.addStretch(1)
        ticks_row.addWidget(self.ticks, 12)
        ticks_row.addStretch(1)
        self.tick_box = QWidget()
        tick_layout = QVBoxLayout(self.tick_box)
        tick_layout.setContentsMargins(0, 0, 0, 0)
        tick_layout.addLayout(ticks_row)
        tick_layout.addWidget(self.ticks.hint)
        tick_layout.addWidget(self.check_btn, 0, Qt.AlignCenter)
        self.tick_box.hide()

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

        # Explain this card: asks an AI, in Vocab or in the browser.
        self.ask_btn = QToolButton()
        self.ask_btn.setObjectName("askAi")
        self.ask_btn.setText("Explain this card")
        self.ask_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.ask_btn.setIconSize(QSize(20, 20))
        self.ask_btn.setIcon(bulb_icon())
        self.ask_btn.setToolTip("Have this card explained by an AI. The arrow chooses which one.")
        self.ask_btn.setFocusPolicy(Qt.NoFocus)         # Enter still means Next
        self.ask_btn.setPopupMode(QToolButton.MenuButtonPopup)
        self.ask_menu = QMenu(self.ask_btn)
        group = QActionGroup(self.ask_menu)
        self.chat_actions = {}
        for chat, (name, url) in CHATS.items():
            if chat in ("claude", "copy"):
                self.ask_menu.addSeparator()
            action = self.ask_menu.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, c=chat: self._choose_chat(c))
            group.addAction(action)
            self.chat_actions[chat] = action
        self.ask_menu.addSeparator()
        self.ask_menu.addAction("Settings for the chat in Vocab…").triggered.connect(self.chat_settings)
        self.ask_btn.setMenu(self.ask_menu)
        self.ask_btn.clicked.connect(self.ask_ai)
        self.ask_note = QLabel()
        self.ask_note.setAlignment(Qt.AlignCenter)
        self.ask_note.setObjectName("muted")
        self.ask_note.setWordWrap(True)
        ask_row = QHBoxLayout()
        ask_row.addStretch()
        ask_row.addWidget(self.ask_btn)
        ask_row.addStretch()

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
        self.chat = ChatPanel(store)                    # beside the card, when asked for
        self.chat.hide()
        self.chat.closed.connect(self._chat_closed)
        self.finished.connect(self.chat.reset)
        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.scroll)
        self.split.addWidget(self.chat)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        outer.addWidget(self.split, 1)
        outer.addWidget(self.controls)
        layout.addStretch(2)
        layout.addWidget(self.clause)
        # Reading cards: one word, with only the letter, vowel or mark asked in colour.
        self.word = ScriptWord()
        self.word.hide()
        layout.addWidget(self.word)
        # Writing cards: what to type (the transliteration of the coloured syllable).
        self.syllable = QLabel()
        self.syllable.setAlignment(Qt.AlignCenter)
        self.syllable.setFont(text_font("Greek", 11))      # a font with ḥ, ḇ, ə, ǭ
        self.syllable.setStyleSheet(f"color: {C.muted};")
        self.syllable.hide()
        layout.addWidget(self.syllable)
        layout.addWidget(self.reference)
        layout.addSpacing(6)
        layout.addWidget(self.context_hint)
        layout.addLayout(translation_row)
        layout.addWidget(self.lexeme_hint)
        layout.addSpacing(24)
        layout.addWidget(self.typed)
        layout.addWidget(self.tick_box)
        layout.addWidget(self.feedback)
        layout.addSpacing(14)
        layout.addWidget(self.facts)
        layout.addSpacing(8)
        layout.addLayout(ask_row)
        layout.addWidget(self.ask_note)
        layout.addStretch(3)
        self._show_ask(False)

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
        self.context_hint.hide()
        self._show_ask(False)
        self.chat.reset()                               # a conversation is about one card
        self.chat.hide()
        self._given = self._result = None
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
        writing = item.sp in TRANSLITERATED
        self.clause.setVisible(not item.is_script)
        self.word.setVisible(item.is_script)
        self.syllable.setVisible(writing)
        self.syllable.setText(
            f"Transliterate the {'word' if item.sp == 'word' else 'coloured syllable'} (SBL style); "
            "the buttons type the special letters" if writing else "")
        if item.is_grammar:
            asked = [q.label for q in item.questions]
            if self._asks("pos"):                        # all: not to give it away
                asked = [name for f, name in grammar.FEATURES.items() if f in self.session.cfg.test]
            self.syllable.setText("Parse the coloured word: " + ", ".join(a.lower() for a in asked))
            self.syllable.setVisible(self.session.cfg.answer_mode == "self")
        self._set_writing(item if writing else None)
        if item.is_script:
            self.word.set_word(item.clause[0].form, text_font(item.language, 60 if item.rtl else 52),
                               item.segments)
        self.lexeme_hint.setFont(text_font(item.language, 28 if item.rtl else 24))
        self.clause.setText(clause_html(item))
        new = (f' · <span style="color:{C.good}">new '
               f'{item.sp if item.is_script else "form" if item.is_grammar else "word"}</span>'
               if item.is_new else "")
        self.reference.setTextFormat(Qt.RichText)
        self.reference.setText(html.escape(item.reference) + new)
        self.lexeme_hint.setText(item.voc_lex_utf8)
        self.lexeme_hint.setVisible(self.session.cfg.show_lexeme and not item.is_script
                                    and not self._asks("lexeme"))
        self._show_context_hint()
        self.answer.setPlaceholderText(
            PROMPTS.get(item.sp, PROMPTS["letter"]) if item.is_script
            else "Type the gloss and press Enter (empty = I don't know)")
        if self.session.cfg.answer_mode == "self":
            self._set_controls(1)
            self.show_btn.setFocus()
        elif item.is_grammar:
            self.ticks.set_questions(item.questions, item.language, item.alternatives)
            self._set_controls(0)
            self.ticks.setFocus()
        else:
            self._set_controls(0)
            self.answer.clear()
            self.answer.setFocus()
        self.timer.start()
        self._bring_into_view(self.clause if self.session.cfg.answer_mode == "self"
                              else self.tick_box if item.is_grammar else self.typed)

    def _show_context_hint(self) -> None:
        """If the form can be parsed in more than one way, say what the context decides,
        with a clue to ask for."""
        item = self.item
        self.context_hint.setVisible(bool(item.others))
        if not item.others:
            return
        if self._asks("pos"):                            # not to give the part of speech away
            text = "This form can be parsed in more than one way: look at the context."
        else:
            names = [q.label.lower() for q in grammar.differing(item.questions, item.others)]
            what = " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
            text = f"This form can be parsed in more than one way: the context decides the {what}."
        if item.clue is not None:
            text += ' <a href="clue">Give a hint</a>'
        self.context_hint.setText(f'<span style="color:{C.muted};">{text}</span>')

    def _give_clue(self) -> None:
        """The clue asked for: marked in the boxes, or told if it has none (not asked, or
        answered without boxes)."""
        item = self.item
        text = self.context_hint.text().split(" <a ")[0]
        if self.tick_box.isHidden() or not self.ticks.give(*item.clue):
            text += f"<br><b>Hint: {grammar.clue_text(item.language, item.sp, item.clue)}</b>"
        self.context_hint.setText(text + "</span>")

    def _other_parsings(self) -> str:
        """After the answer: what else the same form can be."""
        texts = [grammar.parsing_text(self.item.questions, o) for o in (self.item.others or [])[:3]]
        texts = [t for t in texts if t]
        return ("Elsewhere this form can also be: " + "; or ".join(texts)) if texts else ""

    def _asks(self, feature: str) -> bool:
        return self.item.is_grammar and any(q.feature == feature for q in self.item.questions)

    def _set_writing(self, item: StudyItem | None) -> None:
        """For a writing card: the answer box in a font for transliteration, with the
        special letters (ḇ, ʾ, ə, ā) below it; for other cards as usual."""
        for keys in self.script_keys.values():
            keys.hide()
        if item is None:
            self.answer.setFont(self.answer_font)
            self.answer.setLayoutDirection(Qt.LeftToRight)
            self.answer.setAlignment(Qt.AlignLeft)
            return
        font = text_font("Greek", 20)                   # Gentium / SBL Greek: ḥ, ḇ, ə, ǭ
        self.answer.setFont(font)
        self.answer.setLayoutDirection(Qt.LeftToRight)
        self.answer.setAlignment(Qt.AlignCenter)
        keys = self.script_keys.get(item.language)
        if keys is None:
            keys = self.script_keys[item.language] = ScriptKeys(item.language, self.answer)
            self.keys_row.insertWidget(1, keys)
        keys.show()

    def _set_controls(self, page: int) -> None:
        """0: type the answer, 1: show the answer, 2: rate it, 3: next."""
        self.controls.setCurrentIndex(page)
        ticking = self.item is not None and self.item.is_grammar
        self.typed.setVisible(page == 0 and not ticking)
        # The ticks stay after the answer, with the right ones marked.
        self.tick_box.setVisible(ticking and self.session.cfg.answer_mode != "self")
        self.check_btn.setVisible(page == 0)
        self.ticks.hint.setVisible(page == 0)
        self.controls.setVisible(page != 0)          # no empty space below while typing

    def _bring_into_view(self, widget: QWidget) -> None:
        """If the page doesn't fit in the window: from the top, but with `widget` in view."""
        def scroll() -> None:
            self.scroll.widget().layout().activate()
            self.scroll.verticalScrollBar().setValue(0)
            self.scroll.ensureWidgetVisible(widget, 0, 8)
            if widget in (self.typed, self.tick_box):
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
        for w in (self.clause, self.word, self.syllable, self.reference, self.lexeme_hint,
                  self.typed, self.tick_box, self.controls):
            w.hide()
        self.done.show()
        self.ahead_link.hide()
        waiting = self.session.next_learning_due()
        if waiting is None:
            self.done_title.setText("Congratulations!")
            self.done_text.setText("You have finished this deck for today." + self._gate_note())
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

    def _gate_note(self) -> str:
        """Script decks: what has to be learned before the next stage opens."""
        gate = self.session.gate()
        if gate is None:
            return ""
        corpus = self.session.cfg.corpus
        names = script.stage_names(corpus)
        stage = gate.open_stage
        if gate.waiting:
            what = names[gate.next_stage] if gate.next_stage else None
            text = (f"{script.plural(corpus, stage, gate.waiting)} still to learn."
                    + (f" Then the {what} open." if what else ""))
        elif stage < 4:
            text = (f"You have learned all the {names[stage]}. The {names[stage + 1]} "
                    f"come in a later version of Vocab.")
        else:
            text = "You have learned all the stages."
        return f'<br><br><span style="color:{C.muted}">{text}</span>'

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
        if self.item.is_grammar:
            self._submit_ticks()
            return
        outcome = self.session.answer(self.item, self.answer.text(), self._elapsed())
        r = outcome.result
        self._given, self._result = self.answer.text(), r
        given = html.escape(self.answer.text().strip())
        if r.correct:
            status = f'<span style="color:{C.good};">✓ Correct{" (small typo)" if r.typo else ""}</span>'
        elif given:
            status = (f'<span style="color:{C.bad};">✗ Wrong</span>'
                      f'<span style="color:{C.muted};"> · you wrote: {self._typed_html(given)}</span>')
        else:
            status = f'<span style="color:{C.bad};">✗ No answer</span>'
        self._show_gloss(status)
        self._after_answer(outcome)

    def _submit_ticks(self) -> None:
        given = self.ticks.answers()
        outcome = self.session.tick(self.item, given, self._elapsed())
        self._given, self._result = grammar.given_text(self.item.questions, given), outcome.result
        right, asked = self.ticks.show_result(), len(self.item.questions)
        if outcome.result.correct:
            status = f'<span style="color:{C.good};">✓ Correct</span>'
        else:
            status = f'<span style="color:{C.bad};">✗ {right} of {asked} right</span>'
            if grammar.fits_elsewhere(self.item.questions, self.item.others or [], given):
                status += f'<span style="color:{C.muted};"> · your answer fits the form, but not here</span>'
        self._show_gloss(status)
        self._after_answer(outcome)

    def _parsed_html(self) -> str:
        """The answer to a grammar card, when the student rates it."""
        rows = "".join(
            f'<tr><td align="right" style="color:{C.muted}; padding-right:14px;">{q.label}</td>'
            f'<td align="left"><b>{self._option_html(q)}</b></td></tr>' for q in self.item.questions)
        return f'<table align="center" style="font-size:13pt;">{rows}</table>'

    def _option_html(self, q: grammar.Question) -> str:
        text = html.escape(q.answer_text)
        if q.feature != "lexeme":
            return text
        family = ", ".join(f"'{f}'" for f in text_font(self.item.language, 18).families())
        return f'<span style="font-family:{family}; font-size:18pt;">{text}</span>'

    def _typed_html(self, given: str) -> str:
        """What was typed, as shown; a transliteration in a font that has ḥ, ḇ, ʾ."""
        if self.item.sp not in TRANSLITERATED:
            return given
        family = ", ".join(f"'{f}'" for f in self.syllable.font().families())
        return f'<span style="font-family:{family};">{given}</span>'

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
        # A transliteration (writing cards) in a font with ḥ, ḇ, ʾ.
        latin = (" font-family:" + ", ".join(f"'{f}'" for f in self.syllable.font().families()) + ";"
                 if item.sp in TRANSLITERATED else "")
        # The marks (U+200E) keep the Hebrew to the left of the gloss, whatever it starts with.
        parsed = (self._parsed_html() if item.is_grammar and self.session.cfg.answer_mode == "self" else "")
        self.feedback.setText(
            f'{above}{parsed}&lrm;<span style="font-family:{family}; font-size:{28 if item.rtl else 24}pt;">'
            f'{html.escape(item.voc_lex_utf8)}</span>&lrm;'
            + ("<br>" if long else f'<span style="color:{C.muted}; font-size:20pt;"> – </span>')
            + f'<span style="font-size:{15 if long else 20}pt;{latin}">{html.escape(gloss)}</span>')

    def _show_facts(self, outcome: Outcome | None = None) -> None:
        item = self.item
        self.lexeme_hint.hide()              # now with the gloss
        if item.translation is not None:
            self.translation.setText(translation_html(*item.translation))
            self.translation.show()
        if item.others:
            self.context_hint.setText(f'<span style="color:{C.muted};">{self._other_parsings()}</span>')
            self.context_hint.setVisible(bool(self._other_parsings()))
        self._show_ask(True)
        # One quiet line about the word and this form, one about what happens next.
        if item.is_script:
            self._show_script_facts(outcome)
            return
        about = [POS_LABELS.get(item.sp, item.sp)]
        if item.is_grammar:
            about = [parsing(self.store.word(item.node))]
            form = grammar.form_of(item.key)
            if form.classes:
                names = grammar.CLASSES[self.session.cfg.corpus]
                about.append(" + ".join(names[c] for c in form.classes))
        elif item.language == "Greek":
            about.append(" ".join(GREEK_LABELS.get(v, v) for v in
                                  (item.tense, item.voice, item.mood, item.noun_case) if v and v != "NA"))
        elif item.stem != "NA":
            about.append(f"{stem_label(item.stem)} {TENSE_LABELS.get(item.tense, item.tense)}")
        where = "New Testament" if item.language == "Greek" else "Hebrew Bible"
        if item.is_grammar and self.session.cfg.passages:
            where = "selected texts"
        about.append(f"{item.freq}× in the {where}")
        after = [f"next time in {interval_text(outcome.due)}"] if outcome is not None else []
        after.append('<a href="edit-gloss">Edit gloss</a>')
        lines = "<br>".join(" · ".join(part for part in line if part) for line in (about, after))
        self.facts.setText(f'<div style="color:{C.muted}; font-size:10pt; line-height:140%;">{lines}</div>')
        self.facts.setToolTip("How often this grammatical form occurs, in any word" if item.is_grammar
                              else f"Frequency rank {item.rank + 1}")
        self._outcome = outcome
        self._bring_into_view(self.feedback)

    def _show_script_facts(self, outcome: Outcome | None) -> None:
        """For a letter: how often it is read in the text, and when it comes again
        (no gloss to edit)."""
        item = self.item
        where = "New Testament" if item.language == "Greek" else "Hebrew Bible"
        about = [item.sp, f"{item.freq}× in the {where}"]
        if item.sp == "syllable":
            about.insert(1, script.unit_of(item.key)[1].names[0])     # the rule it trains
        after = [f"next time in {interval_text(outcome.due)}"] if outcome is not None else []
        lines = "<br>".join(" · ".join(line) for line in (about, after) if line)
        self.facts.setText(f'<div style="color:{C.muted}; font-size:10pt; line-height:140%;">{lines}</div>')
        self.facts.setToolTip("")
        self._outcome = outcome
        self._bring_into_view(self.feedback)

    # --- Explain this card (Ask AI) ------------------------------------------
    def changeEvent(self, event) -> None:
        if event.type() == QEvent.PaletteChange and hasattr(self, "ask_btn"):
            self.ask_btn.setIcon(bulb_icon())           # light or dark: in the colours in use
        super().changeEvent(event)

    def _show_ask(self, visible: bool) -> None:
        self.ask_btn.setVisible(visible)
        self.ask_note.setVisible(visible)
        self.ask_note.clear()
        if visible:
            chosen = self.store.get_meta(CHAT_KEY)
            for chat, action in self.chat_actions.items():
                action.setChecked(chat == chosen)

    def _choose_chat(self, chat: str) -> None:
        self.store.set_meta(CHAT_KEY, chat)
        self.ask_ai()

    def ask_ai(self) -> None:
        """Ask about this card in the chosen chat; the first time, choose it. For a chat
        in the browser the question is only copied, and the student pastes it."""
        if self.item is None:
            return
        chat = self.store.get_meta(CHAT_KEY)
        if chat not in CHATS:
            self.ask_btn.showMenu()
            return
        text = question(self.store, self.item, self._given, self._result, self.session.cfg.gloss_language)
        if chat == "vocab":
            self.ask_note.clear()
            if ai.get_key(ai.get_model(self.store)[0]) or self.chat_settings():
                opening = self.chat.isHidden()
                self.chat.begin(text)
                if opening:
                    width = self.split.width()
                    self.split.setSizes([width * 3 // 5, width * 2 // 5])
            return
        QGuiApplication.clipboard().setText(text)
        name, url = CHATS[chat]
        name = name.removesuffix(" in the browser")
        if not url:
            note = "Question copied. Paste it in your AI chat."
        elif QDesktopServices.openUrl(QUrl(url)):
            note = f"Question copied. Paste it in {name}, which opens in your browser."
        else:
            note = f"Question copied, but the browser didn't open. Paste it at {url}"
        self.ask_note.setText(note)
        self._bring_into_view(self.ask_note)

    def chat_settings(self) -> bool:
        return bool(AiSettings(self.store, self).exec())

    def _chat_closed(self) -> None:
        """Enter means Next again."""
        page = self.controls.currentIndex()
        (self.rate_buttons[Rating.Good] if page == 2 else self.next_btn).setFocus()

    def _link(self, href: str) -> None:
        if href == "edit-gloss" and self.item is not None:
            self.edit_gloss()

    def edit_gloss(self) -> None:
        item = self.item
        language = self.session.cfg.gloss_language
        cfg = self.session.cfg
        general = cfg.general_gloss and not cfg.split_stems
        if not GlossDialog(self.store, item.lex_id, language, self, general=general).exec():
            return
        item.gloss = expected_gloss(self.store.glosses(item.lex_id, language),
                                    item.stem, item.card_stem, cfg.general_gloss)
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

