"""Statistics screen: progress, coverage of the text, history, forecast, FSRS fitting."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QMessageBox, QProgressBar, QPushButton, QScrollArea,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import decks, optimize, stats
from ..decks import CORPORA
from ..session import fsrs_parameters
from ..store import Store
from .charts import BarChart
from .theme import C


def tile(value: str, label: str, tip: str, compact: bool = False) -> QFrame:
    """A figure with its label: large and on two lines, or compact on one line."""
    box = QFrame()
    box.setObjectName("tileCompact" if compact else "tile")
    if compact:
        v = QHBoxLayout(box)
        v.setContentsMargins(10, 3, 10, 3)
        v.setSpacing(6)
    else:
        v = QVBoxLayout(box)
    big = QLabel(value)
    big.setObjectName("tileValueCompact" if compact else "tileValue")
    small = QLabel(label)
    small.setObjectName("muted")
    v.addWidget(big)
    v.addWidget(small)
    if compact:
        v.addStretch()
    box.setToolTip(tip)
    return box


def heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("subtitle")
    return label


def subheading(text: str) -> QLabel:
    """A heading inside a block."""
    label = QLabel(f"<b>{text}</b>")
    label.setContentsMargins(0, 8, 0, 0)
    return label


CORPUS_TEXT = {"bhsa": "the Hebrew Bible", "n1904": "the Greek New Testament"}


MATURE_TIP = (f"<b>Mature</b>: learned words with an interval of {stats.MATURE_DAYS} days or more. "
              "You have recalled them several times with growing gaps: your solid vocabulary.")
YOUNG_TIP = (f"<b>Young</b>: learned words with an interval under {stats.MATURE_DAYS} days. "
             "You know them, but the memory is still being consolidated.")


class StackedBar(QWidget):
    """One bar: mature (dark), young (light) and the rest (track), 2 px apart."""

    def __init__(self, mature: float, young: float, total: float, parent=None):
        super().__init__(parent)
        self.mature, self.young, self.total = mature, young, max(total, 1)
        self.setFixedHeight(10)
        self.setMinimumWidth(80)
        self.setToolTip(f"Mature {mature} · young {young} · of {total}")

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        w, h = self.width(), self.height()
        p.setBrush(QColor(C.track))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        x = 0.0
        for value, colour in ((self.mature, QColor(C.series)), (self.young, QColor(C.young))):
            if value <= 0:
                continue
            seg = max(w * value / self.total, 2)
            p.setBrush(colour)
            p.drawRoundedRect(QRectF(x, 0, min(seg, w - x), h), h / 2, h / 2)
            x += seg + 2                        # 2 px gap between the segments
        p.end()


def legend() -> QWidget:
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    for colour, label, tip in ((QColor(C.series), f"Mature ({stats.MATURE_DAYS}+ days)", MATURE_TIP),
                               (QColor(C.young), "Young", YOUNG_TIP)):
        swatch = QLabel()
        swatch.setFixedSize(12, 12)
        swatch.setStyleSheet(f"background: {colour.name()}; border-radius: 3px;")
        text = QLabel(label)
        for part in (swatch, text):
            part.setToolTip(tip)
        row.addWidget(swatch)
        row.addWidget(text)
        row.addSpacing(12)
    row.addStretch()
    return w


def progress_table(headers: list[str], rows: list[tuple[str, int, int, int]],
                   unit: str = "", notes: list[str] | None = None) -> QTableWidget:
    """Rows of (name, mature, young, total) with a two-part bar per row; the numbers
    (and the row's note) are shown when the mouse is over the row."""
    table = QTableWidget(len(rows), 2)
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.NoSelection)
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
    table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
    for r, (name, mature, young, total) in enumerate(rows):
        table.setItem(r, 0, QTableWidgetItem(name))
        holder = QWidget()
        h = QHBoxLayout(holder)
        h.setContentsMargins(8, 0, 8, 0)
        h.addWidget(StackedBar(mature, young, total))
        table.setCellWidget(r, 1, holder)
        known = mature + young
        if total:
            text = (f"{100 * known / total:.1f}% (mature {100 * mature / total:.1f}%)" if unit == "%"
                    else f"{known} of {total} ({mature} mature)")
        else:
            text = "–"
        if notes:
            text += f"\n{notes[r]}"
        table.item(r, 0).setToolTip(text)
        holder.setToolTip(text)
    table.setFixedHeight(min(table.verticalHeader().length() + table.horizontalHeader().height() + 4,
                             420))
    return table


def overview_tiles(store: Store, compact: bool = False, corpus: str | None = None) -> QWidget:
    """The row of overview figures (shared by the deck list and the statistics), for all
    your words or for one corpus.

    The deck list uses the compact form, so the decks themselves stay in focus."""
    s = stats.summary(store, corpus=corpus)
    tiles = QGridLayout()
    tiles.setContentsMargins(0, 0, 0, 0)
    if compact:
        tiles.setHorizontalSpacing(6)

    def pct(x):
        return f"{100 * x:.0f}%" if x is not None else "–"
    for i, t in enumerate([
        tile(str(s.mature), "mature words", MATURE_TIP, compact),
        tile(str(s.young), "young words", YOUNG_TIP, compact),
        tile(str(s.learning), "in learning", "Words met recently or forgotten, still in short steps.",
             compact),
        tile(str(s.reviews_today), "reviews today", "Answers given today (the day starts at 04:00).",
             compact),
        tile("–" if s.retention_30d is None else f"{pct(s.retention_young)} · {pct(s.retention_mature)}",
             "remembered: young · mature",
             "Share of reviews in the last 30 days that you remembered, for young and for "
             f"mature words (a review counts as mature if the word had gone {stats.MATURE_DAYS} "
             f"days or more since its previous review). All together: {pct(s.retention_30d)}.",
             compact),
        tile(f"{s.streak_days} d", "study streak", "Days in a row with at least one review.", compact),
    ]):
        tiles.addWidget(t, 0, i)
    holder = QWidget()
    holder.setObjectName("overview")
    holder.setLayout(tiles)
    return holder


class FitWorker(QObject):
    done = Signal(object)

    def __init__(self, data, current):
        super().__init__()
        self.data, self.current = data, current

    def run(self) -> None:
        try:
            self.done.emit(optimize.fit(self.data, self.current))
        except Exception as exc:     # report rather than crash the app
            self.done.emit(exc)


def corpora_in_database(store: Store) -> list[str]:
    return [c for c in CORPORA if store.books(c)]


# The language of each text: the statistics are ordered by language.
LANGUAGE_OF = {"bhsa": "Hebrew", "n1904": "Greek"}


def language_title(corpus: str) -> str:
    """'Hebrew · Hebrew Bible (BHSA)', the name of the text in a lighter weight."""
    return f'{LANGUAGE_OF[corpus]} <span style="font-weight:400;">· {CORPORA[corpus]}</span>'


def reading_figures(s: stats.ReadingSummary) -> QLabel:
    cards = "1 card" if s.learned == 1 else f"{s.learned} cards"
    figures = QLabel(f"{cards} learned ({s.mature} mature) · {s.learning} in learning · "
                     f"{s.reviews_30d} reviews in the last 30 days")
    figures.setObjectName("muted")
    figures.setWordWrap(True)
    return figures


def grammar_figures(s: stats.GrammarSummary) -> QLabel:
    forms = "1 form" if s.learned == 1 else f"{s.learned} forms"
    decks_text = "1 deck" if len(s.decks) == 1 else f"{len(s.decks)} decks"
    figures = QLabel(f"{forms} learned ({s.mature} mature) · {s.learning} in learning · "
                     f"{decks_text} · {s.reviews_30d} reviews in the last 30 days")
    figures.setObjectName("muted")
    figures.setWordWrap(True)
    return figures


def grammar_share_text(s: stats.GrammarSummary) -> str:
    return "learned in your grammar deck" if len(s.decks) == 1 else "learned, the average of your grammar decks"


def vocabulary_figures(store: Store, corpus: str, s: stats.Summary) -> QLabel:
    n_decks = sum(1 for d in decks.list_decks(store)                  # word decks only
                  if d.config.corpus == corpus and d.config.kind == "vocabulary")
    reviews_30 = sum(n for _, n in stats.reviews_per_day(store, 30, corpus=corpus, reading=False))
    words = "1 word" if s.learned == 1 else f"{s.learned} words"
    decks_text = "1 deck" if n_decks == 1 else f"{n_decks} decks"
    figures = QLabel(f"{words} learned ({s.mature} mature) · {s.learning} in learning · "
                     f"{decks_text} · {reviews_30} reviews in the last 30 days")
    figures.setObjectName("muted")
    figures.setWordWrap(True)
    return figures


def share_line(name: str, share: float, mature: float, of_what: str) -> QLabel:
    """'Reading 46.9% of the cards learned · 8.0% mature' (`name` may be empty)."""
    name = f"<b>{name}</b> &nbsp;" if name else ""
    return QLabel(
        f'{name}<span style="font-size:18pt; font-weight:600;">{100 * share:.1f}%</span>'
        f' {of_what} <span style="color:{C.muted};">· {100 * mature:.1f}% mature</span>')


class LanguageCard(QFrame):
    """A brief overview of one language: a bar for learning to read it, one for its grammar
    and one for the vocabulary of its text (each only once begun), with a button to the
    details of them all."""

    def __init__(self, store: Store, corpus: str, reading: stats.ReadingSummary,
                 grammar: stats.GrammarSummary, words: stats.Summary, on_details, parent=None):
        super().__init__(parent)
        self.setObjectName("tile")
        self.corpus = corpus
        title = QLabel(language_title(corpus))
        title.setObjectName("subtitle")
        self.details = QPushButton("Details ›")
        self.details.setToolTip(f"Detailed statistics for {LANGUAGE_OF[corpus]}")
        self.details.clicked.connect(lambda: on_details(corpus))
        top = QHBoxLayout()
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.details)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(14, 10, 14, 12)
        self.box.addLayout(top)

        self.reading_bar = self.grammar_bar = self.vocabulary_bar = None
        if reading.started:
            self.reading_bar = StackedBar(reading.mature, reading.learned - reading.mature,
                                          reading.total)
            self._add("Reading", reading.learned / reading.total, reading.mature / reading.total,
                      "of the cards learned", self.reading_bar, reading_figures(reading))
        if grammar.started:
            if reading.started:
                self.box.addSpacing(8)
            share, mature = grammar.share, grammar.mature_share
            self.grammar_bar = StackedBar(100 * mature, 100 * (share - mature), 100)
            self.grammar_bar.setToolTip(f"Mature {100 * mature:.1f}% · young {100 * (share - mature):.1f}%")
            self._add("Grammar", share, mature, grammar_share_text(grammar),
                      self.grammar_bar, grammar_figures(grammar))
        if words.started:
            if reading.started or grammar.started:
                self.box.addSpacing(8)
            cov = stats.coverage_detail(store, corpus)
            self.vocabulary_bar = StackedBar(cov.mature, cov.known - cov.mature, cov.words)
            self._add("Vocabulary", cov.share, cov.mature_share,
                      f"of {CORPUS_TEXT[corpus]} learned", self.vocabulary_bar,
                      vocabulary_figures(store, corpus, words))

    def _add(self, name: str, share: float, mature: float, of_what: str,
             bar: StackedBar, figures: QLabel) -> None:
        self.box.addWidget(share_line(name, share, mature, of_what))
        self.box.addWidget(bar)
        self.box.addWidget(figures)


def page_header(title_text: str, back_text: str, on_back) -> tuple[QHBoxLayout, QLabel]:
    back = QPushButton(back_text)
    back.setFlat(True)
    back.clicked.connect(on_back)
    title = QLabel(title_text)
    title.setObjectName("title")
    header = QHBoxLayout()
    header.addWidget(back)
    header.addWidget(title)
    header.addStretch()
    return header, title


class ScrollPage(QWidget):
    """A page with a fixed header and a scrolling body that is rebuilt by refresh()."""

    def __init__(self, title_text: str, back_text: str, parent=None):
        super().__init__(parent)
        header, self.title = page_header(title_text, back_text, self._back)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 8, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.body)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.addLayout(header)
        layout.addWidget(scroll, 1)

    def _back(self) -> None:
        self.finished.emit()

    def clear(self) -> QVBoxLayout:
        while self.body_layout.count():
            widget = self.body_layout.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)          # gone at once, not only when Qt next idles
                widget.deleteLater()
        return self.body_layout


def charts(lay: QVBoxLayout, store: Store, corpus: str | None = None,
           heading=heading) -> None:
    lay.addWidget(heading("Reviews in the last 30 days"))
    history = BarChart("reviews")
    history.set_data(stats.reviews_per_day(store, 30, corpus=corpus))
    lay.addWidget(history)
    lay.addWidget(heading("Reviews due in the next 30 days"))
    fc = BarChart("reviews due")
    fc.set_data(stats.forecast(store, 30, corpus=corpus))
    lay.addWidget(fc)


class StatsPage(ScrollPage):
    """Overview: your figures, a card per text, and your reviews over the last and next 30 days."""

    finished = Signal()
    details_requested = Signal(str)     # corpus

    def __init__(self, store: Store, parent=None):
        super().__init__("Statistics", "← Decks", parent)
        self.store = store
        self.cards: list[LanguageCard] = []

    def refresh(self) -> None:
        lay = self.clear()
        lay.addWidget(overview_tiles(self.store))

        # A card for each language studied. Languages not begun are left out, so the page
        # stays short as languages are added.
        lay.addWidget(heading("Your languages"))
        self.cards = []
        for corpus in corpora_in_database(self.store):
            reading = stats.reading_summary(self.store, corpus)
            grammar = stats.grammar_summary(self.store, corpus)
            words = stats.summary(self.store, corpus=corpus)
            if reading.started or grammar.started or words.started:
                self.cards.append(LanguageCard(self.store, corpus, reading, grammar, words,
                                               self.details_requested.emit))
                lay.addWidget(self.cards[-1])
        if not self.cards:
            none = QLabel("Nothing studied yet. Make a deck to begin.")
            none.setObjectName("muted")
            lay.addWidget(none)

        charts(lay, self.store)

        lay.addWidget(heading("Personal scheduling"))
        self.scheduling = SchedulingSection(self.store)
        lay.addWidget(self.scheduling)
        lay.addStretch()


class CorpusStatsPage(ScrollPage):
    """Detailed statistics for one language, in blocks: the stages of learning to read it,
    its grammar decks, the vocabulary of its text (figures, books, decks), and all its
    reviews over the last and next 30 days. The first three only once begun."""

    finished = Signal()

    def __init__(self, store: Store, parent=None):
        super().__init__("", "← Statistics", parent)
        self.store = store
        self.corpus = "bhsa"

    def show_corpus(self, corpus: str) -> None:
        self.corpus = corpus
        self.title.setText(language_title(corpus))
        self.refresh()

    def refresh(self) -> None:
        lay = self.clear()
        lay.setSpacing(12)
        lay.addWidget(legend())
        self.blocks: dict[str, QFrame] = {}
        reading = stats.reading_summary(self.store, self.corpus)
        if reading.started:
            self._reading(self._block("Reading"), reading)
        grammar = stats.grammar_summary(self.store, self.corpus)
        if grammar.started:
            self._grammar(self._block("Grammar"), grammar)
        words = stats.summary(self.store, corpus=self.corpus)
        if words.started:
            self._vocabulary(self._block("Vocabulary"), words)
        charts(self._block("Last and next 30 days"), self.store, self.corpus, heading=subheading)
        lay.addStretch()

    def _block(self, name: str) -> QVBoxLayout:
        """A titled block on the page; returns the layout to fill."""
        box = QFrame()
        box.setObjectName("tile")
        v = QVBoxLayout(box)
        v.setContentsMargins(14, 10, 14, 12)
        v.addWidget(heading(name))
        self.blocks[name] = box
        self.body_layout.addWidget(box)
        return v

    def _reading(self, lay: QVBoxLayout, s: stats.ReadingSummary) -> None:
        lay.addWidget(share_line("", s.learned / s.total, s.mature / s.total, "of the cards learned"))
        lay.addWidget(reading_figures(s))
        lay.addWidget(progress_table(
            ["Stage", "Cards learned"],
            [(f"{p.stage}. {p.name.capitalize()}", p.mature, p.young, p.total) for p in s.stages]))

    def _grammar(self, lay: QVBoxLayout, s: stats.GrammarSummary) -> None:
        lay.addWidget(share_line("", s.share, s.mature_share, grammar_share_text(s)))
        lay.addWidget(grammar_figures(s))
        lay.addWidget(subheading("Decks"))
        lay.addWidget(progress_table(
            ["Deck", "Forms learned, by how often they occur"],
            [(p.name, p.coverage.mature, p.coverage.known - p.coverage.mature, p.coverage.words)
             for p in s.decks], unit="%",
            notes=[f"{p.learned} of {p.total} forms learned ({p.mature} mature)" for p in s.decks]))

    def _vocabulary(self, lay: QVBoxLayout, s: stats.Summary) -> None:
        corpus = self.corpus
        cov = stats.coverage_detail(self.store, corpus)
        lay.addWidget(share_line("", cov.share, cov.mature_share,
                                 f"of the words in {CORPUS_TEXT[corpus]} belong to words you have learned"))
        lay.addWidget(vocabulary_figures(self.store, corpus, s))

        lay.addWidget(subheading("Books"))
        books = stats.coverage_by_book(self.store, corpus=corpus)
        lay.addWidget(progress_table(["Book", "Known words in the text"],
                                     [(b.book, b.mature, b.known - b.mature, b.words)
                                      for b in books], unit="%"))

        lay.addWidget(subheading("Decks"))
        progress = [stats.deck_progress(self.store, d) for d in decks.list_decks(self.store)
                    if d.config.corpus == corpus and d.config.kind == "vocabulary"]
        if progress:
            lay.addWidget(progress_table(["Deck", "Words learned"],
                                         [(p.name, p.mature, p.young, p.total) for p in progress]))
        else:
            none = QLabel("No decks")
            none.setObjectName("muted")
            lay.addWidget(none)


class SchedulingSection(QWidget):
    """Fitting FSRS to the user's own answers (or going back to the defaults),
    shown at the bottom of the statistics overview."""

    def __init__(self, store: Store, parent=None):
        super().__init__(parent)
        self.store = store
        self._thread: QThread | None = None
        explain = QLabel(
            "FSRS can be fitted to your own answers, so that intervals match how quickly "
            f"<i>you</i> forget. This needs at least {optimize.MIN_REVIEWS} reviews; the "
            "fitted parameters are only used if they predict your answers better.")
        explain.setWordWrap(True)
        explain.setObjectName("muted")
        self.fit_status = QLabel(optimize.status(store))
        self.fit_status.setWordWrap(True)
        self.fit_btn = QPushButton("Fit to my answers")
        n = optimize.total_reviews(store)
        self.fit_btn.setEnabled(n >= optimize.MIN_REVIEWS)
        if n < optimize.MIN_REVIEWS:
            self.fit_btn.setToolTip(f"{n} of {optimize.MIN_REVIEWS} reviews so far.")
        self.fit_btn.clicked.connect(self.fit)
        self.reset_btn = QPushButton("Use default parameters")
        self.reset_btn.setEnabled(fsrs_parameters(store) is not None)
        self.reset_btn.clicked.connect(self.reset_parameters)
        row = QHBoxLayout()
        row.addWidget(self.fit_btn)
        row.addWidget(self.reset_btn)
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(explain)
        layout.addWidget(self.fit_status)
        layout.addLayout(row)

    def fit(self) -> None:
        data = optimize.training_data(self.store)
        self.fit_btn.setEnabled(False)
        self.fit_status.setText("Fitting… this can take a little while.")
        self._thread = QThread(self)
        self._worker = FitWorker(data, fsrs_parameters(self.store))
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.done.connect(self._fitted)
        self._worker.done.connect(self._thread.quit)
        self._thread.start()

    def _fitted(self, result) -> None:
        if isinstance(result, Exception):
            QMessageBox.warning(self, "Fitting failed", str(result))
        else:
            optimize.apply(self.store, result)
            QMessageBox.information(self, "Personal scheduling", result.message)
        self.fit_status.setText(optimize.status(self.store))
        self.reset_btn.setEnabled(fsrs_parameters(self.store) is not None)

    def reset_parameters(self) -> None:
        optimize.reset(self.store)
        self.fit_status.setText(optimize.status(self.store))
        self.reset_btn.setEnabled(False)
