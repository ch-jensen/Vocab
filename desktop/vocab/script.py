"""Learning to read the script: Hebrew and Greek letters first.

A script deck works like a vocabulary deck: each unit of the script is a card,
scheduled by FSRS, introduced in a fixed order and shown in a real word of the
text, with the unit highlighted. The learner types its name (letters) or how it
is read (later stages).

The units come in stages: letters; simple syllables (a letter and a vowel, Greek:
with a breathing or diphthong); advanced syllables (reading rules); and the most
frequent words, transliterated whole. New cards of a
stage are only introduced once every card of the stages before it has been
learned (see `learned` and `gate`).

Everything is computed from the pointed text in the database the first time it
is needed, so no extra data is stored.
"""

from __future__ import annotations

import math
import sqlite3
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from . import answers
from .decks import ALL_STEMS, CardKey
from .occurrences import strip_accents

PREFIX = "script:"
EXAMPLES = 60            # the most frequent forms a unit is shown in
WORDS = 300              # stage 4: the most frequent words, to transliterate whole

# The language codes used in card ids, by corpus.
LANGUAGE_CODE = {"bhsa": "hbo", "n1904": "grc"}
_STAGES = {
    "bhsa": {1: "letters", 2: "simple syllables", 3: "advanced syllables", 4: "words"},
    "n1904": {1: "letters", 2: "simple syllables", 3: "advanced syllables", 4: "words"},
}
# What one card of a stage is called, where there is a single word for it.
_SINGULAR = {"letters": "letter", "simple syllables": "simple syllable",
             "advanced syllables": "advanced syllable", "words": "word"}


def stage_names(corpus: str) -> dict[int, str]:
    return _STAGES[corpus]


def plural(corpus: str, stage: int, n: int) -> str:
    """'1 letter', '3 vowels', '2 cards'."""
    name = _STAGES[corpus][stage]
    singular = _SINGULAR.get(name)
    if singular is None:
        return "1 card" if n == 1 else f"{n} cards"
    return f"1 {singular}" if n == 1 else f"{n} {name}"


def singular(corpus: str, stage: int) -> str:
    return _SINGULAR.get(_STAGES[corpus][stage], "card")


@dataclass(frozen=True)
class Unit:
    unit_id: str             # e.g. 'bet'; the card is 'script:hbo:bet'
    stage: int
    shown: str               # the unit on its own, e.g. 'בּ'
    names: tuple[str, ...]   # accepted names, the usual one first
    sounds: tuple[str, ...]  # accepted sounds, the usual one first
    base: str                # the letter it is written with
    dagesh: bool | None = None   # Hebrew: needs a dagesh (True), none (False), or either
    dot: str = ""                # Hebrew: shin or sin dot
    kind: str = "letter"         # 'letter' | 'vowel' | 'mark' (breathing, iota subscript) |
                                 # 'diphthong' | 'rule' | 'syllable' (written from a transliteration)

    @property
    def answer(self) -> str:
        """As shown with the answer: 'bet · b'."""
        if not self.names:
            return self.shown                         # a word (stage 4)
        return f"{self.names[0]} · {self.sounds[0]}"

    @property
    def transliterated(self) -> bool:
        """Answered with the transliteration of a syllable shown in a word (stages 2
        and 3) or of a whole word (stage 4), not with a name."""
        return self.stage in (2, 3, 4)

    @property
    def accepted(self) -> list[str]:
        """The answers counted as right: the name of the letter, vowel, sign or rule
        (the sound is shown with the answer)."""
        return list(self.names)


DAGESH, SHIN_DOT, SIN_DOT, HOLAM = "\u05bc", "\u05c1", "\u05c2", "\u05b9"
HIREQ, TSERE = "\u05b4", "\u05b5"
CIRCLE = "\u25cc"           # dotted circle: a vowel shown on its own


def _hebrew() -> list[Unit]:
    def u(unit_id, shown, names, sounds, dagesh=None, dot=""):
        return Unit(unit_id, 1, shown, tuple(names), tuple(sounds), shown[0], dagesh, dot)
    return [
        u("alef", "א", ["alef", "aleph"], ["ʾ", "'"]),
        # The letters stage is without vowels and dagesh: בּ/ב, כּ/כ and פּ/פ are one
        # letter each. Shin and sin keep their dot. Final forms are named as such.
        u("bet", "ב", ["bet", "beth", "vet", "veth"], ["b", "v", "ḇ", "bh"]),
        u("gimel", "ג", ["gimel"], ["g"]),
        u("dalet", "ד", ["dalet", "daleth"], ["d"]),
        u("he", "ה", ["he"], ["h"]),
        u("vav", "ו", ["vav", "waw"], ["v", "w"]),
        u("zayin", "ז", ["zayin"], ["z"]),
        u("chet", "ח", ["chet", "het", "heth", "ḥet"], ["ḥ", "ch", "h"]),
        u("tet", "ט", ["tet", "teth", "ṭet"], ["ṭ", "t"]),
        u("yod", "י", ["yod", "yud"], ["y", "j"]),
        u("kaf", "כ", ["kaf", "kaph", "khaf", "chaf", "khaph"], ["k", "kh", "ch", "ḵ"]),
        u("final-kaf", "ך", ["final kaf", "final khaf", "final kaph"], ["k", "kh", "ch", "ḵ"]),
        u("lamed", "ל", ["lamed"], ["l"]),
        u("mem", "מ", ["mem"], ["m"]),
        u("final-mem", "ם", ["final mem"], ["m"]),
        u("nun", "נ", ["nun"], ["n"]),
        u("final-nun", "ן", ["final nun"], ["n"]),
        u("samekh", "ס", ["samekh", "samech"], ["s"]),
        u("ayin", "ע", ["ayin"], ["ʿ", "'"]),
        u("pe", "פ", ["pe", "fe", "phe"], ["p", "f", "ph"]),
        u("final-pe", "ף", ["final pe", "final fe", "final phe"], ["p", "f", "ph"]),
        u("tsade", "צ", ["tsade", "tsadi", "sade", "ṣade", "tzade"], ["ṣ", "ts", "tz"]),
        u("final-tsade", "ץ", ["final tsade", "final tsadi", "final sade", "final tzade"],
          ["ṣ", "ts", "tz"]),
        u("qof", "ק", ["qof", "qoph", "kof"], ["q", "k"]),
        u("resh", "ר", ["resh"], ["r"]),
        u("shin", "שׁ", ["shin"], ["š", "sh"], dot=SHIN_DOT),
        u("sin", "שׂ", ["sin", "śin"], ["ś", "s"], dot=SIN_DOT),
        u("tav", "ת", ["tav", "taw", "tau"], ["t", "th"]),
    ]


def _greek() -> list[Unit]:
    def u(shown, names, sounds, unit_id=None):
        return Unit(unit_id or names[0], 1, shown, tuple(names), tuple(sounds), shown)
    return [
        u("α", ["alpha"], ["a"]), u("β", ["beta", "vita"], ["b", "v"]),
        u("γ", ["gamma"], ["g"]), u("δ", ["delta"], ["d"]), u("ε", ["epsilon"], ["e"]),
        u("ζ", ["zeta"], ["z", "dz", "zd"]), u("η", ["eta"], ["ē", "ê"]),
        u("θ", ["theta"], ["th"]), u("ι", ["iota"], ["i"]), u("κ", ["kappa"], ["k"]),
        u("λ", ["lambda", "lamda"], ["l"]), u("μ", ["mu", "my"], ["m"]),
        u("ν", ["nu", "ny"], ["n"]), u("ξ", ["xi", "ksi"], ["x", "ks"]),
        u("ο", ["omicron", "omikron"], ["o"]), u("π", ["pi"], ["p"]),
        u("ρ", ["rho"], ["r", "rh"]), u("σ", ["sigma"], ["s"]),
        u("ς", ["final sigma"], ["s"], unit_id="final-sigma"),
        u("τ", ["tau"], ["t"]), u("υ", ["upsilon", "ypsilon"], ["u", "y", "ü"]),
        u("φ", ["phi"], ["ph", "f"]), u("χ", ["chi"], ["ch", "kh"]),
        u("ψ", ["psi"], ["ps"]), u("ω", ["omega"], ["ō", "ô"]),
    ]


def _hebrew_vowels() -> list[Unit]:
    """Stage 2: the vowel signs, with the vowel letters (yod, vav) they are written with."""
    def u(unit_id, shown, names, sounds, mark=""):
        return Unit(unit_id, 2, shown, tuple(names), tuple(sounds), mark, kind="vowel")
    return [
        u("patah", CIRCLE + "\u05b7", ["patah", "pataḥ", "patach", "pathah"], ["a"], "\u05b7"),
        u("qamets", CIRCLE + "\u05b8", ["qamets", "qamats", "qametz", "kamatz", "qames"], ["ā"], "\u05b8"),
        u("segol", CIRCLE + "\u05b6", ["segol"], ["e"], "\u05b6"),
        u("tsere", CIRCLE + TSERE, ["tsere", "sere", "ṣere", "tzere"], ["ē"], TSERE),
        u("tsere-yod", CIRCLE + TSERE + "י", ["tsere yod", "sere yod", "tzere yod", "tsere male"],
          ["ê"]),
        u("hireq", CIRCLE + HIREQ, ["hireq", "hiriq", "ḥireq", "chireq", "chiriq"], ["i"], HIREQ),
        u("hireq-yod", CIRCLE + HIREQ + "י", ["hireq yod", "hiriq yod", "chireq yod", "hireq male"],
          ["î"]),
        u("holem", CIRCLE + HOLAM, ["holem", "holam", "ḥolem", "cholem"], ["ō"], HOLAM),
        u("holem-vav", CIRCLE + HOLAM + "ו", ["holem vav", "holem waw", "holam vav", "cholem vav",
                                             "holem male"], ["ô"]),
        u("qibbuts", CIRCLE + "\u05bb", ["qibbuts", "qubbuts", "qibbus", "kibbutz", "kubbutz"], ["u"],
          "\u05bb"),
        u("shureq", "וּ", ["shureq", "shuruq", "šureq", "shurek"], ["û"]),
        u("shewa", CIRCLE + "\u05b0", ["shewa", "sheva", "schwa", "shva", "šewa"], ["ə"], "\u05b0"),
        u("hatef-patah", CIRCLE + "\u05b2", ["hatef patah", "hataf patah", "ḥatef pataḥ",
                                             "chatef patach"], ["ă"], "\u05b2"),
        u("hatef-segol", CIRCLE + "\u05b1", ["hatef segol", "hataf segol", "ḥatef segol",
                                             "chatef segol"], ["ĕ"], "\u05b1"),
        u("hatef-qamets", CIRCLE + "\u05b3", ["hatef qamets", "hataf qamats", "ḥatef qamets",
                                              "chatef kamatz"], ["ŏ"], "\u05b3"),
    ]


ROUGH, SMOOTH, SUBSCRIPT = "\u0314", "\u0313", "\u0345"


def _greek_signs() -> list[Unit]:
    """Stage 2: breathings, iota subscript and diphthongs."""
    def mark(unit_id, shown, names, sounds, base):
        return Unit(unit_id, 2, shown, tuple(names), tuple(sounds), base, kind="mark")

    def diphthong(letters, names, sounds, unit_id=None):
        return Unit(unit_id or names[0], 2, letters, tuple(names), tuple(sounds), letters,
                    kind="diphthong")
    return [
        mark("rough-breathing", "ἁ", ["rough breathing", "rough", "spiritus asper", "asper"], ["h"],
             ROUGH),
        mark("smooth-breathing", "ἀ", ["smooth breathing", "smooth", "spiritus lenis", "lenis"],
             ["–"], SMOOTH),
        mark("iota-subscript", "ᾳ", ["iota subscript", "subscript", "iota subscriptum"], ["–"],
             SUBSCRIPT),
        diphthong("αι", ["ai", "alpha iota"], ["ai"]),
        diphthong("ει", ["ei", "epsilon iota"], ["ei"]),
        diphthong("οι", ["oi", "omicron iota", "omikron iota"], ["oi"]),
        diphthong("ου", ["ou", "omicron upsilon", "omikron upsilon"], ["ou"]),
        diphthong("αυ", ["au", "alpha upsilon"], ["au"]),
        diphthong("ευ", ["eu", "epsilon upsilon"], ["eu"]),
        diphthong("ηυ", ["eta upsilon", "ēu", "êu"], ["ēu"], "eta-upsilon"),
        diphthong("υι", ["ui", "upsilon iota", "hui"], ["ui"]),
    ]


MAQAF, QAMATS, PATAH, SHEWA = "\u05be", "\u05b8", "\u05b7", "\u05b0"
ACUTE, GRAVE, CIRCUMFLEX, APOSTROPHE = "\u0301", "\u0300", "\u0342", "\u2019"
DIAERESIS = "\u0308"


def _rule(unit_id, shown, names, sounds, mark):
    return Unit(unit_id, 3, shown, tuple(names), tuple(sounds), mark, kind="rule")


def _hebrew_rules() -> list[Unit]:
    """The reading rules: signs that are read in more than one way, and how to tell.
    They are not cards themselves: each has a card of syllables to transliterate."""
    return [
        _rule("dagesh-lene", "בּ", ["dagesh lene", "dagesh qal", "dagesh kal", "lene", "weak dagesh"],
              ["hard b g d k p t"], DAGESH),
        _rule("dagesh-forte", "◌ּ", ["dagesh forte", "dagesh hazaq", "dagesh ḥazaq", "dagesh chazak",
                                    "forte", "strong dagesh"], ["the letter doubled"], DAGESH),
        _rule("mappiq", "הּ", ["mappiq", "mapiq"], ["h pronounced"], DAGESH),
        _rule("vocal-shewa", CIRCLE + SHEWA, ["vocal shewa", "vocal sheva", "shewa na", "sheva na",
                                             "mobile shewa"], ["ə"], SHEWA),
        _rule("silent-shewa", CIRCLE + SHEWA, ["silent shewa", "silent sheva", "shewa nah",
                                              "sheva nach", "quiescent shewa", "resting shewa"],
              ["no vowel"], SHEWA),
        _rule("qamets-hatuf", CIRCLE + QAMATS, ["qamets hatuf", "qamets ḥatuf", "qamets chatuf",
                                               "qamats qatan", "qamets qatan", "short qamets"],
              ["o"], QAMATS),
        _rule("furtive-patah", "חַ", ["furtive patah", "patah furtive", "patah furtivum",
                                     "furtive", "patah genuvah", "patach ganuv"],
              ["a before the letter"], PATAH),
    ]


def _greek_rules() -> list[Unit]:
    return [
        # (SBL marks no accents, so they have no card.)
        _rule("gamma-nasal", "γγ", ["gamma nasal", "nasal gamma", "agma"], ["n"], ""),
        _rule("diaeresis", "ϊ", ["diaeresis", "dieresis", "trema"], ["two vowels"], DIAERESIS),
        _rule("elision", "δι’", ["elision", "apostrophe", "elided vowel"], ["a vowel left out"], ""),
    ]


def _writing(rules: list[Unit]) -> list[Unit]:
    """Stage 3: for each reading rule, a card that shows a syllable in which the
    rule decides how it is read, to be transliterated (כָּל־ → kol)."""
    return [Unit("write-" + r.unit_id, 3, r.shown, r.names, r.sounds, r.base, kind="syllable")
            for r in rules]


RULES: dict[str, list[Unit]] = {"bhsa": _hebrew_rules(), "n1904": _greek_rules()}
UNITS: dict[str, list[Unit]] = {
    "bhsa": _hebrew() + _hebrew_vowels() + _writing(RULES["bhsa"]),
    "n1904": _greek() + _greek_signs() + _writing(RULES["n1904"])}


def is_script(lex_id: str) -> bool:
    return lex_id.startswith(PREFIX)


def card_key(corpus: str, unit: Unit) -> CardKey:
    return CardKey(f"{PREFIX}{LANGUAGE_CODE[corpus]}:{unit.unit_id}", ALL_STEMS)


def unit_of(key: CardKey | str) -> tuple[str, Unit]:
    """(corpus, unit) of a script card."""
    lex_id = key if isinstance(key, str) else key.lex_id
    code, unit_id = lex_id[len(PREFIX):].split(":", 1)
    corpus = next(c for c, k in LANGUAGE_CODE.items() if k == code)
    if unit_id.startswith(WORD_PREFIX):
        return corpus, word_unit(unit_id[len(WORD_PREFIX):])
    return corpus, next(u for u in UNITS[corpus] if u.unit_id == unit_id)


# Stage 4: a card for each of the most frequent words (see unit_data), e.g.
# 'script:hbo:w-הָאָרֶץ'. They come from the text, so they are not in UNITS.
WORD_PREFIX = "w-"


def word_unit(form: str) -> Unit:
    return Unit(WORD_PREFIX + form, 4, form, (), (), form, kind="word")


# --- finding the units in the text ------------------------------------------

def _hebrew_graphemes(form: str):
    """(start, end, letter, marks) for each letter of a pointed Hebrew word."""
    i = 0
    while i < len(form):
        j = i + 1
        while j < len(form) and unicodedata.combining(form[j]):
            j += 1
        if "\u05d0" <= form[i] <= "\u05ea":
            yield i, j, form[i], form[i + 1:j]
        i = j


def _is_vowel(mark: str) -> bool:
    return "\u05b0" <= mark <= "\u05bb" or mark == "\u05c7"


def _hebrew_unit(units: list[Unit], letter: str, marks: str) -> Unit | None:
    """The unit a letter is read as, if it is clearly a sounded consonant: it has
    a vowel or shewa of its own (so silent letters and vowel letters, such as the
    yod in בֵּית, are left out), or it is a final form."""
    vowels = [m for m in marks if _is_vowel(m)]
    if letter not in "ךםןףץ" and not vowels:
        return None
    # (A holem male is written as a holem on the consonant before the vav, as in
    # קֹול, so a vav with a holem of its own is a consonant: עָוֹן.)
    for unit in units:
        if unit.stage != 1 or unit.base != letter:
            continue
        if unit.dagesh is not None and unit.dagesh != (DAGESH in marks):
            continue
        if unit.dot and unit.dot not in marks:
            continue
        return unit
    return None


# Greek diphthongs: second letter -> the letters it follows in a diphthong.
_DIPHTHONG = {"ι": "αεουη", "υ": "αεοη"}


def _greek_graphemes(form: str):
    """(start, end, base letter, marks) for each letter of a Greek word (NFC)."""
    for i, ch in enumerate(form):
        decomposed = unicodedata.normalize("NFD", ch)
        if not unicodedata.combining(decomposed[0]):
            yield i, i + 1, decomposed[0], decomposed[1:]


def _greek_units(units: list[Unit], form: str):
    """(start, end, unit) of the letters in a Greek word that are read as single
    letters: not in a diphthong (αι, ου, ...), and not γ before γ, κ, ξ, χ (read n)."""
    by_letter = {u.base: u for u in units if u.stage == 1}
    letters = list(_greek_graphemes(form))
    for n, (start, end, base, marks) in enumerate(letters):
        unit = by_letter.get(base)
        if unit is None:
            continue                     # capitals and punctuation
        before = letters[n - 1] if n else None
        after = letters[n + 1] if n + 1 < len(letters) else None
        if after and after[2] in _DIPHTHONG and base in _DIPHTHONG[after[2]] \
                and DIAERESIS not in after[3]:
            continue                     # first letter of a diphthong
        if before and base in _DIPHTHONG and before[2] in _DIPHTHONG[base] \
                and DIAERESIS not in marks:
            continue                     # second letter of a diphthong
        if base == "γ" and after and after[2] in "γκξχ":
            continue
        yield start, end, unit


def _simple(letter: str, marks: str) -> bool:
    """A letter read without a reading rule: no dagesh, and not one of בגדכפת
    (read hard or soft: dagesh lene). The final forms are always soft (ךָ ḵā)."""
    return DAGESH not in marks and letter not in _BEGADKEFAT


def _rule_in_word(form: str, letters, rules) -> bool:
    """Whether a word shows a mappiq (לָהּ) or a patah under a final ח or ע,
    perhaps furtive (רוּחַ): such words are left out of stage 2 altogether, not
    only the syllable, as they show a reading rule not learned yet."""
    if any(u.unit_id in ("mappiq", "furtive-patah") for _s, _e, u in rules):
        return True
    for n, (_start, end, letter, marks) in enumerate(letters):
        word_end = n == len(letters) - 1 or not form[end:end + 1].strip()
        if word_end and letter in "חעה" and PATAH in marks:
            return True
        if word_end and letter == "ה" and DAGESH in marks:
            return True                               # a mappiq the rules didn't name
    return False


def _hebrew_vowel_units(units: list[Unit], form: str, rules, reading=None):
    """(start, end, unit) of the simple syllables of a pointed word, for stage 2:
    a letter with a vowel (לָ lā), with its vowel letter if it has one (מִי mî),
    or a letter before shureq (רוּ rû). Only where no reading rule applies: no
    dagesh, no בגדכפת, no qamets that could be hatuf, not before a doubled letter,
    no patah under a final ח or ע (furtive); a shewa only at the start of the word
    (read ə)."""
    by_mark = {u.base: u for u in units if u.stage == 2 and u.base}
    by_id = {u.unit_id: u for u in units}
    letters, texts, _s = reading or _hebrew_reading(form, rules)
    if _rule_in_word(form, letters, rules):
        return                                        # not a word for stage 2 at all
    ruled = {start for start, _e, u in rules if not (u.unit_id == "vocal-shewa" and start == 0)}
    doubled = {start for start, _e, u in rules if u.unit_id == "dagesh-forte"}
    for n, (start, end, letter, marks) in enumerate(letters):
        after = letters[n + 1] if n + 1 < len(letters) else None
        before = letters[n - 1] if n else None
        vowels = [m for m in marks if _is_vowel(m)]
        if letter == "ו" and DAGESH in marks and not vowels:          # shureq
            if before and not [m for m in before[3] if _is_vowel(m)] and _simple(*before[2:]) \
                    and texts[n - 1] is not None and before[0] not in ruled:
                yield before[0], end, by_id["shureq"]
            continue
        if len(vowels) != 1 or not _simple(letter, marks) or start in ruled or texts[n] is None \
                or (after and after[0] in doubled):       # הַזֶּה: the syllable is haz
            continue
        unit = by_mark.get(vowels[0])
        if unit is None or (vowels[0] == SHEWA and n):
            continue
        if after is not None and not after[3] and after[2] == "ה" and n + 1 == len(letters) - 1:
            continue                                  # זֶה zeh: a vowel letter, though written h
        if after is not None and not after[3] and texts[n + 1] == "":   # a vowel letter
            mater = {(HIREQ, "י"): "hireq-yod", (TSERE, "י"): "tsere-yod",
                     (HOLAM, "ו"): "holem-vav"}.get((vowels[0], after[2]))
            if mater:
                yield start, after[1], by_id[mater]
            continue                                  # (segol yod, qamets he: not simple)
        yield start, end, unit


def _greek_sign_units(units: list[Unit], form: str, reading=None):
    """(start, end, unit) of the simple syllables of a Greek word with a breathing,
    iota subscript or diphthong, for stage 2: the vowel or diphthong with the
    consonant before it, if there is one (ἁ ha, τοῦ tou, τῷ tǭ)."""
    by_base = {u.base: u for u in units if u.stage == 2}
    letters, _texts, _s = reading or _greek_reading(form)
    vowels = set("αεηιουω")
    n = 0
    while n < len(letters):
        start, _end, base, marks = letters[n]
        if base not in vowels:
            n += 1
            continue
        last = n
        after = letters[n + 1] if n + 1 < len(letters) else None
        if after and after[2] in _DIPHTHONG and base in _DIPHTHONG[after[2]] \
                and DIAERESIS not in after[3]:
            last = n + 1
        nucleus = letters[n:last + 1]
        found = []
        if last > n and base + after[2] in by_base:
            found.append(by_base[base + after[2]])
        for mark in (ROUGH, SMOOTH, SUBSCRIPT):
            if any(mark in m for *_x, m in nucleus):
                found.append(by_base[mark])
        first = n
        if n and letters[n - 1][2] not in vowels and letters[n - 1][2] != APOSTROPHE:
            first = n - 1                             # the consonant before it
        if not any(DIAERESIS in m for *_x, m in nucleus):
            for unit in found:
                yield letters[first][0], letters[last][1], unit
        n = last + 1


_BEGADKEFAT = "בגדכפת"
_SHORT_VOWELS = {"\u05b7", "\u05b6", "\u05b4", "\u05bb"}    # patah, segol, hireq, qibbuts


def _full_vowels(marks: str) -> list[str]:
    """The vowels of a letter other than shewa."""
    return [m for m in marks if _is_vowel(m) and m != SHEWA]


def _hebrew_rule_units(form: str):
    """(start, end, unit) of the signs in a word that a reading rule decides, but
    only where the rule is clear from the points alone (the accents and meteg are
    not in the text shown, so e.g. a qamets before a shewa is left out)."""
    by_id = {u.unit_id: u for u in RULES["bhsa"]}
    letters = list(_hebrew_graphemes(form))
    last = len(letters) - 1
    for n, (start, end, letter, marks) in enumerate(letters):
        before = letters[n - 1] if n else None
        after = letters[n + 1] if n < last else None
        vowels = _full_vowels(marks)
        before_vowels = _full_vowels(before[3]) if before else []
        # Dagesh: mappiq, lene (no vowel before it) or forte (a vowel before it).
        if DAGESH in marks and not (letter == "ו" and not vowels and SHEWA not in marks):
            if letter == "ה" and n == last:
                yield start, end, by_id["mappiq"]
            elif letter in _BEGADKEFAT and (n == 0 or (before and SHEWA in before[3])):
                yield start, end, by_id["dagesh-lene"]
            elif n > 0 and before_vowels:
                yield start, end, by_id["dagesh-forte"]
        # Shewa: vocal or silent, where the rule is clear.
        if SHEWA in marks:
            kind = None
            if n == 0 or (before and SHEWA in before[3]) or (DAGESH in marks and before_vowels):
                kind = "vocal-shewa"         # at the start, second of two, or under a doubled letter
            elif n == last or (after and SHEWA in after[3]):
                kind = "silent-shewa"        # at the end, or first of two
            elif n >= 2 and DAGESH not in marks and set(before_vowels) & _SHORT_VOWELS \
                    and not (after and after[2] == letter):
                kind = "silent-shewa"        # after a short vowel: it closes the syllable
            if kind:
                yield start, end, by_id[kind]
        # Qamets hatuf: in כָּל־ (a closed syllable before maqaf), or before hatef qamets.
        if QAMATS in marks:
            closed = (n == last - 1 and form.endswith(MAQAF) and after and not _full_vowels(after[3])
                      and SHEWA not in after[3] and after[2] not in "אהוי")    # not מָה־, קְרָא־
            if closed or (after and "\u05b3" in after[3]):
                yield start, end, by_id["qamets-hatuf"]
        # Furtive patah: under a final ח, ע or הּ after another vowel (רוּחַ).
        if n == last and n > 0 and letter in "חעה" and vowels == [PATAH] \
                and (letter != "ה" or DAGESH in marks):
            sounded = before_vowels and PATAH not in before_vowels
            mater = before[2] in "וי" and not before[3] and n >= 2 and _full_vowels(letters[n - 2][3])
            shureq = before[2] == "ו" and DAGESH in before[3] and not before_vowels
            if sounded or mater or shureq:
                yield start, end, by_id["furtive-patah"]


def _greek_rule_units(form: str):
    by_id = {u.unit_id: u for u in RULES["n1904"]}
    letters = list(_greek_graphemes(form))
    for n, (start, end, base, marks) in enumerate(letters):
        after = letters[n + 1] if n + 1 < len(letters) else None
        if base == "γ" and after and after[2] in "γκξχ":
            yield start, end, by_id["gamma-nasal"]
        if DIAERESIS in marks:
            yield start, end, by_id["diaeresis"]
    at = form.find(APOSTROPHE)
    if at > 0:
        yield at, at + 1, by_id["elision"]


# --- advanced syllables (stage 3) ----------------------------------------------
#
# A syllable is shown in its word, and the student writes its transliteration in
# the academic (SBL) style: the transliteration says how the reading rules apply
# (b or ḇ, bb, ə, o or ā, aḥ), so the student has to apply them. Only syllables
# whose transliteration is certain from the points alone are used. Greek accents
# are not transliterated, so for Greek only the rules that change the
# transliteration have a card (nasal gamma, diaeresis, elision).

_HEBREW_CONSONANTS = {"א": "ʾ", "ב": "b", "ג": "g", "ד": "d", "ה": "h", "ו": "w", "ז": "z",
                      "ח": "ḥ", "ט": "ṭ", "י": "y", "כ": "k", "ך": "k", "ל": "l", "מ": "m",
                      "ם": "m", "נ": "n", "ן": "n", "ס": "s", "ע": "ʿ", "פ": "p", "ף": "p",
                      "צ": "ṣ", "ץ": "ṣ", "ק": "q", "ר": "r", "ת": "t"}
_SPIRANTS = {"ב": "ḇ", "ג": "ḡ", "ד": "ḏ", "כ": "ḵ", "ך": "ḵ", "פ": "p̄", "ף": "p̄", "ת": "ṯ"}
_HEBREW_VOWELS = {"\u05b1": "ĕ", "\u05b2": "ă", "\u05b3": "ŏ", "\u05b4": "i", "\u05b5": "ē",
                  "\u05b6": "e", "\u05b7": "a", "\u05b9": "ō", "\u05ba": "ō", "\u05bb": "u",
                  "\u05c7": "o"}
_MATRES = {"ו": {"ō": "ô"}, "י": {"i": "î", "ē": "ê", "e": "ê"}}
_FINAL_HE = {"ā": "â", "ē": "ê", "ō": "ô"}       # (segol: eh, as in מֹשֶׁה mōšeh)


def _hebrew_reading(form: str, rules) -> tuple[list, list[str | None], list[tuple[int, int]]]:
    """The letters of a word, the transliteration of each (None where it is not
    certain from the points), and its syllables as (first, last) letter."""
    letters = list(_hebrew_graphemes(form))
    by_start: dict[int, set[str]] = defaultdict(set)
    for start, _end, unit in rules:
        by_start[start].add(unit.unit_id)
    last = len(letters) - 1
    cons: list[str | None] = []
    vowel: list[str | None] = []
    starts: list[bool] = []
    for n, (start, _end, letter, marks) in enumerate(letters):
        found = by_start[start]
        after = letters[n + 1] if n < last else None
        vowels = [m for m in marks if _is_vowel(m)]
        shureq = letter == "ו" and DAGESH in marks and not vowels
        # The consonant.
        if shureq:
            c = ""
        elif letter == "ש":
            c = "š" if SHIN_DOT in marks else "ś" if SIN_DOT in marks else None
        else:
            c = _HEBREW_CONSONANTS[letter]
        if c and DAGESH in marks and not shureq:
            if "dagesh-forte" in found:
                c = c * 2
            elif not found & {"dagesh-lene", "mappiq"}:
                c = None                              # a dagesh the points don't explain
        elif c and letter in _SPIRANTS:
            c = _SPIRANTS[letter]
        # The vowel.
        v: str | None = ""
        if shureq:
            v = "û"
        elif vowels:
            m = vowels[0]
            if m == SHEWA:
                v = "ə" if "vocal-shewa" in found else "" if "silent-shewa" in found else None
            elif m == QAMATS:
                ambiguous = after is not None and SHEWA in after[3] and n + 1 < last
                v = "o" if "qamets-hatuf" in found else None if ambiguous else "ā"
            else:
                v = _HEBREW_VOWELS.get(m)
        cons.append(c)
        vowel.append(v)
        sounded = bool(vowels) and v not in ("", None) and "furtive-patah" not in found
        starts.append(sounded or v is None and bool(vowels) and vowels[0] != SHEWA)
        if shureq and n and not [m for m in letters[n - 1][3] if _is_vowel(m)]:
            starts[n - 1], starts[n] = True, False    # רוּ: the shureq is read with the ר
        elif shureq:
            starts[n] = True
    # Vowel letters: a bare ו, י or final ה after its vowel (קֹול, בִּי, לָה).
    for n, (_start, _end, letter, marks) in enumerate(letters):
        if n == 0 or marks or vowel[n - 1] is None:
            continue
        sign = _MATRES.get(letter, {}).get(vowel[n - 1])
        if letter == "ה" and n == last:
            sign = _FINAL_HE.get(vowel[n - 1])
        if sign:
            vowel[n - 1], cons[n] = sign, ""
    texts: list[str | None] = []
    for n, (start, *_rest) in enumerate(letters):
        if cons[n] is None or vowel[n] is None:
            texts.append(None)
        elif "furtive-patah" in by_start[start]:
            texts.append(vowel[n] + cons[n])          # רוּחַ: rûaḥ
        else:
            texts.append(cons[n] + vowel[n])
    syllables: list[tuple[int, int]] = []
    for n in range(len(letters)):
        if starts[n] or not syllables:
            syllables.append((n, n))
        else:
            syllables[-1] = (syllables[-1][0], n)
    return letters, texts, syllables


def _hebrew_writing_units(units: list[Unit], form: str, rules, reading=None):
    """(start, end, unit) of a syllable to write for each reading rule in a word."""
    by_id = {u.unit_id: u for u in units if u.kind == "syllable"}
    letters, texts, syllables = reading or _hebrew_reading(form, rules)
    if not letters:
        return
    vocal = {start for start, _e, u in rules if u.unit_id == "vocal-shewa"}
    forte = {start for start, _e, u in rules if u.unit_id == "dagesh-forte"}
    def syllable_of(start: int) -> int:
        n = next(i for i, letter in enumerate(letters) if letter[0] == start)
        return next(s for s, (a, b) in enumerate(syllables) if a <= n <= b)
    done = set()
    for start, _end, rule in rules:
        s = syllable_of(start)
        first, last = s, s
        if rule.unit_id == "dagesh-forte" and s:
            first = s - 1                             # וַיֹּ: the doubling closes the syllable before
        if letters[syllables[first][0]][0] in forte and first:
            first -= 1
        while letters[syllables[last][0]][0] in vocal and syllables[last][0] == syllables[last][1] \
                and last + 1 < len(syllables):
            last += 1                                 # בְּנֵי: a vocal shewa is read with what follows
        a, b = syllables[first][0], syllables[last][1]
        if any(t is None for t in texts[a:b + 1]) or (rule.unit_id, a, b) in done:
            continue
        done.add((rule.unit_id, a, b))
        end = len(form) if b == len(letters) - 1 and form.endswith(MAQAF) else letters[b][1]
        yield letters[a][0], end, by_id["write-" + rule.unit_id]


def hebrew_transliteration(form: str, part: tuple[int, int]) -> str:
    """The transliteration of part of a word: 'wayyōʾ', 'leḵ', 'kol'."""
    letters, texts, _s = _hebrew_reading(form, list(_hebrew_rule_units(form)))
    start, end = part
    return "".join("?" if t is None else t for (s, e, *_), t in zip(letters, texts)
                   if start <= s and e <= end)


_GREEK_LETTERS = {"α": "a", "β": "b", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "ē",
                  "θ": "th", "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x",
                  "ο": "o", "π": "p", "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "y",
                  "φ": "ph", "χ": "ch", "ψ": "ps", "ω": "ō"}
_GREEK_VOWELS = set("αεηιουω")
_ONSETS = set("πβφκγχτδθ")          # + λ ρ μ ν: may begin a syllable together
_OGONEK = "\u0328"


def _greek_reading(form: str) -> tuple[list, list[str], list[tuple[int, int]]]:
    """The letters of a word, the transliteration of each, and its syllables as
    (first, last) letter (SBL: no accents; Ἰη → Iē, αἱ → hai)."""
    letters = [(s, e, base.lower(), marks) for s, e, base, marks in _greek_graphemes(form)]
    capitals = {n for n, (s, _e, _b, _m) in enumerate(letters) if form[s].isupper()}
    pair: dict[int, int] = {}                         # second letter of a diphthong -> first
    for n in range(1, len(letters)):
        a, b = letters[n - 1], letters[n]
        if b[2] in _DIPHTHONG and a[2] in _DIPHTHONG[b[2]] and DIAERESIS not in b[3] \
                and n - 1 not in pair:
            pair[n] = n - 1
    texts = []
    for n, (_s, _e, base, marks) in enumerate(letters):
        if base == "’":
            texts.append("’")
            continue
        t = _GREEK_LETTERS.get(base, base)
        after = letters[n + 1] if n + 1 < len(letters) else None
        if base == "γ" and after and after[2] in "γκξχ":
            t = "n"
        if base == "υ" and (n in pair or n + 1 in pair):
            t = "u"                                   # αυ, ευ, ου, υι
        if SUBSCRIPT in marks:
            t = t[0] + _OGONEK + t[1:]                # ᾳ ą, ῃ ę̄, ῳ ǭ
        if DIAERESIS in marks:
            t += DIAERESIS                            # ϊ ï, ϋ ÿ
        if ROUGH in marks:
            if base == "ρ":
                t += "h"
            elif n in pair:
                texts[pair[n]] = "h" + texts[pair[n]]  # αἱ: hai
            else:
                t = "h" + t
        texts.append(unicodedata.normalize("NFC", t))
    for n in capitals:
        texts[n] = texts[n][:1].upper() + texts[n][1:]   # Ἁ → Ha
    # Syllables: one per vowel or diphthong; a consonant between vowels goes with the
    # next one, and so do two that can begin a syllable (πρ, στ); otherwise they split.
    nuclei = [n for n, (_s, _e, base, _m) in enumerate(letters)
              if base in _GREEK_VOWELS and n not in pair]
    if not nuclei:
        return letters, texts, [(0, len(letters) - 1)]
    bounds = [0]
    for a, b in zip(nuclei, nuclei[1:]):
        first = a + 1 + (1 if a + 1 in pair else 0)
        between = [letters[i][2] for i in range(first, b)]
        if len(between) <= 1 or (len(between) == 2 and (
                (between[0] in _ONSETS and between[1] in "λρμν") or
                (between[0] == "σ" and between[1] in _ONSETS) or between == ["μ", "ν"])):
            bounds.append(first)
        else:
            bounds.append(first + 1)
    bounds.append(len(letters))
    return letters, texts, [(bounds[i], bounds[i + 1] - 1) for i in range(len(bounds) - 1)]


def _greek_writing_units(units: list[Unit], form: str, rules, reading=None):
    by_id = {u.unit_id: u for u in units if u.kind == "syllable"}
    letters, _texts, syllables = reading or _greek_reading(form)
    done = set()
    for start, _end, rule in rules:
        n = next(i for i, letter in enumerate(letters) if letter[0] == start)
        s = next(i for i, (a, b) in enumerate(syllables) if a <= n <= b)
        first, last = s, s
        if rule.unit_id == "gamma-nasal" and s + 1 < len(syllables):
            last = s + 1                              # ἄγ|γε: ange
        if rule.unit_id == "diaeresis" and s:
            first = s - 1                             # ωϋ: two vowels
        if (rule.unit_id, first, last) in done:
            continue
        done.add((rule.unit_id, first, last))
        yield letters[syllables[first][0]][0], letters[syllables[last][1]][1], \
            by_id["write-" + rule.unit_id]


def greek_transliteration(form: str, part: tuple[int, int]) -> str:
    letters, texts, _s = _greek_reading(form)
    start, end = part
    return "".join(t for (s, e, *_), t in zip(letters, texts) if start <= s and e <= end)


def transliteration(corpus: str, form: str, part: tuple[int, int]) -> str:
    return (hebrew_transliteration if corpus == "bhsa" else greek_transliteration)(form, part)


def units_in(corpus: str, form: str):
    """(start, end, unit) of each unit read in a word."""
    units = UNITS[corpus]
    if corpus == "bhsa":
        for start, end, letter, marks in _hebrew_graphemes(form):
            unit = _hebrew_unit(units, letter, marks)
            if unit is not None:
                yield start, end, unit
        if _two_vowels(form):
            return                                    # יְרוּשָׁלִַם: a perpetual qere, letters only
        rules = list(_hebrew_rule_units(form))
        reading = _hebrew_reading(form, rules)        # read once, for stages 2 and 3
        yield from _hebrew_vowel_units(units, form, rules, reading)
        yield from _hebrew_writing_units(units, form, rules, reading)
    else:
        yield from _greek_units(units, form)
        reading = _greek_reading(form)
        yield from _greek_sign_units(units, form, reading)
        rules = list(_greek_rule_units(form))
        yield from _greek_writing_units(units, form, rules, reading)


def _two_vowels(form: str) -> bool:
    """Whether a letter has two vowels: the vowels of a perpetual qere written in
    (יְרוּשָׁלִַם, read yərûšālayim). Such words are only used for the letters."""
    return any(sum(m in _VOWEL_SIGNS for m in marks) > 1
               for _s, _e, _l, marks in _hebrew_graphemes(form))


_VOWEL_SIGNS = frozenset(chr(c) for c in range(0x05B0, 0x05BC)) | {"\u05C7"}


# Not read as written: the divine name (read Adonai).
NOT_AS_WRITTEN = {"hbo:JHWH/"}


def written_words(con: sqlite3.Connection, corpus: str):
    """(first node, form) of each word as written, without cantillation marks.
    BHSA counts prefixes such as וְ and הַ as words of their own; here they are
    joined to the word they are written with (וְהָאָרֶץ). Words with a qere,
    Aramaic and the divine name are left out."""
    language = "hbo:" if corpus == "bhsa" else "grc:"
    rows = con.execute(
        "SELECT node, form_utf8, trailer_utf8, lex_id, qere_utf8 FROM bhsa.words "
        "WHERE node BETWEEN ? AND ? ORDER BY node",
        (1, 9_999_999) if corpus == "bhsa" else (10_000_000, 99_999_999)).fetchall()
    node0, parts, ok = None, [], True
    for node, form, trailer, lex_id, qere in rows:
        if node0 is None:
            node0, parts, ok = node, [], True
        parts.append(form)
        ok = ok and qere is None and bool(form) and lex_id.startswith(language) \
            and lex_id not in NOT_AS_WRITTEN
        if trailer:                      # the written word ends here
            if trailer.startswith(MAQAF):
                parts.append(MAQAF)          # כָּל־: the maqaf is part of how it is read
            if ok:
                yield node0, strip_accents("".join(parts))
            node0 = None
    if node0 is not None and ok:
        yield node0, strip_accents("".join(parts))


@dataclass
class UnitData:
    freq: int                                   # times read in the text
    examples: list[tuple[int, str, int]]        # (node, form, count), most frequent first
    spans: dict[int, tuple[int, int]]           # node -> where the unit is in its form


_data: dict[tuple[str, str], dict[str, UnitData]] = {}


def unit_data(con: sqlite3.Connection, corpus: str) -> dict[str, UnitData]:
    """unit_id -> frequency and example words, counted once per run from the text."""
    db = next((r[2] for r in con.execute("PRAGMA database_list") if r[1] == "bhsa"), "")
    key = (db, corpus)
    if key not in _data:
        counts: dict[str, list[int]] = {}
        for node, form in written_words(con, corpus):
            entry = counts.get(form)
            if entry is None:
                counts[form] = [node, 1]
            else:
                entry[1] += 1
        result = {u.unit_id: UnitData(0, [], {}) for u in UNITS[corpus]}
        found: dict[str, list[tuple[int, int, int, int, str]]] = defaultdict(list)
        for form, (node, n) in counts.items():
            seen = set()
            for start, end, unit in units_in(corpus, form):
                result[unit.unit_id].freq += n
                if unit.unit_id not in seen:         # one example per form
                    seen.add(unit.unit_id)
                    found[unit.unit_id].append((n, node, start, end, form))
        transliterated = {u.unit_id for u in UNITS[corpus] if u.transliterated}
        for unit_id, rows in found.items():
            rows.sort(key=lambda r: (-r[0], r[1]))
            data = result[unit_id]
            if unit_id in transliterated:
                # Syllables: each written once (וַיֹּ is in many words); its most frequent word.
                seen_syllables: set[str] = set()
                rows = [r for r in rows if not (r[4][r[2]:r[3]] in seen_syllables
                                                or seen_syllables.add(r[4][r[2]:r[3]]))]
            for n, node, start, end, form in rows[:EXAMPLES]:
                data.examples.append((node, form, n))
                data.spans[node] = (start, end)
        result.update(_word_data(corpus, counts))
        _data[key] = result
    return _data[key]


def _word_data(corpus: str, counts: dict[str, list[int]]) -> dict[str, UnitData]:
    """Stage 4: the WORDS most frequent words whose transliteration is certain from
    the points alone. Forms read the same (כָּל־ and כָּל, καί and καὶ) are one card,
    shown as the most frequent of them."""
    by_reading: dict[str, list] = {}               # transliteration -> [form, node, n, total]
    for form, (node, n) in sorted(counts.items(), key=lambda kv: (-kv[1][1], kv[1][0])):
        if n < 2 or " " in form:
            continue                                  # names of two words (בֵּית לֶחֶם)
        if corpus == "bhsa":
            if _two_vowels(form):
                continue
            _letters, texts, _s = _hebrew_reading(form, list(_hebrew_rule_units(form)))
            if not texts or any(t is None for t in texts):
                continue
        reading = transliteration(corpus, form, (0, len(form))).lower()
        entry = by_reading.get(reading)
        if entry is None:
            by_reading[reading] = [form, node, n, n]
            if len(by_reading) == WORDS:
                break
        else:
            entry[3] += n
    return {WORD_PREFIX + form: UnitData(total, [(node, form, n)], {node: (0, len(form))})
            for form, node, n, total in by_reading.values()}


def stages(corpus: str) -> set[int]:
    """The stages that exist so far for a script."""
    return {u.stage for u in UNITS[corpus]} | {4}


def plan(con: sqlite3.Connection, corpus: str, start_stage: int = 1) -> list[CardKey]:
    """The cards of a script deck in the order they are introduced: by stage,
    then the most frequent first. Stages before `start_stage` are left out (the
    learner knows them already), and so are units that never occur."""
    data = unit_data(con, corpus)
    units = [u for u in UNITS[corpus] if data[u.unit_id].freq and u.stage >= start_stage]
    if start_stage <= 4:
        units += [word_unit(unit_id[len(WORD_PREFIX):]) for unit_id in data
                  if unit_id.startswith(WORD_PREFIX)]
    units.sort(key=lambda u: (u.stage, -data[u.unit_id].freq, u.unit_id))
    return [card_key(corpus, u) for u in units]


def examples(con: sqlite3.Connection, key: CardKey) -> list[tuple[int, str]]:
    """(node, form) of the words a unit is shown in, for choose_occurrence. A
    frequent form is listed several times, so common words come up more often."""
    corpus, unit = unit_of(key)
    out = []
    for node, form, n in unit_data(con, corpus)[unit.unit_id].examples:
        out += [(node, form)] * max(1, round(math.sqrt(n) / 4))
    return out


def span(con: sqlite3.Connection, key: CardKey, node: int) -> tuple[int, int]:
    corpus, unit = unit_of(key)
    return unit_data(con, corpus)[unit.unit_id].spans[node]


def plain_hebrew(form: str, part: tuple[int, int]) -> tuple[str, tuple[int, int]]:
    """A pointed Hebrew word without vowels, dagesh and cantillation, for the
    letters stage, and where the part asked about is in it. Only the dots that
    tell shin (שׁ) from sin (שׂ) are kept."""
    out, new_part = [], part
    for start, _end, letter, marks in _hebrew_graphemes(form):
        keep = letter + "".join(m for m in marks if m in (SHIN_DOT, SIN_DOT))
        if start == part[0]:
            at = sum(map(len, out))
            new_part = (at, at + len(keep))
        out.append(keep)
    return "".join(out), new_part


def colour_segments(form: str, part: tuple[int, int], unit: Unit) -> list[tuple[int, int, str]]:
    """What to colour of the part asked about, as (start, end, marks) for
    ScriptWord: the whole letter (stage 1) or syllable (stages 2 and 3)."""
    return [(part[0], part[1], "")]


def frequency(con: sqlite3.Connection, key: CardKey) -> int:
    corpus, unit = unit_of(key)
    return unit_data(con, corpus)[unit.unit_id].freq


# Other ways to type the signs of a transliteration.
_TYPED = {"bhsa": {"'": "ʾ", "’": "ʾ", "ʼ": "ʾ", "‘": "ʿ", "`": "ʿ", "ʻ": "ʿ", "ǝ": "ə"},
          "n1904": {"'": "’", "ʼ": "’", "ʾ": "’"}}


def written(corpus: str, text: str) -> str:
    """A transliteration as compared: small letters, the signs of a letter in a
    fixed order, without a hyphen at the end (maqaf), the usual stand-ins for ʾ,
    ʿ and ə."""
    text = text.strip().lower().rstrip("-" + MAQAF).strip()
    for typed, sign in _TYPED[corpus].items():
        text = text.replace(typed, sign)
    out: list[str] = []
    for ch in unicodedata.normalize("NFD", text):
        if unicodedata.combining(ch) and out:
            out[-1] += ch
        else:
            out.append(ch)
    return "".join(c[0] + "".join(sorted(c[1:])) for c in out)


def check_answer(key: CardKey, text: str, expected: list[str] | None = None) -> answers.AnswerResult:
    """As for glosses, but a small typo only counts if it isn't the answer for
    another unit ('sin' is not a typo for 'shin'). The transliteration of a
    syllable must be exactly `expected`: ḇ is not b, ā is not a."""
    corpus, unit = unit_of(key)
    if unit.transliterated:
        return answers.AnswerResult(any(written(corpus, text) == written(corpus, e)
                                        for e in expected or []))
    result = answers.check_answer(text, unit.accepted)
    if result.typo:
        given = answers.normalize(text)
        others = {answers.normalize(a) for u in UNITS[corpus] if u is not unit for a in u.accepted}
        if given in others:
            return answers.AnswerResult(False)
    return result


# --- stages and gating -------------------------------------------------------

def stage_of(key: CardKey) -> int:
    return unit_of(key)[1].stage


def learned(con: sqlite3.Connection, keys: list[CardKey]) -> set[CardKey]:
    """The cards that have been learned: answered right (Hard, Good or Easy) at a
    review after they left learning, i.e. on a later day. Once learned, a card
    stays learned here even if it is forgotten later, so a stage that has opened
    stays open."""
    if not keys:
        return set()
    marks = ",".join("?" * len(keys))
    return {CardKey(r[0], r[1]) for r in con.execute(f"""
        SELECT DISTINCT c.lex_id, c.stem FROM cards c JOIN reviews r ON r.card_id = c.card_id
        WHERE c.lex_id IN ({marks}) AND c.stem = ? AND r.state_before = 2 AND r.rating > 1""",
        [*(k.lex_id for k in keys), ALL_STEMS])}


@dataclass
class Gate:
    open_stage: int          # new cards come from this stage and those before it
    cutoff: int              # how many cards (in plan order) may be introduced
    waiting: int             # cards of the open stage not learned yet (0: all learned)
    next_stage: int | None   # the stage that opens next, if there is one


def gate(con: sqlite3.Connection, keys: list[CardKey]) -> Gate:
    """Which stages are open: the first stage with a card not yet learned, and
    all before it. `keys` are in plan order (by stage)."""
    done = learned(con, keys)
    stages = sorted({stage_of(k) for k in keys})
    for stage in stages:
        left = sum(1 for k in keys if stage_of(k) == stage and k not in done)
        if left:
            later = [s for s in stages if s > stage]
            return Gate(stage, sum(1 for k in keys if stage_of(k) <= stage), left,
                        later[0] if later else None)
    return Gate(stages[-1] if stages else 1, len(keys), 0, None)
