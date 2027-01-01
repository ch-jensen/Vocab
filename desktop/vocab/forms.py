"""The words of a corpus grouped by lexeme and grammatical form, for grammar decks.

Reading a dozen columns of 420,000 words takes seconds, so build_db.py does it once and
stores the result in the vocabulary database (the table word_forms). This module only
uses the standard library, so build_db.py can import it.
"""

from __future__ import annotations

import sqlite3
from array import array
from collections.abc import Iterator

# Words that are asked about: not qere/ketiv cases, nor words without letters.
ASKABLE = "(w.qere_utf8 IS NULL AND w.form_utf8 <> '')"

# What makes up a form, and the columns of the words table it comes from.
FIELDS = ("sp", "stem", "tense", "voice", "mood", "person", "gender", "number", "case", "state",
          "sfx_person", "sfx_gender", "sfx_number")
COLUMNS = tuple("noun_case" if f == "case" else f for f in FIELDS)

# (lex_id, the values of FIELDS, the word nodes in order)
WordForm = tuple[str, tuple[str, ...], array]


def group(con: sqlite3.Connection, corpus: str, schema: str = "main",
          which: str = ASKABLE) -> Iterator[WordForm]:
    """Group the words that meet the condition `which`, as they are in the database."""
    cur = con.cursor()
    cur.row_factory = None
    first, last = cur.execute(
        f"SELECT MIN(w.node), MAX(w.node) FROM {schema}.words w WHERE w.verse_id IN "
        f"(SELECT verse_id FROM {schema}.verses WHERE corpus = ?)", (corpus,)).fetchone()
    groups: dict[tuple, array] = {}
    for row in cur.execute(
            f"SELECT w.node, w.lex_id, {', '.join('w.' + c for c in COLUMNS)} FROM {schema}.words w "
            f"WHERE w.node BETWEEN ? AND ? AND {which} ORDER BY w.node", (first, last)):
        key = row[1:]
        if key in groups:
            groups[key].append(row[0])
        else:
            groups[key] = array("i", (row[0],))
    for (lex_id, *values), nodes in groups.items():
        yield lex_id, tuple(values), nodes


def store(con: sqlite3.Connection) -> int:
    """Write the table word_forms, replacing an earlier one."""
    con.execute("DROP TABLE IF EXISTS word_forms")
    con.execute(f"CREATE TABLE word_forms (corpus TEXT NOT NULL, lex_id TEXT NOT NULL, "
                f"{', '.join(c + ' TEXT NOT NULL' for c in COLUMNS)}, "
                "nodes BLOB NOT NULL)   -- 32-bit integers")
    corpora = [r[0] for r in con.execute("SELECT DISTINCT corpus FROM lexemes")]
    rows = [(corpus, lex_id, *values, nodes.tobytes())
            for corpus in corpora for lex_id, values, nodes in group(con, corpus)]
    con.executemany(f"INSERT INTO word_forms VALUES ({', '.join('?' * (len(FIELDS) + 3))})", rows)
    con.execute("CREATE INDEX word_forms_corpus ON word_forms (corpus)")
    return len(rows)


def _stored(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM bhsa.sqlite_master WHERE name = 'word_forms'").fetchone() is not None


def lexeme_stems(con: sqlite3.Connection) -> frozenset[tuple[str, str]]:
    """(lex_id, stem) of all askable words: from the stored forms, which are far fewer."""
    cur = con.cursor()
    cur.row_factory = None
    return frozenset(cur.execute(
        "SELECT lex_id, stem FROM bhsa.word_forms" if _stored(con)
        else f"SELECT DISTINCT lex_id, stem FROM bhsa.words w WHERE {ASKABLE}"))


def load(con: sqlite3.Connection, corpus: str) -> Iterator[WordForm]:
    """The stored forms; grouped now if the database was built before they were stored."""
    if not _stored(con):
        yield from group(con, corpus, "bhsa")
        return
    cur = con.cursor()
    cur.row_factory = None
    for lex_id, *values, blob in cur.execute(
            f"SELECT lex_id, {', '.join(COLUMNS)}, nodes FROM bhsa.word_forms "
            "WHERE corpus = ? ORDER BY rowid", (corpus,)):
        nodes = array("i")
        nodes.frombytes(blob)
        yield lex_id, tuple(values), nodes
