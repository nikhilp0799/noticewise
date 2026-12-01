"""Find where each marked field is printed in a rendered PDF.

Templates wrap every field occurrence in an element whose id is ``nw--<key>--<k>``.
WeasyPrint reports each id's box (``Page.anchors``, CSS px, origin top-left; for an inline
element that wraps, the box of its first line). The PDF's characters (PyMuPDF ``rawdict``)
are joined per page into a whitespace-normalized stream, and each field's text is searched
in it. A field occurrence is accepted only when:

1. the text occurs in the whole document exactly as many times as it is marked, and
2. exactly one occurrence starts on the anchor's page within ``tolerance`` points of the
   anchor's top-left corner.

Anything else raises :class:`GroundTruthError`. Nothing is guessed: an unmarked copy of a
field's text, a missing field or a field that moved all stop the run.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import pymupdf

from noticewise.data.formats import normalize_space

ANCHOR_PREFIX: Final = "nw--"
ANCHOR_RE: Final = re.compile(r"^nw--(?P<key>[a-z0-9_.]+)--(?P<k>\d+)$")
PX_TO_PT: Final = 0.75  # CSS px are 1/96 in; PDF points are 1/72 in
BOX_DECIMALS: Final = 2
TEXT_BLOCK: Final = 0
RECT_LEN: Final = 4
# Unicode bidi classes of right-to-left letters (Hebrew "R", Arabic "AL").
RTL_CLASSES: Final = frozenset({"R", "AL"})

Rect = tuple[float, float, float, float]


def page_rawdict(page: pymupdf.Page) -> dict[str, Any]:
    """``page.get_text("rawdict")`` with a type.

    PyMuPDF ships ``py.typed`` but ``Page.get_text`` itself is unannotated, so mypy --strict
    rejects calling it directly. This is the single place that call is made.
    """
    get_text: Any = getattr(page, "get_text")  # noqa: B009 - see docstring
    result: dict[str, Any] = get_text("rawdict")
    return result


def open_pdf(pdf: bytes) -> pymupdf.Document:
    """``pymupdf.open`` for in-memory PDF bytes, with a type (``Document()`` is unannotated)."""
    opener: Any = getattr(pymupdf, "open")  # noqa: B009 - see page_rawdict
    doc: pymupdf.Document = opener(stream=pdf, filetype="pdf")
    return doc


class GroundTruthError(Exception):
    """A field's printed position could not be determined exactly."""


@dataclass(frozen=True)
class Anchor:
    key: str
    occurrence: int
    page: int
    rect: Rect  # PDF points


@dataclass(frozen=True)
class LocatedBox:
    page: int
    occurrence: int
    rect: Rect


@dataclass(frozen=True)
class _Char:
    char: str
    rect: Rect
    line: int


class PageText:
    """A page's characters as one whitespace-normalized string, with geometry per character."""

    def __init__(self, page: pymupdf.Page) -> None:
        pieces: list[str] = []
        chars: list[_Char | None] = []
        line_no = 0
        for block in page_rawdict(page)["blocks"]:
            if block.get("type") != TEXT_BLOCK:
                continue
            for line in block["lines"]:
                for ch in line_chars(line):
                    self._append(pieces, chars, ch["c"], tuple(ch["bbox"]), line_no)
                self._append(pieces, chars, " ", None, line_no)  # line break = space
                line_no += 1
        while pieces and pieces[-1] == " ":
            pieces.pop()
            chars.pop()
        self.text = "".join(pieces)
        self._chars = chars

    @staticmethod
    def _append(
        pieces: list[str], chars: list[_Char | None], c: str, rect: object, line: int
    ) -> None:
        if c.isspace():
            if not pieces or pieces[-1] == " ":
                return
            pieces.append(" ")
            chars.append(None)
            return
        pieces.append(c)
        if not (isinstance(rect, tuple) and len(rect) == RECT_LEN):
            raise GroundTruthError(f"unexpected character box {rect!r}")
        x0, y0, x1, y1 = (float(v) for v in rect)
        chars.append(_Char(c, (x0, y0, x1, y1), line))

    def find_all(self, needle: str) -> list[int]:
        """Start offsets of every (possibly overlapping) occurrence of ``needle``."""
        starts: list[int] = []
        start = self.text.find(needle)
        while start != -1:
            starts.append(start)
            start = self.text.find(needle, start + 1)
        return starts

    def line_rects(self, start: int, length: int) -> list[Rect]:
        """One rectangle per printed line covered by ``text[start:start+length]``."""
        by_line: dict[int, list[Rect]] = {}
        for ch in self._chars[start : start + length]:
            if ch is not None:
                by_line.setdefault(ch.line, []).append(ch.rect)
        return [_union(rects) for _, rects in sorted(by_line.items())]


def line_chars(line: dict[str, Any]) -> list[dict[str, Any]]:
    """A line's characters in reading order for left-to-right fields.

    MuPDF joins everything that shares a baseline into one line, in drawing order. When a
    line holds right-to-left text (an Arabic tagline beside its phone number), drawing order
    is not page order: a number's "(" and the space before it can be drawn out of place.
    For such lines the characters are ordered by position on the page, which restores the
    left-to-right fields; the Arabic text itself then reads in visual order, and it is
    never a field. Lines without right-to-left characters keep MuPDF's order unchanged.
    """
    chars: list[dict[str, Any]] = [c for span in line["spans"] for c in span["chars"]]
    if any(unicodedata.bidirectional(c["c"]) in RTL_CLASSES for c in chars):
        chars.sort(key=lambda c: float(c["bbox"][0]))
    return chars


def _union(rects: Sequence[Rect]) -> Rect:
    return (
        min(r[0] for r in rects),
        min(r[1] for r in rects),
        max(r[2] for r in rects),
        max(r[3] for r in rects),
    )


def _round(rect: Rect) -> Rect:
    x0, y0, x1, y1 = (round(v, BOX_DECIMALS) for v in rect)
    return (x0, y0, x1, y1)


def anchors_from_pages(
    page_anchors: Sequence[Mapping[str, Sequence[float]]],
) -> dict[str, list[Anchor]]:
    """Field anchors (``nw--<key>--<k>``) from WeasyPrint's per-page anchor maps, in pt."""
    found: dict[str, list[Anchor]] = defaultdict(list)
    for page_index, page_map in enumerate(page_anchors):
        for name, box in page_map.items():
            if not name.startswith(ANCHOR_PREFIX):
                continue
            match = ANCHOR_RE.match(name)
            if match is None:
                raise GroundTruthError(f"malformed field anchor id {name!r}")
            x0, y0, x1, y1 = (float(v) * PX_TO_PT for v in box)
            found[match["key"]].append(
                Anchor(match["key"], int(match["k"]), page_index, (x0, y0, x1, y1))
            )
    for key, key_anchors in found.items():
        key_anchors.sort(key=lambda a: a.occurrence)
        numbers = [a.occurrence for a in key_anchors]
        if numbers != list(range(len(numbers))):
            raise GroundTruthError(f"field {key!r} has occurrences {numbers}, expected 0..k-1")
    return dict(found)


def locate_fields(
    doc: pymupdf.Document,
    anchors: Mapping[str, Sequence[Anchor]],
    texts: Mapping[str, str],
    tolerance_pt: float,
) -> dict[str, list[LocatedBox]]:
    """Boxes for every anchored field. See the module docstring for the rules."""
    unknown = sorted(set(anchors) - set(texts))
    if unknown:
        raise GroundTruthError(f"template marked unknown fields: {unknown}")

    pages = [PageText(doc[i]) for i in range(doc.page_count)]
    by_text: dict[str, list[Anchor]] = defaultdict(list)
    for key, key_anchors in anchors.items():
        by_text[normalize_space(texts[key])].extend(key_anchors)

    located: dict[str, list[LocatedBox]] = defaultdict(list)
    for text, text_anchors in sorted(by_text.items()):
        matches = [
            (page_index, rects)
            for page_index, page in enumerate(pages)
            for start in page.find_all(text)
            for rects in [page.line_rects(start, len(text))]
        ]
        if len(matches) != len(text_anchors):
            keys = sorted({a.key for a in text_anchors})
            raise GroundTruthError(
                f"text {text!r} (fields {keys}) is printed {len(matches)} time(s) but marked "
                f"{len(text_anchors)} time(s); every occurrence must be marked exactly once"
            )
        used: set[int] = set()
        for anchor in text_anchors:
            candidates = [
                i
                for i, (page_index, rects) in enumerate(matches)
                if page_index == anchor.page and _near(rects[0], anchor.rect, tolerance_pt)
            ]
            if len(candidates) != 1 or candidates[0] in used:
                raise GroundTruthError(
                    f"field {anchor.key!r} occurrence {anchor.occurrence}: {len(candidates)} "
                    f"match(es) for {text!r} near its position on page {anchor.page}"
                )
            used.add(candidates[0])
            _, rects = matches[candidates[0]]
            located[anchor.key].extend(
                LocatedBox(anchor.page, anchor.occurrence, _round(rect)) for rect in rects
            )
    return dict(located)


def _near(found: Rect, anchor: Rect, tolerance: float) -> bool:
    return abs(found[0] - anchor[0]) <= tolerance and abs(found[1] - anchor[1]) <= tolerance


def text_in_rect(page: pymupdf.Page, rect: Rect) -> str:
    """Characters whose centre lies inside ``rect``, whitespace-normalized.

    Used to check ground truth independently of how it was located: PyMuPDF's own
    ``get_textbox`` also returns neighbours that merely touch the rectangle.
    """
    x0, y0, x1, y1 = rect
    out: list[str] = []
    for block in page_rawdict(page)["blocks"]:
        if block.get("type") != TEXT_BLOCK:
            continue
        for line in block["lines"]:
            for ch in line_chars(line):
                cx0, cy0, cx1, cy1 = ch["bbox"]
                cx, cy = (cx0 + cx1) / 2, (cy0 + cy1) / 2
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    out.append(ch["c"])
            out.append(" ")
    return normalize_space("".join(out))
