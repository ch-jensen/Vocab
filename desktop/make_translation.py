"""Make sources/translation/bsb_*.tsv.gz: the Berean Standard Bible linked to our words.

Run by the developer only when the sources change; build_db.py reads the result.
It needs Text-Fabric with BHSA 2021 and N1904 1.0.0, and these files in one folder:

  github.com/eliranwong/OpenHebrewBible (CC BY-NC 4.0)
    005-BSB-with-clause-segmentation/BSB-with-clause-segmentation_full.csv
    015-mapping-bhsa-4c-to-2017/2017to4c.csv
  github.com/Clear-Bible/Alignments (CC BY 4.0; the BSB itself is in the public domain)
    data/eng/alignments/BSB/SBLGNT-BSB-manual.json
    data/eng/targets/BSB/nt_BSB.tsv
  github.com/Clear-Bible/macula-greek (CC BY 4.0)
    sources/Clear/mappings/mappings-GNT-stripped.tsv

Usage: python make_translation.py build/translation_src

Output, one line per unit (a BHSA clause, or a Greek verse), tab-separated:
  unit node, English text, links: 'node:start-end[,start-end] node:...' (characters of the text)
"""

from __future__ import annotations

import csv
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TF_DATA = Path.home() / "text-fabric-data" / "github"
OUT = HERE / "sources" / "translation"
EDGE = " \t.,;:!?…—–-\"'“”‘’()"          # not highlighted at either end of a phrase


def load(path: Path, features: str):
    from tf.fabric import Fabric
    return Fabric(locations=str(path), silent="deep").load(features, silent="deep")


def trim(text: str, start: int, end: int) -> tuple[int, int]:
    """The span without punctuation and spaces at its ends (an apostrophe in 'sons’ ' goes too)."""
    while start < end and text[start] in EDGE:
        start += 1
    while end > start and text[end - 1] in EDGE:
        end -= 1
    return start, end


def write(name: str, units: dict[int, tuple[str, dict[int, list[tuple[int, int]]]]]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lines = []
    for unit, (text, links) in sorted(units.items()):
        spans = " ".join(f"{node}:" + ",".join(f"{a}-{b}" for a, b in sorted(parts))
                         for node, parts in sorted(links.items()) if parts)
        lines.append(f"{unit}\t{text}\t{spans}\n")
    with open(OUT / name, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as fh:
        fh.write("".join(lines).encode("utf-8"))


# What the prefixed conjunction and article look like in a phrase; nothing else is highlighted
# for them ('and careful' -> 'and'; no highlight if the translation has no such word).
PREFIX_WORDS = {
    "W": re.compile(r"\W*(and|but|or|nor|so|then|now|when|yet|while|also|for|that|if)\b", re.I),
    "H": re.compile(r".*?\b(the)\b", re.I),
}


# --- Hebrew ------------------------------------------------------------------------

def clean(text: str) -> str:
    """Without markup, the 'vvv' for untranslated words, and the marks around supplied words."""
    text = re.sub(r"<[^>]*>|vvv|[\[\]{}]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def hebrew(src: Path) -> None:
    api = load(TF_DATA / "ETCBC" / "bhsa" / "tf" / "2021", "otype lex prs trailer_utf8 omap@2017-2021")
    F, L = api.F, api.L
    to_2021 = api.Es("omap@2017-2021")
    words = F.otype.s("word")

    # The links use word numbers of BHSA version 4c: 4c -> 2017 -> 2021.
    node_of: dict[int, int] = {}
    with open(src / "2017to4c.csv", encoding="utf-8-sig", newline="") as fh:
        for v2017, v4c in list(csv.reader(fh, delimiter="\t"))[1:]:
            target = to_2021.f(int(v2017)) if v4c else None
            if target:
                first = target[0]
                node_of[int(v4c)] = first[0] if isinstance(first, tuple) else first

    full = (src / "BSB-with-clause-segmentation_full.csv").read_text(encoding="utf-8")
    # English order, phrase, Hebrew word
    phrases = sorted((float(n), clean(text), node_of[int(word)])
                     for n, text, word in re.findall(r"〔([\d.]+)＠(.*?)＊BHS(\d+)〕", full))
    by_clause: dict[int, list[tuple[int, str, int]]] = defaultdict(list)
    for i, (_n, text, node) in enumerate(phrases):
        by_clause[L.u(node, "clause")[0]].append((i, text, node))

    units = {}
    for clause, parts in by_clause.items():
        text, links, previous = "", {}, None
        for i, phrase, node in parts:
            if not phrase:
                continue
            if previous is not None and i != previous + 1:
                text += " …"                       # words of another clause stand in between
            if text and not text.endswith("—"):
                text += " "
            span = trim(text + phrase, len(text), len(text) + len(phrase))
            text += phrase
            previous = i
            if span[0] < span[1]:
                links[node] = [span]
        plain_object_markers = []
        for node in list(links):
            # The object marker has no English counterpart: 'and' belongs to the w- before it.
            if F.lex.v(node) == ">T" and F.prs.v(node) in ("absent", "n/a", None):
                plain_object_markers.append(node)
        # A prefix (and, the, in ...) without its own link gets the phrase of the word it is part of.
        # It is looked for in the phrase of the whole word, so from the end backwards.
        phrase_of = dict(links)
        for node in sorted(L.d(clause, "word"), reverse=True):
            if node in phrase_of or F.trailer_utf8.v(node) or node + 1 not in phrase_of:
                continue
            phrase_of[node] = phrase_of[node + 1]
            pattern = PREFIX_WORDS.get(F.lex.v(node))
            if pattern is None:
                links[node] = phrase_of[node]
                continue
            start, end = phrase_of[node][0]
            found = pattern.match(text, start, end)
            if found:
                links[node] = [found.span(1)]
        for node in plain_object_markers:
            links.pop(node, None)
        if re.search(r"\w", text):
            units[clause] = (text, links)
    write("bsb_hebrew.tsv.gz", units)
    n = sum(len(links) for _t, links in units.values())
    print(f"Hebrew: {len(units)} of {len(F.otype.s('clause'))} clauses; "
          f"{n} of {len(words)} words linked ({100 * n / len(words):.1f}%)")


# --- Greek -------------------------------------------------------------------------

def greek(src: Path) -> None:
    api = load(TF_DATA / "CenterBLC" / "N1904" / "tf" / "1.0.0", "otype id")
    F, L = api.F, api.L
    words = F.otype.s("word")

    sblgnt: dict[str, str] = {}                     # Nestle 1904 word id -> SBLGNT word id
    with open(src / "mappings-GNT-stripped.tsv", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
            if r["NA1904_ID"] and r["SBLGNT_ID"]:
                sblgnt[r["NA1904_ID"]] = r["SBLGNT_ID"]

    tokens: dict[str, list[dict]] = defaultdict(list)         # verse -> English tokens
    with open(src / "nt_BSB.tsv", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
            tokens[r["source_verse"]].append(r)
    english: dict[str, list[str]] = defaultdict(list)         # SBLGNT word id -> English tokens
    with open(src / "SBLGNT-BSB-manual.json", encoding="utf-8") as fh:
        for rec in json.load(fh)["records"]:
            for word in rec["source"]:
                english[word.lstrip("n")] += rec["target"]

    units, n = {}, 0
    for verse in F.otype.s("verse"):
        nodes = L.d(verse, "word")
        ref = F.id.v(nodes[0]).lstrip("n")[:8]
        text, spans = "", {}
        for t in tokens.get(ref, []):
            spans[t["id"]] = (len(text), len(text) + len(t["text"]))
            text += t["text"] + ("" if t["skip_space_after"] else " ")
        text = text.rstrip()
        links = {}
        for w in nodes:
            parts = sorted(spans[t] for t in set(english.get(sblgnt.get(F.id.v(w).lstrip("n"), ""), []))
                           if t in spans)
            merged: list[tuple[int, int]] = []
            for a, b in parts:
                if merged and not re.search(r"\S", text[merged[-1][1]:a]):
                    merged[-1] = (merged[-1][0], b)           # neighbours: one phrase
                else:
                    merged.append((a, b))
            merged = [s for s in (trim(text, *m) for m in merged) if s[0] < s[1]]
            if merged:
                links[w] = merged
        if text:
            units[verse] = (text, links)
            n += len(links)
    write("bsb_greek.tsv.gz", units)
    print(f"Greek: {len(units)} of {len(F.otype.s('verse'))} verses; "
          f"{n} of {len(words)} words linked ({100 * n / len(words):.1f}%)")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    hebrew(folder)
    greek(folder)
