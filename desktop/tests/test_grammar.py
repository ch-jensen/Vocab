"""Grammar decks: verb classes, forms as cards, tick-box answers, and their pages."""

import json
import os
import random

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from fsrs import Rating                                    # noqa: E402

from vocab import deckfile, decks, forms, grammar, stats   # noqa: E402
from vocab.decks import DeckConfig, Passage                # noqa: E402
from vocab.session import StudySession                     # noqa: E402
from vocab.store import DEFAULT_BHSA_DB, Store             # noqa: E402

pytestmark = pytest.mark.skipif(not DEFAULT_BHSA_DB.exists(), reason="run build_db.py first")


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "user.sqlite") as s:
        yield s


def config(**kw):
    return DeckConfig(kind="grammar", **{"test": ["person", "gender", "number"], **kw})


def item_of(store, cfg, name="Deck", seed=1):
    session = StudySession(store, decks.create_deck(store, name, cfg), rng=random.Random(seed))
    return session, session.next_item()


def right(item):
    return {q.feature: q.answer for q in item.questions}


@pytest.mark.parametrize("lex, root, classes", [
    ("QVL[", "קטל", ("strong",)), ("<FH[", "עשׂה", ("I-gutt", "III-he")), ("NTN[", "נתן", ("I-nun",)),
    ("BW>[", "בוא", ("II-waw", "III-aleph")), ("FJM[", "שׂים", ("II-yod",)),
    ("JD<[", "ידע", ("I-yod", "III-gutt")), (">MR[", "אמר", ("I-aleph",)),
    ("GBH[", "גבה", ("III-gutt",)),                 # a consonantal he
    ("YWH[", "צוה", ("III-he",)),                   # a consonantal waw
    (">JB[", "איב", ("I-aleph",)), ("SBB[", "סבב", ("gem",)), ("R<<[", "רעע", ("gem",)),
    ("MLK[", "מלך", ("strong",)), ("TRGM[", "תרגם", ("other",))])
def test_verb_classes(lex, root, classes):
    assert grammar.verb_class(lex, root) == classes


def test_greek_classes():
    assert [grammar.greek_class(w)[0] for w in ("λύω", "ἀγαπάω", "ποιέω", "πληρόω", "δίδωμι", "ἔρχομαι", "οἶδα")] == \
        ["omega", "alpha", "epsilon", "omicron", "mi", "mai", "other"]


def test_forms_match_the_database(store):
    """The index in memory gives the same words as asking the database directly."""
    cfg = config(pos=["verb"], tenses=["wayq"], stems=["hif"], rank_max=500,
                 passages=[Passage("Genesis"), Passage("Jona", 1, 2)])
    keys = decks.deck_cards(store.con, cfg)
    nodes = [n for k in keys for n, _ in grammar.occurrences(store.con, cfg, k, random.Random(0))]
    expected = [r[0] for r in store.con.execute(
        "SELECT w.node FROM bhsa.words w JOIN bhsa.lexemes l USING (lex_id) JOIN bhsa.verses v "
        "ON v.verse_id = w.verse_id WHERE l.language = 'Hebrew' AND l.sp = 'verb' AND w.sp = 'verb' "
        "AND l.rank <= 500 AND w.tense = 'wayq' AND w.stem = 'hif' AND w.qere_utf8 IS NULL "
        "AND w.form_utf8 <> '' AND (v.book = 'Genesis' OR v.book = 'Jona' AND v.chapter <= 2)")]
    assert sorted(nodes) == sorted(expected) and len(nodes) > 50
    # Most frequent first.
    sizes = [len(grammar.occurrences(store.con, cfg, k, random.Random(0))) for k in keys]
    assert sizes == sorted(sizes, reverse=True)


@pytest.mark.parametrize("corpus", ["bhsa", "n1904"])
def test_stored_forms(store, corpus):
    """What build_db.py stored is what the words table says."""
    assert store.con.execute("SELECT 1 FROM bhsa.sqlite_master WHERE name = 'word_forms'").fetchone(), \
        "run build_db.py again"
    assert list(forms.load(store.con, corpus)) == list(forms.group(store.con, corpus, "bhsa"))


def test_lexeme_stems(store, monkeypatch):
    """The words that can be asked about, from the stored forms or from the words."""
    stored = forms.lexeme_stems(store.con)
    monkeypatch.setattr(forms, "_stored", lambda _con: False)
    assert stored and stored == forms.lexeme_stems(store.con)


def test_selection(store):
    def forms(**kw):
        return [grammar.form_of(k) for k in decks.deck_cards(store.con, config(**kw))]
    he = forms(pos=["verb"], verb_classes=["III-he"])
    assert he and all(f.classes == ("III-he",) for f in he)            # strictly: not נטה
    both = {f.classes for f in forms(pos=["verb"], verb_classes=["I-nun", "III-he"])}
    assert both == {("I-nun",), ("III-he",), ("I-nun", "III-he")}
    nouns = forms(pos=["subs"], states=["c"])
    assert {f.values["state"] for f in nouns} == {"c"}
    assert all(f.values["gender"] != "NA" for f in nouns)             # open gender: not asked
    assert any(f.values["gender"] == "NA" for f in forms(pos=["subs"], test=["number"]))
    assert {f.values["state"] for f in forms(pos=["subs"], suffix="with")} == {"suffix"}
    assert all(f.values["sfx_person"] == "NA" for f in forms(pos=["verb"], suffix="without"))
    assert {f.language for f in forms(languages=["Aramaic"])} == {"Aramaic"}
    greek = forms(corpus="n1904", languages=["Greek"], test=["case"])
    assert "prep" not in {f.values["sp"] for f in greek}
    assert "NA" not in {f.values["case"] for f in greek if f.values["sp"] != "verb"}
    # A feature is only asked of what can have it; what has none of them is left out.
    mixed = forms(pos=["verb", "subs", "prps"], test=["tense", "state"])
    assert {(f.values["sp"], f.test) for f in mixed} == {("verb", ("tense", "state")), ("subs", ("state",))}


@pytest.mark.parametrize("corpus, language", [("bhsa", "Hebrew"), ("bhsa", "Aramaic"), ("n1904", "Greek")])
def test_every_answer_can_be_ticked(store, corpus, language):
    cfg = config(corpus=corpus, languages=[language], test=grammar.features(corpus))
    for key in decks.deck_cards(store.con, cfg):
        form = grammar.form_of(key)
        for feature in set(form.test) - {"pos", "lexeme", "suffix"}:
            values = {v for v, _ in grammar.options(form.language, form.values["sp"], feature)}
            if feature == "class":
                assert form.classes and set(form.classes) <= values
            elif feature != "stem":                                    # rare stems: 'other'
                assert form.values[feature] in values, (key, feature)


def test_answering(store):
    session, item = item_of(store, config(pos=["verb"], verb_classes=["III-he"], tenses=["wayq"],
                                          test=["class", "stem", "person", "lexeme"]))
    assert item.is_grammar and not item.is_script and item.lex_id.startswith("hbo:")
    asked = {q.feature: q for q in item.questions}
    assert list(asked) == ["lexeme", "class", "stem", "person"]
    assert asked["class"].multiple and not asked["person"].multiple
    assert [label for _, label in asked["person"].options] == ["1st", "2nd", "3rd", "unknown"]
    assert len(asked["lexeme"].options) == 5 and asked["lexeme"].answer == {item.lex_id}
    # One mistake among four: again. (A verb class too many is a mistake too.)
    out = session.tick(item, {**right(item), "person": frozenset({"p1"})}, 5000)
    assert not out.result.correct and out.rating == Rating.Again
    assert not grammar.check(item.questions, {**right(item), "class": frozenset({"III-he", "I-nun"})}).correct
    assert not grammar.check(item.questions, {}).correct
    row = store.con.execute("SELECT mode, answer, correct FROM reviews").fetchone()
    assert tuple(row)[0] == "tick" and "person=p1" in row[1] and row[2] == 0
    item = session.next_item()
    out = session.tick(item, right(item), 9000)
    assert out.result.correct and out.rating == Rating.Good


def test_frequency_of_the_form(store):
    """The number on a card counts the form in any word, in the deck's texts."""
    sql = ("SELECT w.lex_id, COUNT(*) FROM bhsa.words w JOIN bhsa.lexemes l USING (lex_id) "
           "JOIN bhsa.verses v ON v.verse_id = w.verse_id WHERE l.language = 'Hebrew' AND l.sp = 'verb' "
           "AND w.sp = 'verb' AND w.stem = 'qal' AND w.tense = 'wayq' AND w.person = 'p3' AND w.gender = 'm' "
           "AND w.number = 'sg' AND w.sfx_person = 'NA' {} "
           "GROUP BY w.lex_id")
    classes = grammar.verb_classes(store.con)
    for name, passages, where in (("All", None, ""), ("Gen", [Passage("Genesis")], "AND v.book = 'Genesis'")):
        # The deck itself only has the commonest words: the others count too.
        cfg = config(pos=["verb"], stems=["qal"], tenses=["wayq"], suffix="without", rank_max=60, passages=passages)
        key = next(k for k in decks.deck_cards(store.con, cfg)
                   if "|p3|m|sg|" in k.lex_id and grammar.form_of(k).classes == ("I-gutt", "III-he"))
        expected = sum(n for lex, n in store.con.execute(sql.format(where)) if classes[lex] == ("I-gutt", "III-he"))
        item = StudySession(store, decks.create_deck(store, name, cfg))._make_item(key, None)
        assert item.freq == expected > len(grammar.occurrences(store.con, cfg, key, random.Random(0)))


def test_qere_is_counted_but_not_asked(store):
    """Qal qatal 2nd feminine singular of strong verbs: 15 times, 3 of them qere/ketiv."""
    cfg = config(pos=["verb"], stems=["qal"], tenses=["perf"], suffix="without", verb_classes=["strong"])
    key = next(k for k in decks.deck_cards(store.con, cfg) if "|p2|f|sg|" in k.lex_id)
    assert grammar.frequency(store.con, cfg, key) == 15
    assert len(grammar.occurrences(store.con, cfg, key, random.Random(0))) == 12


def test_unknown_and_other(store):
    _, item = item_of(store, config(pos=["verb"], tenses=["infc"]))
    assert right(item)["person"] == {"NA"} and dict(item.questions[0].options)["NA"] == "unknown"
    _, item = item_of(store, config(pos=["verb"], stems=["pasq"], test=["stem"]), "Rare")
    assert right(item)["stem"] == {"other"}


def test_same_form_in_other_words_and_shared(store):
    cfg = config(pos=["verb"], tenses=["wayq"], verb_classes=["strong"])
    session, first = item_of(store, cfg)
    words = {session._make_item(first.key, None).lex_id for _ in range(12)}
    assert len(words) > 3
    session.rate(first, Rating.Easy)
    # Another deck with the same features shares the progress; other features don't.
    other = decks.create_deck(store, "All", config(pos=["verb"]))
    assert stats.deck_progress(store, other).learned == 1
    other = decks.create_deck(store, "Stem", config(pos=["verb"], test=["stem"]))
    assert stats.deck_progress(store, other).learned == 0


def test_statistics(store):
    session, item = item_of(store, config(pos=["verb"]))
    session.rate(item, Rating.Easy)
    s = stats.grammar_summary(store, "bhsa")
    assert (s.learned, s.learning, s.reviews_30d, len(s.decks)) == (1, 0, 1, 1) and s.started
    assert not stats.grammar_summary(store, "n1904").started
    words = stats.summary(store)
    assert words.learned == 0 and words.reviews_total == 1 and words.streak_days == 1
    assert not stats.summary(store, corpus="bhsa").started
    assert sum(n for _, n in stats.forecast(store, 60, corpus="bhsa")) == 1
    assert sum(n for _, n in stats.reviews_per_day(store, 30, corpus="n1904")) == 0


def test_progress_of_the_decks(store):
    """A common form counts for more than a rare one in a deck; the overview is the
    average of the decks."""
    cfg = config(pos=["verb"], tenses=["wayq"])
    session, _ = item_of(store, cfg)
    keys = decks.deck_cards(store.con, cfg)
    common, rare = keys[0], keys[-1]
    n, few = (grammar.frequency(store.con, cfg, k) for k in (common, rare))
    assert few < n
    session.rate(session._make_item(rare, None), Rating.Easy)
    session.rate(session._make_item(common, None), Rating.Easy)
    s = stats.grammar_summary(store, "bhsa")
    whole, = s.decks
    assert (whole.learned, whole.coverage.known, whole.coverage.mature) == (2, n + few, 0)
    assert whole.coverage.words == sum(grammar.frequency(store.con, cfg, k) for k in keys)
    assert s.share == whole.coverage.share > 0 and s.mature_share == 0
    genesis = config(pos=["verb"], tenses=["wayq"], passages=[Passage("Genesis")])
    decks.create_deck(store, "Genesis", genesis)
    stems = decks.create_deck(store, "Stems", config(pos=["verb"], test=["stem"]))
    s = stats.grammar_summary(store, "bhsa")
    shares = {d.name: d.coverage.share for d in s.decks}
    assert shares["Deck"] == whole.coverage.share and shares["Genesis"] > 0 and shares["Stems"] == 0
    assert s.share == pytest.approx(sum(shares.values()) / 3) and s.learned == 2
    # The same form learned with other features is one form.
    other = StudySession(store, stems)
    key = next(k for k in decks.deck_cards(store.con, other.cfg) if k.lex_id == common.lex_id)
    other.rate(other._make_item(key, None), Rating.Easy)
    assert stats.grammar_summary(store, "bhsa").learned == 2
    # Without decks there is nothing to average.
    for deck in decks.list_decks(store):
        decks.delete_deck(store, deck.deck_id)
    s = stats.grammar_summary(store, "bhsa")
    assert not s.started and s.share == 0


def key_of(form, test="person+gender+number"):
    return decks.CardKey("gram:" + form, test)


def lexeme_id(store, name, sp="verb"):
    return store.con.execute("SELECT lex_id FROM bhsa.lexemes WHERE voc_lex_utf8 = ? AND sp = ?",
                             (name, sp)).fetchone()[0]


def test_spelling():
    same = lambda language, a, b: grammar.spelling(language, a) == grammar.spelling(language, b)
    assert same("Hebrew", "תִּקְטֹ֥ל", "תִקְטֹול") and same("Hebrew", "תָּקֻם", "תָקוּם")
    assert not same("Hebrew", "קָטַל", "קָטֵל") and not same("Hebrew", "קִוָּה", "קִוֻה")
    assert not same("Hebrew", "שָׁם", "שָׂם")
    assert same("Greek", "ἀγαθὸν", "ἀγαθόν") and same("Greek", "ὄνομά", "ὄνομα")
    assert not same("Greek", "αὐτή", "αὕτη")


def test_other_parsings(store):
    """The same spelling as another form: from the text, or because they are always alike."""
    def others(form, lex_id, word, test="person+gender+number"):
        key = key_of(form, test)
        found, clue = grammar.other_parsings(store.con, key, lex_id, word)
        asked = [q for q in grammar.questions(store.con, key, lex_id, random.Random(0))]
        return [grammar.parsing_text(asked, o) for o in found], [q.feature for q in grammar.differing(asked, found)], clue
    F = grammar.FIELDS

    def form(code, classes, **values):
        return f"{code}:{'|'.join(values.get(f, 'NA') for f in F)}|{classes}"
    you = form("hbo", "strong", sp="verb", stem="qal", tense="impf", person="p2", gender="m", number="sg")
    # A verb whose other form is not in the text is recognised too.
    for lex in ("QVL[", "CMR["):
        lex_id = store.con.execute("SELECT lex_id FROM bhsa.lexemes WHERE lex = ? AND language = 'Hebrew'",
                                   (lex,)).fetchone()[0]
        texts, features, clue = others(you, lex_id, "תִּקְטֹל")
        assert clue == ("gender", "m")                                 # so it is 2nd person
        assert texts == ["3rd person, feminine, singular"] and features == ["person", "gender"]
    assert others(you, lex_id, "תִּקְטֹל", "number") == ([], [], None)  # the same answer to what is asked
    he = form("hbo", "strong", sp="verb", stem="qal", tense="impf", person="p3", gender="m", number="sg")
    assert others(he, lex_id, "יִשְׁמֹר") == ([], [], None)
    # A feature that isn't asked, if there is only one to find out; or none.
    assert others(you, lex_id, "תִּקְטֹל", "gender+number")[2] == ("person", "p2")
    assert others(you, lex_id, "תִּקְטֹל", "person")[2] == ("gender", "m")
    they = form("hbo", "strong", sp="verb", stem="qal", tense="impf", person="p3", gender="f", number="pl")
    assert others(they, lex_id, "תִּקְטֹלְנָה")[1:] == (["person"], None)
    name = store.con.execute("SELECT lex_id FROM bhsa.lexemes WHERE lex_utf8 LIKE 'ὄνομα' OR voc_lex_utf8 = 'ὄνομα'"
                             ).fetchone()[0]
    noun = form("grc", "", sp="subs", gender="neuter", number="singular", case="nominative")
    assert others(noun, name, "ὄνομα", "gender+number+case") == (["neuter, singular, accusative"], ["case"], None)
    assert grammar.clue_text("Hebrew", "verb", ("gender", "m")) == "the gender is masculine"
    assert grammar.clue_text("Hebrew", "verb", ("person", "NA")) == "the form has no person"


def test_order_of_new_forms(store):
    """New forms are mixed: not foreseeable, and not nearly all 3rd masculine singular."""
    cfg = config(pos=["verb"], languages=["Hebrew"])
    keys = decks.deck_cards(store.con, cfg)
    often = grammar.frequencies(store.con, "bhsa")
    firsts, persons, median = set(), [], []
    for seed in range(4):
        rng, new, begun = random.Random(seed), list(keys), []
        for _ in range(30):
            begun.append(grammar.pick_new(new, begun, often, rng))
            new.remove(begun[-1])
        firsts.add(begun[0])
        persons += [grammar.form_of(k).values["person"] for k in begun]
        median.append(sorted(often[k.lex_id] for k in begun)[15])
    assert len(firsts) >= 3 and len(set(begun)) == 30
    assert persons.count("p3") < 0.5 * len(persons)
    assert all(persons.count(p) > 0.08 * len(persons) for p in ("p1", "p2"))
    assert min(median) >= 10                                            # still common forms
    # In a session: every form of a small deck comes once, then none is left.
    small = config(pos=["verb"], tenses=["wayq"], stems=["hof"], new_per_day=500)
    session, item = item_of(store, small, "Small")
    seen = []
    while item is not None and item.is_new:
        seen.append(item.key)
        session.rate(item, Rating.Easy)
        item = session.next_item()
    assert sorted(seen) == sorted(session.keys) and len(seen) > 5


def test_settings_and_deck_file(store, tmp_path):
    cfg = config(verb_classes=["II-waw"], states=["a"])
    assert DeckConfig.from_json(cfg.to_json()) == cfg
    for bad in ([], ["case"]):                                         # none; not Hebrew
        with pytest.raises(ValueError):
            config(test=bad).validate()
    deck = decks.create_deck(store, "Hollow", cfg)
    deckfile.export_deck(store, deck, tmp_path / "x.vocabdeck")
    data = json.loads((tmp_path / "x.vocabdeck").read_text(encoding="utf-8"))
    assert data["config"]["kind"] == "grammar"
    done = deckfile.import_deck(store, tmp_path / "x.vocabdeck")
    assert done.words == len(decks.deck_cards(store.con, cfg)) > 0 and done.deck.config == cfg


# --- the pages ---------------------------------------------------------------------

@pytest.fixture
def window(store):
    from PySide6.QtWidgets import QApplication
    from vocab.gui.app import MainWindow, VocabApplication
    app = QApplication.instance() or VocabApplication([])
    win = MainWindow(store)
    win.resize(1000, 700)
    win.show()
    app.processEvents()
    yield win
    win.close()


def test_common_forms_only(store):
    kw = dict(pos=["verb"], languages=["Hebrew"], verb_classes=["III-he"], suffix="without")
    every = decks.deck_cards(store.con, config(**kw))
    cfg = config(**kw, common_only=True)
    common = decks.deck_cards(store.con, cfg)
    assert common == every[:len(common)] and len(common) < len(every) / 2
    sizes = [len(grammar.occurrences(store.con, cfg, k, random.Random(0))) for k in every]
    assert sum(sizes[:len(common) - 1]) < 0.9 * sum(sizes) <= sum(sizes[:len(common)])
    assert DeckConfig.from_json(cfg.to_json()) == cfg
    # Of each part of speech: a deck of nouns and verbs has the common ones of both.
    both = decks.deck_cards(store.con, config(pos=["subs", "verb"], common_only=True))
    apart = [decks.deck_cards(store.con, config(pos=[sp], common_only=True)) for sp in ("subs", "verb")]
    assert sorted(both) == sorted(apart[0] + apart[1])


def test_ticking(window, store, monkeypatch):
    monkeypatch.setattr(grammar, "pick_new", lambda new, *_: new[0])   # the most frequent: 3rd person
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    window.start_study(decks.create_deck(store, "W", config(
        pos=["verb"], tenses=["wayq"], verb_classes=["III-he"], test=["class", "person", "number"])))
    page, ticks = window.study, window.study.ticks
    assert page.tick_box.isVisible() and page.typed.isHidden() and page.check_btn.isVisible()
    key = page.item.key
    classes, person, number = ticks.rows
    assert all(r.label.width() >= r.label.sizeHint().width() for r in ticks.rows)      # not cut off
    assert all(ticks.rect().contains(b.geometry()) for r in ticks.rows for b in r.boxes.values())
    # Verb classes can be several (0 = the tenth, III-he); then one person only.
    ticks.at = 0
    QTest.keyClick(ticks, Qt.Key_0)
    QTest.keyClick(ticks, Qt.Key_1)
    assert classes.ticked() == {"III-he", "I-gutt"} and ticks.at == 0
    QTest.keyClick(ticks, Qt.Key_Down)
    QTest.keyClick(ticks, Qt.Key_1)
    assert person.ticked() == {"p1"} and ticks.at == 2                 # on to the next row
    QTest.mouseClick(person.boxes["p2"], Qt.LeftButton)
    assert person.ticked() == {"p2"}
    QTest.keyClick(ticks, Qt.Key_Return)                               # checks
    assert "of 3 right" in page.feedback.text() and page.controls.currentIndex() == 3
    assert page.item.key == key and page.tick_box.isVisible() and page.check_btn.isHidden()
    assert person.label.text() == "✗ Person" and person.boxes["p2"].property("result") == "wrong"
    assert person.boxes["p3"].property("result") == "missed" and person.boxes["p1"].property("result") == "other"
    assert "wayyiqtol" in page.facts.text() and "III-he" in page.facts.text()
    assert f"{page.item.freq}× in the Hebrew Bible" in page.facts.text()
    from vocab.gui.ask_ai import question
    text = question(store, page.item, page._given, page._result)
    assert "Person: 3rd" in text and "Person: 2nd" in text and "(wrong)" in text
    QTest.keyClick(page.next_btn, Qt.Key_Return)
    assert page.item.key != key and not any(r.ticked() for r in ticks.rows)
    for q in page.item.questions:
        for value in q.answer:
            ticks._tick([r.question for r in ticks.rows].index(q), value, True)
    page._enter()
    assert "✓ Correct" in page.feedback.text()
    # A vocabulary deck afterwards: the answer box again.
    window.start_study(decks.create_deck(store, "V", DeckConfig(plan_id="hebrew-frequency")))
    assert page.tick_box.isHidden() and page.typed.isVisible()


def test_rows_follow_the_part_of_speech(window, store):
    """The rows must not give the part of speech away."""
    window.start_study(decks.create_deck(store, "P", config(
        pos=["subs"], test=["pos", "tense", "person", "gender", "state"])))
    page, ticks = window.study, window.study.ticks

    def rows():
        return [r.question.feature for r in ticks.rows]
    assert rows() == ["pos"]
    ticks._tick(0, "verb", True)                                       # wrong
    assert rows() == ["pos", "tense", "person", "gender", "state"]
    ticks._tick(3, "f", True)
    ticks._tick(0, "conj", True)
    assert rows() == ["pos"]
    ticks._tick(0, "subs", True)
    assert rows() == ["pos", "gender", "state"] and ticks.rows[0].ticked() == {"subs"}
    ticks._tick(0, "subs", False)
    assert rows() == ["pos"]
    ticks._tick(0, "prps", True)
    ticks._tick(2, "m", True)
    page._enter()                                                      # the right rows, marked
    assert rows() == ["pos", "gender", "state"] and "of 3 right" in page.feedback.text()
    assert not page._result.correct and "personal pronoun" in page._given
    page._enter()
    for q in page.item.questions:
        for value in q.answer:
            ticks._tick(rows().index(q.feature), value, True)
    page._enter()
    assert "✓ Correct" in page.feedback.text()
    window.start_study(decks.create_deck(store, "P2", config(pos=["conj"], test=["pos", "tense"],
                                                            answer_mode="self")))
    assert "part of speech, tense" in page.syllable.text()


def test_anki_mode(window, store):
    window.start_study(decks.create_deck(store, "S", config(pos=["verb"], answer_mode="self")))
    page = window.study
    assert page.tick_box.isHidden() and "person, gender, number" in page.syllable.text()
    page._enter()
    assert page.item.questions[0].answer_text in page.feedback.text() and page.controls.currentIndex() == 2
    key = page.item.key
    page._enter()
    assert page.item.key != key
    window.start_study(decks.create_deck(store, "J", config(answer_mode="self", passages=[Passage("Jona")])))
    page._enter()
    assert f"{page.item.freq}× in the selected texts" in page.facts.text()
    window.show_stats()
    assert window.stats.cards[0].grammar_bar is not None and window.stats.cards[0].vocabulary_bar is None
    window.stats.cards[0].details.click()
    assert list(window.corpus_stats.blocks) == ["Grammar", "Last and next 30 days"]
    from PySide6.QtWidgets import QTableWidget
    table, = window.corpus_stats.blocks["Grammar"].findChildren(QTableWidget)
    assert [table.item(r, 0).text() for r in range(table.rowCount())] == ["J", "S"]
    assert "forms learned" in table.item(0, 0).toolTip()


def test_parts_of_speech(store):
    def forms(**kw):
        return [grammar.form_of(k) for k in decks.deck_cards(store.con, config(**kw))]
    for corpus, language in (("bhsa", "Hebrew"), ("n1904", "Greek")):
        everything = {r[0] for r in store.con.execute(
            "SELECT DISTINCT sp FROM bhsa.lexemes WHERE language = ?", (language,))}
        found = forms(corpus=corpus, languages=[language], test=["pos", "number"])
        assert {f.values["sp"] for f in found} == everything == set(grammar.APPLIES[corpus])
        assert {f.test for f in found if f.values["sp"] == "conj"} == {("pos",)}
    # Not asking the part of speech: only what can be parsed, הִנְנִי and לֹו with their suffix.
    found = forms(test=["sfx_person"])
    assert {f.values["sp"] for f in found} == {"verb", "subs", "adjv", "prep", "intj", "inrg"}
    assert all(f.values["sfx_person"] != "NA" for f in found if f.values["sp"] in ("prep", "intj"))
    # Asking whether there is a suffix: also those without.
    assert {f.values["sfx_person"] for f in forms(pos=["prep"], test=["suffix"])} == {"p1", "p2", "p3", "NA"}
    _, item = item_of(store, config(pos=["conj"], test=["pos"]))
    q, = item.questions
    assert q.label == "Part of speech" and q.answer_text == "conjunction" and len(q.options) == 14


def test_editor(window, store):
    from PySide6.QtCore import Qt
    from vocab.gui.deck_editor import DeckEditor, set_all
    dlg = DeckEditor(store, None)
    dlg.kind.setCurrentIndex(dlg.kind.findData("grammar"))
    assert [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())] == ["1. Words", "2. Forms", "3. Test", "4. Study"]
    cfg = dlg.config()
    assert cfg.kind == "grammar" and cfg.plan_id is None and cfg.pos is None and cfg.rank_max is None
    assert cfg.languages == ["Hebrew"] and cfg.test == grammar.DEFAULT_TEST["bhsa"]
    assert not cfg.common_only
    dlg.common.setCurrentIndex(1)
    set_all(dlg.classes, False)
    dlg.classes.item(9).setCheckState(Qt.Checked)
    set_all(dlg.test, False)
    with pytest.raises(ValueError):
        dlg.config()
    dlg.test.item(5).setCheckState(Qt.Checked)
    assert dlg.name.placeholderText() == "Hebrew grammar"
    dlg.save()
    saved = decks.get_deck(store, "Hebrew grammar")
    assert saved.config.common_only
    assert saved.config.verb_classes == ["III-he"] and saved.config.test == ["person"]
    again = DeckEditor(store, saved)
    assert again.config() == saved.config
    dlg = DeckEditor(store, None)
    dlg.kind.setCurrentIndex(dlg.kind.findData("grammar"))
    dlg.corpus.setCurrentIndex(dlg.corpus.findData("n1904"))
    assert dlg.config().test == grammar.DEFAULT_TEST["n1904"] and dlg.config().states is None
    dlg.kind.setCurrentIndex(0)                                        # back to vocabulary
    assert dlg.config().kind == "vocabulary" and dlg.config().test == [] and dlg.tabs.count() == 3


def tick(grid, *values):
    from PySide6.QtCore import Qt
    for i in range(grid.count()):
        item = grid.item(i)
        item.setCheckState(Qt.Checked if item.data(Qt.UserRole) in values else Qt.Unchecked)


def offered(grid):
    from PySide6.QtCore import Qt
    return [it.data(Qt.UserRole) for it in grid.offered()]


def test_steps_offer_only_what_applies(window, store):
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.kind.setCurrentIndex(dlg.kind.findData("grammar"))
    assert "etpa" in offered(dlg.stems) and "peal" not in offered(dlg.stems) and "e" not in offered(dlg.states)
    dlg.aramaic.setChecked(True)
    assert "peal" in offered(dlg.stems) and "e" in offered(dlg.states)
    dlg.aramaic.setChecked(False)
    # Nouns: no stem, tense, class or person; what was ticked comes back with verbs.
    tick(dlg.tenses, "wayq")
    tick(dlg.pos, "subs")
    assert not any(offered(g) for g in (dlg.stems, dlg.tenses, dlg.classes))
    assert offered(dlg.states) == ["a", "c", "suffix"] and not dlg.sections["tense"].isVisibleTo(dlg)
    assert offered(dlg.test) == ["pos", "lexeme", "gender", "number", "state", "suffix",
                                 "sfx_person", "sfx_gender", "sfx_number"]
    assert "always noun" in dlg.test.item(0).text()
    cfg = dlg.config()
    assert cfg.tenses is None and cfg.test == ["gender", "number", "state"]
    # Without suffixes nothing about suffixes can be asked.
    dlg.suffix.setCurrentIndex(dlg.suffix.findData("without"))
    assert offered(dlg.test) == ["pos", "lexeme", "gender", "number", "state"]
    assert offered(dlg.states) == ["a", "c"] and dlg.config().suffix == "without"
    dlg.suffix.setCurrentIndex(0)
    tick(dlg.pos, "verb")
    assert dlg.config().tenses == ["wayq"] and "state" not in offered(dlg.test)     # finite: no state
    assert dlg.config().test == ["stem", "tense", "person", "gender", "number"]
    tick(dlg.tenses, "ptca")
    assert "state" in offered(dlg.test) and "person" not in offered(dlg.test)
    # Conjunctions have no forms: the step is left out; only their part of speech can be asked.
    tick(dlg.pos, "conj")
    assert dlg.steps() == ["Words", "Test", "Study"] and offered(dlg.test) == ["pos"]
    assert dlg.tabs.tabText(2) == "2. Test"
    dlg._go(1)                                                         # from the opening questions
    dlg._go(1)
    assert dlg.tabs.currentIndex() == 2 and dlg.back_btn.isEnabled()
    dlg._go(1)
    assert dlg.tabs.currentIndex() == 3 and not dlg.next_btn.isEnabled()
    tick(dlg.pos, "conj", "subs")
    assert "conjunction" in dlg.left_out.text() and "noun" not in dlg.left_out.text()
    tick(dlg.pos)
    with pytest.raises(ValueError, match="part of speech"):
        dlg.config()
    dlg.hebrew.setChecked(False)
    with pytest.raises(ValueError, match="Hebrew or Aramaic"):
        dlg.config()


def test_what_is_offered_is_what_the_cards_have(store):
    """The features offered are those the deck's cards show, for various choices."""
    for kw in ({"pos": ["verb"], "tenses": ["infc"]}, {"pos": ["subs", "prep"], "suffix": "with"},
               {"languages": ["Aramaic"]}, {"pos": ["verb"], "verb_classes": ["II-waw"], "stems": ["hif"]},
               {"corpus": "n1904", "languages": ["Greek"], "pos": ["verb"], "moods": ["participle"]}):
        corpus = kw.get("corpus", "bhsa")
        cfg = config(**{"test": ["pos"], **kw})
        cards = [grammar.form_of(k) for k in decks.deck_cards(store.con, cfg)]
        found = grammar.found(store.con, cfg)
        for feature in set(grammar.features(corpus)) - {"pos", "lexeme", "class", "suffix"}:
            values = {f.values[feature] for f in cards if feature in grammar.APPLIES[corpus][f.values["sp"]]}
            assert found.get(feature, set()) == (values if values - {"NA"} else set()), (kw, feature)


def test_opening_questions(window, store, monkeypatch):
    """The text, then what to train, then the name; then the steps."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.show()

    def shown():
        return [w.isVisible() for w in (dlg.text_box, dlg.kind_box, dlg.name, dlg.tabs)]
    assert shown() == [True, False, False, False] and not dlg.next_btn.isEnabled()
    assert not dlg.save_btn.isVisible()
    dlg.text_cards["n1904"].click()
    assert shown() == [True, True, False, False] and not dlg.next_btn.isEnabled()
    dlg.kind_cards["grammar"].click()
    assert shown() == [True, True, True, False] and dlg.save_btn.isVisible()
    assert dlg.name.placeholderText() == "Greek grammar"
    dlg.kind_cards["script"].click()                                   # another choice after all
    assert dlg.name.placeholderText() == "Greek letters" and shown() == [True, True, True, False]
    dlg.kind_cards["grammar"].click()
    dlg.name.setText("Parsing")
    QTest.keyClick(dlg.name, Qt.Key_Return)                            # on to the steps, not saved
    assert shown() == [False, False, False, True]
    assert "Parsing" in dlg.about.text() and "Greek NT · Grammar" in dlg.about.text()
    assert not dlg.back_btn.hasFocus()
    assert decks.get_deck(store, "Parsing") is None and dlg.tabs.currentIndex() == 0
    dlg.back_btn.click()                                               # back to the questions
    assert shown() == [True, True, True, False] and dlg.name.text() == "Parsing"
    assert dlg.kind_cards["grammar"].isChecked()
    for _ in range(4):
        dlg.next_btn.click()
    assert not dlg.next_btn.isEnabled() and dlg.save_btn.isDefault()
    dlg.save_btn.click()
    deck = decks.get_deck(store, "Parsing")
    assert deck.config.corpus == "n1904" and deck.config.kind == "grammar"
    # An existing deck opens at its steps.
    again = DeckEditor(store, deck)
    again.show()
    assert again.name.isVisible() and again.tabs.isVisible() and again.text_box.isHidden() and not again.back_btn.isEnabled()
    # A reading deck has one step; Back leads to the questions.
    dlg = DeckEditor(store, None)
    dlg.show()
    dlg.text_cards["bhsa"].click()
    dlg.kind_cards["script"].click()
    dlg.next_btn.click()
    assert dlg.steps() == ["Study"] and dlg.back_btn.isVisible() and not dlg.next_btn.isVisible()
    dlg.back_btn.click()
    assert dlg.text_box.isVisible()
    # One's own selection of words needs a name: asked for where the name is given.
    from PySide6.QtWidgets import QMessageBox
    asked = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: asked.append(a[1]))
    dlg.kind_cards["vocabulary"].click()
    dlg.next_btn.click()
    dlg.custom_radio.setChecked(True)
    dlg.save()
    assert asked == ["Name missing"] and dlg.name.isVisible() and dlg.result() == 0


def test_steps_of_a_vocabulary_deck(window, store):
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    assert dlg.steps() == ["Words", "Forms", "Study"] and dlg.custom_box.isHidden()
    assert "peal" not in offered(dlg.stems)                            # a Hebrew plan
    dlg.plan.setCurrentIndex(dlg.plan.findData("aramaic-frequency"))
    assert "peal" in offered(dlg.stems) and "qal" not in offered(dlg.stems)
    dlg.custom_radio.setChecked(True)
    tick(dlg.pos, "conj")
    assert dlg.steps() == ["Words", "Study"]
    tick(dlg.pos, "subs")
    assert dlg.steps() == ["Words", "Forms", "Study"] and not offered(dlg.stems)
    assert not dlg.study_form.isRowVisible(dlg.split)
    # Where: choosing passages starts from none, going back clears them.
    assert dlg.books.isHidden() and dlg.config().passages is None
    dlg.where.setCurrentIndex(1)
    dlg._where_chosen(1)
    assert not dlg.books.isHidden()
    dlg.books.set_book("Jona", "1")
    assert dlg.config().passages == [Passage("Jona", 1, 1)]
    dlg.where.setCurrentIndex(0)
    dlg._where_chosen(0)
    assert dlg.books.isHidden() and dlg.config().passages is None
    # The rarer settings are behind 'More options', unless they are used.
    assert not dlg.study_form.isRowVisible(dlg.retention)
    dlg.more_btn.click()
    assert dlg.study_form.isRowVisible(dlg.retention)
    deck = decks.create_deck(store, "R", DeckConfig(plan_id="hebrew-frequency", max_interval=30))
    dlg = DeckEditor(store, deck)
    assert dlg.study_form.isRowVisible(dlg.max_interval)


def test_boxes_in_the_deck_window(window, store):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from vocab.gui.deck_editor import DeckEditor
    dlg = DeckEditor(store, None)
    dlg.show()
    dlg.text_cards["bhsa"].click()
    dlg.kind_cards["grammar"].click()
    dlg.next_btn.click()
    from PySide6.QtWidgets import QApplication
    QApplication.processEvents()
    grid, noun = dlg.pos, dlg.pos.item(0)
    place = grid.visualItemRect(noun).center()
    QTest.mouseClick(grid.viewport(), Qt.LeftButton, Qt.NoModifier, place)
    assert noun.checkState() == Qt.Unchecked and "subs" not in dlg.config().pos
    QTest.mouseClick(grid.viewport(), Qt.LeftButton, Qt.NoModifier, place)
    assert dlg.config().pos is None
    QTest.keyClick(grid, Qt.Key_Space)
    assert noun.checkState() == Qt.Unchecked
    # All boxes are in view, whatever the width.
    for width in (900, 460):
        dlg.resize(width, 600)
        QApplication.processEvents()
        assert all(grid.viewport().rect().contains(grid.visualItemRect(it)) for it in grid.offered())
    QTest.mouseClick(dlg.aramaic, Qt.LeftButton)
    assert dlg.config().languages == ["Hebrew", "Aramaic"]


def test_help_with_ambiguous_forms(store, window):
    page = window.study
    session, _ = item_of(store, config(pos=["verb"], languages=["Hebrew"], tenses=["impf"]))
    key = next(k for k in session.keys if "|p2|m|sg|" in k.lex_id)
    window.start_study(session.deck)

    def show(key):
        item = page.session._make_item(key, None)
        page.session.next_item = lambda: item
        page.next_card()
    show(key)
    assert not page.context_hint.isHidden() and page.translation.isHidden()
    assert "decides the person and gender" in page.context_hint.text()
    assert not any(r.ticked() for r in page.ticks.rows)
    page.context_hint.linkActivated.emit("clue")                       # marks the box
    assert page.ticks.answers() == {"person": set(), "gender": {"m"}, "number": set()}
    assert "int" not in page.context_hint.text().split("decides")[1] and page.translation.isHidden()
    item = page.item
    given = {**right(item), "person": frozenset({"p3"}), "gender": frozenset({"f"})}
    assert grammar.fits_elsewhere(item.questions, item.others, given)
    assert not grammar.fits_elsewhere(item.questions, item.others, {**given, "number": frozenset({"pl"})})
    page.ticks.answers = lambda: given
    page.submit()
    del page.ticks.answers
    assert "fits the form, but not here" in page.feedback.text()
    assert "can also be: 3rd person, feminine, singular" in page.context_hint.text()
    from vocab.gui.ask_ai import question
    assert "can elsewhere be: 3rd person" in question(store, item, "x", None, "English")
    # Without a box for it, the clue is told: here when rating yourself.
    page.session.cfg.answer_mode = "self"
    show(key)
    page.context_hint.linkActivated.emit("clue")
    assert "the gender is masculine" in page.context_hint.text()
    page.session.cfg.answer_mode = "typed"
    show(next(k for k in session.keys if "|p3|m|pl|" in k.lex_id))
    assert page.context_hint.isHidden()
