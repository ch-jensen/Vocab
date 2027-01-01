"""Smoke tests for the desktop UI (run without showing windows)."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt                              # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel              # noqa: E402

from vocab import decks                                    # noqa: E402
from vocab.decks import DeckConfig, Passage                # noqa: E402
from vocab.store import DEFAULT_BHSA_DB, Store             # noqa: E402

pytestmark = pytest.mark.skipif(not DEFAULT_BHSA_DB.exists(), reason="run build_db.py first")


@pytest.fixture(scope="module")
def app():
    from vocab.gui.app import VocabApplication
    return QApplication.instance() or VocabApplication([])


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "user.sqlite") as s:
        yield s


def test_home_lists_decks(app, store):
    from vocab.gui.app import MainWindow
    decks.create_deck(store, "Frequency", DeckConfig(plan_id="hebrew-frequency"))
    win = MainWindow(store)
    assert len(win.home.cards) == 1
    card = win.home.cards[0]
    assert card.name.text() == "Frequency" and card.language == "Hebrew"
    assert card.pill.text() == "Hebrew Bible" and "Hebrew" in card.pill.toolTip()
    sheet = card.pill.styleSheet()                       # balanced braces: Qt can parse it
    assert sheet.count("{") == sheet.count("}") == 1
    assert card.figures["new"].text() == "10"


def test_typed_study_flow(app, store):
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "Verbs", DeckConfig(pos=["verb"], rank_max=40, new_per_day=2))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    assert page.item.key.lex_id == "hbo:>MR["
    assert "<span" in page.clause.text()           # target word highlighted
    page.answer.setText("say")
    page._enter()                                  # submit
    assert "Correct" in page.feedback.text()
    assert page.controls.currentIndex() == 3
    page._enter()                                  # next
    assert page.item.key.lex_id != "hbo:>MR["
    page.answer.setText("xyz")
    page._enter()
    assert "✗" in page.feedback.text()
    assert store.con.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 2


def test_self_graded_flow(app, store):
    from fsrs import Rating
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "Self", DeckConfig(plan_id="hebrew-frequency",
                                                       answer_mode="self", new_per_day=1))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    assert page.controls.currentIndex() == 1
    page.rate(Rating.Good)                          # ignored before the answer is shown
    assert store.con.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0
    page._enter()                                   # show answer
    assert page.controls.currentIndex() == 2
    assert "min" in page.rate_buttons[Rating.Again].text()
    first = page.item
    page.rate(Rating.Good)
    assert store.con.execute("SELECT rating FROM reviews").fetchone()[0] == Rating.Good
    assert page.item is None or page.item is not first     # straight on, no Next step
    assert page.controls.currentIndex() != 3


def test_deck_editor_creates_deck(app, store):
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.custom_radio.setChecked(True)
    dlg.name.setText("Jonah")
    dlg.books.set_all(False)
    dlg.books.set_book("Jona")
    cfg = dlg.config()
    assert cfg.plan_id is None
    assert [(p.book, p.chapter_from, p.chapter_to) for p in cfg.passages] == [("Jona", None, None)]
    assert 0 < dlg.card_count() < 600
    dlg.save()
    saved = decks.get_deck(store, "Jonah")
    assert saved is not None and saved.config == cfg


def test_deck_editor_chapters_per_book(app, store):
    from vocab.decks import Passage
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.custom_radio.setChecked(True)
    dlg.name.setText("Primeval history and Exodus")
    dlg.books.set_all(False)
    dlg.books.set_book("Genesis", "1-11; 37–50")
    dlg.books.set_book("Exodus", "1-15")
    dlg.books.set_book("Jona")                      # whole book
    cfg = dlg.config()
    assert cfg.passages == [Passage("Genesis", 1, 11), Passage("Genesis", 37, 50),
                            Passage("Exodus", 1, 15), Passage("Jona")]
    n = dlg.card_count()
    dlg.save()
    # Reopening shows the same chapters per book.
    again = DeckEditor(store, decks.get_deck(store, "Primeval history and Exodus"))
    texts = {again.books._books[r][0]: again.books.edits[r].text()
             for r in range(len(again.books.edits))
             if again.books.table.item(r, 0).checkState() == Qt.Checked}
    assert texts == {"Genesis": "1–11; 37–50", "Exodus": "1–15", "Jona": ""}
    assert again.config() == cfg and again.card_count() == n


def test_deck_editor_bad_chapters(app, store):
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.custom_radio.setChecked(True)
    dlg.books.set_all(False)
    dlg.books.set_book("Jona", "3-9")               # Jonah has 4 chapters
    with pytest.raises(ValueError, match="Jonah"):
        dlg.config()
    dlg.update_count()
    assert "chapters 1–4" in dlg.count.text()
    dlg.books.set_all(False)
    with pytest.raises(ValueError, match="at least one book"):
        dlg.config()


def test_deck_editor_all_books_means_no_restriction(app, store):
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    assert dlg.config().passages is None
    dlg.books.set_book("Genesis", "1-50")           # all chapters: still the whole Bible
    assert dlg.config().passages is None


def test_deck_editor_round_trip(app, store):
    from vocab.gui.deck_editor import DeckEditor
    # pos in the order the editor lists them
    cfg = DeckConfig(pos=["subs", "verb"], rank_min=10, rank_max=500, stems=["qal", "piel"],
                     tenses=["wayq"], suffix="without", split_stems=True, gloss_language="Danish",
                     new_per_day=15, answer_mode="self", show_lexeme=True)
    deck = decks.create_deck(store, "Mixed", cfg)
    assert DeckEditor(store, deck).config() == cfg


def test_return_key_shows_feedback(app, store):
    """A real Return key press in the answer box must show feedback, not skip ahead."""
    from PySide6.QtTest import QTest
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "Keys", DeckConfig(pos=["verb"], rank_max=40, new_per_day=2))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    first = page.item
    QTest.keyClicks(page.answer, "say")
    QTest.keyClick(page.answer, Qt.Key_Return)
    assert page.item is first                       # still on the same word
    assert page.controls.currentIndex() == 3
    assert "Correct" in page.feedback.text()
    QTest.keyClick(page.next_btn, Qt.Key_Return)    # Return again: next word
    assert page.item is not first
    assert page.feedback.text() == ""


def test_return_key_self_graded(app, store):
    from PySide6.QtTest import QTest
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "SelfKeys", DeckConfig(plan_id="hebrew-frequency",
                                                           answer_mode="self", new_per_day=2))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    first = page.item
    QTest.keyClick(page.show_btn, Qt.Key_Return)    # show answer
    assert page.controls.currentIndex() == 2 and page.item is first
    QTest.keyClick(page.rate_buttons[next(iter(page.rate_buttons))], Qt.Key_3)
    assert page.item is not first                   # rating goes straight to the next word
    assert page.controls.currentIndex() == 1 and page.feedback.text() == ""


def test_finished_for_now_screen(app, store):
    from fsrs import Rating
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "Done", DeckConfig(plan_id="hebrew-frequency",
                                                       answer_mode="self", new_per_day=1))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    page._enter()                       # show answer
    page.rate(Rating.Again)             # due again in 1 minute; nothing else is due
    assert page.item is None
    assert page.done.isVisibleTo(page)
    assert "Finished for now" in page.done_title.text()
    assert "1 word" in page.done_text.text()
    assert not page.continue_btn.isEnabled()
    assert page.wait_timer.isActive()
    page._learning_due()                # what the timer does after a minute
    assert page.continue_btn.isEnabled()


def test_counts_bar_and_tooltips(app, store):
    from fsrs import Rating
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "Bar", DeckConfig(plan_id="hebrew-frequency",
                                                      answer_mode="self", new_per_day=3))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    page._enter()
    page.rate(Rating.Again)                         # wrong: returns in 1 minute
    bar = page.counts
    assert bar.learning.text() == "0 (+1) learning"
    assert bar.new.text() == "2 new"
    assert "later today" in bar.learning.toolTip() and bar.due.toolTip()
    win.show_home()
    assert win.home.cards[0].figures["learning"].text() == "0 (+1)"
    assert win.home.cards[0].figures["learning"].toolTip() == bar.learning.toolTip()


def test_stats_page(app, store):
    from fsrs import Rating
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "S", DeckConfig(plan_id="hebrew-frequency", new_per_day=2))
    win = MainWindow(store)
    win.start_study(deck)
    win.study.session.rate(win.study.item, Rating.Easy)     # graduate 'and'
    win.show_stats()
    texts = " ".join(w.text() for w in win.stats.body.findChildren(type(win.study.feedback)))
    assert "0 mature words" in texts and "1 young words" in texts   # a new word just graduated
    assert "% " in texts or "%</span>" in texts           # coverage hero
    assert not win.stats.scheduling.fit_btn.isEnabled()      # too few reviews to fit
    assert "Default FSRS parameters" in win.stats.scheduling.fit_status.text()


def test_gloss_dialog_from_study(app, store):
    from vocab.gui.app import MainWindow
    from vocab.gui.gloss_dialog import GlossDialog
    deck = decks.create_deck(store, "G", DeckConfig(pos=["verb"], rank_max=40, new_per_day=1))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    page.answer.setText("speak")
    page._enter()
    assert "✗" in page.feedback.text()
    assert "edit-gloss" in page.facts.text()
    dlg = GlossDialog(store, "hbo:>MR[", "English")
    assert dlg.fields["default"].text() == "say"           # the gloss in use, ready to edit
    assert not dlg.resets["default"].isEnabled()           # nothing to reset yet
    assert "qal" in dlg.fields
    dlg.fields["default"].setText("say, speak")
    assert dlg.resets["default"].isEnabled()
    dlg.save()
    assert store.glosses("hbo:>MR[", "English")["default"] == "say, speak"
    # Saving the built-in text again removes the user's own entry.
    dlg2 = GlossDialog(store, "hbo:>MR[", "English")
    assert dlg2.fields["default"].text() == "say, speak"
    dlg2.resets["default"].click()                        # Reset: the built-in gloss again
    assert dlg2.fields["default"].text() == "say"
    dlg2.save()
    assert store.con.execute("SELECT COUNT(*) FROM user_glosses").fetchone()[0] == 0
    dlg3 = GlossDialog(store, "hbo:>MR[", "English")       # an empty field: built-in too
    dlg3.fields["default"].clear()
    dlg3.save()
    assert store.glosses("hbo:>MR[", "English")["default"] == "say"


def test_bar_chart_scale():
    from vocab.gui.charts import nice_max
    assert [nice_max(v) for v in (0, 1, 3, 7, 12, 180, 999)] == [1, 1, 5, 10, 20, 200, 1000]


def test_export_and_import_deck_from_home(app, store, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from vocab.gui.app import MainWindow
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: shown.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: shown.append(a[2]))
    decks.create_deck(store, "Jonah", DeckConfig(passages=[Passage("Jona", 1, 2)]))
    win = MainWindow(store)
    path = tmp_path / "jonah.vocabdeck"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    win.home.export_deck()
    assert path.exists() and "progress is not included" in shown[-1]
    result = win.home.import_deck_file(str(path))
    assert result.deck.name == "Jonah (2)"
    assert len(win.home.cards) == 2
    assert win.home.selected_deck().name == "Jonah (2)"
    bad = tmp_path / "bad.vocabdeck"
    bad.write_text("{}", encoding="utf-8")
    assert win.home.import_deck_file(str(bad)) is None and "not a Vocab deck" in shown[-1]


def test_deck_editor_semicolon_example(app, store):
    from vocab.decks import Passage
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.custom_radio.setChecked(True)
    dlg.books.set_all(False)
    dlg.books.set_book("Genesis", "1-3; 11; 45-48")
    assert dlg.config().passages == [Passage("Genesis", 1, 3), Passage("Genesis", 11, 11),
                                     Passage("Genesis", 45, 48)]
    assert dlg.card_count() > 0


def test_deck_file_opened_from_finder(app, store, tmp_path, monkeypatch):
    """macOS delivers double-clicked files as FileOpen events, also before the window exists."""
    from PySide6.QtGui import QFileOpenEvent
    from vocab.gui.app import MainWindow, VocabApplication
    if not isinstance(app, VocabApplication):
        pytest.skip("another QApplication was created first")
    opened = []
    win = MainWindow(store)
    monkeypatch.setattr(win.home, "import_deck_file", lambda path: opened.append(path))
    app.window, app.pending = None, []
    path = str(tmp_path / "shared.vocabdeck")
    assert app.event(QFileOpenEvent(path))           # before the window: queued
    assert app.event(QFileOpenEvent(str(tmp_path / "notes.txt")))   # other files: ignored
    assert app.pending == [path] and opened == []
    app.set_window(win)
    app.processEvents()
    assert opened == [path] and app.pending == []
    app.window = None


def test_deck_editor_counts_in_background(app, store):
    """The word count runs on a worker thread; only the newest result is shown."""
    import time
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.custom_radio.setChecked(True)
    dlg.books.set_all(False)
    dlg.books.set_book("Genesis", "1-3")
    dlg.update_count()
    first = dlg._generation
    dlg.books.set_book("Jona")
    dlg.update_count()                                  # supersedes the first count
    assert dlg.count.text() == "Counting words…"
    expected = dlg.card_count()
    deadline = time.time() + 30
    while "words in this deck" not in dlg.count.text() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert dlg.count.text() == f"{expected} words in this deck"
    dlg._count_done(first, 1)                            # a stale result is ignored
    assert dlg.count.text() == f"{expected} words in this deck"


def test_about_window(app):
    from vocab import __version__
    from vocab.gui.about import AboutDialog
    dlg = AboutDialog()
    assert [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())] == \
        ["About", "How studying works", "Licence"]
    text = [dlg.tabs.widget(i).toPlainText() for i in range(dlg.tabs.count())]
    assert "flash card approach" in text[0] and "such as Anki" in text[0] and "BHSA" in text[0]
    assert "Again" in text[1] and "your usual time" in text[1] and "21 days" in text[1]
    assert "Christian Canu Højgaard" in text[2] and "CC BY-NC 4.0" in text[2]
    assert "ETCBC" in text[2]


def test_current_group_underlined(app, store):
    from fsrs import Rating
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "U", DeckConfig(plan_id="hebrew-frequency",
                                                    answer_mode="self", new_per_day=1))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    assert page.counts.current() == "new"
    assert page.counts.new.font().underline() and not page.counts.due.font().underline()
    page._enter()
    page.rate(Rating.Again)                     # nothing else due: finished for now
    assert page.item is None and page.counts.current() is None
    from datetime import datetime, timedelta, timezone
    page.session.clock = lambda: datetime.now(timezone.utc) + timedelta(minutes=2)
    page.next_card()
    assert page.item is not None and page.counts.current() == "learning"


def test_streak_and_week_bar_on_deck_list(app, store):
    from fsrs import Rating
    from vocab.gui.app import MainWindow
    from vocab.gui.home import ProgressBarStrip
    deck = decks.create_deck(store, "O", DeckConfig(plan_id="hebrew-frequency", new_per_day=2))
    win = MainWindow(store)
    bar = win.home.overview
    assert isinstance(bar, ProgressBarStrip)
    assert "0 days" in bar.streak.text() and "Study streak" in bar.streak.text()
    assert ">0</span>" in bar.learned.text() and "0 mature" in bar.learned.text()
    assert ">0</span>" in bar.total.text()
    assert len(bar.chart.data) == 7 and sum(n for _, n in bar.chart.data) == 0
    win.start_study(deck)
    win.study.session.rate(win.study.item, Rating.Easy)     # one review today
    win.show_home()                                          # back on the deck list: refreshed
    bar = win.home.overview
    assert "1 day<" in bar.streak.text()
    assert ">1</span>" in bar.learned.text() and ">1</span>" in bar.total.text()
    assert bar.chart.data[-1][1] == 1 and ">1</span>" in bar.week_label.text()
    assert len(win.home.findChildren(ProgressBarStrip)) == 1      # no duplicates
    bar.stats_btn.click()                                     # Statistics › opens the statistics
    assert win.pages.currentWidget() is win.stats


def test_deck_editor_greek(app, store):
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.corpus.setCurrentIndex(dlg.corpus.findData("n1904"))
    assert dlg.plan.currentData() == "greek-frequency"
    assert dlg.voices.count() > 0 and dlg.moods.count() > 0 and dlg.stems.count() == 0
    assert dlg.books._books[0][1] == "Matthew"
    assert "Swahili" in [dlg.gloss.itemText(i) for i in range(dlg.gloss.count())]
    dlg.gloss.setCurrentText("Danish")
    dlg.name.setText("NT Greek")
    cfg = dlg.config()
    assert (cfg.corpus, cfg.plan_id, cfg.languages, cfg.gloss_language) == \
        ("n1904", "greek-frequency", ["Greek"], "Danish")
    dlg.save()
    saved = decks.get_deck(store, "NT Greek")
    again = DeckEditor(store, saved)
    assert again.config() == saved.config and not again.corpus.isEnabled()


def test_study_greek_left_to_right(app, store):
    from vocab.gui.app import MainWindow
    from vocab.gui.study import clause_html
    deck = decks.create_deck(store, "G", DeckConfig(corpus="n1904", plan_id="greek-frequency",
                                                    languages=["Greek"], answer_mode="self"))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    assert 'dir="ltr"' in clause_html(page.item)
    assert "Greek" in page.clause.font().families()[0] or "SBL Greek" in page.clause.font().families()
    page._enter()                                       # show answer and facts
    assert "New Testament" in page.facts.text()


def test_stats_overview_and_details(app, store):
    from fsrs import Rating
    from PySide6.QtWidgets import QLabel, QPushButton
    from vocab.gui.app import MainWindow
    from vocab.gui.charts import BarChart
    win = MainWindow(store)
    win.show_stats()
    assert win.stats.cards == []                                 # nothing studied
    assert "Nothing studied yet" in " ".join(l.text() for l in win.stats.body.findChildren(QLabel))

    greek = decks.create_deck(store, "NT", DeckConfig(corpus="n1904", plan_id="greek-frequency",
                                                      languages=["Greek"], new_per_day=2))
    win.start_study(greek)
    win.study.session.rate(win.study.item, Rating.Easy)         # ὁ learned
    win.show_stats()
    # Only the languages studied, and only what of them: Greek vocabulary.
    assert [c.corpus for c in win.stats.cards] == ["n1904"]
    labels = [l.text() for l in win.stats.body.findChildren(QLabel)]
    assert "Hebrew" not in " ".join(labels)
    greek_card = win.stats.cards[0]
    greek_text = " ".join(l.text() for l in greek_card.findChildren(QLabel))
    assert greek_card.vocabulary_bar is not None and greek_card.reading_bar is None
    assert "Greek New Testament (Nestle 1904)" in greek_text     # the text beside the language
    assert "Vocabulary" in greek_text and "Reading" not in greek_text
    assert "of the Greek New Testament learned" in greek_text and "1 word learned" in greek_text and "1 deck" in greek_text
    # The overview has no per-book table; the details do.
    assert "Matthew" not in " ".join(labels)
    greek_card.details.click()
    assert win.pages.currentWidget() is win.corpus_stats
    title = win.corpus_stats.title.text()
    assert title.startswith("Greek ") and "Greek New Testament (Nestle 1904)" in title
    assert list(win.corpus_stats.blocks) == ["Vocabulary", "Last and next 30 days"]
    from PySide6.QtWidgets import QTableWidget
    tables = win.corpus_stats.body.findChildren(QTableWidget)
    assert tables[0].item(0, 0).text() == "Matthew" and tables[0].rowCount() == 27
    assert tables[1].item(0, 0).text() == "NT"                   # only this text's decks
    win.corpus_stats.finished.emit()                              # ← Statistics
    assert win.pages.currentWidget() is win.stats

    # Hebrew reading begun: a card for Hebrew, before Greek, with one bar for reading.
    reading = decks.create_deck(store, "Letters", DeckConfig(kind="script", new_per_day=2))
    win.start_study(reading)
    win.study.session.rate(win.study.item, Rating.Easy)          # alef learned
    win.show_stats()
    assert [c.corpus for c in win.stats.cards] == ["bhsa", "n1904"]
    card = win.stats.cards[0]
    assert card.reading_bar is not None and card.vocabulary_bar is None
    text = " ".join(l.text() for l in card.findChildren(QLabel))
    assert "of the cards learned" in text and "1 card learned (0 mature)" in text
    assert "Letters" not in text                                  # the stages: in the details

    # The details: the four stages; no vocabulary, as none is begun.
    def details():
        card = win.stats.cards[0]
        assert len(card.findChildren(QPushButton)) == 1          # one button for both
        card.details.click()
        return win.corpus_stats.body.findChildren(QTableWidget), list(win.corpus_stats.blocks)
    tables, blocks = details()
    assert len(tables) == 1 and tables[0].rowCount() == 4
    assert tables[0].item(0, 0).text() == "1. Letters"
    assert tables[0].columnCount() == 2                           # the numbers: on hover
    assert tables[0].cellWidget(0, 1).toolTip() == "1 of 28 (0 mature)"
    assert blocks == ["Reading", "Last and next 30 days"]

    # Hebrew words too: both bars on one card, and the stages before the vocabulary.
    words = decks.create_deck(store, "Words", DeckConfig(plan_id="hebrew-frequency", new_per_day=2))
    win.start_study(words)
    win.study.session.rate(win.study.item, Rating.Easy)
    win.show_stats()
    card = win.stats.cards[0]
    assert len(win.stats.cards) == 2 and card.reading_bar is not None and card.vocabulary_bar is not None
    assert "1 deck" in " ".join(l.text() for l in card.findChildren(QLabel))   # not the reading deck
    tables, blocks = details()
    assert [t.item(0, 0).text() for t in tables] == ["1. Letters", "Genesis", "Words"]
    assert blocks == ["Reading", "Vocabulary", "Last and next 30 days"]
    text = " ".join(l.text() for l in win.corpus_stats.blocks["Vocabulary"].findChildren(QLabel))
    assert "1 word learned (0 mature) · 0 in learning · 1 deck · 1 reviews" in text
    assert "study streak" not in text                             # a line like Reading's, no tiles
    lay, frames = win.corpus_stats.body_layout, list(win.corpus_stats.blocks.values())
    assert [lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget() in frames] == frames
    # The 30 days count the reviews of the language, reading and vocabulary; not Greek.
    history = win.corpus_stats.blocks["Last and next 30 days"].findChildren(BarChart)[0]
    assert sum(n for _, n in history.data) == 2


def test_stats_per_corpus_engine(store):
    from datetime import datetime, timezone
    from vocab import stats
    for lex in ("grc:καί", "hbo:W"):
        store.con.execute("INSERT INTO cards (lex_id, stem, state, due, last_review, created_at) "
                          "VALUES (?, '*', 2, '2030-01-01T04:00:00.000+00:00', "
                          "'2029-12-01T04:00:00.000+00:00', '2026-01-01T00:00:00.000+00:00')", (lex,))
    store.con.commit()
    now = datetime(2029, 12, 15, tzinfo=timezone.utc)
    assert stats.summary(store, now).learned == 2
    assert stats.summary(store, now, corpus="n1904").learned == 1
    assert stats.summary(store, now, corpus="n1904").mature == 1          # 31-day interval
    assert sum(n for _, n in stats.forecast(store, 30, now, corpus="bhsa")) == 1


def test_deck_cards_select_and_study(app, store):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from vocab.gui.app import MainWindow
    decks.create_deck(store, "A Hebrew", DeckConfig(plan_id="hebrew-frequency"))
    decks.create_deck(store, "B Greek", DeckConfig(corpus="n1904", plan_id="greek-frequency",
                                                   languages=["Greek"]))
    win = MainWindow(store)
    home = win.home
    assert [c.deck.name for c in home.cards] == ["A Hebrew", "B Greek"]
    assert [c.language for c in home.cards] == ["Hebrew", "Greek"]
    assert [c.pill.text() for c in home.cards] == ["Hebrew Bible", "Greek NT"]
    assert home.selected_deck().name == "A Hebrew" and home.cards[0].property("selected")
    QTest.mouseClick(home.cards[1], Qt.LeftButton)              # click a card: selects it
    assert home.selected_deck().name == "B Greek"
    assert home.cards[1].property("selected") and not home.cards[0].property("selected")
    QTest.keyClick(home, Qt.Key_Up)                              # arrow keys move the selection
    assert home.selected_deck().name == "A Hebrew"
    home.cards[1].study_btn.click()                              # Study › on a card studies that deck
    assert win.pages.currentWidget() is win.study and win.study.deck_label.text() == "B Greek"
    win.show_home()
    QTest.keyClick(home, Qt.Key_Return)                          # Enter studies the selected deck
    assert win.study.deck_label.text() == "A Hebrew"


def test_study_button_disabled_when_nothing_to_study(app, store):
    from fsrs import Rating
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from vocab.gui.app import MainWindow
    decks.create_deck(store, "Busy", DeckConfig(plan_id="hebrew-frequency", new_per_day=5))
    done = decks.create_deck(store, "Done", DeckConfig(plan_id="aramaic-frequency",
                                                       languages=["Hebrew", "Aramaic"],
                                                       answer_mode="self", new_per_day=1))
    win = MainWindow(store)
    win.start_study(done)
    win.study._enter()
    win.study.rate(Rating.Again)                 # the day's only new word, back in 1 minute
    win.show_home()
    home = win.home
    busy, finished = home.cards
    assert busy.study_btn.isEnabled() and busy.has_work
    assert not finished.study_btn.isEnabled() and not finished.has_work
    assert "come back at" in finished.study_btn.toolTip()
    home.select_deck(done.deck_id)
    QTest.keyClick(home, Qt.Key_Return)          # Enter does nothing for a finished deck
    assert win.pages.currentWidget() is home
    QTest.mouseDClick(finished, Qt.LeftButton)   # nor does a double-click
    assert win.pages.currentWidget() is home


def test_new_deck_card(app, store, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from vocab.gui import home as home_mod
    from vocab.gui.app import MainWindow
    opened = []
    monkeypatch.setattr(home_mod.DeckEditor, "exec", lambda self: opened.append(self) or 0)
    win = MainWindow(store)
    home = win.home
    assert home.cards == [] and home.new_card.isVisibleTo(home)          # no decks: just the card
    from PySide6.QtWidgets import QLabel
    assert "most common words" in " ".join(l.text() for l in home.new_card.findChildren(QLabel))
    QTest.mouseClick(home.new_card, Qt.LeftButton)                       # opens the deck editor
    assert len(opened) == 1 and opened[0].windowTitle() == "New deck"
    decks.create_deck(store, "D", DeckConfig(plan_id="hebrew-frequency"))
    home.refresh()
    layout = home.cards_layout
    assert layout.itemAt(0).widget() is home.cards[0] and layout.itemAt(1).widget() is home.new_card
    from PySide6.QtWidgets import QPushButton
    texts = {b.text() for b in home.findChildren(QPushButton)}
    assert not texts & {"New deck…", "Edit…", "Delete", "Export…", "Import…"}   # no bottom row
    assert "Import deck…" in texts


def test_deck_card_menu(app, store, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from vocab.gui import home as home_mod
    from vocab.gui.app import MainWindow
    decks.create_deck(store, "First", DeckConfig(plan_id="hebrew-frequency"))
    decks.create_deck(store, "Second", DeckConfig(corpus="n1904", plan_id="greek-frequency",
                                                  languages=["Greek"]))
    edited = []
    monkeypatch.setattr(home_mod.DeckEditor, "exec", lambda self: edited.append(self.deck.name) or 0)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    path = tmp_path / "second.vocabdeck"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    win = MainWindow(store)
    home = win.home
    first, second = home.cards
    assert home.selected_deck().name == "First"
    assert [a.text() for a in second.more_btn.menu().actions() if a.text()] ==         ["Edit…", "Export…", "Delete…"]
    second.actions_["edit"].trigger()                  # acts on that card's deck, not the selection
    assert edited == ["Second"]
    second.actions_["export"].trigger()
    assert path.exists()
    second.actions_["delete"].trigger()
    assert [c.deck.name for c in home.cards] == ["First"]


def test_deck_editor_can_be_made_small(app, store):
    """The tabs scroll, so the editor fits small screens and can be resized freely."""
    from vocab.gui.deck_editor import DeckEditor
    for cfg in (DeckConfig(plan_id="hebrew-frequency"),
                DeckConfig(corpus="n1904", plan_id="greek-frequency", languages=["Greek"])):
        dlg = DeckEditor(store, decks.create_deck(store, cfg.corpus, cfg))
        hint = dlg.minimumSizeHint()
        assert hint.width() <= 600 and hint.height() <= 400, hint
        screen = dlg.screen().availableGeometry()
        assert dlg.height() <= screen.height() and dlg.width() <= screen.width()


def test_interval_text_in_study_days():
    """Within today: minutes or hours; a later study day (from 04:00): days."""
    from datetime import datetime, timedelta, timezone
    from vocab.gui.common import interval_text
    utc = timezone.utc
    now = datetime(2026, 11, 30, 13, 0, tzinfo=utc)             # the study day began at 04:00
    tomorrow = datetime(2026, 12, 1, 4, 0, tzinfo=utc)           # Good: 04:00 tomorrow
    assert interval_text(tomorrow, now, utc) == "1 day"          # not "15 h"
    assert interval_text(now + timedelta(minutes=10), now, utc) == "10 min"
    assert interval_text(now + timedelta(hours=5), now, utc) == "5 h"
    assert interval_text(datetime(2026, 12, 1, 2, 0, tzinfo=utc), now, utc) == "13 h"  # before 04:00
    assert interval_text(datetime(2026, 12, 4, 4, 0, tzinfo=utc), now, utc) == "4 days"
    late = datetime(2026, 11, 30, 23, 30, tzinfo=utc)
    assert interval_text(tomorrow, late, utc) == "1 day"         # also late in the evening
    assert interval_text(datetime(2027, 3, 1, 4, 0, tzinfo=utc), now, utc) == "3 months"
    assert interval_text(datetime(2027, 1, 15, 4, 0, tzinfo=utc), now, utc) == "1.5 months"
    assert interval_text(datetime(2027, 12, 1, 4, 0, tzinfo=utc), now, utc) == "1 year"
    assert interval_text(datetime(2028, 6, 1, 4, 0, tzinfo=utc), now, utc) == "1.5 years"


def test_deck_editor_verses(app, store):
    from vocab.decks import Passage
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.custom_radio.setChecked(True)
    dlg.name.setText("Eden and Abram")
    dlg.books.set_all(False)
    dlg.books.set_book("Genesis", "2:4-3:24; 12:1-9")
    dlg.books.set_book("Jona", "1:1-16")
    cfg = dlg.config()
    assert cfg.passages == [Passage("Genesis", 2, 3, 4, None), Passage("Genesis", 12, 12, None, 9),
                            Passage("Jona", 1, 1)]                    # 1:16 is the last verse
    dlg.save()
    again = DeckEditor(store, decks.get_deck(store, "Eden and Abram"))
    texts = {again.books._books[r][0]: again.books.edits[r].text()
             for r in range(len(again.books.edits))
             if again.books.table.item(r, 0).checkState() == Qt.Checked}
    assert texts == {"Genesis": "2:4–3:24; 12:1–9", "Jona": "1"}   # all of chapter 1
    assert again.config() == cfg
    bad = DeckEditor(store, None)
    bad.custom_radio.setChecked(True)
    bad.books.set_all(False)
    bad.books.set_book("Jona", "1:20")                # Jonah 1 has 16 verses
    with pytest.raises(ValueError, match="verses 1–16"):
        bad.config()


def test_home_refreshes_itself(app, store):
    from datetime import UTC, datetime, timedelta
    from fsrs import Rating
    from vocab.gui.app import MainWindow
    from vocab.store import ts
    deck = decks.create_deck(store, "Auto", DeckConfig(plan_id="hebrew-frequency",
                                                       answer_mode="self", new_per_day=3))
    win = MainWindow(store)
    win.start_study(deck)
    win.study._enter()
    win.study.rate(Rating.Again)                    # wrong: returns in 1 minute
    win.show_home()
    win.show()
    home = win.home
    assert home.cards[0].figures["learning"].text() == "0 (+1)"
    # The interval asked for; remainingTime() may be 5% off, as Qt's coarse timers are.
    assert home.timer.isActive() and 30_000 < home.timer.interval() <= 61_000
    # The minute passes: the word is due, and the page shows it without being told.
    store.con.execute("UPDATE cards SET due = ? WHERE state IN (1, 3)",
                      (ts(datetime.now(UTC) - timedelta(seconds=1)),))
    home.auto_refresh()
    assert home.cards[0].figures["learning"].text() == "1"
    # Nothing in learning later today: wait for the next study day, at most 15 minutes.
    assert home.next_change_ms() <= 15 * 60 * 1000
    win.close()


def test_study_ahead_from_finished_screen(app, store):
    from fsrs import Rating
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "Ahead", DeckConfig(plan_id="hebrew-frequency",
                                                        answer_mode="self", new_per_day=1))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    first = page.item.key
    page._enter()
    page.rate(Rating.Again)                         # back in 1 minute
    page.next_card()
    assert page.item is None                        # finished for now
    assert not page.ahead_link.isHidden() and "Study it now" in page.ahead_link.text()
    page.ahead_link.linkActivated.emit("ahead")
    assert page.item is not None and page.item.key == first
    assert page.done.isHidden()
    win.close()


def test_congratulations_has_no_study_ahead(app, store):
    from fsrs import Rating
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "Done", DeckConfig(plan_id="hebrew-frequency",
                                                       answer_mode="self", new_per_day=1))
    win = MainWindow(store)
    win.start_study(deck)
    win.study._enter()
    win.study.rate(Rating.Easy)                     # learned: not back today
    win.study.next_card()
    assert win.study.done_title.text() == "Congratulations!"
    assert win.study.ahead_link.isHidden()
    win.close()



def test_gloss_dialog_verb_without_general(app, store):
    from vocab.gui.gloss_dialog import GlossDialog

    def own():
        return {r[0]: r[1] for r in store.con.execute("SELECT stem, gloss FROM user_glosses")}

    dlg = GlossDialog(store, "hbo:ZR<[", "Danish")       # glosses for qal, pual, hif only
    general, qal, nif = (dlg.fields[s] for s in ("default", "qal", "nif"))
    assert general.text() == "så" and not dlg.resets["default"].isEnabled()     # from qal
    assert nif.text() == "" and nif.placeholderText() == "same as General: så"
    dlg.save()
    assert own() == {}                                   # nothing of the user's own

    qal.setText("så, udså")                              # General follows the stem it comes from
    assert general.text() == "så, udså"
    dlg.save()
    assert own() == {"qal": "så, udså"}

    dlg = GlossDialog(store, "hbo:ZR<[", "Danish")
    general, qal, nif = (dlg.fields[s] for s in ("default", "qal", "nif"))
    general.setText("sprede frø")                        # the user's own General stays put
    qal.setText("så")
    assert general.text() == "sprede frø"
    assert nif.placeholderText() == "same as General: sprede frø"
    dlg.save()
    assert own() == {"default": "sprede frø"}
    dlg = GlossDialog(store, "hbo:ZR<[", "Danish")
    dlg.resets["default"].click()
    assert dlg.fields["default"].text() == "så"
    dlg.save()
    assert own() == {}


def test_deck_editor_general_gloss(app, store):
    from vocab.gui.deck_editor import DeckEditor
    from vocab.gui.gloss_dialog import GlossDialog
    assert not DeckEditor(store, None).general.isChecked()              # off by default
    deck = decks.create_deck(store, "General", DeckConfig(pos=["verb"], general_gloss=True))
    dlg = DeckEditor(store, deck)
    assert dlg.general.isChecked() and dlg.config().general_gloss
    dlg.split.setChecked(True)                                    # the two exclude each other
    assert not dlg.general.isEnabled()
    assert dlg.config().split_stems and not dlg.config().general_gloss
    dlg.split.setChecked(False)
    assert dlg.general.isEnabled()
    notes = [w.text() for w in GlossDialog(store, "hbo:BW>[", "Danish", general=True).findChildren(QLabel)]
    assert any("uses the General gloss for all stems" in text for text in notes)


def test_translation_is_shown_with_the_answer(app, store):
    from vocab.gui.app import MainWindow
    from vocab.gui.deck_editor import DeckEditor
    from vocab.gui.study import translation_html
    assert "bold;\">a &amp; b</span> c" in translation_html("a & b c", [(0, 5)])
    cfg = DeckConfig(plan_id="hebrew-frequency-no-names", answer_mode="self", new_per_day=1,
                     passages=[Passage("Genesis", 1, 1)])
    deck = decks.create_deck(store, "T", cfg)
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    assert page.item.translation and page.translation.isHidden()      # not before the answer
    page._enter()
    assert not page.translation.isHidden() and "(BSB)" in page.translation.text()
    win.show()
    app.processEvents()
    assert page.reference.y() < page.translation.y() < page.feedback.y() < page.facts.y()
    assert page.controls.y() >= page.scroll.geometry().bottom()           # the buttons come last
    assert page.item.voc_lex_utf8 in page.feedback.text() and page.lexeme_hint.isHidden()
    win.hide()
    page.next_card()
    assert page.translation.isHidden()
    dlg = DeckEditor(store, deck)
    assert dlg.show_translation.isChecked()                            # on by default
    dlg.show_translation.setChecked(False)
    deck.config = dlg.config()
    assert not deck.config.show_translation
    decks.update_deck(store, deck)
    win.start_study(decks.create_deck(store, "U", DeckConfig(
        pos=["verb"], answer_mode="self", show_translation=False)))
    page._enter()
    assert page.translation.isHidden()


def test_result_screen_is_short(app, store):
    from vocab.gui.app import MainWindow
    win = MainWindow(store)
    win.start_study(decks.create_deck(store, "R", DeckConfig(pos=["verb"], rank_max=40, new_per_day=3)))
    page = win.study
    page.answer.setText("xyz <b>")
    page._enter()
    assert "✗ Wrong" in page.feedback.text() and "you wrote: xyz &lt;b&gt;" in page.feedback.text()
    facts = page.facts.text()
    assert "stems:" not in facts and facts.count("<br>") == 1         # the word; what happens next
    assert "in the Hebrew Bible" in facts and "next time in" in facts
    page.next_card()
    page._enter()
    assert "✗ No answer" in page.feedback.text()


def test_long_clause_is_not_cut_off(app, store, monkeypatch):
    from vocab import session
    from vocab.gui.app import MainWindow
    clause = store.con.execute("SELECT clause_id FROM bhsa.words WHERE node < 10000000 "
                               "GROUP BY clause_id ORDER BY COUNT(*) DESC").fetchone()[0]
    node = store.con.execute("SELECT MIN(node) FROM bhsa.words WHERE clause_id = ?", (clause,)).fetchone()[0]
    monkeypatch.setattr(session, "choose_occurrence", lambda *a, **k: node)
    win = MainWindow(store)
    win.resize(800, 500)
    win.show()
    win.start_study(decks.create_deck(store, "L", DeckConfig(plan_id="hebrew-frequency")))
    page = win.study
    page._enter()
    for _ in range(3):
        app.processEvents()
    assert page.clause.height() >= page.clause.heightForWidth(page.clause.width())
    assert page.scroll.verticalScrollBar().maximum() > 0
    assert not page.feedback.visibleRegion().isEmpty()            # the gloss is in view
    assert page.feedback.visibleRegion().boundingRect().height() == page.feedback.height()
    size = page.clause.font().pointSize()
    page.next_card()
    for _ in range(3):
        app.processEvents()
    assert page.clause.font().pointSize() == size == 30           # whatever the length
    assert page.scroll.verticalScrollBar().value() == 0           # the next question from the top
    assert page.answer.visibleRegion().boundingRect().height() == page.answer.height()
    win.close()


def test_maximum_interval_in_deck_editor(app, store):
    from vocab.gui.deck_editor import DeckEditor
    deck = decks.create_deck(store, "M", DeckConfig(plan_id="hebrew-frequency"))
    dlg = DeckEditor(store, deck)
    assert dlg.max_interval.text() == "No limit" and dlg.config().max_interval is None
    dlg.max_interval.setValue(1)
    assert dlg.max_interval.text() == "1 day"
    dlg.max_interval.setValue(30)
    assert dlg.max_interval.text() == "30 days" and dlg.config().max_interval == 30
    dlg.corpus.setCurrentIndex(dlg.corpus.findData("n1904"))       # kept when the text changes
    assert dlg.config().corpus == "n1904" and dlg.config().max_interval == 30


def test_gloss_dialog_uses_the_font_of_the_study_page(app, store):
    from PySide6.QtWidgets import QLabel
    from vocab.gui.common import text_font
    from vocab.gui.gloss_dialog import GlossDialog
    for lex_id in ("hbo:DBR/", "grc:λόγος"):
        lex = store.lexeme(lex_id)
        word = next(w for w in GlossDialog(store, lex_id, "English").findChildren(QLabel)
                    if w.text() == lex["voc_lex_utf8"])
        assert word.font().families() == text_font(lex["language"], 24).families()


def test_writing_card_with_letter_buttons(app, store):
    """A writing card: a syllable coloured in its word, to transliterate; the special
    letters can be typed with the buttons below the answer box, and only the exact
    transliteration counts."""
    from vocab.gui.app import MainWindow
    deck = decks.create_deck(store, "bhsa", DeckConfig(kind="script", start_stage=3))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    item = page.item
    assert item.sp == "syllable" and not page.syllable.isHidden() and not page.word.isHidden()
    assert item.expected == [item.gloss] and item.voc_lex_utf8 in page.word.text()
    keys = page.script_keys["Hebrew"]
    assert not keys.isHidden()
    # The special letters come from the buttons, the others from the keyboard.
    for ch in item.gloss:
        if ch in keys.buttons:
            keys.buttons[ch].click()
        else:
            page.answer.insert(ch)
    assert page.answer.text() == item.gloss
    page._enter()
    assert "Correct" in page.feedback.text()


def test_sign_keys_type_every_special_letter():
    from vocab.gui import script_keys as sk
    for language, keys in (("Hebrew", sk.HEBREW_KEYS), ("Greek", sk.GREEK_KEYS)):
        for sign, _name in filter(None, keys):
            text = ""
            for key in sk.keys_for(language, sign).split():
                old, new = sk.typed(language, text, key) or ("", key)
                text = text[:len(text) - len(old)] + new
            assert text == sign, (language, sign)
    assert sk.typed("Hebrew", "s", "=") == ("s", "š")          # + without Shift
    assert sk.typed("Hebrew", "kol", "-") is None              # maqaf
    assert sk.typed("Greek", "", "c") is None                  # χ is ch
    assert sk.typed("Greek", "E", "-") == ("E", "Ē")


def test_shortcuts_window(app, store):
    from vocab.gui.app import MainWindow
    from vocab.gui.script_keys import HEBREW_KEYS, ScriptKeys
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QLineEdit
    win = MainWindow(store)
    next(a for a in win.findChildren(QAction) if a.text() == "&Keyboard shortcuts").trigger()
    dlg = win.shortcuts
    assert dlg.isVisible() and not dlg.isModal()               # may stay open while studying
    studying, hebrew, greek = (dlg.tabs.widget(i).toPlainText() for i in range(3))
    assert "Esc" in studying and "Again" in studying
    assert all(key[0] in hebrew and key[1] in hebrew for key in HEBREW_KEYS if key)
    assert "u ," in hebrew and "o - ," in greek
    dlg.close()
    # The keys of a button are shown on mouseover only.
    keys = ScriptKeys("Hebrew", QLineEdit())
    assert "u ," in keys.buttons["ə"].toolTip() and "vocal shewa" in keys.buttons["ə"].toolTip()
    assert [w.text() for w in keys.findChildren(QLabel)] == ["consonants", "vowels"]


def test_sign_keys_in_the_answer_box(app):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit
    from vocab.gui.script_keys import ScriptKeys

    def type_(language, text):
        box = QLineEdit()
        keys = ScriptKeys(language, box)
        keys.show()
        QTest.keyClicks(box, text)
        return box, keys

    for text, result in {"da-b-a-r": "dāḇār", "s+a-lo+m": "šālôm", "'a,s+er": "ʾăšer",
                         "cal": "ʿal", "bu,re-'s+i+t-": "bərēʾšîṯ", "'e,lo-hi+m": "ʾĕlōhîm",
                         "kol-": "kol-"}.items():
        assert type_("Hebrew", text)[0].text() == result
    assert type_("Greek", "to-,")[0].text() == "tǭ"
    assert type_("Greek", "Mo-y:")[0].text() == "Mōÿ"
    assert type_("Greek", "ch")[0].text() == "ch"
    box, keys = type_("Hebrew", "ap-")
    QTest.keyClick(box, Qt.Key_Backspace)                      # p̄ is two characters
    assert box.text() == "a"
    box.setText("dabar")
    box.setCursorPosition(2)
    QTest.keyClicks(box, "-")                                  # in the middle of a word
    assert box.text() == "dābar" and box.cursorPosition() == 2
    box.clear()
    keys.hide()                                                # a letter's name: plain keys
    QTest.keyClicks(box, "chet")
    assert box.text() == "chet"


def test_reading_deck_in_editor_and_study(app, store):
    from vocab.gui.app import MainWindow
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.corpus.setCurrentIndex(dlg.corpus.findData("n1904"))
    dlg.kind.setCurrentIndex(dlg.kind.findData("script"))
    assert [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())] == ["Study"]
    # Only the stages that exist can be chosen.
    stages = dlg.stage.model()
    assert dlg.stage.currentData() == 1 and stages.rowCount() == 4
    assert [stages.item(i).isEnabled() for i in range(4)] == [True, True, True, True]
    cfg = dlg.config()
    assert cfg.kind == "script" and cfg.start_stage == 1 and dlg.card_count() == 25 + 11 + 3 + 300
    dlg.save()                                       # no name: a name is given
    deck = decks.get_deck(store, "Greek letters")
    assert deck is not None and deck.config == cfg
    assert not DeckEditor(store, deck).kind.isEnabled()

    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    assert page.item.is_script and "letter" in page.answer.placeholderText()
    assert page.lexeme_hint.isHidden() and page.clause.isHidden() and not page.word.isHidden()
    assert page.word.text() == page.item.clause[0].form and not page.word.coloured_path().isEmpty()
    page.answer.setText("alpha")
    page._enter()
    assert "Correct" in page.feedback.text() and "alpha · a" in page.feedback.text()
    assert "Edit gloss" not in page.facts.text() and "New Testament" in page.facts.text()


def test_script_word_colours_only_the_mark(app):
    from vocab.gui.common import text_font
    from PySide6.QtGui import QFontDatabase
    from vocab.gui.common import HEBREW_FONTS
    from vocab.gui.script_word import glyph_paths
    has_hebrew_font = bool(set(HEBREW_FONTS) & set(QFontDatabase.families()))
    # The whole letter, the hireq alone, a breathing alone (also on a capital).
    for language, text, segments in (("Hebrew", "בִּי", [(0, 4, "")]),
                                      ("Hebrew", "בִּי", [(0, 4, "\u05b4")]),
                                      ("Greek", "ὁ", [(0, 1, "\u0314")]),
                                      ("Greek", "Ἰη", [(0, 1, "\u0313")])):
        plain, coloured, bounds = glyph_paths(text, text_font(language, 40), segments)
        # (Without the fonts, as on CI, the glyphs are boxes; the split is still made.)
        assert not coloured.isEmpty() and bounds.width() > 0
        if text == "בִּי" and has_hebrew_font:
            assert plain.isEmpty() != bool(segments[0][2])     # the bet is black only with marks

    # A letter with two signs in one glyph (ἂ, Ἢ): only the one asked about is coloured.
    from vocab.gui.common import GREEK_FONTS
    from vocab.gui.script_word import _area
    if set(GREEK_FONTS) & set(QFontDatabase.families()):
        font = text_font("Greek", 40)
        for text in ("ἂ", "Ἢ", "Ἦ"):
            _, breathing, _ = glyph_paths(text, font, [(0, 1, "\u0313")])
            _, accent, _ = glyph_paths(text, font, [(0, 1, "\u0300\u0342")])
            _, both, _ = glyph_paths(text, font, [(0, 1, "\u0313\u0300\u0342")])
            assert 0 < _area(breathing) < 0.8 * _area(both)
            assert 0 < _area(accent) < 0.8 * _area(both)


def test_ask_ai_after_an_answer(app, store, monkeypatch):
    from PySide6.QtGui import QDesktopServices, QGuiApplication
    from vocab.gui.app import MainWindow
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    deck = decks.create_deck(store, "Verbs", DeckConfig(pos=["verb"], rank_max=40))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    assert page.ask_btn.isHidden()                       # not before the answer
    page.answer.setText("run")
    page._enter()
    assert not page.ask_btn.isHidden() and page.controls.currentIndex() == 3
    assert page.ask_btn.text() == "Explain this card" and not page.ask_btn.icon().isNull()
    asked = []
    monkeypatch.setattr(page.ask_btn, "showMenu", lambda: asked.append(1))
    page.ask_btn.click()                                 # the first time: which chat?
    assert asked and not opened
    page.chat_actions["chatgpt"].trigger()
    assert opened == ["https://chatgpt.com/"] and "Paste it in ChatGPT," in page.ask_note.text()
    text = QGuiApplication.clipboard().text()
    from vocab.gui.common import stem_label                   # (the word shown is chosen at random)
    assert "I wrote: run (wrong)" in text and f"verb, {stem_label(page.item.stem)}" in text and page.item.voc_lex_utf8 in text
    page.ask_btn.click()                                 # remembered
    assert len(opened) == 2
    page.chat_actions["copy"].trigger()                  # only copies
    assert len(opened) == 2 and "copied" in page.ask_note.text()
    page._enter()                                        # the next card starts afresh
    assert page.ask_btn.isHidden() and page.ask_note.text() == ""


def test_ask_ai_when_rating_yourself(app, store):
    from PySide6.QtGui import QGuiApplication
    from vocab.gui.app import MainWindow
    store.set_meta("ai_chat", "copy")
    deck = decks.create_deck(store, "Self", DeckConfig(plan_id="hebrew-frequency", answer_mode="self"))
    win = MainWindow(store)
    win.start_study(deck)
    page = win.study
    assert page.ask_btn.isHidden()
    page.reveal()
    page.ask_btn.click()
    text = QGuiApplication.clipboard().text()
    assert "Lexeme:" in text and "I wrote" not in text and "didn't know" not in text
    assert page.controls.currentIndex() == 2             # still to be rated


def test_ask_ai_questions(store):
    from vocab.gui.ask_ai import parsing, question
    from vocab.session import StudySession

    def ask(cfg, answer):
        session = StudySession(store, decks.create_deck(store, f"{cfg.kind} {cfg.corpus} {cfg.start_stage}", cfg))
        item = session.next_item()
        return item, question(store, item, answer, session.answer(item, answer, 3000).result,
                              cfg.gloss_language)

    item, text = ask(DeckConfig(kind="script", start_stage=2), "x")
    assert f"The correct answer is: {item.gloss}" in text and "ḇ ḡ ḏ ḵ p̄ ṯ" in text
    assert "which reading rule I missed" in text
    item, text = ask(DeckConfig(kind="script", start_stage=4), "")
    assert "I didn't know the answer." in text and "easiest to miss" in text and "two or three short sentences" in text
    _, text = ask(DeckConfig(kind="script", corpus="n1904"), "zeta")
    assert "New Testament Greek" in text and "tell it from the one I named" in text
    _, text = ask(DeckConfig(pos=["subs"], gloss_language="Danish"), "x")
    assert "Please answer in Danish." in text
    # Genesis 1:1 bara, and a Greek participle.
    assert parsing(store.word(3)) == "verb, qal, qatal (perfect), 3rd person, masculine, singular"
    node = store.con.execute("SELECT node FROM bhsa.words WHERE mood = 'participle' AND tense = 'aorist' "
                             "AND voice = 'passive' ORDER BY node LIMIT 1").fetchone()[0]
    assert parsing(store.word(node)).startswith("verb, aorist, passive, participle, ")


def test_order_of_the_decks(app, store):
    """Decks are moved by dragging; the order is kept."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from vocab.gui.app import MainWindow
    for name in "CABD":
        decks.create_deck(store, name, DeckConfig(plan_id="hebrew-frequency", passages=[decks.Passage("Jona")]))
    win = MainWindow(store)
    win.resize(900, 700)
    win.show()
    app.processEvents()
    home = win.home

    def names():
        app.processEvents()
        shown = [c.deck.name for c in sorted(home.cards, key=lambda c: c.y())]
        assert shown == [c.deck.name for c in home.cards] == [d.name for d in home._decks]
        return "".join(shown)

    def saved():
        return "".join(d.name for d in decks.list_decks(store))
    assert names() == "ABCD" == saved()                                  # by name at first

    def mouse(card, kind, y, buttons=Qt.LeftButton):
        """The mouse at a height in the list."""
        at = QPointF(home.deck_list.mapToGlobal(home.deck_list.rect().topLeft())) + QPointF(200, y)
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        app.sendEvent(card, QMouseEvent(kind, card.mapFromGlobal(at), at, button, buttons, Qt.NoModifier))
    a, d = home.cards[0], home.cards[3]
    middle = lambda card: card.geometry().center().y()
    mouse(a, QEvent.MouseButtonPress, middle(a))
    mouse(a, QEvent.MouseMove, middle(a) + 2)                            # not yet a drag
    assert not a.dragging
    mouse(a, QEvent.MouseMove, middle(home.cards[2]) + 3)
    assert a.dragging and names() == "BCAD" and saved() == "ABCD"
    home.auto_refresh()                                                  # not while dragging
    assert home.cards[2] is a
    mouse(a, QEvent.MouseMove, middle(home.cards[1]) - 3)
    assert names() == "BACD"
    mouse(a, QEvent.MouseButtonRelease, middle(a), Qt.NoButton)
    assert not a.dragging and not home.drag_timer.isActive() and saved() == "BACD"
    assert home.selected_deck().name == "A"
    mouse(d, QEvent.MouseButtonPress, middle(d))                         # up, beyond the top
    mouse(d, QEvent.MouseMove, -50)
    mouse(d, QEvent.MouseButtonRelease, -50, Qt.NoButton)
    assert names() == "DBAC" == saved() and home.selected_deck().name == "D"
    # New decks come last; a renamed one stays; a deleted one leaves no place behind.
    last = decks.create_deck(store, "0", DeckConfig(plan_id="hebrew-frequency"))
    b = decks.get_deck(store, "B")
    b.name = "Z"
    decks.update_deck(store, b)
    home.refresh()
    assert names() == "DZAC0"
    decks.set_deck_order(store, [last.deck_id] + [x.deck_id for x in decks.list_decks(store)][:-1])
    decks.delete_deck(store, last.deck_id)
    decks.create_deck(store, "New", DeckConfig(plan_id="hebrew-frequency"))      # the same number again
    home.refresh()
    assert names() == "DZACNew"
    win.close()
