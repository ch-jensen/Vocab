"""Home screen: the list of decks with today's counts."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

from .. import deckfile, decks, stats
from ..session import StudySession
from ..store import Store, day_start, parse_ts, ts
from .theme import C
from .counts import DUE_TIP, LEARNING_TIP, NEW_TIP, learning_text
from .deck_editor import DeckEditor
from .charts import WeekBars
from .stats_page import StackedBar

# A soft colour per corpus for the deck's corpus label: (background, text).


def corpus_pill(corpus: str) -> QLabel:
    bg, fg = C.pills.get(corpus, C.pills[""])
    pill = QLabel(decks.CORPUS_LABELS.get(corpus, corpus))
    pill.setObjectName("pill")
    pill.setStyleSheet(f"QLabel#pill {{ background: {bg}; color: {fg}; border-radius: 9px; "
                       "padding: 1px 9px; font-size: 9.5pt; }")
    pill.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return pill


def figure(caption: str, value: str, extra: str = "", tip: str = "") -> QLabel:
    """A caption in grey above a value in bold (optionally with a grey note after it)."""
    note = f' <span style="color:{C.muted}; font-size:10pt;">{extra}</span>' if extra else ""
    label = QLabel(f'<span style="color:{C.muted};">{caption}</span><br>'
                   f'<span style="font-size:14pt; font-weight:600;">{value}</span>{note}')
    label.setToolTip(tip)
    return label


class ProgressBarStrip(QFrame):
    """The bar at the top of the front page: study streak, words learned, reviews in
    total and over the last 7 days (with a small chart), and a button to the statistics."""

    def __init__(self, store: Store, on_stats, parent=None):
        super().__init__(parent)
        self.setObjectName("tileCompact")
        s = stats.summary(store)
        week = stats.reviews_per_day(store, 7)
        week_total = sum(n for _, n in week)

        self.streak = figure("Study streak", f'{s.streak_days} {"day" if s.streak_days == 1 else "days"}',
                             tip="Days in a row with at least one review.")
        self.learned = figure("Words learned", str(s.learned), f"{s.mature} mature",
                              tip=f"Words that have graduated from learning. Mature words have an "
                                  f"interval of {stats.MATURE_DAYS} days or more.")
        self.total = figure("Reviews in total", str(s.reviews_total),
                            tip="All your answers since you started.")
        self.week_label = figure("Last 7 days", str(week_total), tip="Your reviews over the last 7 days.")
        self.chart = WeekBars("reviews")
        self.chart.set_data(week)
        self.stats_btn = QPushButton("Statistics ›")
        self.stats_btn.clicked.connect(on_stats)

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 6, 10, 6)
        row.setSpacing(14)
        parts = [self.streak, self.learned, self.total]
        for part in parts:
            row.addWidget(part)
            line = QFrame()
            line.setFrameShape(QFrame.VLine)
            line.setObjectName("rule")
            row.addWidget(line)
        row.addWidget(self.week_label)
        row.addWidget(self.chart)
        row.addStretch()
        row.addWidget(self.stats_btn)


class NewDeckCard(QFrame):
    """The last card in the deck list: a dashed card with a plus to make a new deck."""

    clicked = Signal()

    def __init__(self, first: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("newDeckCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Make a new deck")
        plus = QLabel("+")
        plus.setObjectName("newDeckPlus")
        plus.setAlignment(Qt.AlignCenter)
        plus.setFixedSize(34, 34)
        title = QLabel("New deck…")
        title.setObjectName("deckName")
        hint = QLabel("Start with the most common words of the Hebrew Bible or the Greek New "
                      "Testament, or make your own selection." if first else
                      "Choose a text and a plan, or make your own selection.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(title)
        text.addWidget(hint)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(14)
        row.addWidget(plus)
        row.addLayout(text, 1)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class Grip(QWidget):
    """Two by three dots: what is behind them can be dragged."""

    DOT, STEP = 3, 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.DOT + self.STEP, self.DOT + 2 * self.STEP)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C.muted))
        for x in (0, self.STEP):
            for y in (0, self.STEP, 2 * self.STEP):
                p.drawEllipse(x, y, self.DOT, self.DOT)
        p.end()


class DeckCard(QFrame):
    """One deck: name, corpus, progress, today's counts and a Study button. It can be
    dragged to another place in the list."""

    clicked = Signal(object)          # DeckCard
    study = Signal(object)            # Deck
    edit = Signal(object)             # Deck
    export = Signal(object)           # Deck
    delete = Signal(object)           # Deck
    dragged = Signal(object, QPoint)  # DeckCard, where the mouse is on the screen
    dropped = Signal(object)          # DeckCard

    def __init__(self, store: Store, deck: decks.Deck, parent=None):
        super().__init__(parent)
        self.deck = deck
        self.setObjectName("deckCard")
        self.setCursor(Qt.PointingHandCursor)
        session = StudySession(store, deck)
        self.counts = session.counts()
        # Something to study right now? (New words left today, or words due now.)
        c0 = self.counts
        self.has_work = c0.new + c0.learning + c0.review > 0
        waiting = None if self.has_work else session.next_learning_due()
        progress = stats.deck_progress(store, deck)
        self.language = decks.language_label(store.con, deck.config)

        self.name = QLabel(deck.name)
        self.name.setObjectName("deckName")
        self.corpus = deck.config.corpus
        self.pill = corpus_pill(self.corpus)
        self.pill.setToolTip(f"{decks.CORPORA[self.corpus]} · {self.language}")
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(self.name)
        top.addWidget(self.pill)
        top.addStretch()

        noun = {"script": "cards", "grammar": "forms"}.get(deck.config.kind, "words")
        self.details = QLabel(f"{progress.total} {noun} · {progress.learned} learned "
                              f"({progress.mature} mature)")
        self.details.setObjectName("muted")
        bar = StackedBar(progress.mature, progress.young, progress.total)
        bar.setFixedHeight(6)
        bar.setMaximumWidth(360)

        left = QVBoxLayout()
        left.setSpacing(4)
        left.addLayout(top)
        left.addWidget(self.details)
        left.addWidget(bar)

        c = self.counts
        self.figures = {}
        right = QHBoxLayout()
        right.setSpacing(18)
        for key, number, label, colour, tip in (
                ("new", str(c.new), "new", C.good, NEW_TIP),
                ("learning", learning_text(c), "learning", C.bad, LEARNING_TIP),
                ("due", str(c.review), "due", C.text, DUE_TIP)):
            box = QVBoxLayout()
            box.setSpacing(0)
            value = QLabel(number)
            value.setObjectName("deckFigure")
            value.setAlignment(Qt.AlignCenter)
            value.setStyleSheet(f"color: {colour if number not in ('0', '') else C.muted};")
            caption = QLabel(label)
            caption.setObjectName("muted")
            caption.setAlignment(Qt.AlignCenter)
            for part in (value, caption):
                part.setToolTip(tip)
            box.addWidget(value)
            box.addWidget(caption)
            right.addLayout(box)
            self.figures[key] = value
        self.study_btn = QPushButton("Study ›")
        self.study_btn.setObjectName("primary")
        self.study_btn.clicked.connect(lambda: self.study.emit(self.deck))
        self.study_btn.setEnabled(self.has_work)
        if waiting is not None:
            due, n = waiting
            words = "1 word" if n == 1 else f"{n} words"
            self.study_btn.setToolTip(f"Nothing to study right now. {words} in learning come back "
                                      f"at {due.astimezone():%H:%M}.")
        elif not self.has_work:
            self.study_btn.setToolTip("Nothing more to study in this deck today.")
        right.addSpacing(6)
        right.addWidget(self.study_btn)
        self.more_btn = QToolButton()
        self.more_btn.setObjectName("more")
        self.more_btn.setText("⋯")
        self.more_btn.setToolTip("Edit, export or delete this deck")
        self.more_btn.setPopupMode(QToolButton.InstantPopup)
        self.more_btn.setMenu(self.menu())
        right.addWidget(self.more_btn)

        row = QHBoxLayout(self)
        row.setContentsMargins(16, 12, 16, 12)
        row.addLayout(left, 1)
        row.addLayout(right)
        # Dots in the left margin, when the mouse is over the card: it can be dragged.
        self.grip = Grip(self)
        self.grip.hide()
        self.can_move = False                         # set by the page: more than one deck
        self._pressed: QPoint | None = None
        self.dragging = False
        self.set_selected(False)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        self.clicked.emit(self)
        if event.button() == Qt.LeftButton and self.can_move:
            self._pressed = event.globalPosition().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        at = event.globalPosition().toPoint()
        if self._pressed is not None and not self.dragging and \
                (at - self._pressed).manhattanLength() >= QApplication.startDragDistance():
            self.dragging = True
            self.setCursor(Qt.ClosedHandCursor)
        if self.dragging:
            self.dragged.emit(self, at)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._pressed = None
            if self.dragging:
                self.dragging = False
                self.setCursor(Qt.PointingHandCursor)
                self.dropped.emit(self)
        super().mouseReleaseEvent(event)

    def enterEvent(self, event) -> None:
        self.grip.move(5, (self.height() - self.grip.height()) // 2)
        self.grip.setVisible(self.can_move)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.grip.hide()
        super().leaveEvent(event)

    def menu(self) -> QMenu:
        """Edit…, Export…, Delete: the deck's actions (also on right-click)."""
        menu = QMenu(self)
        menu.setObjectName("deckMenu")
        edit = menu.addAction("Edit…")
        edit.triggered.connect(lambda: self.edit.emit(self.deck))
        export = menu.addAction("Export…")
        export.setToolTip("Save this deck as a file to share. Your progress is not included.")
        export.triggered.connect(lambda: self.export.emit(self.deck))
        menu.addSeparator()
        delete = menu.addAction("Delete…")
        delete.setObjectName("delete")
        delete.triggered.connect(lambda: self.delete.emit(self.deck))
        self.actions_ = {"edit": edit, "export": export, "delete": delete}
        return menu

    def contextMenuEvent(self, event) -> None:
        self.clicked.emit(self)
        self.more_btn.menu().exec(event.globalPos())

    def mouseDoubleClickEvent(self, event) -> None:
        if self.has_work:
            self.study.emit(self.deck)

# The front page refreshes itself when its counts change: when a word in learning
# comes back, and when a new study day starts. It also checks at least this often,
# in case the computer slept through a planned refresh.
MAX_WAIT_S = 15 * 60
BUSY_RETRY_S = 30            # a menu or dialog is open: try again a little later


class HomePage(QWidget):
    study_requested = Signal(object)   # Deck
    stats_requested = Signal()

    def __init__(self, store: Store, parent=None):
        super().__init__(parent)
        self.store = store
        self.refreshed_at = 0.0        # time.monotonic() of the last refresh
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.auto_refresh)
        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._app_state_changed)

        title = QLabel("Decks")
        title.setObjectName("title")

        # The decks, one card each, in a scroll area.
        self.cards: list[DeckCard] = []
        self._selected: int | None = None
        self.deck_list = QWidget()
        self.deck_list.setObjectName("deckList")
        self.cards_layout = QVBoxLayout(self.deck_list)
        self.cards_layout.setContentsMargins(0, 0, 4, 0)
        self.cards_layout.setSpacing(8)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidget(self.deck_list)
        self.setFocusPolicy(Qt.StrongFocus)
        # A card being dragged: the list scrolls when the mouse is near its top or bottom.
        self._drag: tuple[DeckCard, QPoint] | None = None
        self.drag_timer = QTimer(self, interval=30)
        self.drag_timer.timeout.connect(self._drag_scroll)

        self.import_btn = QPushButton("Import deck…")
        self.import_btn.setObjectName("quiet")
        self.import_btn.setToolTip("Add a deck from a .vocabdeck file, e.g. one shared by a teacher.")
        self.import_btn.clicked.connect(self.import_deck)
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.import_btn, 0, Qt.AlignBottom)

        self.empty = QLabel("No decks yet. Click <b>New deck…</b> and choose "
                            "<i>Biblical Hebrew by frequency</i> to start with the most common words.")
        self.empty.setWordWrap(True)
        self.empty.setObjectName("muted")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addLayout(header)
        # Overview figures, the same as at the top of the statistics; rebuilt in refresh().
        self.overview_box = QVBoxLayout()
        self.overview_box.setContentsMargins(0, 2, 0, 6)
        layout.addLayout(self.overview_box)
        layout.addWidget(self.scroll, 1)
        layout.addWidget(self.empty)
        self._decks: list[decks.Deck] = []

    def refresh(self) -> None:
        selected = self.selected_deck()
        self._decks = decks.list_decks(self.store)
        while self.cards_layout.count():
            old = self.cards_layout.takeAt(0).widget()
            if old is not None:
                old.setParent(None)
                old.deleteLater()
        self.cards = []
        for deck in self._decks:
            card = DeckCard(self.store, deck)
            card.clicked.connect(lambda c: self._select(self.cards.index(c)))
            card.study.connect(self.study_requested.emit)
            card.edit.connect(lambda d: self._on_deck(d, self.edit_deck))
            card.export.connect(lambda d: self._on_deck(d, self.export_deck))
            card.delete.connect(lambda d: self._on_deck(d, self.delete_deck))
            card.dragged.connect(self._dragged)
            card.dropped.connect(self._dropped)
            self.cards_layout.addWidget(card)
            card.can_move = len(self._decks) > 1
            self.cards.append(card)
        self.new_card = NewDeckCard(first=not self._decks)
        self.new_card.clicked.connect(self.new_deck)
        self.cards_layout.addWidget(self.new_card)
        self.cards_layout.addStretch()
        self._selected = None
        if self._decks:
            self._select(next((i for i, d in enumerate(self._decks)
                               if selected and d.deck_id == selected.deck_id), 0))
        self.empty.setVisible(False)

        while self.overview_box.count():
            old = self.overview_box.takeAt(0).widget()
            if old is not None:
                old.setParent(None)          # gone at once, not only when Qt next idles
                old.deleteLater()
        self.overview = ProgressBarStrip(self.store, self.stats_requested.emit)
        self.overview_box.addWidget(self.overview)
        self._update_buttons()
        self.refreshed_at = time.monotonic()
        self.timer.start(self.next_change_ms())

    def next_change_ms(self, now: datetime | None = None) -> int:
        """Milliseconds until the counts may change: the next word in learning
        comes back, or the next study day starts (at most MAX_WAIT_S)."""
        now = now or datetime.now(timezone.utc)
        moments = [day_start(now) + timedelta(days=1)]
        row = self.store.con.execute(
            "SELECT MIN(due) FROM cards WHERE state IN (1, 3) AND due > ?", (ts(now),)).fetchone()
        if row and row[0]:
            moments.append(parse_ts(row[0]))
        seconds = (min(moments) - now).total_seconds() + 1      # just after, not just before
        return int(min(max(seconds, 1), MAX_WAIT_S) * 1000)

    def auto_refresh(self) -> None:
        """Refresh if the page is in view; not while a menu or dialog is open."""
        if not self.isVisible():
            return                      # the window refreshes the page when it is shown
        app = QApplication.instance()
        if self._drag is not None or app.activePopupWidget() is not None or app.activeModalWidget() is not None:
            self.timer.start(BUSY_RETRY_S * 1000)
            return
        self.refresh()

    def _app_state_changed(self, state) -> None:
        # Back to Vocab (e.g. after the computer slept): bring the counts up to date.
        if state == Qt.ApplicationActive and time.monotonic() - self.refreshed_at > 60:
            self.auto_refresh()

    def selected_deck(self) -> decks.Deck | None:
        if self._selected is not None and self._selected < len(self.cards):
            return self.cards[self._selected].deck
        return None

    def _select(self, index: int) -> None:
        self._selected = index
        for i, card in enumerate(self.cards):
            card.set_selected(i == index)
        if 0 <= index < len(self.cards):
            self.scroll.ensureWidgetVisible(self.cards[index])
        self._update_buttons()

    def keyPressEvent(self, event) -> None:
        if not self.cards:
            return super().keyPressEvent(event)
        current = self._selected or 0
        if event.key() == Qt.Key_Down:
            self._select(min(current + 1, len(self.cards) - 1))
        elif event.key() == Qt.Key_Up:
            self._select(max(current - 1, 0))
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.study()
        else:
            super().keyPressEvent(event)

    # --- the order of the decks ------------------------------------------------------
    def _move_card(self, old: int, new: int) -> None:
        """Put the chosen deck in another place in the list."""
        card = self.cards.pop(old)
        self.cards.insert(new, card)
        self._decks.insert(new, self._decks.pop(old))
        self.cards_layout.removeWidget(card)
        self.cards_layout.insertWidget(new, card)
        self.cards_layout.activate()                  # the cards have their new places at once
        self._selected = new

    def _dragged(self, card: DeckCard, at: QPoint) -> None:
        """The card changes places with a neighbour once the mouse is past its middle."""
        if self._drag is None:
            self.drag_timer.start()
        self._drag = (card, at)
        y = self.deck_list.mapFromGlobal(at).y()
        while (i := self.cards.index(card)) + 1 < len(self.cards) \
                and y > self.cards[i + 1].geometry().center().y():
            self._move_card(i, i + 1)
        while (i := self.cards.index(card)) > 0 and y < self.cards[i - 1].geometry().center().y():
            self._move_card(i, i - 1)

    def _drag_scroll(self) -> None:
        if self._drag is None:
            return
        card, at = self._drag
        y, height = self.scroll.viewport().mapFromGlobal(at).y(), self.scroll.viewport().height()
        step = -12 if y < 40 else 12 if y > height - 40 else 0
        bar = self.scroll.verticalScrollBar()
        if step:
            bar.setValue(bar.value() + step)          # (stops at the ends by itself)
            self._dragged(card, at)

    def _dropped(self, card: DeckCard) -> None:
        self._drag = None
        self.drag_timer.stop()
        decks.set_deck_order(self.store, [card.deck.deck_id for card in self.cards])

    def _on_deck(self, deck: decks.Deck, action) -> None:
        """Run a deck action (edit, export, delete) from a card's menu on that deck."""
        self.select_deck(deck.deck_id)
        action()

    def _update_buttons(self) -> None:
        pass                              # the deck actions are on each card now

    def study(self) -> None:
        """Study the selected deck, if it has anything to study right now."""
        if self._selected is not None and self._selected < len(self.cards):
            card = self.cards[self._selected]
            if card.has_work:
                self.study_requested.emit(card.deck)

    def new_deck(self) -> None:
        dlg = DeckEditor(self.store, None, self)
        if dlg.exec():
            self.refresh()

    def edit_deck(self) -> None:
        deck = self.selected_deck()
        if deck and DeckEditor(self.store, deck, self).exec():
            self.refresh()

    def export_deck(self) -> None:
        deck = self.selected_deck()
        if not deck:
            return
        safe = "".join(c if c.isalnum() or c in " -_()" else "_" for c in deck.name).strip()
        path, _ = QFileDialog.getSaveFileName(self, "Export deck", f"{safe}{deckfile.EXTENSION}",
                                              f"Vocab decks (*{deckfile.EXTENSION})")
        if not path:
            return
        try:
            n = deckfile.export_deck(self.store, deck, path)
        except OSError as exc:
            QMessageBox.warning(self, "Export deck", f"Could not save the file: {exc}")
            return
        own = f" It includes {n} of your own glosses." if n else ""
        QMessageBox.information(self, "Export deck",
                                f"The deck “{deck.name}” was saved.{own}\n\n"
                                "Your learning progress is not included.")

    def import_deck(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import deck", "",
                                              f"Vocab decks (*{deckfile.EXTENSION});;All files (*)")
        if path:
            self.import_deck_file(path)

    def import_deck_file(self, path: str) -> deckfile.DeckImport | None:
        try:
            result = deckfile.import_deck(self.store, path)
        except ValueError as exc:
            QMessageBox.warning(self, "Import deck", str(exc))
            return None
        lines = [f"Added the deck “{result.deck.name}” with {result.words} words."]
        if result.renamed:
            lines.append("(You already had a deck with that name, so a number was added.)")
        if result.glosses_added:
            lines.append(f"{result.glosses_added} glosses from the deck were added.")
        if result.glosses_kept:
            lines.append(f"{result.glosses_kept} of your own glosses were kept.")
        lines += result.warnings
        QMessageBox.information(self, "Import deck", "\n".join(lines))
        self.refresh()
        self.select_deck(result.deck.deck_id)
        return result

    def select_deck(self, deck_id: int) -> None:
        for i, card in enumerate(self.cards):
            if card.deck.deck_id == deck_id:
                self._select(i)

    def delete_deck(self) -> None:
        deck = self.selected_deck()
        if not deck:
            return
        answer = QMessageBox.question(
            self, "Delete deck",
            f"Delete the deck “{deck.name}”?\n\nYour progress on its words is kept and "
            "still counts in your other decks.")
        if answer == QMessageBox.Yes:
            decks.delete_deck(self.store, deck.deck_id)
            self.refresh()
