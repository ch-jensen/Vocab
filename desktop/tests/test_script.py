"""Reading decks: the letters of Hebrew and Greek, shown in real words, with stages."""

import random
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fsrs import Rating

from vocab import decks, script, stats
from vocab.decks import DeckConfig
from vocab.session import StudySession
from vocab.store import DEFAULT_BHSA_DB, Store

UTC = timezone.utc


def units(corpus, form, stage=1):
    return [(form[s:e], u.unit_id) for s, e, u in script.units_in(corpus, form) if u.stage == stage]


# --- finding the letters (no database needed) -----------------------------------

def test_hebrew_letters_in_a_word():
    # בְּרֵאשִׁית: the alef and the yod are silent, so only bet, resh, shin and tav.
    assert [u for _, u in units("bhsa", "בְּרֵאשִׁית")] == ["bet", "resh", "shin"]
    assert [u for _, u in units("bhsa", "אָרֶץ")] == ["alef", "resh", "final-tsade"]
    # Without points, בּ and ב are one letter; shin and sin are told apart by their dot.
    assert [u for _, u in units("bhsa", "וַיִּכְתֹּב")][-1] == "tav"
    assert [u for _, u in units("bhsa", "יִשְׂרָאֵל")] == ["yod", "sin", "resh", "alef"]
    assert units("bhsa", "כָל") == [("כָ", "kaf")]
    # A holem waw is a vowel, not the letter vav.
    assert [u for _, u in units("bhsa", "קֹול")] == ["qof"]


def test_hebrew_letters_are_shown_without_vowels():
    form = "מִשְׁפָּט"
    (shin,) = [(s, e) for s, e, u in script.units_in("bhsa", form) if u.unit_id == "shin"]
    plain, (start, end) = script.plain_hebrew(form, shin)
    assert plain == "משׁפט" and plain[start:end] == "שׁ"
    assert script.plain_hebrew("הַמֶּלֶךְ", (2, 5)) == ("המלך", (1, 2))


def test_greek_letters_in_a_word():
    # Diphthongs (ου, αι, ει) are left for a later stage; a diaeresis splits them.
    assert [u for _, u in units("n1904", "τοῦ")] == ["tau"]
    assert [u for _, u in units("n1904", "καὶ")] == ["kappa"]
    assert [u for _, u in units("n1904", "Μωϋσῆς")] == ["omega", "upsilon", "sigma", "eta",
                                                        "final-sigma"]
    # γ before γ, κ, ξ, χ is read n.
    assert [u for _, u in units("n1904", "ἄγγελος")] == ["alpha", "gamma", "epsilon", "lambda",
                                                         "omicron", "final-sigma"]


def test_answers():
    bet = script.card_key("bhsa", next(u for u in script.UNITS["bhsa"] if u.unit_id == "bet"))
    shin = script.card_key("bhsa", next(u for u in script.UNITS["bhsa"] if u.unit_id == "shin"))
    beta = script.card_key("n1904", next(u for u in script.UNITS["n1904"] if u.unit_id == "beta"))
    assert script.check_answer(bet, "Beth").correct and script.check_answer(bet, "vet").correct
    assert not script.check_answer(bet, "b").correct        # letters: the name, not the sound
    assert not script.check_answer(bet, "kaf").correct
    assert not script.check_answer(shin, "sin").correct and not script.check_answer(shin, "sh").correct
    final_mem = script.card_key("bhsa", next(u for u in script.UNITS["bhsa"] if u.unit_id == "final-mem"))
    assert script.check_answer(final_mem, "Final mem").correct
    assert not script.check_answer(final_mem, "mem").correct
    assert script.check_answer(shin, "shinn").typo
    assert not script.check_answer(beta, "eta").correct     # another letter, not a typo
    assert script.unit_of(shin)[1].answer == "shin · š"


# --- with the database ----------------------------------------------------------

pytestmark_db = pytest.mark.skipif(not DEFAULT_BHSA_DB.exists(), reason="run build_db.py first")


class Clock:
    def __init__(self, start):
        self.now = start

    def __call__(self):
        return self.now


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "user.sqlite") as s:
        yield s


def session(store, cfg, clock, name="letters"):
    deck = decks.get_deck(store, name) or decks.create_deck(store, name, cfg)
    return StudySession(store, deck, clock=clock, tz=UTC, rng=random.Random(1), fuzzing=False)


@pytestmark_db
def test_letter_decks(store):
    hebrew = decks.deck_cards(store.con, DeckConfig(kind="script"))
    greek = decks.deck_cards(store.con, DeckConfig(kind="script", corpus="n1904"))
    assert len(hebrew) == 28 + 15 + 7 + 300 and len(greek) == 25 + 11 + 3 + 300
    assert hebrew[0].lex_id == "script:hbo:alef" and greek[0].lex_id == "script:grc:alpha"
    # Letters as in the alphabet, a final form after its letter.
    names = [k.lex_id.rsplit(":", 1)[1] for k in hebrew]
    assert names[:5] == ["alef", "bet", "gimel", "dalet", "he"] and names[27] == "tav"
    assert names[10:15] == ["kaf", "final-kaf", "lamed", "mem", "final-mem"]
    assert [k.lex_id.rsplit(":", 1)[1] for k in greek[:3]] == ["alpha", "beta", "gamma"]
    # The other stages: the most frequent first.
    often = [script.frequency(store.con, k) for k in hebrew if script.stage_of(k) == 2]
    assert often == sorted(often, reverse=True)
    assert all(script.is_script(k.lex_id) for k in hebrew + greek)


@pytestmark_db
def test_letter_items(store):
    clock = Clock(datetime(2026, 3, 2, 10, 0, tzinfo=UTC))
    s = session(store, DeckConfig(kind="script", corpus="n1904", new_per_day=3), clock)
    item = s.next_item()
    assert item.is_script and item.language == "Greek" and item.gloss == "alpha · a"
    form = item.clause[0].form
    start, end = item.part
    assert script.strip_accents(form[start:end].lower())[0] in "αἀἁὰάἄἅἂἃ" and item.reference
    assert not script.check_answer(item.key, "a").correct      # the sound is not enough
    assert s.answer(item, "alpha", 3000).rating == Rating.Good
    item = s.next_item()
    assert s.answer(item, "gamma", 3000).rating == Rating.Again

    hebrew = session(store, DeckConfig(kind="script", new_per_day=3), clock, "Hebrew").next_item()
    form = hebrew.clause[0].form
    assert form[slice(*hebrew.part)] == "א" and not any("\u0591" <= c <= "\u05c7" for c in form)


@pytestmark_db
def test_stages_open_when_the_letters_are_learned(store):
    clock = Clock(datetime(2026, 3, 2, 10, 0, tzinfo=UTC))
    s = session(store, DeckConfig(kind="script", new_per_day=100), clock)
    assert len(s.keys) == 28 + 15 + 7 + 300 and script.stage_of(s.keys[28]) == 2
    gate = s.gate()
    assert (gate.open_stage, gate.cutoff, gate.waiting, gate.next_stage) == (1, 28, 28, 2)
    assert s.counts().new == 28

    # Learn every letter: the next stage opens the same day, as soon as the last
    # letter has left learning.
    for _ in range(200):
        item = s.next_item()
        if item is None or script.stage_of(item.key) == 2:
            break
        assert s.gate().open_stage == 1
        s.rate(item, Rating.Good)
        clock.now += timedelta(minutes=10)
    assert clock.now.day == 2
    gate = s.gate()
    assert (gate.open_stage, gate.waiting, gate.next_stage) == (2, 15, 3)
    assert s.counts().new == 15                # simple syllables, not yet advanced ones
    item = s.next_item()
    assert script.stage_of(item.key) == 2 and item.sp == "syllable"

    # Statistics: the letters count as study (reviews, streak), not as words learned.
    deck = decks.get_deck(store, "letters")
    progress = stats.deck_progress(store, deck)
    assert (progress.total, progress.learned) == (350, 28)
    assert [(p.name, p.total, p.learned) for p in stats.reading_progress(store, "bhsa")] == [
        ("letters", 28, 28), ("simple syllables", 15, 0), ("advanced syllables", 7, 0),
        ("words", 300, 0)]
    assert [p.learned for p in stats.reading_progress(store, "n1904")] == [0, 0, 0, 0]
    summary = stats.summary(store, clock.now, UTC)
    assert summary.learned == 0 and summary.reviews_total > 28 and summary.streak_days >= 1
    assert stats.summary(store, clock.now, UTC, corpus="bhsa").reviews_total == 0   # vocabulary only
    assert stats.summary(store, clock.now, UTC, corpus="n1904").reviews_total == 0
    def reviews(**kw):
        return sum(n for _, n in stats.reviews_per_day(store, 60, clock.now, UTC, **kw))
    assert reviews(corpus="bhsa") == summary.reviews_total        # the language's study,
    assert reviews(corpus="bhsa", reading=False) == 0             # or its vocabulary only
    assert reviews(corpus="n1904") == 0
    assert sum(n for _, n in stats.forecast(store, 60, clock.now, UTC, corpus="bhsa")) == 28
    assert sum(n for _, n in stats.reviews_per_day(store, 60, clock.now, UTC)) == summary.reviews_total

    # A letter forgotten later doesn't close the stage again.
    later = Clock(clock.now + timedelta(days=30))
    s2 = session(store, None, later)
    forgotten = s2.next_item()
    assert script.stage_of(forgotten.key) == 1 and s2.rate(forgotten, Rating.Again)
    assert s2.gate().open_stage == 2


@pytestmark_db
def test_start_at_a_later_stage(store):
    cfg = DeckConfig(kind="script", start_stage=2)
    keys = decks.deck_cards(store.con, cfg)
    assert len(keys) == 15 + 7 + 300 and script.stage_of(keys[0]) == 2 and script.stage_of(keys[15]) == 3
    s = session(store, cfg, Clock(datetime(2026, 3, 2, 10, 0, tzinfo=UTC)))
    gate = s.gate()
    assert (gate.open_stage, gate.waiting, gate.next_stage) == (2, 15, 3)
    item = s.next_item()
    # A simple syllable with the vowel, coloured in its word, to transliterate: רָ rā.
    assert item.sp == "syllable" and item.key == keys[0]
    vowel = script.unit_of(item.key)[1]
    form = item.clause[0].form
    assert form[slice(*item.part)] == item.voc_lex_utf8 and vowel.base in item.voc_lex_utf8
    assert item.expected == [item.gloss] and item.gloss.endswith(vowel.sounds[0]) and len(form) > 2
    assert item.segments == [(*item.part, "")]
    assert s.answer(item, item.gloss, 3000).rating == Rating.Good
    assert script.plural("bhsa", 2, 1) == "1 simple syllable" and script.plural("bhsa", 1, 3) == "3 letters"
    assert script.plural("n1904", 3, 2) == "2 advanced syllables"
    assert script.stage_names("n1904")[2] == "simple syllables"
    with pytest.raises(ValueError):
        DeckConfig(kind="script", start_stage=5).validate()


def simple(corpus, form):
    """The stage 2 syllables of a word, with their transliteration."""
    return [(form[s:e], u.unit_id, script.transliteration(corpus, form, (s, e)))
            for s, e, u in script.units_in(corpus, form) if u.stage == 2]


def test_simple_syllables_in_a_word():
    # A letter with its vowel (and vowel letter), only where no reading rule applies:
    # בְּ (dagesh lene) and the בגדכפת are left out.
    assert simple("bhsa", "בּ\u05b0רֵאש\u05c1\u05b4ית") == [("רֵ", "tsere", "rē"),
                                                         ("ש\u05c1\u05b4י", "hireq-yod", "šî")]
    assert simple("bhsa", "שָׁלֹום") == [("שָׁ", "qamets", "šā"), ("לֹו", "holem-vav", "lô")]
    assert simple("bhsa", "לְמַעַן") == [("לְ", "shewa", "lə"), ("מַ", "patah", "ma"),
                                        ("עַ", "patah", "ʿa")]
    assert ("אֲ", "hatef-patah", "ʾă") in simple("bhsa", "אֲשֶׁר")
    assert simple("bhsa", "חָכְמָה") == []      # חָ: qamets hatuf; מָה: qamets he
    assert ("קָ", "qamets", "qā") not in simple("bhsa", script._as_in_text("וַיָּקָם"))    # wayyāqom
    assert not simple("bhsa", "הַזֶּה")                              # הַ before a dagesh forte, זֶּ
    assert simple("bhsa", "לְךָ") == [("לְ", "shewa", "lə"), ("ךָ", "qamets", "ḵā")]   # final forms
    # Words with a reading rule not learned yet are left out: furtive patah, mappiq.
    assert simple("bhsa", "רוּחַ") == simple("bhsa", "רֵעַ") == simple("bhsa", "לָהּ") == []
    # So are words with a qamets hatuf, or a qamets that might be one, for every vowel.
    for form in ("וַיָּקָם", "כָּל־", "אָהֳלֹו", "אָזְנֵיהֶם", "לְיָדְךָ", "קָדָשִׁים"):
        assert simple("bhsa", script._as_in_text(form)) == []
    assert simple("bhsa", "רוּחַ אֵל") == []                        # also before a space
    assert simple("bhsa", "הוּא") == [("הוּ", "shureq", "hû")]
    assert [u.stage for _s, _e, u in script.units_in("bhsa", "יְרוּשָׁלִַם")] == [1] * 4   # letters only
    assert simple("bhsa", "זֶה") == []                      # zeh: the he is a vowel letter


@pytestmark_db
def test_words_to_transliterate(store):
    """Stage 4: frequent words, transliterated whole; forms read the same
    are one card."""
    def words(corpus):
        return {script.unit_of(k)[1].shown: script.transliteration(
            corpus, script.unit_of(k)[1].shown, (0, len(script.unit_of(k)[1].shown)))
            for k in script.plan(store.con, corpus, 4)}
    hebrew, greek = words("bhsa"), words("n1904")
    assert len(hebrew) == len(greek) == script.WORDS
    assert hebrew["אֶת־"] == "ʾeṯ" and hebrew["ו\u05b7י\u05bc\u05b9אמ\u05b6ר"] == "wayyōʾmer" and hebrew["הָאָרֶץ"] == "hāʾāreṣ"
    assert "אֶת" not in hebrew                                   # the same word as אֶת־
    assert not [w for w in hebrew if "\u05b4\u05b7" in w or "\u05b4\u05b8" in w]   # יְרוּשָׁלִַם: a qere
    assert hebrew["מ\u05b9ש\u05c1\u05b6ה"] == "mōšeh" and hebrew["ה\u05b7ז\u05bc\u05b6ה"] == "hazzeh"   # final segol he: eh
    assert hebrew["א\u05b7ת\u05bc\u05b8ה"] == "ʾattâ"
    assert greek["καὶ"] == "kai" and greek["αὐτοῦ"] == "autou" and greek["αὐτῷ"] == "autǭ"
    assert "καί" not in greek and "Καὶ" not in greek             # the same word as καὶ
    # A word card: the whole word, nothing coloured, its transliteration exactly.
    s = session(store, DeckConfig(kind="script", start_stage=4), Clock(datetime(2026, 3, 2, 10, 0, tzinfo=UTC)))
    item = s.next_item()
    assert item.sp == "word" and item.segments == [] and item.voc_lex_utf8 == "אֶת־"
    assert item.gloss == "ʾeṯ" and s.answer(item, "'et", 3000).rating == Rating.Again
    assert script.check_answer(item.key, "ʾeṯ-", item.expected).correct


def test_letters_and_syllables_are_coloured_whole():
    by_id = {u.unit_id: u for u in script.UNITS["bhsa"]}
    assert script.colour_segments("בִּי", (0, 4), by_id["hireq-yod"]) == [(0, 4, "")]
    assert script.colour_segments("בַּ", (0, 3), by_id["bet"]) == [(0, 3, "")]


def test_reading_rules_in_a_word():
    def rules(corpus, form):
        found = script._hebrew_rule_units(form) if corpus == "bhsa" else script._greek_rule_units(form)
        return [(form[s:e], u.unit_id) for s, e, u in found]
    assert rules("bhsa", "כָּל־") == [("כָּ", "dagesh-lene"), ("כָּ", "qamets-hatuf")]
    assert ("יֹּ", "dagesh-forte") in rules("bhsa", "וַיֹּאמֶר")
    assert ("בְּ", "vocal-shewa") in rules("bhsa", "בְּנֵי")
    assert ("שְׁ", "silent-shewa") in rules("bhsa", "וַיִּשְׁלַח")
    assert ("ךְ", "silent-shewa") in rules("bhsa", "מֶלֶךְ")
    assert rules("bhsa", "רוּחַ") == [("חַ", "furtive-patah")]
    assert rules("bhsa", "לָהּ") == [("הּ", "mappiq")]
    assert not [u for _, u in rules("bhsa", "כָּל") if u == "qamets-hatuf"]   # no maqaf: not sure
    assert rules("n1904", "ἄγγελος") == [("γ", "gamma-nasal")]
    assert ("’", "elision") in rules("n1904", "δι’")
    assert ("ϋ", "diaeresis") in rules("n1904", "Μωϋσῆς")


def test_syllables_to_write():
    def syllables(corpus, form):
        return {(u.unit_id[len("write-"):], form[s:e], script.transliteration(corpus, form, (s, e)))
                for s, e, u in script.units_in(corpus, form) if u.stage == 3}
    assert syllables("bhsa", "כָּל־") == {("dagesh-lene", "כָּל־", "kol"),
                                         ("qamets-hatuf", "כָּל־", "kol")}
    assert ("dagesh-forte", "וַיֹּא", "wayyōʾ") in syllables("bhsa", "וַיֹּאמֶר")
    assert ("vocal-shewa", "בְּנֵי", "bənê") in syllables("bhsa", "בְּנֵי")
    assert ("silent-shewa", "לֶךְ", "leḵ") in syllables("bhsa", "מֶלֶךְ")
    assert syllables("bhsa", "רוּחַ") == {("furtive-patah", "רוּחַ", "rûaḥ")}
    assert syllables("bhsa", "לָהּ") == {("mappiq", "לָהּ", "lāh")}
    assert ("dagesh-lene", "פָּט", "pāṭ") in syllables("bhsa", "מִשְׁפָּט")
    assert not syllables("bhsa", "מָה־")                 # mah-: no qamets hatuf
    assert ("qamets-hatuf", "חָכְ", "ḥoḵ") in syllables("bhsa", "חָכְמָה")
    assert not [s for s in syllables("bhsa", "הָיְתָה") if "ā" in s[2] or "o" in s[2]]   # not sure
    # SBL Greek: no accents, so only the rules that change the transliteration.
    assert syllables("n1904", "ἄγγελος") == {("gamma-nasal", "ἄγγε", "ange")}
    assert syllables("n1904", "δι’") == {("elision", "δι’", "di’")}
    assert syllables("n1904", "Μωϋσῆς") == {("diaeresis", "Μωϋ", "Mōÿ")}
    assert not syllables("n1904", "τοῦ")                 # accents: not in SBL
    whole = lambda form: script.transliteration("n1904", form, (0, len(form)))   # noqa: E731
    assert [whole(f) for f in ("αὐτῷ", "υἱὸς", "ῥῆμα", "Ἰησοῦς", "οἱ", "ᾅδης")] == \
        ["autǭ", "huios", "rhēma", "Iēsous", "hoi", "hądēs"]


def test_written_syllables_are_checked_exactly():
    key = script.card_key("n1904", next(u for u in script.UNITS["n1904"] if u.unit_id == "write-elision"))
    right = lambda text, expected: script.check_answer(key, text, [expected]).correct  # noqa: E731
    assert right("di'", "di’") and not right("di", "di’")
    assert right("Mōÿ", "Mōÿ") and right("mōÿ", "Mōÿ") and not right("Moy", "Mōÿ")
    key = script.card_key("bhsa", next(u for u in script.UNITS["bhsa"] if u.unit_id == "write-mappiq"))
    right = lambda text, expected: script.check_answer(key, text, [expected]).correct  # noqa: E731
    assert right("kol", "kol") and right("kol-", "kol")      # with or without the maqaf
    assert not right("kāl", "kol") and not right("leh", "lāh") and not right("lek", "leḵ")
    assert right("wayyo\u0304'", "wayyōʾ") and right("wayyō’", "wayyōʾ")   # ō typed in two, ' for ʾ
    assert right("bǝnê", "bənê") and not right("benê", "bənê")
    assert not right("wayyōʿ", "wayyōʾ")                     # ayin is not aleph


def test_long_hireq_and_qibbuts_are_accepted():
    def right(text, answer, corpus="bhsa"):
        return script.written(corpus, text) == script.written(corpus, answer)
    assert right("dāwīḏ", "dāwiḏ") and right("yəhôšūaʿ", "yəhôšuaʿ")
    assert right("dāwi\u0304ḏ", "dāwiḏ") and right("dāwiḏ", "dāwiḏ")
    assert not right("lī", "lî") and not right("hū", "hû")          # yod and vav: a circumflex
    assert not right("dawiḏ", "dāwiḏ")                              # other vowels stay exact
    assert not right("tī", "ti", "n1904")


@pytest.mark.parametrize("corpus", ["bhsa", "n1904"])
def test_stored_units(store, corpus):
    """What build_db.py stored is what the rules make of the text: if they have been
    changed, the database must be built again."""
    stored, computed = script._stored_units(store.con, corpus), script.compute_units(store.con, corpus)
    assert stored, "run build_db.py again"
    assert list(stored) == list(computed)
    changed = [u for u in computed if stored[u] != computed[u]]
    assert not changed, f"run build_db.py again: {changed}"


def test_reading_decks_open_without_reading_the_whole_text(store, monkeypatch):
    """It takes some ten seconds, and the front page counts the cards of every deck."""
    def compute(*_args):
        raise AssertionError("computed from the text")
    monkeypatch.setattr(script, "_data", {})
    monkeypatch.setattr(script, "compute_units", compute)
    for corpus in script.UNITS:
        assert script.plan(store.con, corpus)


def test_database_without_stored_units(store, monkeypatch):
    monkeypatch.setattr(script, "_data", {})
    monkeypatch.setattr(script, "_stored_units", lambda *_args: {})
    monkeypatch.setattr(script, "compute_units", lambda _con, corpus: {"computed": corpus})
    assert script.unit_data(store.con, "bhsa") == {"computed": "bhsa"}


def test_usual_time_of_each_kind_of_answer(store):
    """Names, transliterations and glosses take their time from answers of the same kind."""
    clock = Clock(datetime(2026, 1, 5, 9, tzinfo=UTC))
    names = session(store, DeckConfig(kind="script"), clock)
    item = names.next_item()
    for _ in range(12):
        names.answer(item, item.expected[0], 2500)
    assert names.reference_ms(item, item.expected[0]) == 2500
    syllable = next(k for k in script.plan(store.con, "bhsa") if script.stage_of(k) == 2)
    other = SimpleNamespace(is_script=True, key=syllable)
    assert names.reference_ms(other, "abcde") == 6000                  # no answers of this kind yet
    assert names.reference_ms(SimpleNamespace(is_script=False, key=None), "abcde") == 6000


def test_words_of_stage_4_are_varied(store):
    def words(corpus):
        return [u[2:] for u in script.unit_data(store.con, corpus) if u.startswith(script.WORD_PREFIX)]

    hebrew, greek = words("bhsa"), words("n1904")
    assert len(hebrew) == len(greek) == script.WORDS
    # The same consonants, or only another prefix: the most frequent form is enough.
    for kept, left_out in (("אֶל־", "אַל־"), ("אֶת־", "וְאֶת־"), ("הָאָרֶץ", "אֶרֶץ"), ("הַמֶּלֶךְ", "מֶלֶךְ")):
        assert script._as_in_text(kept) in hebrew and script._as_in_text(left_out) not in hebrew
    # At most two forms of a word: אֱלֹהִים and אֱלֹהֵי, but not אֱלֹהֶיךָ, אֱלֹהֵינוּ, ...
    assert sum(w.startswith("אֱלֹה") for w in hebrew) == 2
    assert sum(w.startswith(("αὐτ", "αὑτ")) for w in greek) == 2
    assert "הִוא" not in hebrew                       # read hîʾ
    assert script._as_in_text("אַתָּה") in hebrew      # not like אֶת־: the final he counts


def test_qamets_or_qamets_hatuf(store):
    def read(form):
        form = script._as_in_text(form)
        reading = script._hebrew_reading(form, list(script._hebrew_rule_units(form)))[1]
        return None if None in reading else "".join(reading)

    assert read("כָּל־") == "kol" and read("זְכָר־") == "zəḵor"
    assert read("הָעָם־") is None and read("יָם־") is None        # hāʿām, yām: not sure, not asked
    assert read("וַי\u05bc\u05b8קָם") == "wayyāqom"
    assert read("חָכְמָה") == "ḥoḵmâ" and read("הָיְתָה") is None    # (hāyəṯâ: only with its meteg)
    assert read("הָ\u05bdיְתָה") == "hāyəṯâ"
    assert read("אָהֳלֹו") == "ʾohŏlô" and read("וָאֳנִי") is None
    assert read("חָנ\u05bc\u05b5נִי") is None and read("קָדָשִׁים") is None    # ḥonnēnî, qoḏāšîm

    # Half of the words have a long qamets, with a meteg before the shewa; only this card shows one.
    data = script.unit_data(store.con, "bhsa")
    examples = data["write-qamets-hatuf"].examples
    readings = [script.transliteration("bhsa", form, data["write-qamets-hatuf"].spans[node])
                for node, form, _n in examples]
    long = [r for (_node, form, _n), r in zip(examples, readings) if script.METEG in form]
    assert len(examples) == 60 and len(long) == 30
    assert all("ā" in r and r.endswith("ə") for r in long)
    assert sum("o" in r for r in readings) == 30 and "hāyə" in long and "ḥoḵ" in readings
    assert not any(script.METEG in form for unit_id, d in data.items() if unit_id != "write-qamets-hatuf"
                   for _node, form, _n in d.examples)


@pytestmark_db
def test_greek_simple_syllables_in_a_word():
    assert simple("n1904", "εἰς") == [("εἰ", "ei", "ei"), ("εἰ", "smooth-breathing", "ei")]
    assert simple("n1904", "ὁ") == [("ὁ", "rough-breathing", "ho")]
    assert simple("n1904", "τῷ") == [("τῷ", "iota-subscript", "tǭ")]
    assert simple("n1904", "τοῦ") == [("τοῦ", "ou", "tou")]
    assert simple("n1904", "υἱὸς") == [("υἱ", "ui", "hui"), ("υἱ", "rough-breathing", "hui")]
    assert simple("n1904", "Μωϋσῆς") == []                 # diaeresis: no diphthong
    ai = script.card_key("n1904", next(u for u in script.UNITS["n1904"] if u.unit_id == "ai"))
    assert script.check_answer(ai, "kai", ["kai"]).correct and script.check_answer(ai, "Kai", ["kai"]).correct
    assert not script.check_answer(ai, "ai", ["kai"]).correct
    assert not script.check_answer(ai, "alpha iota", ["kai"]).correct      # not the name any more
