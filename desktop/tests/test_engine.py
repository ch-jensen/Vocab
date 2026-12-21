"""Engine tests against the real BHSA database (skipped if it is not built)."""

import random
from datetime import datetime, timedelta, timezone

import pytest
from fsrs import Rating, State

from vocab import decks
from vocab.decks import ALL_STEMS, CardKey, DeckConfig, Passage
from vocab.occurrences import choose_occurrence, strip_accents
from vocab.session import StudySession, day_start, expected_gloss
from vocab.store import DEFAULT_BHSA_DB, Store, ts

pytestmark = pytest.mark.skipif(not DEFAULT_BHSA_DB.exists(), reason="run build_db.py first")

UTC = timezone.utc


class Clock:
    def __init__(self, start):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "user.sqlite") as s:
        yield s


@pytest.fixture
def clock():
    return Clock(datetime(2026, 3, 2, 10, 0, tzinfo=UTC))


def session(store, cfg, clock, name="deck"):
    deck = decks.get_deck(store, name) or decks.create_deck(store, name, cfg)
    return StudySession(store, deck, clock=clock, tz=UTC, rng=random.Random(1), fuzzing=False)


# --- decks -------------------------------------------------------------------

def test_plan_deck_order(store):
    keys = decks.deck_cards(store.con, DeckConfig(plan_id="hebrew-frequency"))
    askable = store.con.execute(
        "SELECT COUNT(DISTINCT lex_id) FROM bhsa.words WHERE lex_id LIKE 'hbo:%' "
        "AND qere_utf8 IS NULL AND form_utf8 <> ''").fetchone()[0]
    assert len(keys) == askable and 8400 < askable < 8522
    assert keys[:3] == [CardKey("hbo:W", "*"), CardKey("hbo:H", "*"), CardKey("hbo:L", "*")]


def test_filter_deck(store):
    cfg = DeckConfig(pos=["verb"], rank_max=200)
    keys = decks.deck_cards(store.con, cfg)
    assert keys and all(store.lexeme(k.lex_id)["sp"] == "verb" for k in keys)
    assert keys[0] == CardKey("hbo:>MR[", "*")
    assert all(store.lexeme(k.lex_id)["rank"] <= 200 for k in keys)


def test_split_stems(store):
    cfg = DeckConfig(pos=["verb"], rank_max=100, split_stems=True)
    keys = decks.deck_cards(store.con, cfg)
    halak = [k.stem for k in keys if k.lex_id == "hbo:HLK["]
    assert halak[0] == "qal" and {"hit", "piel", "hif"} <= set(halak)


def test_stem_filter_only_affects_verbs(store):
    cfg = DeckConfig(rank_max=30, stems=["nif"])
    keys = {k.lex_id for k in decks.deck_cards(store.con, cfg)}
    assert "hbo:W" in keys            # not a verb: unaffected
    assert "hbo:>MR[" in keys         # has nifal forms
    assert "hbo:HJH[" in keys         # has nifal forms
    for node, _ in decks.occurrences(store.con, cfg, CardKey("hbo:>MR[", "*")):
        assert store.word(node)["stem"] == "nif"


def test_passage_and_suffix_filter(store):
    cfg = DeckConfig(passages=[Passage("Jona")], suffix="with")
    keys = decks.deck_cards(store.con, cfg)
    assert keys
    for node, _ in decks.occurrences(store.con, cfg, keys[0]):
        w = store.word(node)
        assert w["has_suffix"] == 1
        assert store.con.execute("SELECT book FROM bhsa.verses WHERE verse_id=?",
                                 (w["verse_id"],)).fetchone()[0] == "Jona"


def test_gloss_language_restricts_deck(store):
    danish = decks.deck_cards(store.con, DeckConfig(gloss_language="Danish"))
    english = decks.deck_cards(store.con, DeckConfig())
    assert 0 < len(danish) < len(english)


def test_include_exclude(store):
    cfg = DeckConfig(pos=["verb"], rank_max=10, include_lex=["hbo:MLK/"], exclude_lex=["hbo:>MR["])
    keys = {k.lex_id for k in decks.deck_cards(store.con, cfg)}
    assert "hbo:MLK/" in keys and "hbo:>MR[" not in keys


def test_deck_round_trip(store):
    cfg = DeckConfig(passages=[Passage("Genesis", 1, 11)], stems=["qal"])
    deck = decks.create_deck(store, "Gen", cfg)
    assert decks.get_deck(store, "Gen").config == cfg
    assert decks.get_deck(store, deck.deck_id).name == "Gen"


def test_invalid_config():
    with pytest.raises(ValueError):
        DeckConfig(suffix="sometimes").validate()


# --- occurrences ---------------------------------------------------------------

def test_strip_accents():
    assert strip_accents("אֱלֹהִ֑ים") == "אֱלֹהִים"


def test_choose_occurrence_prefers_unseen_forms():
    rng = random.Random(0)
    cands = [(1, "דָּבָר"), (2, "דָּבָר"), (3, "דְּבַר")]
    # Form of node 1 seen: must pick the other form.
    assert choose_occurrence(cands, {1: "2026-01-01"}, rng) == 3
    # Everything seen: pick the node shown longest ago.
    seen = {1: "2026-01-03", 2: "2026-01-01", 3: "2026-01-02"}
    picks = {choose_occurrence(cands, seen, random.Random(i)) for i in range(20)}
    assert picks <= {2, 3}


# --- glosses -----------------------------------------------------------------

def test_expected_gloss():
    g = {"default": "go", "hit": "walk about"}
    assert expected_gloss(g, "hit", "*") == "walk about"     # the stem's own gloss only
    assert expected_gloss(g, "qal", "*") == "go"             # else General
    assert expected_gloss({"piel": "speak"}, "qal", "*") == "speak"
    assert expected_gloss({}, "qal", "*") == ""
    # No General gloss (as in Danish_glosses.csv): Qal, not the first stem alphabetically.
    g = {"hif": "sætte frø", "pual": "blive sået", "qal": "så"}
    assert expected_gloss(g, "nif", "*") == "så"
    assert expected_gloss(g, "hif", "*") == "sætte frø"
    assert expected_gloss({"hif": "lede", "piel": "vandre"}, "nif", "*") == "vandre"
    # The order for the General meaning: qal > piel > hif > hit > nif > pual > hof.
    g = {s: s for s in ("hof", "pual", "nif", "hit", "hif", "piel", "qal", "pasq", "peal")}
    for s in ("qal", "piel", "hif", "hit", "nif", "pual", "hof", "peal", "pasq"):
        assert expected_gloss(g, "tif", "*") == s
        del g[s]
    assert expected_gloss({"pael": "x", "peal": "y"}, "haf", "*") == "y"     # Aramaic
    assert expected_gloss({"qal": "så"}, "qal", "nif") == "så"           # a card for one stem


# --- sessions ----------------------------------------------------------------

def test_new_card_limit_and_learning(store, clock):
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=3), clock)
    assert s.counts().new == 3
    shown = []
    for _ in range(3):
        item = s.next_item()
        assert item.is_new
        shown.append(item.key.lex_id)
        out = s.answer(item, "wrong answer", 3000)
        assert out.rating == Rating.Again and out.state == State.Learning
    assert shown == ["hbo:W", "hbo:H", "hbo:L"]
    assert s.counts().new == 0
    # Daily dose done: nothing is shown until a word in learning is due (1 min).
    assert s.next_item() is None
    due, waiting = s.next_learning_due()
    assert waiting == 3 and due == clock.now + timedelta(minutes=1)
    clock.advance(minutes=1)
    item = s.next_item()
    assert item is not None and not item.is_new
    # Nothing new the same day, even after all learning is done.
    clock.advance(hours=2)
    while (item := s.next_item()) is not None:
        s.rate(item, Rating.Good)
    assert s.counts().new == 0
    # The next day there are new cards again.
    clock.advance(days=1)
    assert s.counts().new == 3


def test_cards_graduate_and_come_back(store, clock):
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=1), clock)
    item = s.next_item()
    s.rate(item, Rating.Good)            # learning step 1 -> 2
    clock.advance(minutes=10)
    item = s.next_item()
    out = s.rate(item, Rating.Good)      # graduates
    assert out.state == State.Review
    # Scheduled to 04:00 on a later study day.
    assert (out.due.hour, out.due.minute) == (4, 0) and out.due > day_start(clock.now, UTC)
    assert s.next_item() is None
    clock.now = out.due + timedelta(minutes=1)
    s = session(store, None, clock)      # a new day, a new session
    item = s.next_item()
    assert item.key.lex_id == "hbo:W" and not item.is_new
    assert s.counts().review >= 1


def test_review_shows_new_form(store, clock):
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=1), clock)
    first = s.next_item()
    s.rate(first, Rating.Again)
    clock.advance(minutes=2)
    second = s.next_item()
    assert second.key == first.key
    assert strip_accents(store.word(second.node)["form_utf8"]) != \
        strip_accents(store.word(first.node)["form_utf8"])


def test_typed_answer_correct(store, clock):
    s = session(store, DeckConfig(pos=["verb"], rank_max=50, new_per_day=1), clock)
    item = s.next_item()
    assert item.key.lex_id == "hbo:>MR["
    assert "say" in item.expected
    out = s.answer(item, "to say", 4000)
    assert out.result.correct and out.rating == Rating.Good
    row = store.con.execute("SELECT * FROM reviews").fetchone()
    assert row["correct"] == 1 and row["state_before"] == 0 and row["node"] == item.node


def test_cards_shared_between_decks(store, clock):
    s1 = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=1), clock, "a")
    s1.rate(s1.next_item(), Rating.Easy)
    s2 = session(store, DeckConfig(rank_max=5, new_per_day=5), clock, "b")
    item = s2.next_item()
    assert item.key.lex_id != "hbo:W"    # already known from deck a, not due


def test_review_limit(store, clock):
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=5,
                                  max_reviews_per_day=2), clock)
    for _ in range(5):
        s.rate(s.next_item(), Rating.Easy)   # Easy on a new card graduates at once
    clock.advance(days=60)
    assert s.counts().review == 2
    s.rate(s.next_item(), Rating.Good)
    s.rate(s.next_item(), Rating.Good)
    item = s.next_item()
    assert item is None or item.is_new


def test_day_start():
    assert day_start(datetime(2026, 3, 2, 10, tzinfo=UTC), UTC) == datetime(2026, 3, 2, 4, tzinfo=UTC)
    assert day_start(datetime(2026, 3, 2, 3, tzinfo=UTC), UTC) == datetime(2026, 3, 1, 4, tzinfo=UTC)


def test_elided_article_is_never_shown(store):
    # The article is often elided after a preposition and has no written form.
    rows = decks.occurrences(store.con, DeckConfig(), CardKey("hbo:H", "*"))
    assert rows and all(form for _, form in rows)


def test_qere_ketiv_cases_left_out(store):
    # NJWT/ (Naioth) only occurs as a ketiv with a qere: in no deck at all.
    for cfg in (DeckConfig(plan_id="hebrew-frequency"), DeckConfig(suffix="without")):
        assert "hbo:NJWT/" not in {k.lex_id for k in decks.deck_cards(store.con, cfg)}
    # A common word with some qere/ketiv occurrences: those are never shown.
    nodes = [n for n, _ in decks.occurrences(store.con, DeckConfig(), CardKey("hbo:HJH[", "*"))]
    qere = {r[0] for r in store.con.execute(
        "SELECT node FROM bhsa.words WHERE lex_id = 'hbo:HJH[' AND qere_utf8 IS NOT NULL")}
    assert qere and nodes and not qere & set(nodes)


def test_no_learn_ahead(store, clock):
    """Like Anki finishing a session: a card due in 10 minutes is not shown early."""
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=1), clock)
    s.rate(s.next_item(), Rating.Good)          # next learning step: 10 minutes
    assert s.next_item() is None
    clock.advance(minutes=9)
    assert s.next_item() is None
    clock.advance(minutes=1)
    assert s.next_item() is not None


def test_next_learning_due_only_today(store, clock):
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=1), clock)
    assert s.next_learning_due() is None
    s.rate(s.next_item(), Rating.Easy)          # graduates: due in days, not today
    assert s.next_learning_due() is None


def test_learning_count_includes_later_today(store, clock):
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=3), clock)
    s.rate(s.next_item(), Rating.Again)       # back in 1 min
    s.rate(s.next_item(), Rating.Good)        # back in 10 min
    c = s.counts()
    assert (c.learning, c.learning_later) == (0, 2)   # a wrong answer is counted at once
    clock.advance(minutes=1)
    c = s.counts()
    assert (c.learning, c.learning_later) == (1, 1)   # one is due now
    item = s.next_item()
    assert not item.is_new
    s.rate(item, Rating.Again)                        # waiting again: back in parentheses
    c = s.counts()
    assert (c.learning, c.learning_later) == (0, 2)


def test_parse_and_format_chapters():
    from vocab.decks import format_chapters, parse_chapters
    assert parse_chapters("", 50) == [(1, 50)]
    assert parse_chapters("1-11, 37–50", 50) == [(1, 11), (37, 50)]
    assert parse_chapters("3; 1-2, 12-11", 50) == [(1, 3), (11, 12)]     # sorted, merged, swapped
    assert parse_chapters(" 5 ", 50) == [(5, 5)]
    for bad in ("1-60", "0", "a-b", "1--3"):
        with pytest.raises(ValueError):
            parse_chapters(bad, 50)
    assert format_chapters([(1, 11), (37, 50)], 50) == "1–11; 37–50"
    # Several ranges and single chapters separated by semicolons.
    assert parse_chapters("1-3; 11; 45-48", 50) == [(1, 3), (11, 11), (45, 48)]
    assert format_chapters(parse_chapters("1-3; 11; 45-48", 50), 50) == "1–3; 11; 45–48"
    # A book name or abbreviation at the start is ignored.
    assert parse_chapters("Genesis 1-3; 11; 45-48", 50) == [(1, 3), (11, 11), (45, 48)]
    assert parse_chapters("1 Sam 3-4", 31) == [(3, 4)]
    assert parse_chapters("Gen. 12", 50) == [(12, 12)]
    assert format_chapters([(5, 5)], 50) == "5"
    assert format_chapters([(1, 50)], 50) == ""


def test_several_chapter_ranges_in_one_book(store):
    cfg = DeckConfig(passages=[Passage("Genesis", 1, 1), Passage("Genesis", 50, 50)])
    keys = decks.deck_cards(store.con, cfg)
    one = decks.deck_cards(store.con, DeckConfig(passages=[Passage("Genesis", 1, 1)]))
    assert len(keys) > len(one)
    for node, _ in decks.occurrences(store.con, cfg, keys[0]):
        chapter = store.con.execute("SELECT chapter FROM bhsa.verses v JOIN bhsa.words w "
                                    "USING (verse_id) WHERE w.node = ?", (node,)).fetchone()[0]
        assert chapter in (1, 50)


def test_user_data_dir_per_system(monkeypatch, tmp_path):
    import sys
    from pathlib import Path
    from vocab import store as store_mod
    monkeypatch.setattr(sys, "platform", "darwin")
    assert store_mod.user_data_dir() == Path.home() / "Library" / "Application Support" / "Vocab"
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert store_mod.user_data_dir() == tmp_path / "Vocab"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert store_mod.default_user_db() == tmp_path / "Roaming" / "Vocab" / "user.sqlite"


def test_learned_words_due_from_start_of_day(store):
    """As in Anki: a learned word due today at 19:48 can be reviewed in the morning."""
    clock = Clock(datetime(2026, 11, 27, 10, 13, tzinfo=UTC))
    deck = decks.create_deck(store, "d", DeckConfig(plan_id="hebrew-frequency", new_per_day=0))
    def add(lex_id, due):
        store.con.execute(
            "INSERT INTO cards (lex_id, stem, state, step, stability, difficulty, due, last_review, "
            "created_at) VALUES (?, '*', 2, NULL, 1.2, 5, ?, ?, ?)",
            (lex_id, ts(due), ts(due - timedelta(days=1)), ts(due - timedelta(days=1))))
    add("hbo:W", datetime(2026, 11, 27, 19, 48, tzinfo=UTC))     # later today
    add("hbo:H", datetime(2026, 11, 28, 3, 30, tzinfo=UTC))      # before 04:00: still today's day
    add("hbo:L", datetime(2026, 11, 28, 10, 0, tzinfo=UTC))      # tomorrow
    store.con.commit()
    s = StudySession(store, deck, clock=clock, tz=UTC, rng=random.Random(1), fuzzing=False)
    assert s.counts().review == 2
    shown = []
    while (item := s.next_item()) is not None:
        shown.append(item.key.lex_id)
        s.rate(item, Rating.Good)
    assert shown == ["hbo:W", "hbo:H"]
    assert s.counts().review == 0
    # Words in learning still keep their exact minutes (no learn-ahead).
    assert s.next_learning_due() is None


def test_learned_words_scheduled_at_four(store, clock):
    """As in Anki, a learned word is scheduled to a day: 04:00 local on its due day."""
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=1), clock)
    item = s.next_item()
    preview = s.preview(item)
    assert (preview[Rating.Easy].hour, preview[Rating.Easy].minute) == (4, 0)
    assert preview[Rating.Again] == clock.now + timedelta(minutes=1)     # learning: exact time
    out = s.rate(item, Rating.Easy)                                       # graduates at once
    assert out.state == State.Review and out.due == preview[Rating.Easy]
    stored = store.con.execute("SELECT due FROM cards").fetchone()[0]
    assert stored.endswith("T04:00:00.000+00:00")
    # Learning steps are not moved to 04:00.
    s2 = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=2), clock, "two")
    out2 = s2.rate(s2.next_item(), Rating.Again)
    assert out2.due == clock.now + timedelta(minutes=1)


def test_align_learned_due_times():
    import sqlite3
    from vocab.store import USER_SCHEMA, align_learned_due_times
    con = sqlite3.connect(":memory:")
    con.executescript(USER_SCHEMA)
    rows = [("hbo:W", 2, "2026-11-27T19:48:00.000+00:00"),   # learned, later today -> 04:00
            ("hbo:H", 2, "2026-11-28T03:30:00.000+00:00"),   # before 04:00: belongs to the 27th
            ("hbo:L", 1, "2026-11-27T10:14:00.000+00:00"),   # learning: unchanged
            ("hbo:B", 2, "2026-11-30T04:00:00.000+00:00")]   # already aligned
    for lex, state, due in rows:
        con.execute("INSERT INTO cards (lex_id, stem, state, due, created_at) VALUES (?, '*', ?, ?, ?)",
                    (lex, state, due, due))
    assert align_learned_due_times(con, UTC) == 2
    due = dict(con.execute("SELECT lex_id, due FROM cards"))
    assert due["hbo:W"] == "2026-11-27T04:00:00.000+00:00"
    assert due["hbo:H"] == "2026-11-27T04:00:00.000+00:00"
    assert due["hbo:L"] == "2026-11-27T10:14:00.000+00:00"
    assert due["hbo:B"] == "2026-11-30T04:00:00.000+00:00"
    assert align_learned_due_times(con, UTC) == 0                      # safe to run again


def test_existing_database_aligned_once(tmp_path):
    from vocab.store import parse_ts
    path = tmp_path / "user.sqlite"
    with Store(path) as s:                                              # new database
        s.con.execute("DELETE FROM meta WHERE key = 'learned_due_at_day_start'")   # as before this version
        s.con.execute("INSERT INTO cards (lex_id, stem, state, due, created_at) "
                      "VALUES ('hbo:W', '*', 2, '2026-11-27T19:48:00.000+00:00', '2026-11-26T19:48:00.000+00:00')")
        s.con.commit()
    with Store(path) as s:                                              # opened by the new version
        due = parse_ts(s.con.execute("SELECT due FROM cards").fetchone()[0]).astimezone()
        assert (due.hour, due.minute) == (4, 0)
        assert s.get_meta("learned_due_at_day_start") == "1"


def test_learning_left_from_yesterday_counts_as_due(store):
    """At the start of a day, words left in learning since yesterday are shown as due."""
    yesterday = datetime(2026, 11, 26, 18, 0, tzinfo=UTC)
    clock = Clock(yesterday)
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=2), clock)
    s.rate(s.next_item(), Rating.Again)          # in learning, due 18:01 yesterday
    s.rate(s.next_item(), Rating.Good)           # in learning, due 18:10 yesterday
    c = s.counts()
    assert (c.learning, c.learning_later, c.review) == (0, 2, 0)
    # Next morning: both are due, none are "learning".
    clock.now = datetime(2026, 11, 27, 8, 0, tzinfo=UTC)
    s = session(store, None, clock)
    c = s.counts()
    assert (c.new, c.learning, c.learning_later, c.review) == (2, 0, 0, 2)
    item = s.next_item()
    assert not item.is_new                       # due words come before new ones
    out = s.rate(item, Rating.Again)             # answered today: an ordinary learning step
    c = s.counts()
    assert (c.learning, c.learning_later, c.review) == (0, 1, 1)
    clock.advance(minutes=1)
    assert s.counts().learning == 1


def test_deck_cards_cached_and_gloss_filter_live(store):
    """Deck contents are remembered, but the user's new glosses count at once."""
    from vocab import glosses
    cfg = DeckConfig(gloss_language="German")
    assert decks.deck_cards(store.con, cfg) == []
    glosses.set_gloss(store, "hbo:>MR[", "German", "default", "sagen")
    assert [k.lex_id for k in decks.deck_cards(store.con, cfg)] == ["hbo:>MR["]
    # The same settings in another order of fields give the same, cached, result.
    a = decks.deck_cards(store.con, DeckConfig(plan_id="hebrew-frequency"))
    a.append("changed by the caller")
    assert "changed by the caller" not in decks.deck_cards(store.con, DeckConfig(plan_id="hebrew-frequency"))


def test_coverage_matches_word_by_word_count(store):
    from vocab import stats
    for lex, stem in (("hbo:W", "*"), ("hbo:HLK[", "qal"), ("hbo:>MR[", "*")):
        store.con.execute("INSERT INTO cards (lex_id, stem, state, due, created_at) "
                          "VALUES (?, ?, 2, '2030-01-01T04:00:00.000+00:00', '2026-01-01T00:00:00.000+00:00')",
                          (lex, stem))
    store.con.commit()
    known = store.con.execute("""SELECT COUNT(*) FROM bhsa.words w WHERE EXISTS (
        SELECT 1 FROM cards c WHERE c.lex_id = w.lex_id AND c.state = 2
        AND (c.stem = '*' OR c.stem = w.stem))""").fetchone()[0]
    total = store.con.execute("SELECT COUNT(*) FROM bhsa.words w JOIN bhsa.lexemes l USING (lex_id) "
                              "WHERE l.corpus = 'bhsa'").fetchone()[0]
    assert stats.coverage(store) == pytest.approx(known / total)
    books = stats.coverage_by_book(store, corpus="bhsa")
    assert sum(b.known for b in books) == known and sum(b.words for b in books) == total


def test_item_group(store, clock):
    """Each word says which count it comes from: new, learning or due."""
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=2), clock)
    item = s.next_item()
    assert item.group == "new"
    s.rate(item, Rating.Again)                  # learning step, due in 1 minute
    clock.advance(minutes=1)
    item = s.next_item()
    assert item.group == "new"                  # the second new word comes first (not the same lexeme)
    s.rate(item, Rating.Easy)
    item = s.next_item()
    assert item.group == "learning"
    s.rate(item, Rating.Again)
    clock.advance(days=1)                       # left in learning since yesterday -> due
    s = session(store, None, clock)
    item = s.next_item()
    assert item.group == "due" and not item.is_new


# --- Greek New Testament ------------------------------------------------------------

def test_greek_plan_and_filters(store):
    keys = decks.deck_cards(store.con, DeckConfig(corpus="n1904", plan_id="greek-frequency",
                                                  languages=["Greek"]))
    assert len(keys) == 5396 and keys[0] == CardKey("grc:ὁ", "*") and keys[1].lex_id == "grc:καί"
    # Hebrew decks never contain Greek words and vice versa.
    assert all(k.lex_id.startswith("grc:") for k in keys)
    hebrew = decks.deck_cards(store.con, DeckConfig(plan_id="hebrew-frequency"))
    assert not any(k.lex_id.startswith("grc:") for k in hebrew)
    # Only verbs with aorist passive forms (filters apply to verbs only).
    cfg = DeckConfig(corpus="n1904", pos=["verb"], tenses=["aorist"], voices=["passive"])
    verbs = decks.deck_cards(store.con, cfg)
    assert 100 < len(verbs) < 1000
    for node, _ in decks.occurrences(store.con, cfg, verbs[0]):
        w = store.word(node)
        assert (w["tense"], w["voice"]) == ("aorist", "passive")
    subj = decks.deck_cards(store.con, DeckConfig(corpus="n1904", pos=["verb"], moods=["optative"]))
    assert 0 < len(subj) < 60


def test_greek_book_and_chapters(store):
    cfg = DeckConfig(corpus="n1904", passages=[Passage("John", 1, 1)])
    keys = decks.deck_cards(store.con, cfg)
    assert CardKey("grc:λόγος", "*") in keys and 50 < len(keys) < 200
    for node, _ in decks.occurrences(store.con, cfg, CardKey("grc:λόγος", "*")):
        assert store.reference(store.word(node)["verse_id"]).startswith("John 1:")


def test_greek_study_item(store, clock):
    s = session(store, DeckConfig(corpus="n1904", plan_id="greek-frequency", languages=["Greek"],
                                  gloss_language="Danish", new_per_day=3), clock)
    item = s.next_item()
    assert item.key.lex_id == "grc:ὁ" and item.language == "Greek" and not item.rtl
    assert item.gloss == "den, det, de"                       # corrected Danish gloss
    assert item.node in [w.node for w in item.clause] and 1 <= len(item.clause) <= 31
    verbs = session(store, DeckConfig(corpus="n1904", pos=["verb"], new_per_day=1), clock, "verbs")
    verb = verbs.next_item()
    assert verb.key.lex_id == "grc:εἰμί" and verb.sp == "verb"
    assert verb.mood != "NA" and verb.tense != "NA"
    assert store.glosses(verb.key.lex_id, "Danish")["default"] == "er"


def test_greek_gloss_languages(store):
    langs = store.gloss_languages("n1904")
    assert {"Danish", "English", "Dutch", "Portuguese", "Swahili", "Spanish"} <= set(langs)
    assert "Danish" in store.gloss_languages("bhsa") and "Swahili" not in store.gloss_languages("bhsa")


def test_greek_coverage_separate(store):
    from vocab import stats
    store.con.execute("INSERT INTO cards (lex_id, stem, state, due, created_at) VALUES "
                      "('grc:καί', '*', 2, '2030-01-01T04:00:00.000+00:00', '2026-01-01T00:00:00.000+00:00')")
    store.con.commit()
    assert 0.06 < stats.coverage(store, "n1904") < 0.07        # καί: 8,978 of 137,779 words
    assert stats.coverage(store, "bhsa") == 0
    assert stats.corpora_with_progress(store) == ["n1904"]


def test_language_label(store):
    label = lambda **kw: decks.language_label(store.con, DeckConfig(**kw))
    assert label(plan_id="hebrew-frequency", languages=["Hebrew", "Aramaic"]) == "Hebrew"
    assert label(plan_id="aramaic-frequency", languages=["Hebrew", "Aramaic"]) == "Aramaic"
    assert label() == "Hebrew"
    assert label(languages=["Hebrew", "Aramaic"]) == "Hebrew and Aramaic"
    assert label(languages=["Aramaic"]) == "Aramaic"
    assert label(corpus="n1904", plan_id="greek-frequency", languages=["Greek"]) == "Greek"
    assert label(corpus="n1904", languages=["Greek"]) == "Greek"


def test_parse_and_format_passages_with_verses():
    from vocab.decks import format_passages, parse_passages
    verses = {1: 31, 2: 25, 3: 24, 11: 32, 12: 20, 45: 28, 50: 26}   # some chapters of Genesis
    verses.update({c: 30 for c in range(1, 51) if c not in verses})
    assert parse_passages("", verses) == [(1, None, 50, None)]
    assert parse_passages("1-3; 11", verses) == [(1, None, 3, None), (11, None, 11, None)]
    assert parse_passages("45:1-10", verses) == [(45, None, 45, 10)]
    assert parse_passages("2:4-3:24", verses) == [(2, 4, 3, None)]      # 3:24 is the last verse
    assert parse_passages("11:5", verses) == [(11, 5, 11, 5)]
    assert parse_passages("1:1-3:24", verses) == [(1, None, 3, None)]   # whole chapters
    assert parse_passages("3; 2:4-25", verses) == [(2, 4, 3, None)]     # sorted and merged
    assert parse_passages("12:1-3; 12:4-9", verses) == [(12, None, 12, 9)]   # adjacent
    assert parse_passages("Gen 12:1-3", verses) == [(12, None, 12, 3)]
    assert parse_passages("12.1-3", verses) == [(12, None, 12, 3)]       # 12.1 as in some styles
    for bad, message in (("51", "chapters 1–50"), ("2:26", "verses 1–25"), ("x", "not a chapter"),
                         ("3:0", "verses 1–24")):
        with pytest.raises(ValueError, match=message):
            parse_passages(bad, verses)
    for text in ("1–3; 11", "45:1–10", "2:4–3:24", "11:5", "12:1–3; 45:5–50:10"):
        assert format_passages(parse_passages(text, verses), verses) == text
    assert format_passages([(1, None, 50, None)], verses) == ""


def test_passages_with_verses_select_words(store):
    from vocab.decks import passage_nodes
    q = ("SELECT v.chapter, v.verse FROM bhsa.words w JOIN bhsa.verses v "
         "ON v.verse_id = w.verse_id WHERE w.node = ?")
    first, last = passage_nodes(store.con, Passage("Genesis", 2, 3, 4, None))
    assert tuple(store.con.execute(q, (first,)).fetchone()) == (2, 4)
    assert tuple(store.con.execute(q, (last,)).fetchone()) == (3, 24)
    one_verse = decks.deck_cards(store.con, DeckConfig(passages=[Passage("Genesis", 1, 1, 1, 1)]))
    chapters = decks.deck_cards(store.con, DeckConfig(passages=[Passage("Genesis", 1, 3)]))
    part = decks.deck_cards(store.con, DeckConfig(passages=[Passage("Genesis", 2, 3, 4)]))
    assert 0 < len(one_verse) < len(part) < len(chapters)
    greek = decks.deck_cards(store.con, DeckConfig(corpus="n1904", languages=["Greek"],
                                                   passages=[Passage("Mark", 1, 1, None, 15)]))
    assert greek


def test_verses_saved_only_when_used():
    import json
    chapters = DeckConfig(passages=[Passage("Genesis", 1, 11)])
    assert "verse_from" not in chapters.to_json()                # readable by older versions
    verses = DeckConfig(passages=[Passage("Genesis", 2, 3, 4)])
    data = json.loads(verses.to_json())
    assert data["passages"][0]["verse_from"] == 4 and "verse_to" not in data["passages"][0]
    assert DeckConfig.from_json(verses.to_json()) == verses
    assert DeckConfig.from_json(chapters.to_json()) == chapters


def test_general_gloss_for_all_stems(store, clock):
    g = {"hif": "bringe", "qal": "komme"}
    assert expected_gloss(g, "hif", "*") == "bringe"
    assert expected_gloss(g, "hif", "*", general=True) == "komme"
    assert expected_gloss({**g, "default": "gå"}, "hif", "*", general=True) == "gå"
    assert expected_gloss(g, "hif", "hif", general=True) == "bringe"     # a card for one stem
    # In a deck: only hifil forms of BW> ("come"), asked with the stem's or the general meaning.
    for general, gloss in ((False, "bringe, lade komme"), (True, "komme, ankomme, gå ind")):
        cfg = DeckConfig(pos=["verb"], stems=["hif"], rank_max=100, gloss_language="Danish",
                         general_gloss=general)
        assert DeckConfig.from_json(cfg.to_json()).general_gloss is general
        item = session(store, cfg, clock, name=f"general {general}")._make_item(
            CardKey("hbo:BW>[", "*"), None)
        assert (item.stem, item.gloss) == ("hif", gloss)


# --- English translation -----------------------------------------------------

def _english(store, node):
    text, spans = store.translation(store.word(node))
    return text, [text[a:b] for a, b in spans]


def test_translation_is_linked_to_the_words(store):
    assert _english(store, 3) == ("In the beginning God created the heavens and the earth.", ["created"])
    assert _english(store, 5)[1] == []                                # the object marker
    assert _english(store, 8)[1] == ["and"]                           # w- before it
    assert _english(store, 6)[1] == ["the"] and _english(store, 7)[1] == ["the heavens"]
    node = store.con.execute(
        "SELECT w.node FROM bhsa.words w JOIN bhsa.verses v USING (verse_id) WHERE v.book_en = 'John' "
        "AND v.chapter = 3 AND v.verse = 16 AND w.lex_id = 'grc:κόσμος'").fetchone()[0]
    text, parts = _english(store, node)
    assert text.startswith("For God so loved the world") and "world" in parts[0]


def test_translation_spans_are_valid(store):
    n = 0
    for text, spans in store.con.execute(
            "SELECT t.text, l.spans FROM bhsa.translation_links l JOIN bhsa.words w USING (node) "
            "JOIN bhsa.translations t ON t.unit_id = "
            "CASE WHEN w.ctx_from IS NULL THEN w.clause_id ELSE w.verse_id END"):
        for part in spans.split(","):
            start, end = map(int, part.split("-"))
            assert 0 <= start < end <= len(text) and text[start:end].strip() == text[start:end]
        n += 1
    assert n == store.con.execute("SELECT COUNT(*) FROM bhsa.translation_links").fetchone()[0] > 400_000


# --- maximum interval ---------------------------------------------------------

def test_maximum_interval_caps_new_intervals(store, clock):
    s = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=1, max_interval=7), clock)
    item = s.next_item()
    for _ in range(5):                                   # would grow to months
        assert all((due - clock.now).days <= 7 for due in s.preview(item).values())
        out = s.rate(item, Rating.Easy)
        assert out.due <= clock.now + timedelta(days=7)
        clock.now = out.due + timedelta(hours=1)
        s.cfg.new_per_day = 0
        item = s.next_item()
    assert out.due.date() == (clock.now).date()


def test_maximum_interval_brings_back_words_scheduled_later(store, clock):
    cfg = DeckConfig(plan_id="hebrew-frequency", new_per_day=0)
    free = session(store, cfg, clock, name="free")
    key = free.keys[0]
    due = ts(clock.now + timedelta(days=200))
    store.con.execute("INSERT INTO cards (lex_id, stem, state, stability, difficulty, due, last_review, "
                      "created_at) VALUES (?, ?, 2, 200, 5, ?, ?, ?)",
                      (*key, due, ts(clock.now), ts(clock.now)))
    capped = session(store, DeckConfig(plan_id="hebrew-frequency", new_per_day=0, max_interval=30),
                     clock, name="capped")
    clock.advance(days=29)
    assert capped.counts().review == 0 and capped.next_item() is None
    clock.now = clock.now.replace(hour=5) + timedelta(days=1)     # day 30, from the morning
    assert capped.counts().review == 1 and capped.next_item().key == key
    assert free.counts().review == 0 and free.next_item() is None
    assert store.con.execute("SELECT due FROM cards").fetchone()[0] == due     # untouched
    capped.rate(capped.next_item(), Rating.Good)
    assert capped.counts().review == 0


def test_maximum_interval_is_validated_and_saved():
    assert DeckConfig.from_json(DeckConfig(max_interval=30).to_json()).max_interval == 30
    assert DeckConfig.from_json("{}").max_interval is None
    with pytest.raises(ValueError):
        DeckConfig(max_interval=0).validate()
