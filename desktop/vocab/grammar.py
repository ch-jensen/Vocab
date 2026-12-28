"""Learning grammar: the parts of speech, and parsing inflected forms.

A card is a grammatical form, e.g. qal wayyiqtol 3rd person masculine singular of a
III-he verb. Each review shows it in another attested word (וַיַּעַשׂ, וַיִּבֶן, …), so
what is learned is the pattern, not a word. The deck decides which words and forms
are included and which features are asked (person, gender, stem, …). A card belongs to
the form *and* the features asked, since knowing the person of a form doesn't mean
knowing its verb class; decks asking the same features share their progress.

Two things differ from the values in the BHSA:
* State is only given to nouns, adjectives and participles, and a word with a
  pronominal suffix has the state 'suffix' (the BHSA calls it absolute).
* Nouns and adjectives whose gender the BHSA leaves open (e.g. אֶרֶץ in most places)
  are not used in cards that ask the gender.
"""

from __future__ import annotations

import math
import random
import re
import sqlite3
import statistics
import unicodedata
from array import array
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from functools import lru_cache

from . import decks as decks_mod
from . import forms
from .answers import AnswerResult
from .decks import CardKey, DeckConfig
from .forms import FIELDS, WordForm

PREFIX = "gram:"
LANGUAGE_CODES = {"Hebrew": "hbo", "Aramaic": "arc", "Greek": "grc"}
CORPUS_CODES = {"bhsa": ("hbo", "arc"), "n1904": ("grc",)}

UNKNOWN = "NA"            # the form doesn't show it, e.g. the person of an infinitive

POS_LABELS = {
    "subs": "noun", "verb": "verb", "adjv": "adjective", "advb": "adverb",
    "prep": "preposition", "conj": "conjunction", "nmpr": "proper noun",
    "art": "article", "prps": "personal pronoun", "prde": "demonstrative pronoun",
    "prin": "interrogative pronoun", "inrg": "interrogative particle",
    "nega": "negative", "intj": "interjection",
    "pron": "pronoun", "num": "numeral",          # Greek (N1904)
}

# --- features --------------------------------------------------------------------

# In the order they are asked. The names are used in DeckConfig.test and in card keys.
FEATURES = {
    "pos": "Part of speech",
    "lexeme": "Lexeme", "class": "Verb class", "stem": "Stem", "tense": "Tense", "voice": "Voice",
    "mood": "Mood", "person": "Person", "gender": "Gender", "number": "Number", "case": "Case",
    "state": "State", "suffix": "Suffix", "sfx_person": "Suffix person",
    "sfx_gender": "Suffix gender", "sfx_number": "Suffix number",
}
_SUFFIX = ("suffix", "sfx_person", "sfx_gender", "sfx_number")
_NOMINAL = ("lexeme", "gender", "number", "state", *_SUFFIX)
_GREEK_NOMINAL = ("lexeme", "gender", "number", "case")

_WITH_SUFFIX = ("lexeme", *_SUFFIX)        # only their suffix can be parsed: לֹו, הִנְנִי, אַיֹּו

# The features each part of speech has, besides the part of speech itself ('pos'). Those
# with none are only in decks that ask the part of speech.
APPLIES = {
    "bhsa": {
        "verb": ("lexeme", "class", "stem", "tense", "person", "gender", "number", "state", *_SUFFIX),
        "subs": _NOMINAL, "adjv": _NOMINAL,
        "prps": ("person", "gender", "number"), "prde": ("gender", "number"),
        "prep": _WITH_SUFFIX, "intj": _WITH_SUFFIX, "inrg": _WITH_SUFFIX,
        "nmpr": (), "art": (), "conj": (), "advb": (), "nega": (), "prin": (),
    },
    "n1904": {
        "verb": ("lexeme", "class", "tense", "voice", "mood", "person", "gender", "number", "case"),
        "subs": _GREEK_NOMINAL, "adjv": _GREEK_NOMINAL, "nmpr": _GREEK_NOMINAL,
        "pron": _GREEK_NOMINAL, "art": ("gender", "number", "case"),
        "prep": (), "conj": (), "advb": (), "intj": (), "num": (),
    },
}
DEFAULT_TEST = {"bhsa": ["stem", "tense", "person", "gender", "number", "state"],
                "n1904": ["tense", "voice", "mood", "person", "gender", "number", "case"]}


def features(corpus: str) -> list[str]:
    """The features that can be asked in a text, in the order they are asked."""
    used = {"pos", *(f for fs in APPLIES[corpus].values() for f in fs)}
    return [f for f in FEATURES if f in used]


# --- verb classes ------------------------------------------------------------------

CLASSES = {
    "bhsa": {"I-gutt": "I-guttural", "I-aleph": "I-aleph", "I-nun": "I-nun", "I-yod": "I-yod",
             "II-gutt": "II-guttural", "II-waw": "II-waw", "II-yod": "II-yod",
             "III-gutt": "III-guttural", "III-aleph": "III-aleph", "III-he": "III-he",
             "gem": "geminate", "strong": "strong", "other": "four consonants"},
    "n1904": {"omega": "-ω", "alpha": "-άω", "epsilon": "-έω", "omicron": "-όω",
              "mai": "-μαι", "mi": "-μι", "other": "other"},
}
_FINALS = str.maketrans("ךםןףץ", "כמנפצ")
# Verbs whose middle waw or yod is a consonant throughout: not II-waw or II-yod.
_CONSONANTAL = {">JB[", "GW<[", "CW<[", "<WT[", "<WL[", "YWX[", "<JP["}
# Roots that end in a he that is a real consonant (mappiq): III-guttural.
_REAL_HE = {"GBH[", "NGH[", "TMH[", "KMH[", "MHH["}


def verb_class(lex: str, lex_utf8: str) -> tuple[str, ...]:
    """The classes of a Hebrew or Aramaic verb, from the letters of its root:
    עשׂה -> I-guttural and III-he. ('strong' if none applies.)"""
    root = [c for c in lex_utf8.translate(_FINALS) if "א" <= c <= "ת"]
    if len(root) != 3:
        return ("other",)
    lex = re.sub(r"=+", "", lex)
    one, two, three = root
    out = []
    if one == "א":
        out.append("I-aleph")
    elif one in "החע":
        out.append("I-gutt")
    elif one == "נ":
        out.append("I-nun")
    elif one == "י":
        out.append("I-yod")
    if three == "ה" and lex not in _REAL_HE:
        last = "III-he"
    else:
        last = {"א": "III-aleph", "ה": "III-gutt", "ח": "III-gutt", "ע": "III-gutt"}.get(three)
    if two == three and last != "III-he":
        return (*out, "gem")
    if two in "אהחע":
        out.append("II-gutt")
    elif two in "וי" and last != "III-he" and lex not in _CONSONANTAL:
        out.append("II-waw" if two == "ו" else "II-yod")
    if last:
        out.append(last)
    return tuple(out) or ("strong",)


def greek_class(lemma: str) -> tuple[str, ...]:
    """The class of a Greek verb, from the ending of its dictionary form."""
    plain = "".join(c for c in unicodedata.normalize("NFD", lemma) if not unicodedata.combining(c))
    for ending, name in (("μαι", "mai"), ("μι", "mi"), ("αω", "alpha"), ("εω", "epsilon"),
                         ("οω", "omicron"), ("ω", "omega")):
        if plain.endswith(ending):
            return (name,)
    return ("other",)


def verb_classes(con: sqlite3.Connection) -> dict[str, tuple[str, ...]]:
    """lex_id -> the classes of every verb."""
    return decks_mod._cached(con, ("verb classes",), lambda: {
        r[0]: greek_class(r[2]) if r[3] == "n1904" else verb_class(r[1], r[2])
        for r in con.execute("SELECT lex_id, lex, lex_utf8, corpus FROM bhsa.lexemes WHERE sp = 'verb'")})


# --- cards ---------------------------------------------------------------------------

# What makes up a form, in the order of the card key; the verb class comes last.


def _state(form: dict[str, str]) -> str:
    """State as asked: only of nouns, adjectives and participles, and 'suffix' with one."""
    if form["state"] == UNKNOWN or (form["sp"] == "verb" and form["tense"] not in ("ptca", "ptcp")):
        return UNKNOWN
    return "suffix" if form["sfx_person"] != UNKNOWN else form["state"]


def is_grammar(lex_id: str) -> bool:
    return lex_id.startswith(PREFIX)


@dataclass(frozen=True)
class Form:
    """What a card is about."""
    language: str                 # 'Hebrew' | 'Aramaic' | 'Greek'
    values: dict[str, str]        # FIELDS -> value
    classes: tuple[str, ...]      # of verbs
    test: tuple[str, ...]         # the features asked


def form_of(key: CardKey) -> Form:
    code, rest = key.lex_id.removeprefix(PREFIX).split(":", 1)
    *values, classes = rest.split("|")
    language = next(lang for lang, c in LANGUAGE_CODES.items() if c == code)
    return Form(language, dict(zip(FIELDS, values)),
                tuple(classes.split("+")) if classes else (), tuple(key.stem.split("+")))


def tested(cfg: DeckConfig, sp: str) -> list[str]:
    """The features a deck asks of a part of speech."""
    wanted = set(cfg.test)
    return [f for f in FEATURES if f in wanted and (f == "pos" or f in APPLIES[cfg.corpus][sp])]


def _attested(con: sqlite3.Connection, corpus: str) -> list[WordForm]:
    """Every form of every lexeme that can be parsed, read once while Vocab runs."""
    return decks_mod._cached(con, ("attested forms", corpus),
                             lambda: _parsed(con, corpus, forms.load(con, corpus)))


def _qere(con: sqlite3.Connection, corpus: str) -> list[WordForm]:
    """The forms of qere/ketiv cases: never asked, but counted (see frequency)."""
    return decks_mod._cached(con, ("qere forms", corpus), lambda: _parsed(
        con, corpus, forms.group(con, corpus, "bhsa", "w.qere_utf8 IS NOT NULL")))


def _parsed(con: sqlite3.Connection, corpus: str, found_forms) -> list[WordForm]:
    same_sp = {r[0]: r[1] for r in con.execute(
        "SELECT lex_id, sp FROM bhsa.lexemes WHERE corpus = ?", (corpus,))}
    out = []
    for lex_id, values, nodes in found_forms:
        sp = values[0]
        if same_sp.get(lex_id) != sp:
            continue
        form = dict(zip(FIELDS, values))
        if corpus == "n1904" and sp != "verb" and "case" in APPLIES[corpus][sp] \
                and form["case"] == UNKNOWN:
            continue                       # five Greek nouns and adjectives without one
        form["state"] = _state(form)
        out.append((lex_id, tuple(form.values()), nodes))
    return out


def _shapes(con: sqlite3.Connection, corpus: str) -> set[tuple]:
    """Every (language, values of FIELDS, verb classes) attested in a corpus."""
    def compute():
        languages = {r[0]: r[1] for r in con.execute("SELECT lex_id, language FROM bhsa.lexemes")}
        classes = verb_classes(con)
        return {(languages[lex_id], values, classes[lex_id] if values[0] == "verb" else ())
                for lex_id, values, _ in _attested(con, corpus)}
    return decks_mod._cached(con, ("shapes", corpus), compute)


def _form_filter(cfg: DeckConfig):
    """A function (values, verb classes) -> whether the deck's choice of forms allows it."""
    # Verbs only, as in vocabulary decks: stem, tense, voice, mood (and class).
    verbal = [(FIELDS.index(name), set(chosen)) for name, chosen in
              (("stem", cfg.stems), ("tense", cfg.tenses), ("voice", cfg.voices), ("mood", cfg.moods))
              if chosen is not None]
    wanted_classes = set(cfg.verb_classes) if cfg.verb_classes is not None else None
    states = {UNKNOWN, *cfg.states} if cfg.states is not None else None
    at_state, at_suffix = FIELDS.index("state"), FIELDS.index("sfx_person")

    def allowed(values: tuple[str, ...], verb: tuple[str, ...]) -> bool:
        if values[0] == "verb":
            if any(values[i] not in chosen for i, chosen in verbal) or (
                    # Strictly: נטה (I-nun and III-he) is not among the III-he verbs.
                    wanted_classes is not None and not wanted_classes.issuperset(verb)):
                return False
        if states is not None and values[at_state] not in states:
            return False
        return cfg.suffix == "any" or (values[at_suffix] != UNKNOWN) == (cfg.suffix == "with")
    return allowed


def found(con: sqlite3.Connection, cfg: DeckConfig) -> dict[str, set[str]]:
    """The features that the chosen words and forms show, with the values each has: what
    is left to choose from, or to ask. (Whatever the deck asks, its ranks and passages.)"""
    allowed = _form_filter(cfg)
    out: dict[str, set[str]] = {}
    shown: dict[str, set[tuple]] = {}
    for language, values, verb in _shapes(con, cfg.corpus):
        sp = values[0]
        if (cfg.languages and language not in cfg.languages) or (
                cfg.pos is not None and sp not in cfg.pos) or not allowed(values, verb):
            continue
        shown.setdefault(sp, set()).add((values, verb))
    for sp, forms_ in shown.items():
        columns = dict(zip(FIELDS, map(set, zip(*(values for values, _ in forms_)))), pos={sp}, lexeme={""})
        columns["class"] = {c for _, verb in forms_ for c in verb}
        columns["suffix"] = {"no" if person == UNKNOWN else "yes" for person in columns["sfx_person"]}
        for feature in ("pos", *APPLIES[cfg.corpus][sp]):
            out.setdefault(feature, set()).update(columns[feature])
    # What none of the forms shows is not a feature of theirs.
    return {f: values for f, values in out.items() if not values <= {UNKNOWN, "no"}}


def value_label(corpus: str, feature: str, value: str) -> str:
    for language in decks_mod.CORPUS_LANGUAGES[corpus]:
        for v, label in options(language, "subs", feature):
            if v == value:
                return label
    return value


def _selected(con: sqlite3.Connection, cfg: DeckConfig):
    """The forms within a deck's selection: (language, lex_id, values, classes, nodes)."""
    conds, params = decks_mod.lexeme_conditions(cfg)
    lexemes = {r[0]: r[1] for r in con.execute(
        f"SELECT l.lex_id, l.language FROM bhsa.lexemes l WHERE {' AND '.join(conds)}", params)}
    classes = verb_classes(con)
    usable = {sp for sp in APPLIES[cfg.corpus] if tested(cfg, sp)}
    allowed = _form_filter(cfg)
    ranges = _ranges(con, cfg.passages)
    # Prepositions and the like without a suffix only where that is a question.
    bare = "pos" in cfg.test or "suffix" in cfg.test
    at_suffix, at_gender = FIELDS.index("sfx_person"), FIELDS.index("gender")
    for lex_id, values, nodes in _attested(con, cfg.corpus):
        sp = values[0]
        if sp not in usable or lex_id not in lexemes:
            continue
        verb = classes[lex_id] if sp == "verb" else ()
        if not allowed(values, verb):
            continue
        if APPLIES[cfg.corpus][sp] == _WITH_SUFFIX:
            if values[at_suffix] == UNKNOWN and not bare:
                continue
        elif "gender" in cfg.test and values[at_gender] == UNKNOWN and "gender" in APPLIES[cfg.corpus][sp]\
                and sp in ("subs", "adjv", "nmpr"):
            continue
        if ranges is not None:
            nodes = _within(nodes, ranges)
            if not nodes:
                continue
        yield lexemes[lex_id], lex_id, values, verb, nodes


def _ranges(con: sqlite3.Connection, passages) -> list[tuple[int, int]] | None:
    """The first and last words of a deck's passages; None for the whole text."""
    if not passages:
        return None
    return sorted(r for p in passages if (r := decks_mod.passage_nodes(con, p)) is not None)


def _form_id(language: str, values: tuple[str, ...], verb: tuple[str, ...]) -> str:
    """The first part of the key of a form's cards."""
    return f"{PREFIX}{LANGUAGE_CODES[language]}:{'|'.join(values)}|{'+'.join(verb)}"


def frequencies(con: sqlite3.Connection, corpus: str, passages=None) -> dict[str, int]:
    """How often each form occurs in a text or in passages of it, in any word, qere/ketiv
    cases included: form (the lex_id of its cards) -> number."""
    def compute():
        languages = {r[0]: r[1] for r in con.execute("SELECT lex_id, language FROM bhsa.lexemes")}
        classes, ranges = verb_classes(con), _ranges(con, passages)
        counts: dict[tuple, int] = {}
        for lex_id, values, nodes in (*_attested(con, corpus), *_qere(con, corpus)):
            n = len(nodes if ranges is None else _within(nodes, ranges))
            if n:
                form = (languages[lex_id], values, classes[lex_id] if values[0] == "verb" else ())
                counts[form] = counts.get(form, 0) + n
        return {_form_id(*form): n for form, n in counts.items()}
    return decks_mod._cached(con, ("form frequencies", corpus, repr(passages or None)), compute)


def frequency(con: sqlite3.Connection, cfg: DeckConfig, key: CardKey) -> int:
    """How often a form occurs in the deck's texts: also in words that the deck leaves
    out, e.g. by frequency rank."""
    return frequencies(con, cfg.corpus, cfg.passages).get(key.lex_id, 0)


def _within(nodes: array, ranges: list[tuple[int, int]]) -> list[int]:
    out: set[int] = set()
    for first, last in ranges:
        out.update(nodes[bisect_left(nodes, first):bisect_right(nodes, last)])
    return sorted(out)


COMMON = 0.9         # decks of common forms: enough of them for this share of the words


def _common(totals: dict[tuple, int]) -> dict[tuple, int]:
    """The most frequent forms, until they make up COMMON of the words: of each language
    and part of speech, so that nouns don't push out the verbs."""
    groups: dict[tuple, list] = {}
    for form in sorted(totals, key=lambda f: (-totals[f], _form_id(*f))):
        groups.setdefault((form[0], form[1][0]), []).append(form)
    out = {}
    for forms_ in groups.values():
        wanted, so_far = COMMON * sum(totals[f] for f in forms_), 0
        for form in forms_:
            if so_far >= wanted:
                break
            out[form] = totals[form]
            so_far += totals[form]
    return out


def cards(con: sqlite3.Connection, cfg: DeckConfig) -> list[CardKey]:
    """The forms in a deck, the most frequent first."""
    totals: dict[tuple, int] = {}
    for language, _lex_id, values, verb, nodes in _selected(con, cfg):
        form = (language, values, verb)
        totals[form] = totals.get(form, 0) + len(nodes)
    if cfg.common_only:
        totals = _common(totals)
    asked = {sp: "+".join(tested(cfg, sp)) for sp in APPLIES[cfg.corpus]}
    keys = {CardKey(_form_id(language, values, verb), asked[values[0]]): n for (language, values, verb), n in totals.items()}
    return sorted(keys, key=lambda k: (-keys[k], k))


def pick_new(new: list[CardKey], begun: list[CardKey], often: dict[str, int],
             rng: random.Random) -> CardKey:
    """The next new form of a deck: drawn at random, so that it can't be foreseen. Common
    forms are likelier, but each answer (1st, 2nd, 3rd, …) comes about as often as the
    others: one that was asked less among the forms already begun is likelier now."""
    weights = [float(often.get(key.lex_id, 1)) for key in new]
    shown = [_answers(key) for key in new]
    seen = [_answers(key) for key in begun]
    # One feature after the other, the part of speech last: it matters most.
    for feature in [f for f in reversed(FEATURES) if any(f in answers for answers in shown)]:
        total: dict[frozenset, float] = {}
        for weight, answers in zip(weights, shown):
            if feature in answers:
                total[answers[feature]] = total.get(answers[feature], 0) + weight
        asked: dict[frozenset, int] = {}
        for answers in seen:
            if feature in answers:
                asked[answers[feature]] = asked.get(answers[feature], 0) + 1
        # The share meant for each answer: rare ones more than their part of the text.
        root = sum(math.sqrt(n) for n in total.values())
        n_asked = sum(asked.values())
        wanted = {a: (share := math.sqrt(n) / root)
                  * ((share * n_asked + 1) / (asked.get(a, 0) + 1)) ** 2 for a, n in total.items()}
        scale = sum(total.values()) / sum(wanted.values())   # (forms without the feature: as before)
        factor = {a: scale * wanted[a] / n for a, n in total.items()}
        weights = [w * factor[answers[feature]] if feature in answers else w
                   for w, answers in zip(weights, shown)]
    return rng.choices(new, weights)[0]


@lru_cache(maxsize=20000)
def _answers(key: CardKey) -> dict[str, frozenset[str]]:
    """The right answers to what a card asks, except the lexeme (it differs by word) and
    the verb class."""
    form = form_of(key)
    return {f: _answer(form, f) for f in form.test if f not in ("lexeme", "class")}


MOST_WORDS = 2000


def occurrences(con: sqlite3.Connection, cfg: DeckConfig, key: CardKey,
                rng: random.Random) -> list[tuple[int, str]]:
    """The (node, word) pairs in which a form can be shown, within the deck's selection
    (a random sample if there are very many, as for the commonest noun forms)."""
    form = form_of(key)
    wanted = tuple(form.values.values())
    nodes: list[int] = []
    for language, _lex_id, values, verb, found in _selected(con, cfg):
        if values == wanted and verb == form.classes and language == form.language:
            nodes += found
    if len(nodes) > MOST_WORDS:
        nodes = rng.sample(nodes, MOST_WORDS)
    return [(r[0], r[1]) for i in range(0, len(nodes), 500) for r in con.execute(
        f"SELECT node, form_utf8 FROM bhsa.words WHERE node IN ({','.join('?' * len(nodes[i:i + 500]))})",
        nodes[i:i + 500])]


# --- questions -------------------------------------------------------------------------

@dataclass(frozen=True)
class Question:
    """One feature to tick: its options, and which of them are right."""
    feature: str
    label: str
    options: tuple[tuple[str, str], ...]      # (value, label)
    answer: frozenset[str]
    multiple: bool = False                    # several may be right (verb classes)

    @property
    def answer_text(self) -> str:
        return " + ".join(label for value, label in self.options if value in self.answer)


_PERSONS = (("p1", "1st"), ("p2", "2nd"), ("p3", "3rd"))
_HEBREW_STEMS = (("qal", "qal"), ("nif", "nifal"), ("piel", "piel"), ("pual", "pual"),
                 ("hit", "hitpael"), ("hif", "hifil"), ("hof", "hofal"), ("hsht", "hishtafal"))
_ARAMAIC_STEMS = (("peal", "peal"), ("peil", "peil"), ("pael", "pael"), ("haf", "hafel"),
                  ("hof", "hofal"), ("htpe", "hitpeel"), ("htpa", "hitpaal"), ("shaf", "shafel"))
_HEBREW_TENSES = (("perf", "qatal"), ("impf", "yiqtol"), ("wayq", "wayyiqtol"), ("impv", "imperative"),
                  ("infc", "infinitive construct"), ("infa", "infinitive absolute"),
                  ("ptca", "active participle"), ("ptcp", "passive participle"))


def _same(*values: str) -> tuple[tuple[str, str], ...]:
    return tuple((v, v) for v in values)


def options(language: str, sp: str, feature: str) -> tuple[tuple[str, str], ...]:
    """What can be ticked for a feature: the same for every card, so that the choices
    give nothing away."""
    greek, unknown = language == "Greek", ((UNKNOWN, "unknown"),)
    if feature == "pos":
        return tuple((p, label) for p, label in POS_LABELS.items() if p in APPLIES["n1904" if greek else "bhsa"])
    if feature == "class":
        return tuple(CLASSES["n1904" if greek else "bhsa"].items())
    if feature == "stem":
        return (*(_ARAMAIC_STEMS if language == "Aramaic" else _HEBREW_STEMS), ("other", "other"))
    if feature == "tense":
        if greek:
            return _same("present", "imperfect", "future", "aorist", "perfect", "pluperfect")
        return tuple(t for t in _HEBREW_TENSES
                     if language == "Hebrew" or t[0] not in ("wayq", "infa"))
    if feature == "voice":
        return (*_same("active", "middle", "passive"), ("middlepassive", "middle/passive"))
    if feature == "mood":
        return _same("indicative", "subjunctive", "optative", "imperative", "infinitive", "participle")
    if feature in ("person", "sfx_person"):
        return _PERSONS + unknown
    if feature in ("gender", "sfx_gender"):
        return ((*_same("masculine", "feminine", "neuter"),) if greek
                else (("m", "masculine"), ("f", "feminine"))) + unknown
    if feature in ("number", "sfx_number"):
        if greek:
            return _same("singular", "plural") + unknown
        dual = (("du", "dual"),) if feature == "number" and sp in ("subs", "adjv") else ()
        return (("sg", "singular"), *dual, ("pl", "plural")) + unknown
    if feature == "case":
        return _same("nominative", "genitive", "dative", "accusative", "vocative") + unknown
    if feature == "state":
        emphatic = (("e", "emphatic"),) if language == "Aramaic" else ()
        return (("a", "absolute"), ("c", "construct"), *emphatic, ("suffix", "with suffix")) + unknown
    if feature == "suffix":
        return (("yes", "yes"), ("no", "no"))
    raise ValueError(f"unknown feature {feature!r}")


def _answer(form: Form, feature: str) -> frozenset[str]:
    """What is right for a feature of a form."""
    if feature == "pos":
        return frozenset({form.values["sp"]})
    if feature == "class":
        return frozenset(form.classes)
    if feature == "suffix":
        return frozenset({"no" if form.values["sfx_person"] == UNKNOWN else "yes"})
    value = form.values[feature]
    if feature == "stem" and value not in {v for v, _ in options(form.language, "verb", "stem")}:
        value = "other"
    return frozenset({value})


def questions(con: sqlite3.Connection, key: CardKey, lex_id: str, rng: random.Random) -> list[Question]:
    """What is asked about a form, shown in a word of the lexeme `lex_id`."""
    form = form_of(key)
    sp = form.values["sp"]
    out = []
    for feature in form.test:
        if feature == "lexeme":
            opts, answer = _lexeme_options(con, lex_id, rng), {lex_id}
        else:
            opts = options(form.language, sp, feature)
            answer = _answer(form, feature)
        out.append(Question(feature, FEATURES[feature], tuple(opts), frozenset(answer),
                            multiple=feature == "class" and form.language != "Greek"))
    return out


def alternatives(con: sqlite3.Connection, asked: list[Question], cfg: DeckConfig, language: str,
                 lex_id: str, rng: random.Random) -> dict[str, list[Question]]:
    """If the part of speech is asked: what would be asked of each other one. The boxes
    follow the part of speech ticked, right or wrong, so they don't give it away."""
    if not asked or asked[0].feature != "pos":
        return {}
    lexemes = next((q.options for q in asked if q.feature == "lexeme"), None)
    if lexemes is None and "lexeme" in cfg.test:
        lexemes = tuple(_lexeme_options(con, lex_id, rng))
    return {sp: [Question(f, FEATURES[f], lexemes if f == "lexeme" else options(language, sp, f),
                          frozenset(), multiple=f == "class" and language != "Greek")
                 for f in tested(cfg, sp) if f != "pos"]
            for sp in APPLIES[cfg.corpus] if sp not in asked[0].answer}


LEXEME_CHOICES = 5


@lru_cache(maxsize=20000)
def _letters(text: str) -> str:
    """The base letters of a word, without points or accents."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if c.isalpha()).translate(_FINALS)


def _lexeme_options(con: sqlite3.Connection, lex_id: str, rng: random.Random) -> list[tuple[str, str]]:
    """The lexeme among others that look like it: same part of speech, similar letters."""
    def lexemes():
        groups: dict[tuple[str, str], list] = {}
        for r in con.execute("SELECT lex_id, voc_lex_utf8, language, sp, freq FROM bhsa.lexemes"):
            groups.setdefault((r[2], r[3]), []).append((r[0], r[1], _letters(r[1]), r[4]))
        return groups
    groups = decks_mod._cached(con, ("lexemes by part of speech",), lexemes)
    language, sp = tuple(con.execute("SELECT language, sp FROM bhsa.lexemes WHERE lex_id = ?",
                                     (lex_id,)).fetchone())
    group = groups[language, sp]
    _, name, letters, _ = next(x for x in group if x[0] == lex_id)

    def likeness(other: str) -> int:
        same_place = sum(a == b for a, b in zip(letters, other))
        return 2 * same_place + len(set(letters) & set(other)) - abs(len(letters) - len(other))
    pool, seen = [], {letters}
    for other in sorted(group, key=lambda x: (-likeness(x[2]), -x[3])):
        if other[2] not in seen:                     # no homographs of each other
            seen.add(other[2])
            pool.append((other[0], other[1]))
            if len(pool) == 10:
                break
    chosen = [(lex_id, name), *rng.sample(pool, min(LEXEME_CHOICES - 1, len(pool)))]
    rng.shuffle(chosen)
    return chosen


# --- forms that can be parsed in more than one way ---------------------------------------

_POINTS = re.compile("[^\u05d0-\u05ea\u05b0-\u05bc\u05c1\u05c2\u05c7]")


@lru_cache(maxsize=50000)
def spelling(language: str, text: str) -> str:
    """A word as it is compared with others: without accents that depend on the sentence,
    and in Hebrew with or without vowel letters alike (תָּקוּם = תָּקֻם)."""
    text = unicodedata.normalize("NFD", text)
    if language == "Greek":
        # The grave is an acute in the sentence, and an enclitic can add a second accent.
        text = "".join(c for c in text.lower().replace("\u0300", "\u0301")
                       if c.isalpha() or unicodedata.combining(c))
        first = text.find("\u0301") + 1
        return text[:first] + text[first:].replace("\u0301", "") if first else text
    text = _POINTS.sub("", text).replace("\u05ba", "\u05b9")
    # Vowel letters: holam (before or on the waw) and shureq waw, and yod after hireq.
    text = re.sub("\u05b9\u05d5(?![\u05b0-\u05bc\u05c7])", "\u05b9", text)
    text = re.sub("\u05d5\u05b9", "\u05b9", text)
    text = re.sub("(?<=[\u05d0-\u05ea\u05c1\u05c2])\u05d5\u05bc(?![\u05b0-\u05bb\u05c7])", "\u05bb", text)
    text = re.sub("\u05b4\u05d9(?![\u05b0-\u05bc\u05c7])", "\u05b4", text)
    # A dagesh in the first letter comes from the word before.
    return re.sub("^([\u05d0-\u05ea][\u05b0-\u05bb\u05c7]*)\u05bc", r"\1", text)


def _twins(language: str, values: tuple[str, ...]) -> list[tuple[str, ...]]:
    """The forms that look the same in every word, whether the text has them or not."""
    form = dict(zip(FIELDS, values))

    def change(**new: str) -> tuple[str, ...]:
        return tuple({**form, **new}.values())
    person = (form["person"], form["gender"], form["number"])
    if language != "Greek":
        if form["sp"] == "verb" and form["tense"] in ("impf", "wayq"):
            pairs = {("p2", "m", "sg"): ("p3", "f", "sg"), ("p2", "f", "pl"): ("p3", "f", "pl")}
            pairs |= {b: a for a, b in pairs.items()}
            if person in pairs:
                return [change(**dict(zip(("person", "gender", "number"), pairs[person])))]
        return []
    if form["sp"] in ("subs", "adjv") or form["mood"] == "participle":
        out = []
        if form["gender"] == "neuter" and form["case"] in ("nominative", "accusative"):
            out.append(change(case="accusative" if form["case"] == "nominative" else "nominative"))
        if form["sp"] != "subs" and form["case"] in ("genitive", "dative") \
                and form["gender"] in ("masculine", "neuter"):
            out.append(change(gender="neuter" if form["gender"] == "masculine" else "masculine"))
        return out
    if form["tense"] == "present" and person[0] == "p2" and form["number"] == "plural" \
            and form["mood"] in ("indicative", "imperative"):
        return [change(mood="imperative" if form["mood"] == "indicative" else "indicative")]
    return []


RARELY = 0.01        # other parsings of a spelling, if at least this part of its cases


def other_parsings(con: sqlite3.Connection, key: CardKey, lex_id: str,
                   word: str) -> tuple[list[dict], tuple[str, str] | None]:
    """The other answers that the same spelling of a word could have, with what is asked
    (feature -> right answer), the most frequent first; the context decides between them.
    Known from the other places where the text has the word, and from the forms that are
    always alike, like 2nd masculine and 3rd feminine singular yiqtol. Then a clue that
    decides between them, if there is one (see _clue)."""
    form = form_of(key)
    corpus = "n1904" if form.language == "Greek" else "bhsa"

    def by_lexeme():
        out: dict[str, list] = {}
        for lex, values, nodes in _attested(con, corpus):
            out.setdefault(lex, []).append((values, nodes))
        return out
    mine = decks_mod._cached(con, ("forms by lexeme", corpus), by_lexeme).get(lex_id, [])
    same = spelling(form.language, word)
    texts = dict(tuple(r) for r in con.execute(
        "SELECT node, form_utf8 FROM bhsa.words WHERE lex_id = ?", (lex_id,)))
    counts = {values: sum(spelling(form.language, texts[n]) == same for n in nodes)
              for values, nodes in mine}
    least = RARELY * sum(counts.values())
    own = tuple(form.values.values())
    possible = {values: n for values, n in counts.items() if n and n >= least}
    for values in _twins(form.language, own):
        possible.setdefault(values, 0)
    asked = [f for f in form.test if f not in ("lexeme", "class")]
    out: list[dict] = [{f: _answer(form, f) for f in asked}]
    different: list[Form] = []
    for values in sorted(possible, key=lambda v: (-possible[v], v)):
        if values == own or not _comparable(own, values):
            continue
        other = Form(form.language, dict(zip(FIELDS, values)), form.classes, form.test)
        answer = {f: _answer(other, f) for f in asked}
        if answer != out[0]:
            different.append(other)
        if answer not in out:
            out.append(answer)
    return out[1:], _clue(form, different)


# The features to give as a clue, the best first: what tells least about the rest.
_CLUES = ("gender", "number", "case", "state", "voice", "mood", "person", "tense", "stem",
          "sfx_gender", "sfx_number", "sfx_person")


def _clue(form: Form, others: list[Form]) -> tuple[str, str] | None:
    """A feature that decides between a form and the others it looks like, and its value:
    'masculine' tells that תִּקְטֹל is 2nd person. Rather one that is asked, whose box can
    then be marked; but never the only thing there is to find out."""
    if not others:
        return None
    asked = [f for f in form.test if f in _CLUES and any(o.values[f] != form.values[f] for o in others)]
    best, most = None, 0
    for feature in sorted(_CLUES, key=lambda f: f not in form.test):       # (keeps their order)
        if feature in form.test and len(asked) < 2:
            continue
        excluded = sum(o.values[feature] != form.values[feature] for o in others)
        if excluded > most:
            best, most = feature, excluded
    return (best, *_answer(form, best)) if best else None


def clue_text(language: str, sp: str, clue: tuple[str, str]) -> str:
    feature, value = clue
    name = FEATURES[feature].lower()
    if value == UNKNOWN:
        return f"the form has no {name}"
    return f"the {name} is {dict(options(language, sp, feature)).get(value, 'other')}"


def _comparable(a: tuple[str, ...], b: tuple[str, ...]) -> bool:
    """Not a wayyiqtol and something else (its waw shows it), nor a noun whose gender the
    BHSA gives in one place and leaves open in another."""
    one, two = dict(zip(FIELDS, a)), dict(zip(FIELDS, b))
    if one["tense"] != two["tense"]:
        return "wayq" not in (one["tense"], two["tense"])
    return one["sp"] == "verb" or (one["gender"] == UNKNOWN) == (two["gender"] == UNKNOWN)


def differing(asked: list[Question], others: list[dict]) -> list[Question]:
    """The features on which the possible parsings of a spelling differ."""
    return [q for q in asked if any(q.feature in o and o[q.feature] != q.answer for o in others)]


def fits_elsewhere(asked: list[Question], others: list[dict], given: Answers) -> bool:
    """Whether a wrong answer is another parsing of the same spelling."""
    return any(all(given.get(q.feature, frozenset()) == o.get(q.feature, q.answer) for q in asked)
               for o in others)


def parsing_text(asked: list[Question], answer: dict) -> str:
    """'yiqtol, 3rd person, feminine, singular': the answers that a form shows."""
    out = []
    for q in asked:
        label = " + ".join(label for v, label in q.options if v in answer.get(q.feature, ()) and v != UNKNOWN)
        if label and q.feature not in ("pos", "suffix"):
            part = q.feature.removeprefix("sfx_")
            label += " person" if part == "person" else " state" if part == "state" and label != "with suffix" else ""
            out.append(("suffix " if part != q.feature else "") + label)
    return ", ".join(out)


# --- answers -----------------------------------------------------------------------------

Answers = dict[str, frozenset[str]]      # feature -> what was ticked


def check(asked: list[Question], given: Answers) -> AnswerResult:
    """Right only if every feature is."""
    return AnswerResult(all(given.get(q.feature, frozenset()) == q.answer for q in asked))


def answer_text(asked: list[Question], given: Answers) -> str:
    """What was ticked, as kept in the review log: 'person=p3; class=I-gutt+III-he'."""
    return "; ".join(f"{q.feature}={'+'.join(sorted(given.get(q.feature, ())))}" for q in asked)


def given_text(asked: list[Question], given: Answers) -> str:
    """What was ticked, in words: 'Person: 3rd; Gender: (nothing)'."""
    return "; ".join(f"{q.label}: " + (" + ".join(
        label for value, label in q.options if value in given.get(q.feature, ())) or "(nothing)")
        for q in asked)


def reference_ms(history: list[tuple[int, str]], asked: int) -> float:
    """The usual time for a right answer to `asked` features, from (duration, answer
    text) of earlier ones; until there are ten, 3 seconds to read and 3 for each."""
    if len(history) < 10:
        return 3000 * (asked + 1)
    each = statistics.median(ms / (text.count(";") + 2) for ms, text in history)
    return min(max(each, 1000), 10000) * (asked + 1)
