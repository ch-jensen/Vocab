"""One word of a reading card, with only the part asked about in colour.

Rich text can't do this: colouring a vowel sign or a breathing on its own splits
the word, and the font then no longer puts the mark in its place. Here the whole
word is laid out once by the font, and its glyphs are drawn one by one as
outlines, the asked-about ones in the accent colour.

A Hebrew vowel is a glyph of its own and is simply coloured. A dagesh, or a Greek
breathing, accent or iota subscript, is often part of one glyph with its letter
(בּ, ἀ); then the outline of the letter without the mark (ב, α) is cut out of it,
and what is left, the mark, is coloured.
"""

from __future__ import annotations

import unicodedata

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QPainter, QPainterPath, QPainterPathStroker, QTextLayout,
                           QTextOption)
from PySide6.QtWidgets import QSizePolicy, QWidget

from .theme import C

Segment = tuple[int, int, str]       # (start, end, marks): marks '' = the whole letters


def _grapheme_ends(text: str) -> list[int]:
    """For each index of `text`: where its grapheme (letter with its marks) ends."""
    ends = [0] * len(text)
    i = 0
    while i < len(text):
        j = i + 1
        while j < len(text) and unicodedata.combining(text[j]):
            j += 1
        for k in range(i, j):
            ends[k] = j
        i = j
    return ends


def _laid_out(text: str, font) -> tuple[QTextLayout, object]:
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.NoWrap)
    layout.setTextOption(option)
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(100000)
    layout.endLayout()
    return layout, line


def _glyphs(text: str, font) -> list[int]:
    """The glyphs the font draws a piece of text with."""
    layout, _line = _laid_out(text, font)
    return [g for run in layout.glyphRuns() for g in run.glyphIndexes()]


def _without(items: list[int], other: list[int]) -> list[int]:
    """`items` minus `other`, counting repeats."""
    rest = list(other)
    out = []
    for item in items:
        if item in rest:
            rest.remove(item)
        else:
            out.append(item)
    return out


def glyph_paths(text: str, font, segments: list[Segment]) -> tuple[QPainterPath, QPainterPath, QRectF]:
    """The outlines of the word: (plain, coloured, bounds), with the baseline at y=0
    and the word starting at x=0.

    For a segment with marks, the letter is drawn by the font once with and once
    without the marks. The glyphs that differ have the mark in them: a mark of its
    own is coloured whole; a letter drawn as one glyph with the mark (בּ, ἀ) has
    the glyph without the mark (ב, α) cut out of it, and the rest is coloured."""
    layout, line = _laid_out(text, font)
    flags = (QTextLayout.GlyphRunRetrievalFlag.DefaultRetrievalFlags
             | QTextLayout.GlyphRunRetrievalFlag.RetrieveStringIndexes)
    ends = _grapheme_ends(text)
    plain, coloured = QPainterPath(), QPainterPath()
    plain.setFillRule(Qt.WindingFill)
    coloured.setFillRule(Qt.WindingFill)
    baseline = line.ascent()
    differences: dict[int, tuple[list[int], list[int]]] = {}
    for run in layout.glyphRuns(-1, -1, flags):
        raw = run.rawFont()
        indexes, positions = run.glyphIndexes(), run.positions()
        strings = run.stringIndexes() or [0] * len(indexes)
        for glyph, pos, at in zip(indexes, positions, strings):
            path = _outline(raw, glyph).translated(pos.x(), pos.y() - baseline)
            segment = next((s for s in segments if s[0] <= at < s[1]), None)
            if segment is None:
                plain.addPath(path)
                continue
            marks = segment[2]
            if not marks:
                coloured.addPath(path)
                continue
            if at not in differences:
                cluster = text[at:ends[at]]
                bare = unicodedata.normalize(
                    "NFC", "".join(c for c in unicodedata.normalize("NFD", cluster) if c not in marks))
                full, without = _glyphs(cluster, font), _glyphs(bare, font)
                with_mark = _without(full, without)
                if not with_mark and bare != cluster:
                    with_mark = full            # no difference to see (no font): the whole letter
                differences[at] = (with_mark, _without(without, full))
            with_mark, _replaced = differences[at]
            if glyph not in with_mark:
                plain.addPath(path)         # the letter, or a mark not asked about
                continue
            # A glyph with the mark in it: the mark alone (a Hebrew vowel), the letter
            # with its marks (ἂ, בּ), or several marks together (the ̓͂ before Ἆ).
            cluster = text[at:ends[at]]
            split = _marks_in_glyph(raw, glyph, cluster, marks, font)
            if split is not None:
                coloured.addPath(split[0].translated(pos.x(), pos.y() - baseline))
                plain.addPath(split[1].translated(pos.x(), pos.y() - baseline))
            else:
                coloured.addPath(path)      # can't separate them: the whole glyph
    bounds = QRectF(0, -baseline, line.naturalTextWidth(), line.height())
    return plain, coloured, bounds


def _marks_in_glyph(raw, glyph: int, cluster: str, marks: str,
                    font) -> tuple[QPainterPath, QPainterPath] | None:
    """The outlines (asked-about marks, the rest) of one glyph that has a letter and
    one or more marks (ἂ, שּׁ), at the glyph's origin; None if they can't be found.

    The glyph is split into its separate parts (letter, breathing, accent, dots).
    Each part is compared with what each mark looks like on its own (ἀ without α
    is the breathing, ὰ without α the grave) and with the letter alone, and gets
    the name of the one it looks most like. The parts named after the asked-about
    marks are returned. (Cutting the letter with the other marks out of the glyph
    is not enough: next to an accent, the font moves the breathing.)"""
    decomposed = unicodedata.normalize("NFD", cluster)
    letter, letter_marks = decomposed[0], decomposed[1:]
    references: list[tuple[str, QPainterPath]] = []
    alone = _single_glyph(letter, font)
    if alone is None:
        return None
    references += [("letter", c) for c in _components(_outline(raw, alone))]
    # The marks, as they look on the small letter (on a capital they stand before it).
    small = letter.lower()
    small_alone = _single_glyph(small, font)
    for mark in set(letter_marks):
        with_mark = _glyphs(unicodedata.normalize("NFC", small + mark), font)
        if small_alone is None:
            continue
        if len(with_mark) == 1:
            shape = _outline(raw, with_mark[0]).subtracted(_widened(_outline(raw, small_alone)))
        elif len(with_mark) == 2 and small_alone in with_mark and with_mark[0] != with_mark[1]:
            shape = _outline(raw, next(g for g in with_mark if g != small_alone))
        else:
            continue
        references += [(mark, c) for c in _components(shape)]
    if not any(name in marks for name, _ in references):
        return None
    found, rest = QPainterPath(), QPainterPath()
    for part in _components(_outline(raw, glyph), smallest=0):
        name = max(references, key=lambda ref: _likeness(part, ref[1]))[0]
        (found if name in marks else rest).addPath(part)
    return None if found.isEmpty() else (found, rest)


def _outline(raw, glyph: int) -> QPainterPath:
    """A glyph's outline. Fonts may build a letter from overlapping strokes (Η);
    with the winding rule the overlaps are filled, not holes."""
    path = raw.pathForGlyph(glyph)
    path.setFillRule(Qt.WindingFill)
    return path


def _single_glyph(text: str, font) -> int | None:
    glyphs = _glyphs(text, font)
    return glyphs[0] if len(glyphs) == 1 else None


def _components(path: QPainterPath, smallest: float = 0.01) -> list[QPainterPath]:
    """The separate parts of an outline, each with its holes (o, ס); parts smaller
    than `smallest` of the whole (slivers from cutting) are left out."""
    polygons = [poly for poly in path.simplified().toSubpathPolygons() if poly.size() > 2]
    inside = [[j for j, other in enumerate(polygons) if j != i and
               other.containsPoint(poly.at(0), Qt.OddEvenFill)] for i, poly in enumerate(polygons)]
    parts: dict[int, QPainterPath] = {}
    for i, poly in enumerate(polygons):
        if len(inside[i]) % 2 == 0:              # an outline, not a hole
            parts[i] = QPainterPath()
            parts[i].addPolygon(poly)
    for i, poly in enumerate(polygons):
        if len(inside[i]) % 2 == 1:              # a hole: in the smallest outline around it
            hosts = [j for j in inside[i] if j in parts]
            if hosts:
                host = min(hosts, key=lambda j: _area(parts[j]))
                hole = QPainterPath()
                hole.addPolygon(poly)
                parts[host] = parts[host].subtracted(hole)
    total = sum(_area(p) for p in parts.values()) or 1.0
    return [p for p in parts.values() if _area(p) >= smallest * total]


def _likeness(a: QPainterPath, b: QPainterPath) -> float:
    """How alike two shapes are, wherever they are: their overlap when their top
    left corners are put together, as a share of both together (1 = the same)."""
    ra, rb = a.boundingRect(), b.boundingRect()
    a0 = a.translated(-ra.left(), -ra.top())
    b0 = b.translated(-rb.left(), -rb.top())
    both = _area(a0.intersected(b0))
    either = _area(a0) + _area(b0) - both
    return both / either if either > 0 else 0.0


def _area(path: QPainterPath) -> float:
    """The area a path covers (thin slivers count for little)."""
    total = 0.0
    for polygon in path.toFillPolygons():
        points = [polygon.at(i) for i in range(polygon.size())]
        total += abs(sum(a.x() * b.y() - b.x() * a.y()
                         for a, b in zip(points, points[1:] + points[:1]))) / 2
    return total


def _widened(path: QPainterPath) -> QPainterPath:
    """A letter's outline made a little larger, so that cutting it out of a glyph
    leaves no thin edges where the two are drawn a fraction apart."""
    stroker = QPainterPathStroker()
    stroker.setWidth(max(1.0, path.boundingRect().height() * 0.04))
    return path.united(stroker.createStroke(path))


class ScriptWord(QWidget):
    """A single word, centred, with the segments in the accent colour."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._text, self._segments = "", []
        self._paths: tuple[QPainterPath, QPainterPath, QRectF] | None = None

    def set_word(self, text: str, font, segments: list[Segment]) -> None:
        self._text, self._segments = text, segments
        self.setFont(font)
        self._paths = glyph_paths(text, font, segments)
        self.updateGeometry()
        self.update()

    def text(self) -> str:
        return self._text

    def coloured_path(self) -> QPainterPath:
        return self._paths[1] if self._paths else QPainterPath()

    def sizeHint(self) -> QSize:
        if self._paths is None:
            return QSize(100, 60)
        bounds = self._paths[2]
        return QSize(int(bounds.width()) + 20, int(bounds.height() * 1.2) + 10)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event) -> None:
        if self._paths is None:
            return
        plain, coloured, bounds = self._paths
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        x = (self.width() - bounds.width()) / 2
        y = (self.height() - bounds.height()) / 2 - bounds.top()
        painter.translate(QPointF(x, y))
        painter.fillPath(plain, QColor(C.text))
        painter.fillPath(coloured, QColor(C.accent))
