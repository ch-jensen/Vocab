"""Ask AI: a complete question about the card just answered, for the chat in Vocab
(see ai.py, with the student's own key) or for the student's chat in the browser:
then Vocab only copies the question, needs no key and sends nothing itself. The correct answer and the parsing come
from the database; the AI is asked to explain them, not to work them out."""

from __future__ import annotations

from .. import grammar, script
from ..answers import AnswerResult
from ..session import StudyItem
from ..store import Store
from .common import GREEK_LABELS, POS_LABELS, TENSE_LABELS, stem_label

# id -> (name, page to open)
CHATS = {
    "vocab": ("Chat in Vocab", ""),
    "claude": ("Claude in the browser", "https://claude.ai/new"),
    "chatgpt": ("ChatGPT in the browser", "https://chatgpt.com/"),
    "gemini": ("Gemini in the browser", "https://gemini.google.com/app"),
    "copilot": ("Copilot in the browser", "https://copilot.microsoft.com/"),
    "copy": ("Copy question only", ""),
}
CHAT_KEY = "ai_chat"                     # the choice, in the user's database

PERSONS = {"p1": "1st person", "p2": "2nd person", "p3": "3rd person"}
VALUES = {"m": "masculine", "f": "feminine", "sg": "singular", "pl": "plural", "du": "dual"}
STATES = {"a": "absolute state", "c": "construct state", "e": "emphatic state"}

# How Vocab transliterates where usage differs, so that the AI doesn't correct it.
STYLE = {
    "bhsa": "The transliteration follows the SBL academic style, with these choices: begadkepat "
            "letters without dagesh are marked (ḇ ḡ ḏ ḵ p̄ ṯ), final segol he is eh, and hireq and "
            "qibbuts are i and u whether long or short.",
    "n1904": "The transliteration follows the SBL style, and also marks iota subscript (ą ę̄ ǭ), "
             "diaeresis (ï ÿ) and elision (’). Accents are not transliterated.",
}


def question(store: Store, item: StudyItem, given: str | None = None,
             result: AnswerResult | None = None, gloss_language: str = "English") -> str:
    """The question about a card. `given` is what the student typed (None in
    self-graded decks), `result` how it was marked."""
    if item.is_script:
        return _reading(item, given, result)
    if item.is_grammar:
        return _grammar(store, item, given, result, gloss_language)
    return _gloss(store, item, given, result, gloss_language)


def _grammar(store: Store, item: StudyItem, given: str | None, result: AnswerResult | None,
             gloss_language: str) -> str:
    text = {"Hebrew": "Biblical Hebrew", "Aramaic": "Biblical Aramaic"}.get(
        item.language, "New Testament Greek")
    form = next(w.form for w in item.clause if w.node == item.node)
    clause = "".join(w.form + w.trailer for w in item.clause).strip()
    lines = [f"I am learning to parse {text}.",
             f"I had to parse {form} in {item.reference}: {clause}",
             "The correct answer is: " + "; ".join(f"{q.label}: {q.answer_text}" for q in item.questions),
             f"Lexeme: {item.voc_lex_utf8} ({item.gloss or 'no gloss'}). "
             f"Parsing: {parsing(store.word(item.node))}"]
    if item.others:
        lines.append("The same spelling can elsewhere be: " + "; or ".join(
            t for o in item.others[:3] if (t := grammar.parsing_text(item.questions, o)))
            + ". Say briefly how the context decides here.")
    lines += _mine(given, result)
    if any(grammar.UNKNOWN in q.answer for q in item.questions):
        lines.append("('Unknown' means that the form doesn't show the feature.)")
    if given and result is not None and not result.correct:
        lines.append("Explain how I can see from the form what I got wrong.")
    else:
        lines.append("Explain which parts of the form show this parsing.")
    if gloss_language != "English":
        lines.append(f"Please answer in {gloss_language}.")
    return "\n".join([*lines, _TRUST.format("correct answer and the parsing")])


def _reading(item: StudyItem, given: str | None, result: AnswerResult | None) -> str:
    corpus, unit = script.unit_of(item.key)
    form = item.clause[0].form
    text = "Biblical Hebrew" if corpus == "bhsa" else "New Testament Greek"
    part = form[item.part[0]:item.part[1]] if item.part else form
    lines = [f"I am learning to read {text}."]
    if unit.kind == "letter":
        lines.append(f"I had to name the letter {part} in the word {form} ({item.reference}).")
    elif unit.kind == "word":
        lines.append(f"I had to transliterate the word {form} ({item.reference}).")
    else:
        lines.append(f"I had to transliterate {part} in the word {form} ({item.reference}).")
    lines.append(f"The correct answer is: {item.gloss}")
    lines += _mine(given, result)
    if unit.transliterated:
        lines.append(STYLE[corpus])
    wrong = bool(given) and result is not None and not result.correct
    if unit.kind == "letter":
        lines.append("Explain how I can recognise this letter"
                     + (" and tell it from the one I named." if wrong else "."))
    elif wrong:
        lines.append("Explain what is wrong in my answer and which reading rule I missed.")
    else:
        lines.append("Explain why it is read this way: only the sign or rule that is easiest to miss.")
    return "\n".join([*lines, _TRUST.format("correct answer")])


def _gloss(store: Store, item: StudyItem, given: str | None, result: AnswerResult | None,
           gloss_language: str) -> str:
    word = store.word(item.node)
    text = {"Hebrew": "Biblical Hebrew", "Aramaic": "Biblical Aramaic"}.get(
        item.language, "New Testament Greek")
    at = next(i for i, w in enumerate(item.clause) if w.node == item.node)
    form = item.clause[at].form
    clause = "".join(w.form + w.trailer for w in item.clause).strip()
    lines = [f"I am learning {text} vocabulary.",
             f"The word is {form} in {item.reference}: {clause}"]
    whole = _written_word(item, at)
    if whole != form:
        lines.append(f"(It is written together with other words, as {whole}.)")
    if item.clause[at].qere:
        lines.append(f"(This is the written form, ketiv; it is read as {item.clause[at].qere}, qere.)")
    lines += [f"Lexeme: {item.voc_lex_utf8}", f"Parsing: {parsing(word)}",
              f"Meaning in my word list: {item.gloss or '(none)'}"]
    lines += _mine(given, result)
    lines.append("Explain how this form comes from the lexeme and how I can recognise it.")
    if given and result is not None and not result.correct:
        lines.append("Explain also why my answer doesn't fit, or whether I took it for another word.")
    if gloss_language != "English":
        lines.append(f"Please answer in {gloss_language}.")
    return "\n".join([*lines, _TRUST.format("lexeme and the parsing")])


_TRUST = ("Answer in two or three short sentences (about 40 words), with only the main point. "
          "Take the {} as given: it comes from a scholarly database. "
          "If you are unsure of something else, say so.")


def _mine(given: str | None, result: AnswerResult | None) -> list[str]:
    """The line about the student's own answer; none in self-graded decks."""
    if given is None:
        return []
    if not given.strip():
        return ["I didn't know the answer."]
    if result is not None and result.correct:
        return [f"I wrote: {given.strip()} ({'accepted, with a small typo' if result.typo else 'correct'})"]
    return [f"I wrote: {given.strip()} (wrong)"]


def _written_word(item: StudyItem, at: int) -> str:
    """The word with the prefixes and other words written together with it."""
    first = last = at
    while first and not item.clause[first - 1].trailer:
        first -= 1
    while last + 1 < len(item.clause) and not item.clause[last].trailer:
        last += 1
    return "".join(w.form for w in item.clause[first:last + 1])


def parsing(word) -> str:
    """The grammar of an occurrence in words: 'verb, qal, wayyiqtol, 3rd person, ...'."""
    greek = word["mood"] != "NA" or word["noun_case"] != "NA"
    labels = [POS_LABELS.get(word["sp"], word["sp"])]
    if word["stem"] != "NA":
        labels.append(stem_label(word["stem"]))
    for column, names in (("tense", GREEK_LABELS if greek else TENSE_LABELS), ("voice", GREEK_LABELS),
                          ("mood", GREEK_LABELS), ("person", PERSONS), ("gender", VALUES),
                          ("number", VALUES), ("noun_case", {}), ("state", STATES)):
        if word[column] != "NA":
            labels.append(names.get(word[column], word[column]))
    if word["has_suffix"]:
        suffix = [names.get(word[column], word[column]) for column, names in
                  (("sfx_person", PERSONS), ("sfx_gender", VALUES), ("sfx_number", VALUES))
                  if word[column] != "NA"]
        labels.append("with a pronominal suffix" + (f" ({' '.join(suffix)})" if suffix else ""))
    return ", ".join(labels)
