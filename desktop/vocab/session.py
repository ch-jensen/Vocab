"""A study session on one deck: what to show next, and recording answers with FSRS.

Order of cards, as in Anki:
1. learning / relearning cards that are due,
2. review cards that are due (up to the deck's daily review limit),
3. new cards in deck order, in grammar decks mixed (see grammar.pick_new), up to the
   deck's daily new-card limit.
When none of these are due, the session is finished for now, even if words in
learning will be due again in a few minutes; the screen then says when (no
"learn ahead": cards are never shown before they are due).
The same lexeme is not shown twice in a row if anything else is available.

The day starts at 04:00 local time, as in Anki. As in Anki, learned words are
due for the whole study day they fall on: a word due today at 19:48 can be
reviewed from 04:00. Words in learning keep their exact times (1 or 10 minutes).
With a maximum interval in the deck, learned words also return once that many days
have passed since their last review, even if they are scheduled for later (in
another deck, or before the maximum was set). The stored schedule is left alone.
A word left in learning from an earlier day (its step was never finished) is
counted and studied with the due words at the start of the next day; "learning"
only covers steps taken today.
"""

from __future__ import annotations

import json
import random
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Callable

from fsrs import Card, Rating, Scheduler, State

from .glosses import gloss_source
from . import answers, grammar, script
from .decks import ALL_STEMS, RTL_LANGUAGES, CardKey, Deck, deck_cards, occurrences
from .occurrences import choose_occurrence
from .store import DAY_ROLLOVER_HOUR, Store, day_start, parse_ts, ts  # noqa: F401 (re-exported)

NEW = 0  # state_before for a card's first review


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def scheduled_due(card: Card, tz: tzinfo | None = None) -> datetime:
    """When a card is next due, as stored.

    As in Anki, a learned word (FSRS state Review) is scheduled to a day, not a
    time: its due time is set to the start of that study day (04:00 local).
    Words in learning keep their exact due time (1 or 10 minutes).
    """
    if card.state == State.Review:
        return day_start(card.due, tz)
    return card.due


@dataclass
class ClauseWord:
    node: int
    form: str
    trailer: str
    qere: str | None


@dataclass
class StudyItem:
    key: CardKey
    card_id: int | None        # None for a new card
    is_new: bool
    node: int                  # the occurrence shown
    clause: list[ClauseWord]
    reference: str
    lex_utf8: str
    voc_lex_utf8: str
    sp: str
    freq: int                  # of the lexeme; grammar decks: of the form, in any word
    rank: int
    stem: str                  # stem of this occurrence ('NA' for non-verbs)
    tense: str
    gloss: str                 # gloss text to show after answering
    expected: list[str]        # accepted answers
    group: str = "new"         # which count it was taken from: 'new' | 'learning' | 'due'
    language: str = "Hebrew"   # 'Hebrew' | 'Aramaic' | 'Greek'
    voice: str = "NA"          # Greek verbs
    mood: str = "NA"
    noun_case: str = "NA"      # Greek nouns, adjectives, pronouns, participles
    # English text and the parts (start, end) that render the word; None if not shown.
    translation: tuple[str, list[tuple[int, int]]] | None = None
    # Script decks: the part of the word (start, end) that is asked about.
    part: tuple[int, int] | None = None
    # ... and what of it to colour: (start, end, marks), see script.colour_segments.
    segments: list[tuple[int, int, str]] | None = None
    # Grammar decks: the lexeme shown (the card is a form), and what is asked about it.
    lexeme: str = ""
    questions: list[grammar.Question] | None = None
    # ... and what to ask if another part of speech is ticked (see grammar.alternatives).
    alternatives: dict[str, list[grammar.Question]] | None = None
    # ... and the other answers that the same spelling could have elsewhere, if any.
    others: list[dict] | None = None
    clue: tuple[str, str] | None = None       # a feature that decides, and its value

    @property
    def lex_id(self) -> str:
        """The lexeme of the word shown."""
        return self.lexeme or self.key.lex_id

    @property
    def card_stem(self) -> str:
        """The verbal stem the card is limited to, if any."""
        return ALL_STEMS if self.is_grammar else self.key.stem

    @property
    def is_grammar(self) -> bool:
        return self.questions is not None

    @property
    def is_script(self) -> bool:
        return script.is_script(self.key.lex_id)

    @property
    def rtl(self) -> bool:
        """Written right to left (Hebrew and Aramaic)."""
        return self.language in RTL_LANGUAGES


@dataclass
class Outcome:
    rating: Rating
    result: answers.AnswerResult | None   # None when self-graded
    gloss: str
    due: datetime
    state: State


@dataclass
class Counts:
    new: int             # new words still to be introduced today
    learning: int        # words in learning that are due now
    review: int          # graduated words due for review now (within the daily limit)
    learning_later: int = 0   # words in learning not due yet but coming back later today


def expected_gloss(glosses: dict[str, str], occurrence_stem: str, card_stem: str,
                   general: bool = False) -> str:
    """Gloss for an occurrence: its stem's own gloss, else the General gloss, else
    the gloss of the basic stem (see glosses.gloss_source). With `general`, the
    stem of the occurrence is ignored; a card for one stem keeps that stem's gloss."""
    if card_stem != ALL_STEMS:
        stem = card_stem
    else:
        stem = "" if general else occurrence_stem
    source = gloss_source(glosses, stem)
    return glosses[source] if source else ""


def card_from_row(row: sqlite3.Row) -> Card:
    return Card(card_id=row["card_id"], state=State(row["state"]), step=row["step"],
                stability=row["stability"], difficulty=row["difficulty"],
                due=parse_ts(row["due"]), last_review=parse_ts(row["last_review"]))


def fsrs_parameters(store: Store) -> list[float] | None:
    """Parameters fitted to this user's history, if the optimiser has been run."""
    value = store.get_meta("fsrs_parameters")
    return json.loads(value) if value else None


class StudySession:
    def __init__(self, store: Store, deck: Deck, *,
                 clock: Callable[[], datetime] = utcnow,
                 tz: tzinfo | None = None,
                 rng: random.Random | None = None,
                 fuzzing: bool = True):
        self.store = store
        self.con = store.con
        self.deck = deck
        self.cfg = deck.config
        self.clock = clock
        self.tz = tz
        self.rng = rng or random.Random()
        params = fsrs_parameters(store)
        kwargs = {"parameters": params} if params else {}
        if self.cfg.max_interval is not None:
            kwargs["maximum_interval"] = self.cfg.max_interval
        self.scheduler = Scheduler(desired_retention=self.cfg.desired_retention,
                                   enable_fuzzing=fuzzing, **kwargs)
        self.keys = deck_cards(self.con, self.cfg)
        self._load_keys()
        self.last_lex: str | None = None
        # Study ahead: words in learning that come back later today are shown now,
        # without waiting for their step. Chosen on the "finished for now" screen.
        self.learn_ahead = False

    # --- queue -------------------------------------------------------------
    def _load_keys(self) -> None:
        self.con.execute("DROP TABLE IF EXISTS temp.deck_keys")
        self.con.execute("CREATE TEMP TABLE deck_keys (lex_id TEXT, stem TEXT, ord INTEGER, "
                         "PRIMARY KEY (lex_id, stem))")
        self.con.executemany("INSERT INTO temp.deck_keys VALUES (?, ?, ?)",
                             [(k.lex_id, k.stem, i) for i, k in enumerate(self.keys)])

    def _done_today(self) -> tuple[int, int]:
        """(new cards introduced today, review cards reviewed today) in this deck."""
        since = ts(day_start(self.clock(), self.tz))
        row = self.con.execute("""
            SELECT COUNT(DISTINCT CASE WHEN state_before = 0 THEN card_id END),
                   COUNT(DISTINCT CASE WHEN state_before = 2 THEN card_id END)
            FROM reviews WHERE deck_id = ? AND reviewed_at >= ?""",
            (self.deck.deck_id, since)).fetchone()
        return row[0], row[1]

    def _limit_reached(self, today: datetime) -> str:
        """Learned words last reviewed before this time have reached the deck's
        maximum interval by the study day starting at `today`."""
        if self.cfg.max_interval is None:
            return ""                    # before any time
        return ts(day_start(today + timedelta(hours=12) - timedelta(days=self.cfg.max_interval - 1),
                            self.tz))

    @property
    def is_script(self) -> bool:
        return self.cfg.kind == "script"

    def gate(self) -> script.Gate | None:
        """Script decks: which stages are open (see script.gate)."""
        return script.gate(self.con, self.keys) if self.is_script else None

    def _new_cutoff(self) -> int:
        """New cards are taken from the first this many cards of the deck (in order):
        in a script deck, those of the stages that are open."""
        gate = self.gate()
        return gate.cutoff if gate else len(self.keys)

    def counts(self) -> Counts:
        now = ts(self.clock())
        today = day_start(self.clock(), self.tz)
        end_of_day = ts(today + timedelta(days=1))
        new_today, reviews_today = self._done_today()
        learning, carried, review, learning_later = self.con.execute("""
            SELECT
              -- in learning, due now, from a step taken today
              COALESCE(SUM(c.state IN (1, 3) AND c.due >= :sod AND c.due <= :now), 0),
              -- left in learning from an earlier day: counted as due
              COALESCE(SUM(c.state IN (1, 3) AND c.due < :sod), 0),
              -- learned words due any time today
              COALESCE(SUM(c.state = 2 AND (c.due < :eod OR c.last_review < :limit)), 0),
              -- in learning, coming back later today
              COALESCE(SUM(c.state IN (1, 3) AND c.due > :now AND c.due < :eod), 0)
            FROM cards c JOIN temp.deck_keys k ON k.lex_id = c.lex_id AND k.stem = c.stem
            """, {"now": now, "sod": ts(today), "eod": end_of_day,
                  "limit": self._limit_reached(today)}).fetchone()
        unseen = self.con.execute("""
            SELECT COUNT(*) FROM temp.deck_keys k
            WHERE k.ord < ?
              AND NOT EXISTS (SELECT 1 FROM cards c WHERE c.lex_id = k.lex_id AND c.stem = k.stem)
            """, (self._new_cutoff(),)).fetchone()[0]
        return Counts(new=min(unseen, max(self.cfg.new_per_day - new_today, 0)),
                      learning=learning,
                      review=carried + min(review,
                                           max(self.cfg.max_reviews_per_day - reviews_today, 0)),
                      learning_later=learning_later)

    def _due_cards(self, states: tuple[int, ...], until: datetime, limit: int,
                   before: bool = False, since: datetime | None = None,
                   reviewed_before: str = "") -> list[sqlite3.Row]:
        """Cards in `states` due at or before `until` (strictly before, if `before`),
        and not before `since` if given; also those last reviewed before `reviewed_before`."""
        marks = ",".join("?" * len(states))
        op = "<" if before else "<="
        params: list = [*states, ts(until), reviewed_before]
        lower = ""
        if since is not None:
            lower = "AND c.due >= ?"
            params.append(ts(since))
        return self.con.execute(f"""
            SELECT c.* FROM cards c
            JOIN temp.deck_keys k ON k.lex_id = c.lex_id AND k.stem = c.stem
            WHERE c.state IN ({marks}) AND (c.due {op} ? OR c.last_review < ?) {lower}
            ORDER BY c.due LIMIT ?""", (*params, limit)).fetchall()

    def _new_keys(self, limit: int) -> list[CardKey]:
        return [CardKey(r[0], r[1]) for r in self.con.execute("""
            SELECT k.lex_id, k.stem FROM temp.deck_keys k
            WHERE k.ord < ?
              AND NOT EXISTS (SELECT 1 FROM cards c WHERE c.lex_id = k.lex_id AND c.stem = k.stem)
            ORDER BY k.ord LIMIT ?""", (self._new_cutoff(), limit))]

    def _new_forms(self) -> list[CardKey]:
        """The next new card of a grammar deck, if any."""
        begun = {tuple(r) for r in self.con.execute(
            "SELECT c.lex_id, c.stem FROM cards c JOIN temp.deck_keys k "
            "ON k.lex_id = c.lex_id AND k.stem = c.stem")}
        new = [k for k in self.keys if tuple(k) not in begun]
        if not new:
            return []
        often = grammar.frequencies(self.con, self.cfg.corpus, self.cfg.passages)
        return [grammar.pick_new(new, [k for k in self.keys if tuple(k) in begun], often, self.rng)]

    def _candidates(self) -> list[tuple[CardKey, sqlite3.Row | None]]:
        now = self.clock()
        new_today, reviews_today = self._done_today()
        out: list[tuple[CardKey, sqlite3.Row | None]] = []
        today = day_start(now, self.tz)
        learning = (State.Learning, State.Relearning)
        # 1. Learning steps taken today that are due now (or later today, when
        #    studying ahead).
        until = today + timedelta(days=1) if self.learn_ahead else now
        for row in self._due_cards(learning, until, 2, before=self.learn_ahead, since=today):
            out.append((CardKey(row["lex_id"], row["stem"]), row))
        # 2. Due: words left in learning from an earlier day, then learned words due
        #    any time today (not only what is due this minute).
        for row in self._due_cards(learning, today, 2, before=True):
            out.append((CardKey(row["lex_id"], row["stem"]), row))
        review_left = self.cfg.max_reviews_per_day - reviews_today
        if review_left > 0:
            end_of_day = today + timedelta(days=1)
            for row in self._due_cards((State.Review,), end_of_day, min(review_left, 2),
                                       before=True, reviewed_before=self._limit_reached(today)):
                out.append((CardKey(row["lex_id"], row["stem"]), row))
        new_left = self.cfg.new_per_day - new_today
        if self.cfg.kind == "grammar":
            if new_left > 0 and all(key.lex_id == self.last_lex for key, _ in out):
                out += [(k, None) for k in self._new_forms()]
        elif new_left > 0:
            out += [(k, None) for k in self._new_keys(min(new_left, 2))]
        return out

    def next_learning_due(self) -> tuple[datetime, int] | None:
        """When the next word in learning is due today, and how many are waiting.

        Used for the "finished for now" screen. Returns None when no word in
        learning is due before the end of the study day.
        """
        end_of_day = day_start(self.clock(), self.tz) + timedelta(days=1)
        row = self.con.execute("""
            SELECT MIN(c.due), COUNT(*) FROM cards c
            JOIN temp.deck_keys k ON k.lex_id = c.lex_id AND k.stem = c.stem
            WHERE c.state IN (1, 3) AND c.due < ?""", (ts(end_of_day),)).fetchone()
        return (parse_ts(row[0]), row[1]) if row[0] else None

    def next_item(self) -> StudyItem | None:
        candidates = self._candidates()
        if not candidates:
            return None
        others = [c for c in candidates if c[0].lex_id != self.last_lex]
        key, row = (others or candidates)[0]
        return self._make_item(key, row)

    # --- building an item --------------------------------------------------
    def group_of(self, row: sqlite3.Row | None) -> str:
        """Which count a card belongs to now, using the same rules as counts()."""
        if row is None:
            return "new"
        if row["state"] in (State.Learning, State.Relearning) and \
                row["due"] >= ts(day_start(self.clock(), self.tz)):
            return "learning"            # a step taken today
        return "due"                     # learned, or left in learning since an earlier day

    def _make_item(self, key: CardKey, row: sqlite3.Row | None) -> StudyItem:
        card_id = row["card_id"] if row else None
        last_shown = {}
        if card_id is not None:
            last_shown = {r[0]: r[1] for r in self.con.execute(
                "SELECT node, MAX(reviewed_at) FROM reviews WHERE card_id = ? AND node IS NOT NULL "
                "GROUP BY node", (card_id,))}
        if script.is_script(key.lex_id):
            return self._make_script_item(key, row, last_shown)
        parsing = grammar.is_grammar(key.lex_id)
        words = (grammar.occurrences(self.con, self.cfg, key, self.rng) if parsing
                 else occurrences(self.con, self.cfg, key))
        node = choose_occurrence(words, last_shown, self.rng)
        word = self.store.word(node)
        lex = self.store.lexeme(word["lex_id"])
        glosses = self.store.glosses(word["lex_id"], self.cfg.gloss_language)
        gloss = expected_gloss(glosses, word["stem"], ALL_STEMS if parsing else key.stem,
                               self.cfg.general_gloss)
        asked = grammar.questions(self.con, key, word["lex_id"], self.rng) if parsing else None
        others, clue = (grammar.other_parsings(self.con, key, word["lex_id"], word["form_utf8"])
                        if parsing else (None, None))
        return StudyItem(
            group=self.group_of(row),
            key=key, card_id=card_id, is_new=row is None, node=node,
            clause=[ClauseWord(r[0], r[1], r[2], r[3]) for r in self.store.context_words(word)],
            reference=self.store.reference(word["verse_id"]),
            lex_utf8=lex["lex_utf8"], voc_lex_utf8=lex["voc_lex_utf8"], sp=lex["sp"],
            freq=grammar.frequency(self.con, self.cfg, key) if parsing else lex["freq"],
            rank=lex["rank"], stem=word["stem"], tense=word["tense"],
            language=lex["language"], voice=word["voice"], mood=word["mood"],
            noun_case=word["noun_case"],
            gloss=gloss, expected=answers.split_glosses(gloss),
            translation=self.store.translation(word) if self.cfg.show_translation else None,
            lexeme=word["lex_id"],
            questions=asked, others=others, clue=clue,
            alternatives=grammar.alternatives(self.con, asked, self.cfg, lex["language"], word["lex_id"],
                                              self.rng) if parsing else None,
        )

    def _make_script_item(self, key: CardKey, row: sqlite3.Row | None,
                          last_shown: dict[int, str]) -> StudyItem:
        """A letter (or later: vowel, word) shown in a real word, highlighted."""
        corpus, unit = script.unit_of(key)
        examples = script.examples(self.con, key)
        node = choose_occurrence(examples, last_shown, self.rng)
        form = next(f for n, f in examples if n == node)
        part = script.span(self.con, key, node)
        if corpus == "bhsa" and unit.stage == 1:
            form, part = script.plain_hebrew(form, part)      # letters: no vowels yet
        word = self.store.word(node)
        shown, gloss, expected = unit.shown, unit.answer, unit.accepted
        segments = script.colour_segments(form, part, unit)
        sp = unit.kind
        if unit.transliterated:
            # The syllable, coloured in its word, to transliterate: לָ → lā, כָּל־ → kol, exactly.
            shown, sp = form[part[0]:part[1]], "syllable"
            gloss = script.transliteration(corpus, form, part)
            expected = [gloss]
            if unit.kind == "word":
                sp, segments = "word", []                # the whole word, nothing coloured
        return StudyItem(
            group=self.group_of(row), key=key, card_id=row["card_id"] if row else None,
            is_new=row is None, node=node, clause=[ClauseWord(node, form, "", None)],
            reference=self.store.reference(word["verse_id"]),
            lex_utf8=shown, voc_lex_utf8=shown, sp=sp,
            freq=script.frequency(self.con, key), rank=self.keys.index(key),
            stem="NA", tense="NA", gloss=gloss, expected=expected,
            language="Greek" if corpus == "n1904" else "Hebrew",
            part=part, segments=segments)

    def preview(self, item: StudyItem) -> dict[Rating, datetime]:
        """When the card would next be due for each rating (nothing is saved)."""
        now = self.clock()
        row = self.con.execute("SELECT * FROM cards WHERE lex_id = ? AND stem = ?",
                               item.key).fetchone()
        out = {}
        for rating in Rating:
            card = card_from_row(row) if row else Card(card_id=0, state=State.Learning, due=now)
            out[rating] = scheduled_due(self.scheduler.review_card(card, rating, now)[0], self.tz)
        return out

    # --- answering ---------------------------------------------------------
    def reference_ms(self, item: StudyItem, text: str) -> float:
        """The user's typical time for a right answer as long as `text`, from answers of
        the same kind: glosses, names of letters, or transliterations (whose signs take
        longer to type)."""
        rows = self.con.execute(
            "SELECT r.duration_ms, r.answer, c.lex_id, c.stem FROM reviews r JOIN cards c USING (card_id) "
            "WHERE r.mode = 'typed' AND r.correct = 1 AND r.duration_ms IS NOT NULL "
            f"AND r.answer <> '' AND c.lex_id {'' if item.is_script else 'NOT '}LIKE '{script.PREFIX}%' "
            "ORDER BY r.reviewed_at DESC LIMIT ?", (answers.HISTORY * (2 if item.is_script else 1),))
        history = [(r[0], len(r[1].strip())) for r in rows
                   if not item.is_script or self._transliterated(CardKey(r[2], r[3]))
                   == self._transliterated(item.key)]
        return answers.reference_time(history[:answers.HISTORY], len(text.strip()))

    @staticmethod
    def _transliterated(key: CardKey) -> bool:
        return script.unit_of(key)[1].transliterated

    def answer(self, item: StudyItem, text: str, duration_ms: int) -> Outcome:
        """Record a typed answer; the rating is derived from correctness and time."""
        if item.is_script:
            result = script.check_answer(item.key, text, item.expected)
        else:
            result = answers.check_answer(text, item.expected)
        rating = answers.rating_for(result, duration_ms, self.reference_ms(item, text), item.is_new)
        return self._record(item, rating, duration_ms, "typed", text, result)

    def tick(self, item: StudyItem, given: grammar.Answers, duration_ms: int) -> Outcome:
        """Record the ticked answers to a grammar card; right only if all of them are."""
        result = grammar.check(item.questions, given)
        history = [(r[0], r[1]) for r in self.con.execute(
            "SELECT duration_ms, answer FROM reviews WHERE mode = 'tick' AND correct = 1 "
            "AND duration_ms IS NOT NULL ORDER BY reviewed_at DESC LIMIT 100")]
        reference = grammar.reference_ms(history, len(item.questions))
        rating = answers.rating_for(result, duration_ms, reference, item.is_new)
        return self._record(item, rating, duration_ms, "tick",
                            grammar.answer_text(item.questions, given), result)

    def rate(self, item: StudyItem, rating: Rating, duration_ms: int | None = None) -> Outcome:
        """Record a self-graded review (Anki's 'show answer' mode)."""
        return self._record(item, Rating(rating), duration_ms, "self", None, None)

    def _record(self, item: StudyItem, rating: Rating, duration_ms: int | None, mode: str,
                text: str | None, result: answers.AnswerResult | None) -> Outcome:
        now = self.clock()
        if item.card_id is None:
            row = self.con.execute("SELECT * FROM cards WHERE lex_id = ? AND stem = ?",
                                   item.key).fetchone()
        else:
            row = self.con.execute("SELECT * FROM cards WHERE card_id = ?", (item.card_id,)).fetchone()

        if row is None:
            cur = self.con.execute(
                "INSERT INTO cards (lex_id, stem, state, step, due, created_at) VALUES (?, ?, ?, 0, ?, ?)",
                (item.key.lex_id, item.key.stem, int(State.Learning), ts(now), ts(now)))
            card = Card(card_id=cur.lastrowid, state=State.Learning, due=now)
            state_before = NEW
        else:
            card = card_from_row(row)
            state_before = int(card.state)

        card, _log = self.scheduler.review_card(card, rating, now, duration_ms)
        card.due = scheduled_due(card, self.tz)     # learned words: 04:00 on their day
        self.con.execute("""
            UPDATE cards SET state = ?, step = ?, stability = ?, difficulty = ?, due = ?, last_review = ?
            WHERE card_id = ?""",
            (int(card.state), card.step, card.stability, card.difficulty, ts(card.due),
             ts(card.last_review) if card.last_review else None, card.card_id))
        self.con.execute("""
            INSERT INTO reviews (card_id, deck_id, node, reviewed_at, rating, duration_ms, mode,
                                 answer, correct, typo, state_before)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (card.card_id, self.deck.deck_id, item.node, ts(now), int(rating), duration_ms, mode,
             text, None if result is None else int(result.correct),
             int(bool(result and result.typo)), state_before))
        self.con.commit()
        self.last_lex = item.key.lex_id
        return Outcome(rating, result, item.gloss, card.due, card.state)
