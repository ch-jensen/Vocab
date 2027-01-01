"""Dialog for creating or editing a deck."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QEvent, QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QRadioButton, QSizePolicy, QSpinBox, QStyle, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget, QFrame, QScrollArea)

from .. import decks, grammar, script
from ..decks import (CORPORA, CORPUS_LANGUAGES, Deck, DeckConfig, Passage, format_passages,
                     parse_passages, passages_by_book)
from ..store import Store
from .common import GREEK_LABELS, POS_LABELS, TENSE_LABELS, stem_label
from .theme import C

MAX_RANK = 9999


class BoxDelegate(QStyledItemDelegate):
    """Draws a choice as a box that is coloured when marked, as on the grammar cards."""

    def sizeHint(self, option, index) -> QSize:
        metrics = option.fontMetrics
        return QSize(metrics.horizontalAdvance(index.data()) + 28, metrics.height() + 12)

    def paint(self, painter, option, index) -> None:
        marked = Qt.CheckState(index.data(Qt.CheckStateRole)) == Qt.Checked
        over = option.state & (QStyle.State_MouseOver | QStyle.State_HasFocus)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(C.accent if marked or over else C.border_strong), 1))
        painter.setBrush(QColor((C.accent_hover if over else C.accent) if marked else C.surface))
        painter.drawRoundedRect(QRectF(option.rect).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        painter.setPen(QColor(C.accent_text if marked else C.text))
        painter.setFont(option.font)
        painter.drawText(option.rect, Qt.AlignCenter, index.data())
        painter.restore()


class CheckGrid(QListWidget):
    """Boxes to mark, side by side on as many lines as needed, without scrolling. Choices that
    don't apply are hidden with `offer`; they keep their marks in case they come back."""

    def __init__(self, items: list[tuple[str, str]], checked: set[str] | None, tips: dict | None = None):
        super().__init__()
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListWidget.Adjust)
        self.setSpacing(3)
        self.setItemDelegate(BoxDelegate(self))
        self.setMouseTracking(True)
        self.viewport().setCursor(Qt.PointingHandCursor)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.viewport().setAutoFillBackground(False)
        for value, label in items:
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, value)
            it.setFlags(Qt.ItemIsEnabled)
            it.setCheckState(Qt.Checked if checked is None or value in checked else Qt.Unchecked)
            it.setToolTip((tips or {}).get(value, ""))
            self.addItem(it)
        self._fit()

    def offered(self) -> list[QListWidgetItem]:
        return [self.item(i) for i in range(self.count()) if not self.item(i).isHidden()]

    def offer(self, values: set[str], least: int = 2) -> bool:
        """Show only these values; none if there is nothing to choose between."""
        items = [self.item(i) for i in range(self.count())]
        if sum(it.data(Qt.UserRole) in values for it in items) < least:
            values = set()
        for it in items:
            it.setHidden(it.data(Qt.UserRole) not in values)
        self._fit()
        return bool(values)

    def ticked(self) -> list[str]:
        return [it.data(Qt.UserRole) for it in self.offered() if it.checkState() == Qt.Checked]

    def _fit(self) -> None:
        """As high as the lines of boxes."""
        self.doItemsLayout()
        bottom = max((self.visualItemRect(it).bottom() for it in self.offered()), default=20)
        self.setFixedHeight(bottom + 1 + self.spacing())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._fit()

    def _toggle(self, item: QListWidgetItem) -> None:
        item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        item = self.itemAt(event.position().toPoint())
        if item and event.button() == Qt.LeftButton:
            self._toggle(item)

    def mouseDoubleClickEvent(self, event) -> None:
        self.mousePressEvent(event)                  # two quick clicks are two clicks

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Space and self.currentItem():
            self._toggle(self.currentItem())
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event) -> None:
        event.ignore()                      # scrolls the page


def checked_values(grid: CheckGrid) -> list[str] | None:
    """Checked values, or None if all that are offered are checked (= no restriction)."""
    values = grid.ticked()
    return None if len(values) == len(grid.offered()) else values


def set_all(grid: CheckGrid, state: bool) -> None:
    for it in grid.offered():
        it.setCheckState(Qt.Checked if state else Qt.Unchecked)


class Section(QWidget):
    """One decision: a heading, and what to choose below it."""

    def __init__(self, title: str, content: QWidget | QHBoxLayout, note: str = ""):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)     # no gaps between them
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.setSpacing(4)
        head = QHBoxLayout()
        head.addWidget(QLabel(f"<b>{title}</b>"))
        if isinstance(content, CheckGrid):
            head.addSpacing(10)
            for text, state in (("All", True), ("None", False)):
                link = QLabel(f'<a href="#">{text}</a>')
                link.linkActivated.connect(lambda _=None, st=state: set_all(content, st))
                head.addWidget(link)
        head.addStretch()
        layout.addLayout(head)
        if note:
            layout.addWidget(muted(note))
        layout.addLayout(content) if isinstance(content, QHBoxLayout) else layout.addWidget(content)


def muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
    return label


def page(*widgets) -> QScrollArea:
    """A step: its decisions from top to bottom."""
    w = QWidget()
    layout = QVBoxLayout(w)
    for item in widgets:
        layout.addWidget(item)
    layout.addStretch()
    return scrolled(w)


def scrolled(page: QWidget) -> QScrollArea:
    """A tab page that scrolls when the window is smaller than the page, so the
    editor can be made as small as the user likes (and fits small screens)."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    area.setWidget(page)
    return area


class Choice(QPushButton):
    """A card to choose, with a title and a line about it."""

    def __init__(self, title: str, detail: str):
        super().__init__()
        self.setObjectName("choice")
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(title)
        self.setAccessibleDescription(detail)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(3)
        layout.addStretch()
        name = QLabel(title)
        name.setObjectName("choiceTitle")
        for label in (name, muted(detail)):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            layout.addWidget(label)
        layout.addStretch()
        self.setMinimumHeight(88)

    def sizeHint(self) -> QSize:
        return self.layout().sizeHint()


class BookChapters(QWidget):
    """A table of books, each with a checkbox and its own chapters and verses
    (e.g. '1-11; 37-50' or '2:4-3:24; 12:1-9')."""

    changed = Signal()

    def __init__(self, books: list[tuple[str, str, int]], passages: list[Passage] | None,
                 verse_counts, parent=None):
        super().__init__(parent)
        self._books = books
        self._verse_counts = verse_counts         # book -> {chapter: number of verses}
        self._verses: dict[str, dict[int, int]] = {}
        chosen = passages_by_book(passages)
        self.table = QTableWidget(len(books), 2)
        self.table.setHorizontalHeaderLabels(
            ["Book", "Chapters or verses (empty = whole book)"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setMinimumHeight(220)
        self.edits: list[QLineEdit] = []
        for row, (book, english, last) in enumerate(books):
            item = QTableWidgetItem(english)
            item.setData(Qt.UserRole, book)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if passages is None or book in chosen else Qt.Unchecked)
            self.table.setItem(row, 0, item)
            edit = QLineEdit()
            edit.setObjectName("chapters")
            edit.setPlaceholderText(f"1–{last}")
            edit.setToolTip(f"{english} has {last} chapters. Write chapters (1-3; 11), verses "
                            f"(45:1-10; 11:5) or a range across chapters (2:4-3:24), separated "
                            f"by semicolons.")
            if book in chosen:
                verses = self.verses(book)
                ranges = [(a, va, min(b, last), vb) for a, va, b, vb in chosen[book]]
                edit.setText(format_passages(ranges, verses))
            edit.textEdited.connect(lambda _text, r=row: self._edited(r))
            self.table.setCellWidget(row, 1, edit)
            self.edits.append(edit)
        self.table.itemChanged.connect(lambda _item: self.changed.emit())

        links = QHBoxLayout()
        for text, state in (("All", True), ("None", False)):
            link = QLabel(f'<a href="#">{text}</a>')
            link.linkActivated.connect(lambda _=None, st=state: self.set_all(st))
            links.addWidget(link)
        hint = QLabel("e.g. 1-3; 11 · 45:1-10 · 2:4-3:24")
        hint.setObjectName("muted")
        links.addSpacing(12)
        links.addWidget(hint)
        links.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.table)
        layout.addLayout(links)

    def _edited(self, row: int) -> None:
        if self.edits[row].text().strip():
            self.table.item(row, 0).setCheckState(Qt.Checked)   # typing chapters selects the book
        self._validate(row)
        self.changed.emit()

    def verses(self, book: str) -> dict[int, int]:
        if book not in self._verses:
            self._verses[book] = self._verse_counts(book)
        return self._verses[book]

    def _validate(self, row: int) -> str | None:
        book, english, _last = self._books[row]
        try:
            parse_passages(self.edits[row].text(), self.verses(book))
            self.edits[row].setStyleSheet("")
            return None
        except ValueError as exc:
            self.edits[row].setStyleSheet(f"QLineEdit#chapters {{ border: 2px solid {C.bad}; }}")
            return f"{english}: {exc}"

    def set_all(self, state: bool) -> None:
        self.table.blockSignals(True)
        for row in range(self.table.rowCount()):
            self.table.item(row, 0).setCheckState(Qt.Checked if state else Qt.Unchecked)
            if not state:
                self.edits[row].clear()
                self.edits[row].setStyleSheet("")
        self.table.blockSignals(False)
        self.changed.emit()

    def set_book(self, book: str, chapters: str = "", checked: bool = True) -> None:
        for row, (b, _, _) in enumerate(self._books):
            if b == book:
                self.table.item(row, 0).setCheckState(Qt.Checked if checked else Qt.Unchecked)
                self.edits[row].setText(chapters)
                self._validate(row)

    def everything(self) -> bool:
        return all(self.table.item(row, 0).checkState() == Qt.Checked and not self.edits[row].text().strip()
                   for row in range(len(self._books)))

    def choose_everything(self) -> None:
        self.blockSignals(True)
        self.set_all(False)                 # clears the chapters too
        self.blockSignals(False)
        self.set_all(True)

    def passages(self) -> list[Passage] | None:
        """The chosen passages, or None for the whole Bible. Raises ValueError for bad input."""
        out, whole = [], True
        for row, (book, _english, last) in enumerate(self._books):
            if self.table.item(row, 0).checkState() != Qt.Checked:
                whole = False
                continue
            error = self._validate(row)
            if error:
                raise ValueError(error)
            ranges = parse_passages(self.edits[row].text(), self.verses(book))
            if ranges != [(1, None, last, None)]:
                whole = False
            out += [Passage(book) if r == (1, None, last, None) else Passage(book, r[0], r[2], r[1], r[3])
                    for r in ranges]
        if whole:
            return None
        if not out:
            raise ValueError("Choose at least one book.")
        return out


class _CountSignals(QObject):
    done = Signal(int, object)      # generation, number of words or the exception


class _CountTask(QRunnable):
    """Counts a deck's words on a worker thread with its own read-only connection."""

    def __init__(self, store: Store, cfg: DeckConfig, generation: int, signals: _CountSignals):
        super().__init__()
        self.store, self.cfg, self.generation, self.signals = store, cfg, generation, signals

    def run(self) -> None:
        try:
            con = self.store.read_only_connection()
            try:
                result = len(decks.deck_cards(con, self.cfg))
            finally:
                con.close()
        except Exception as exc:     # shown in the dialog instead of crashing the app
            result = exc
        try:
            self.signals.done.emit(self.generation, result)
        except RuntimeError:         # the dialog was closed in the meantime
            pass


class DeckEditor(QDialog):
    """Create or edit a deck. A new one starts with three questions, each shown when the one
    before is answered: the text, what to learn, and the name. Then numbered steps: which words, which of their forms, what to
    test (grammar) and how to study. Each step only offers what the earlier ones leave:
    no tenses for a deck of nouns. A step with nothing to choose is left out."""

    def __init__(self, store: Store, deck: Deck | None, parent=None):
        super().__init__(parent)
        self.store = store
        self.deck = deck
        cfg = deck.config if deck else DeckConfig(plan_id="hebrew-frequency")
        self.setWindowTitle("Edit deck" if deck else "New deck")
        # A comfortable size, but never larger than the screen (the tabs scroll).
        screen = (parent.screen() if parent else self.screen()).availableGeometry()
        self.resize(min(680, screen.width() - 40), min(760, screen.height() - 80))
        self.setSizeGripEnabled(True)

        self.name = QLineEdit(deck.name if deck else "")
        self.corpus = QComboBox()
        for corpus, label in CORPORA.items():
            if store.books(corpus):                    # only corpora in the database
                self.corpus.addItem(label, corpus)
        self.corpus.setCurrentIndex(max(self.corpus.findData(cfg.corpus), 0))
        if deck is not None:
            # Changing the text of an existing deck would change all its words.
            self.corpus.setEnabled(False)
            self.corpus.setToolTip("The text of an existing deck cannot be changed; "
                                   "make a new deck instead.")
        self.corpus.currentIndexChanged.connect(self._corpus_changed)
        self.kind = QComboBox()
        self.kind.addItem("Vocabulary", "vocabulary")
        self.kind.addItem("Reading", "script")
        self.kind.addItem("Grammar", "grammar")
        self.kind.setCurrentIndex(max(self.kind.findData(cfg.kind), 0))
        if deck is not None:
            self.kind.setEnabled(False)
        self.kind.currentIndexChanged.connect(self._corpus_changed)

        self.count = QLabel()
        self.count.setObjectName("muted")
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        bottom = QHBoxLayout()
        self.count.setWordWrap(True)                # an error message can be long
        bottom.addWidget(self.count, 1)
        self.back_btn = QPushButton("← Back")
        self.next_btn = QPushButton("Next →")
        self.save_btn = buttons.button(QDialogButtonBox.Save)
        self.cancel_btn = buttons.button(QDialogButtonBox.Cancel)
        self.cancel_btn.setAutoDefault(False)
        for button, step in ((self.back_btn, -1), (self.next_btn, 1)):
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, by=step: self._go(by))
            bottom.addWidget(button)
        bottom.addSpacing(12)
        bottom.addWidget(buttons)

        # The opening questions. The cards set the (hidden) lists of texts and kinds.
        self.corpus.setParent(self)
        self.kind.setParent(self)
        self.corpus.hide()
        self.kind.hide()
        self._opening = deck is None
        self.text_cards = self._cards(self.corpus, {
            "bhsa": ("Hebrew Bible", "Biblical Hebrew and Aramaic (BHSA)"),
            "n1904": ("Greek New Testament", "New Testament Greek (Nestle 1904)")})
        self.kind_cards = self._cards(self.kind, {
            "script": ("Reading", "The script, from single letters to whole words"),
            "vocabulary": ("Vocabulary", "The meaning of words, the most frequent first"),
            "grammar": ("Grammar", "Parsing forms: person, gender, number, tense …")})
        self.text_box = self._question("Which text?", self.text_cards)
        self.kind_box = self._question("What do you want to train?", self.kind_cards)
        self.about = QLabel()                          # what was chosen, above the steps
        self.about.setTextFormat(Qt.RichText)
        policy = self.count.sizePolicy()
        policy.setRetainSizeWhenHidden(True)           # the buttons stay where they are
        self.count.setSizePolicy(policy)
        self.name_label = QLabel("<b>Name of the deck</b>")
        self.filler = QWidget()
        self.layout_ = QVBoxLayout(self)
        for w in (self.text_box, self.kind_box, self.about, self.name_label, self.name):
            self.layout_.addWidget(w)
        self.layout_.addWidget(self.filler, 1)
        self.tabs = QTabWidget()
        self.layout_.addWidget(self.tabs, 1)
        self.layout_.addLayout(bottom)

        # Live count of words in the deck.
        self._generation = 0
        self._count_signals = _CountSignals()
        self._count_signals.done.connect(self._count_done)
        self._timer = QTimer(self, singleShot=True, interval=300)
        self._timer.timeout.connect(self.update_count)
        self._build(cfg)

    # --- the opening questions ------------------------------------------------------
    def _cards(self, box: QComboBox, texts: dict[str, tuple[str, str]]) -> dict[str, Choice]:
        """A card for each entry of a list; clicking one chooses it there."""
        cards, group = {}, QButtonGroup(self)
        for value, (title, detail) in texts.items():
            if box.findData(value) >= 0:
                cards[value] = card = Choice(title, detail)
                group.addButton(card)
                card.clicked.connect(lambda _=False, v=value: self._choose(box, v))
        if len(cards) == 1:                            # nothing to choose
            next(iter(cards.values())).setChecked(True)
        return cards

    def _question(self, title: str, cards: dict[str, Choice]) -> QWidget:
        row = QHBoxLayout()
        row.setSpacing(10)
        for card in cards.values():
            row.addWidget(card, 1)
        return Section(title, row)

    def _choose(self, box: QComboBox, value: str) -> None:
        box.setCurrentIndex(box.findData(value))       # builds the steps if it is another one
        self._step_changed()
        if box is self.kind:
            self.name.setFocus()

    def _show_opening(self) -> bool:
        """Show either the opening questions or the steps. Returns whether all is answered."""
        text = any(c.isChecked() for c in self.text_cards.values())
        ready = not self._opening or (text and any(c.isChecked() for c in self.kind_cards.values()))
        self.text_box.setVisible(self._opening)
        self.kind_box.setVisible(self._opening and text)
        self.name_label.setVisible(self._opening and ready)
        self.name.setVisible(ready and (self._opening or self.deck is not None))
        self.filler.setVisible(self._opening)
        self.about.setVisible(not self._opening)
        about = f"{decks.CORPUS_LABELS[self.corpus.currentData()]} · {self.kind.currentText()}"
        name = escape(self.name.text().strip() or self._auto_name()) if self.deck is None else ""
        self.about.setText(f'<span style="font-size:14pt; font-weight:600">{name or about}</span>'
                           + (f'&nbsp;&nbsp; <span style="color:{C.muted}">{about}</span>' if name else ""))
        self.tabs.setVisible(not self._opening)
        self.count.setVisible(ready)
        self.save_btn.setVisible(ready)
        return ready

    # --- building the tabs for a corpus ------------------------------------------
    def _corpus_changed(self) -> None:
        corpus = self.corpus.currentData()
        plan = next((p["plan_id"] for p in decks.plans(self.store) if p["corpus"] == corpus), None)
        gloss = self.gloss.currentText()
        cfg = DeckConfig(kind=self.kind.currentData(), corpus=corpus, plan_id=plan, languages=CORPUS_LANGUAGES[corpus],
                         gloss_language=gloss if gloss in self.store.gloss_languages(corpus) else "English",
                         new_per_day=self.new_per_day.value(),
                         max_reviews_per_day=self.max_reviews.value(),
                         desired_retention=round(self.retention.value(), 2),
                         max_interval=self.max_interval.value() or None,
                         answer_mode=self.mode.currentData(), show_lexeme=self.show_lex.isChecked())
        if cfg.kind == "grammar":
            cfg.plan_id, cfg.test = None, list(grammar.DEFAULT_TEST[corpus])
            cfg.languages = cfg.languages[:1]               # Hebrew: Aramaic if chosen
        self._build(cfg)

    def _build(self, cfg: DeckConfig) -> None:
        store = self.store
        self.corpus_id = cfg.corpus
        greek = cfg.corpus == "n1904"
        parsing = cfg.kind == "grammar"

        # --- Words ---
        self.plan_radio = QRadioButton("All words, from the most to the least frequent")
        self.custom_radio = QRadioButton("My own selection")
        group = QButtonGroup(self)
        group.addButton(self.plan_radio)
        group.addButton(self.custom_radio)
        self.plan = QComboBox()
        for p in decks.plans(store):
            if p["corpus"] == cfg.corpus:
                self.plan.addItem(f"{p['name']} ({p['size']} words)", p["plan_id"])
        if cfg.plan_id:
            self.plan.setCurrentIndex(max(self.plan.findData(cfg.plan_id), 0))
        (self.plan_radio if cfg.plan_id else self.custom_radio).setChecked(True)

        self.hebrew = QPushButton("Hebrew")
        self.aramaic = QPushButton("Aramaic")
        for button in (self.hebrew, self.aramaic):
            button.setObjectName("form")
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setCursor(Qt.PointingHandCursor)
        self.hebrew.setChecked("Hebrew" in cfg.languages)
        self.aramaic.setChecked("Aramaic" in cfg.languages)
        lang_row = QHBoxLayout()
        lang_row.addWidget(self.hebrew)
        lang_row.addWidget(self.aramaic)
        lang_row.addStretch()

        # The parts of speech in each language.
        self._pos_of: dict[str, set[str]] = {}
        for language, sp in store.con.execute(
                "SELECT DISTINCT language, sp FROM bhsa.lexemes WHERE corpus = ?", (cfg.corpus,)):
            self._pos_of.setdefault(language, set()).add(sp)
        pos_here = set().union(*self._pos_of.values())
        self.pos = CheckGrid([(k, v) for k, v in POS_LABELS.items() if k in pos_here],
                             set(cfg.pos) if cfg.pos is not None else None)
        self.rank_min = QSpinBox()
        self.rank_max = QSpinBox()
        for sb in (self.rank_min, self.rank_max):
            sb.setRange(1, MAX_RANK)
        self.rank_min.setValue((cfg.rank_min or 0) + 1)
        self.rank_max.setValue(cfg.rank_max + 1 if cfg.rank_max is not None else MAX_RANK)
        rank_row = QHBoxLayout()
        rank_row.addWidget(QLabel("from"))
        rank_row.addWidget(self.rank_min)
        rank_row.addWidget(QLabel("to"))
        rank_row.addWidget(self.rank_max)
        rank_row.addWidget(QLabel("(1 = most frequent)"))
        rank_row.addStretch()

        self.custom_box = QWidget()
        cl = QVBoxLayout(self.custom_box)
        cl.setContentsMargins(0 if parsing else 20, 6, 0, 0)
        if not greek:
            cl.addWidget(Section("Language", lang_row))
        cl.addWidget(Section("Part of speech", self.pos))
        cl.addWidget(Section("Frequency rank", rank_row))

        self.books = BookChapters(store.books(cfg.corpus), cfg.passages, store.verse_counts)
        self.where = QComboBox()
        self.where.addItem("The whole New Testament" if greek else "The whole Hebrew Bible", False)
        self.where.addItem("Chosen books, chapters or verses", True)
        self.where.activated.connect(self._where_chosen)
        places = QWidget()
        pl = QVBoxLayout(places)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(self.where)
        pl.addWidget(self.books)
        words = page(self.plan_radio, self.plan, self.custom_radio, self.custom_box,
                     Section("Where", places))
        if parsing:                                                  # no plans
            for w in (self.plan_radio, self.plan, self.custom_radio):
                w.hide()

        # --- Forms ---
        def grid(items, chosen, tips=None):
            return CheckGrid(items, set(chosen) if chosen is not None else None, tips)

        def values(column, chosen):
            counts = store.corpus_values(cfg.corpus, column) if greek else []
            return grid([(v, GREEK_LABELS.get(v, v)) for v, _ in counts], chosen,
                        {v: f"{n} words" for v, n in counts})

        counts: dict[str, int] = {}                 # (a few stems are in Hebrew and Aramaic)
        for st, _lang, n in store.stems() if not greek else ():
            counts[st] = counts.get(st, 0) + n
        self.stems = grid([(st, stem_label(st)) for st in counts], cfg.stems,
                          {st: f"{n} words" for st, n in counts.items()})
        self.tenses = values("tense", cfg.tenses) if greek else grid(list(TENSE_LABELS.items()), cfg.tenses)
        self.voices = values("voice", cfg.voices)
        self.moods = values("mood", cfg.moods)
        self.suffix = QComboBox()
        for value, label in (("any", "with or without"), ("with", "only with a suffix"),
                             ("without", "only without a suffix")):
            self.suffix.addItem(label, value)
        self.suffix.setCurrentIndex(self.suffix.findData(cfg.suffix))
        # Grammar decks also select by verb class and state.
        self.classes = grid(list(grammar.CLASSES[cfg.corpus].items()) if parsing else [], cfg.verb_classes)
        states = [("a", "absolute"), ("c", "construct"), ("e", "emphatic"), ("suffix", "with suffix")]
        self.states = grid(states if parsing and not greek else [], cfg.states)
        self.common = QComboBox()
        self.common.addItem("all forms", False)
        self.common.addItem("common forms only", True)
        self.common.setCurrentIndex(int(cfg.common_only))
        self.sections = {
            "stem": Section("Verbal stem", self.stems),
            "tense": Section("Tense", self.tenses),
            "voice": Section("Voice", self.voices),
            "mood": Section("Mood", self.moods),
            "class": Section("Verb class", self.classes, "" if greek else
                             "Only verbs that belong to the marked classes completely. E.g. נטה is both "
                             "I-nun and III-he: it is only in the deck if both are marked."),
            "suffix": Section("Pronominal suffix", self.suffix),
            "state": Section("State", self.states),
            "common": Section("Rare forms", self.common, "Common forms only: a smaller deck, with the most "
                              "frequent forms that together make up 90% of the words chosen. Rare forms, "
                              "such as some persons, are then missing.")}
        self.forms_note = muted("")
        forms = page(self.forms_note, *self.sections.values())

        # --- Test (grammar) ---
        self.test = grid([(f, grammar.FEATURES[f]) for f in grammar.features(cfg.corpus)]
                         if parsing else [], cfg.test)
        self.left_out = muted("")
        test = page(Section("What to ask", self.test,
                            "A card counts as right when everything you ask is right."), self.left_out)

        # --- Study ---
        self.gloss = QComboBox()
        for lang in store.gloss_languages(cfg.corpus):
            self.gloss.addItem(lang)
        self.gloss.setCurrentText(cfg.gloss_language)
        self.split = QCheckBox("Learn each verbal stem as a separate word (e.g. qal and piel)")
        self.split.setChecked(cfg.split_stems and not greek)
        self.general = QCheckBox("Use one general meaning for all stems of a verb")
        self.general.setToolTip("Ask for the General gloss (usually the meaning in qal) "
                                "whatever the stem. Simpler, but less exact: a hifil form is then "
                                "asked with the basic meaning of the verb.")
        self.general.setChecked(cfg.general_gloss and not cfg.split_stems and not greek)
        # A card for one stem is about that stem's own meaning, so the two exclude each other.
        self.general.setEnabled(not self.split.isChecked())
        self.split.toggled.connect(self._split_toggled)
        self.mode = QComboBox()
        self.mode.addItem({"script": "Type the name of the letter", "grammar": "Mark the right answers"}
                          .get(cfg.kind, "Type the gloss"), "typed")
        self.mode.addItem("Show the answer and rate yourself (like Anki)", "self")
        self.mode.setCurrentIndex(self.mode.findData(cfg.answer_mode))
        self.show_lex = QCheckBox("Show the dictionary form with the question")
        self.show_lex.setChecked(cfg.show_lexeme)
        self.show_translation = QCheckBox("Show an English translation with the answer")
        self.show_translation.setToolTip("The Berean Standard Bible, with the word you are learning "
                                         "highlighted where it has a counterpart.")
        self.show_translation.setChecked(cfg.show_translation)
        self.new_per_day = QSpinBox()
        self.new_per_day.setRange(0, 9999)
        self.new_per_day.setValue(cfg.new_per_day)
        self.max_reviews = QSpinBox()
        self.max_reviews.setRange(0, 99999)
        self.max_reviews.setValue(cfg.max_reviews_per_day)
        self.retention = QDoubleSpinBox()
        self.retention.setRange(0.70, 0.97)
        self.retention.setSingleStep(0.01)
        self.retention.setValue(cfg.desired_retention)

        self.max_interval = QSpinBox()
        self.max_interval.setRange(0, 36500)
        self.max_interval.setSpecialValueText("No limit")         # 0
        self.max_interval.valueChanged.connect(
            lambda n: self.max_interval.setSuffix(" day" if n == 1 else " days"))
        self.max_interval.setSuffix(" days")
        self.max_interval.setValue(cfg.max_interval or 0)

        noun = {"script": "card", "grammar": "form"}.get(cfg.kind, "word")
        study = QWidget()
        self.study_form = sf = QFormLayout(study)
        if cfg.kind == "script":
            # The stage to start at; stages not made yet can't be chosen.
            self.stage = QComboBox()
            available = script.stages(cfg.corpus)
            for n, name in script.stage_names(cfg.corpus).items():
                self.stage.addItem(f"{n}. {name.capitalize()}" + ("" if n in available
                                                                  else " (in a later version)"), n)
                self.stage.model().item(n - 1).setEnabled(n in available)
            self.stage.setCurrentIndex(max(self.stage.findData(cfg.start_stage), 0))
            self.stage.currentIndexChanged.connect(self._changed)
            sf.addRow("Start at stage", self.stage)
            sf.addRow("", muted("Students who already know a stage can start at a later one. Letters "
                                "come as in the alphabet, other cards in order of frequency. A stage "
                                "opens when everything in the stage before it is learned; its cards "
                                "keep coming back for review."))
        sf.addRow("Answer", self.mode)
        if cfg.kind != "script":                   # letters have no glosses
            sf.addRow("Gloss language", self.gloss)
            sf.addRow("", self.split)
            sf.addRow("", self.general)
            sf.addRow("", self.show_lex)
            sf.addRow("", self.show_translation)
        sf.addRow(f"New {noun}s per day", self.new_per_day)
        self.more_btn = QPushButton()
        self.more_btn.setObjectName("quiet")
        self.more_btn.setAutoDefault(False)
        self.more_btn.clicked.connect(lambda: self._show_more(not self._more))
        more_row = QHBoxLayout()
        more_row.addWidget(self.more_btn)
        more_row.addStretch()
        sf.addRow("", more_row)
        ret_note = muted(f"The chance of remembering a {noun} when it comes up. Higher means "
                         "more reviews; 0.90 is Anki's default.")
        max_note = muted(f"Every {noun} you have learned comes back at least this often, however "
                         "well you know it. Type e.g. 30, or 0 for no limit. A short maximum "
                         "means more reviews.")
        sf.addRow("Maximum reviews per day", self.max_reviews)
        sf.addRow("Desired retention", self.retention)
        sf.addRow("", ret_note)
        sf.addRow("Maximum interval", self.max_interval)
        sf.addRow("", max_note)
        self._more_rows = (self.max_reviews, self.retention, ret_note, self.max_interval, max_note)
        usual = DeckConfig()
        self._show_more((cfg.max_reviews_per_day, cfg.desired_retention, cfg.max_interval)
                        != (usual.max_reviews_per_day, usual.desired_retention, usual.max_interval))

        # --- the steps ---
        tabs = QTabWidget()
        self._steps = [("Words", words), ("Forms", forms), ("Test", test), ("Study", scrolled(study))]
        self._all_steps = list(self._steps)        # keeps the unused ones alive
        if cfg.kind == "script":
            self._steps = self._steps[3:]
        elif not parsing:
            del self._steps[2]
        for title, step in self._steps:
            tabs.addTab(step, title)
        tabs.currentChanged.connect(self._step_changed)
        self.layout_.replaceWidget(self.tabs, tabs)
        self.tabs.setParent(None)
        self.tabs.deleteLater()
        self.tabs = tabs

        for signal in (self.plan_radio.toggled, self.plan.currentIndexChanged,
                       self.hebrew.toggled, self.aramaic.toggled, self.rank_min.valueChanged,
                       self.rank_max.valueChanged, self.suffix.currentIndexChanged,
                       self.common.currentIndexChanged,
                       self.books.changed,
                       self.gloss.currentIndexChanged, self.split.toggled):
            signal.connect(self._changed)
        self._grids = (self.pos, self.stems, self.tenses, self.voices, self.moods,
                       self.classes, self.states, self.test)
        for lw in self._grids:
            lw.itemChanged.connect(self._changed)
        self._changed()

    # --- the steps -----------------------------------------------------------------
    def steps(self) -> list[str]:
        """The steps in use, in order."""
        return [title for i, (title, _) in enumerate(self._steps) if self.tabs.isTabVisible(i)]

    def _go(self, by: int) -> None:
        if self._opening:
            self._opening = False
            self._step_changed()
            (self.next_btn if self.next_btn.isEnabled() else self.save_btn).setFocus()
            return
        if by < 0 and self.deck is None and self._at_first():
            self._opening = True
            self._step_changed()
            return
        i = self.tabs.currentIndex() + by
        while 0 <= i < self.tabs.count():
            if self.tabs.isTabVisible(i):
                self.tabs.setCurrentIndex(i)
                return
            i += by

    def _at_first(self) -> bool:
        return not any(self.tabs.isTabVisible(i) for i in range(self.tabs.currentIndex()))

    def _step_changed(self, *_) -> None:
        ready = self._show_opening()
        shown = [i for i in range(self.tabs.count()) if self.tabs.isTabVisible(i)]
        for n, i in enumerate(shown, 1):
            title = self._steps[i][0]
            self.tabs.setTabText(i, f"{n}. {title}" if len(shown) > 1 else title)
        at = self.tabs.currentIndex()
        last = not self._opening and at == shown[-1]
        self.back_btn.setVisible(not self._opening and (len(shown) > 1 or self.deck is None))
        self.next_btn.setVisible(self._opening or len(shown) > 1)
        self.back_btn.setEnabled(self.deck is None or at != shown[0])
        self.next_btn.setEnabled(ready and not last)
        # The highlighted button is the way on (also with Enter): Next, and Save at the end.
        (self.save_btn if last else self.next_btn).setDefault(True)
        for button, on in ((self.next_btn, not last), (self.save_btn, last)):
            name = "primary" if on else ""
            if button.objectName() != name:
                button.setObjectName(name)
                button.style().unpolish(button)
                button.style().polish(button)

    def _show_more(self, on: bool) -> None:
        self._more = on
        self.more_btn.setText("Fewer options ▴" if on else "More options ▾")
        for w in self._more_rows:
            self.study_form.setRowVisible(w, on)

    def _where_chosen(self, _index: int) -> None:
        if not self.where.currentData():
            self.books.choose_everything()
        elif self.books.everything():
            self.books.set_all(False)              # then tick the books wanted
        self._changed()

    def _words(self) -> tuple[list[str], list[str] | None]:
        """The languages and parts of speech of the words chosen (None = all)."""
        if self.plan_radio.isChecked() and self.kind.currentData() == "vocabulary":
            rows = self.store.con.execute(
                "SELECT DISTINCT l.language, l.sp FROM bhsa.plan_items p JOIN bhsa.lexemes l "
                "USING (lex_id) WHERE p.plan_id = ?", (self.plan.currentData(),)).fetchall()
            return sorted({r[0] for r in rows}), sorted({r[1] for r in rows})
        if self.corpus_id == "n1904":
            return ["Greek"], checked_values(self.pos)
        return ([name for name, box in (("Hebrew", self.hebrew), ("Aramaic", self.aramaic))
                 if box.isChecked()], checked_values(self.pos))

    def _narrow(self) -> None:
        """Offer in each step only what the words and forms chosen before it have."""
        kind = self.kind.currentData()
        languages, _ = self._words()
        self.pos.offer(set().union(*(sps for language, sps in self._pos_of.items()
                                     if language in languages or not languages)), 1)
        languages, pos = self._words()
        so_far = DeckConfig(kind=kind, corpus=self.corpus_id, languages=languages, pos=pos)
        found = grammar.found(self.store.con, so_far)
        verbs = "verb" in found.get("pos", ())
        used = {}
        for feature, name, grid in (("stem", "stems", self.stems), ("tense", "tenses", self.tenses),
                                    ("voice", "voices", self.voices), ("mood", "moods", self.moods),
                                    ("class", "verb_classes", self.classes)):
            used[feature] = grid.offer(found.get(feature, set()))
            setattr(so_far, name, checked_values(grid))
        # Suffix and state depend on the forms too: only participles have a state.
        found = grammar.found(self.store.con, so_far)
        used["suffix"] = found.get("suffix", set()) == {"yes", "no"}
        self._suffix_used = used["suffix"]
        so_far.suffix = self.suffix.currentData() if used["suffix"] else "any"
        found = grammar.found(self.store.con, so_far)
        used["state"] = self.states.offer(found.get("state", set()) - {grammar.UNKNOWN})
        so_far.states = checked_values(self.states)
        used["common"] = kind == "grammar" and bool(set(found) - {"pos", "lexeme", "class", "suffix"})
        self._common_used = used["common"]
        for feature, section in self.sections.items():
            section.setVisible(used[feature])
        others = pos is None or set(pos) != {"verb"}
        note = "These choices only apply to verbs; the other words are not affected." \
            if verbs and others and any(used[f] for f in ("stem", "tense", "class")) else ""
        if note and (used["suffix"] or used["state"]):
            note = ("Stem, tense and verb class only apply to verbs" if kind == "grammar"
                    else "Stem and tense only apply to verbs") + "; the other words are not affected."
        if kind == "vocabulary":
            note = (note + " A word is in the deck if at least one of its forms is.").strip()
        self.forms_note.setText(note)
        self.forms_note.setVisible(bool(note))
        titles = [title for title, _ in self._steps]
        self.tabs.setTabVisible(titles.index("Forms"), any(used.values()))
        if kind == "grammar":
            found = grammar.found(self.store.con, so_far)
            for i in range(self.test.count()):
                item = self.test.item(i)
                feature = item.data(Qt.UserRole)
                label, values = grammar.FEATURES[feature], found.get(feature, set())
                if len(values) == 1 and feature != "lexeme":
                    label += f" (always {grammar.value_label(self.corpus_id, feature, *values)})"
                item.setText(label)
            self.test.offer(set(found), 1)
            asked = self.test.ticked()
            left = [label for sp, label in POS_LABELS.items() if sp in found.get("pos", ())
                    and not set(asked) & {"pos", *grammar.APPLIES[self.corpus_id][sp]}]
            self.left_out.setText(f"Not in the deck, because nothing you ask applies to them: "
                                  f"{', '.join(left)}. Ask the part of speech to include them."
                                  if left and asked else "")
        elif self.corpus_id != "n1904":
            for w in (self.split, self.general):
                self.study_form.setRowVisible(w, verbs)
        if kind == "grammar" or self.corpus_id == "n1904":
            for w in (self.split, self.general):
                self.study_form.setRowVisible(w, False)

    def _changed(self, *_):
        if self.kind.currentData() != "script":
            custom = self.custom_radio.isChecked()
            self.custom_box.setVisible(custom)
            self.plan.setEnabled(not custom)
            if not self.books.everything():
                self.where.setCurrentIndex(1)
            self.books.setVisible(self.where.currentData())
            for grid in self._grids:
                grid.blockSignals(True)
            try:
                self._narrow()
            finally:
                for grid in self._grids:
                    grid.blockSignals(False)
        self.name.setPlaceholderText(self._auto_name() or "Give the deck a name")
        self._step_changed()
        self._timer.start()

    def config(self) -> DeckConfig:
        corpus = self.corpus_id
        if self.kind.currentData() == "script":
            return DeckConfig(
                kind="script", corpus=corpus, plan_id=None,
                languages=list(CORPUS_LANGUAGES[corpus]),
                new_per_day=self.new_per_day.value(), max_reviews_per_day=self.max_reviews.value(),
                desired_retention=round(self.retention.value(), 2),
                max_interval=self.max_interval.value() or None,
                answer_mode=self.mode.currentData(), show_lexeme=False, show_translation=False,
                start_stage=self.stage.currentData())
        greek = corpus == "n1904"
        parsing = self.kind.currentData() == "grammar"
        plan_id = self.plan.currentData() if self.plan_radio.isChecked() and not parsing else None
        if plan_id:
            languages, pos, rank_min, rank_max = list(CORPUS_LANGUAGES[corpus]), None, None, None
        else:
            languages = (["Greek"] if greek else
                         [l for l, cb in (("Hebrew", self.hebrew), ("Aramaic", self.aramaic))
                          if cb.isChecked()])
            pos = checked_values(self.pos)
            rank_min = self.rank_min.value() - 1 if self.rank_min.value() > 1 else None
            rank_max = self.rank_max.value() - 1 if self.rank_max.value() < MAX_RANK else None
            if not languages:
                raise ValueError("Choose Hebrew or Aramaic.")
            if pos == []:
                raise ValueError("Choose at least one part of speech.")
        passages = self.books.passages()       # raises ValueError for bad chapter input
        test = self.test.ticked()
        if parsing and not test:
            raise ValueError("Choose at least one feature to test.")
        return DeckConfig(
            kind=self.kind.currentData(), test=test,
            verb_classes=checked_values(self.classes), states=checked_values(self.states),
            plan_id=plan_id, corpus=corpus, languages=languages, pos=pos,
            rank_min=rank_min, rank_max=rank_max,
            stems=None if greek else checked_values(self.stems),
            tenses=checked_values(self.tenses),
            voices=checked_values(self.voices) if greek else None,
            moods=checked_values(self.moods) if greek else None,
            suffix=self.suffix.currentData() if self._suffix_used else "any", passages=passages,
            common_only=self._common_used and self.common.currentData(),
            include_lex=self.deck.config.include_lex if self.deck else [],
            exclude_lex=self.deck.config.exclude_lex if self.deck else [],
            split_stems=self.split.isChecked() and not greek and not parsing,
            general_gloss=(self.general.isChecked() and not self.split.isChecked() and not greek
                           and not parsing),
            gloss_language=self.gloss.currentText(),
            new_per_day=self.new_per_day.value(), max_reviews_per_day=self.max_reviews.value(),
            desired_retention=round(self.retention.value(), 2),
            max_interval=self.max_interval.value() or None,
            answer_mode=self.mode.currentData(), show_lexeme=self.show_lex.isChecked(),
            show_translation=self.show_translation.isChecked(),
        )

    def _auto_name(self) -> str:
        """The name of a deck that isn't given one, or '' if it needs one."""
        kind = self.kind.currentData()
        if kind == "script":
            return "Greek letters" if self.corpus_id == "n1904" else "Hebrew letters"
        if kind == "grammar":
            return self._grammar_name()
        return self.plan.currentText().rsplit(" (", 1)[0] if self.plan_radio.isChecked() else ""

    def _grammar_name(self) -> str:
        """'Hebrew grammar', with a number if there is one already."""
        language = ("Greek" if self.corpus_id == "n1904" else
                    "Hebrew" if self.hebrew.isChecked() else "Aramaic")
        name, n = f"{language} grammar", 2
        while decks.get_deck(self.store, name) is not None:
            name, n = f"{language} grammar ({n})", n + 1
        return name

    def _split_toggled(self, on: bool) -> None:
        self.general.setEnabled(not on)
        if on:
            self.general.setChecked(False)

    def card_count(self) -> int:
        return len(decks.deck_cards(self.store.con, self.config()))

    def update_count(self) -> None:
        """Count the deck's words in the background, so the dialog never freezes."""
        try:
            cfg = self.config()
        except ValueError as exc:
            self.count.setText(f'<span style="color:{C.bad}">{exc}</span>')
            return
        self._generation += 1
        self.count.setText("Counting words…")
        QThreadPool.globalInstance().start(
            _CountTask(self.store, cfg, self._generation, self._count_signals))

    def _count_done(self, generation: int, result) -> None:
        if generation != self._generation:
            return                                  # settings changed since; a newer count follows
        if isinstance(result, Exception):
            self.count.setText(f'<span style="color:{C.bad}">Could not count the words: {result}</span>')
        else:
            noun = {"script": "cards", "grammar": "forms"}.get(self.kind.currentData(), "words")
            self.count.setText(f"{result} {noun} in this deck")

    def save(self) -> None:
        name = self.name.text().strip() or self._auto_name()
        if not name:
            QMessageBox.warning(self, "Name missing", "Please give the deck a name.")
            self._opening = self.deck is None          # where the name is asked
            self._step_changed()
            self.name.setFocus()
            return
        try:
            cfg = self.config()
        except ValueError as exc:
            QMessageBox.warning(self, "Deck settings", str(exc))
            return
        if self.card_count() == 0:
            QMessageBox.warning(self, "Empty deck", "No words match these settings.")
            return
        existing = decks.get_deck(self.store, name)
        if existing and (not self.deck or existing.deck_id != self.deck.deck_id):
            QMessageBox.warning(self, "Name in use", f"There is already a deck called “{name}”.")
            return
        if self.deck:
            self.deck.name, self.deck.config = name, cfg
            decks.update_deck(self.store, self.deck)
        else:
            self.deck = decks.create_deck(self.store, name, cfg)
        self.accept()
