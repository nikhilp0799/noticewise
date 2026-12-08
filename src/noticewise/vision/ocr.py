"""Tesseract words and lines, and finding an extracted value among them (pipeline A).

Lines are numbered in Tesseract's reading order. The text model cites the line ids a value
came from; ``locate`` then looks for the shortest run of words in those lines whose text
normalises to the value (with the 2C normalisers, so "Dec 4, 2026" matches "12/04/2026"
only if they are the same date), and falls back to every line. A value found nowhere has no
box and is counted as unsupported by the text, a hallucination signal.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np
import pytesseract

from noticewise.evals.answers import (
    InvalidAnswerError,
    normalize_date,
    normalize_id,
    normalize_money,
    normalize_phone,
)
from noticewise.vision.schema import Box, union_box

MAX_SPAN_WORDS: Final = 20
_EDGE_PUNCT: Final = ".,;:()"

FIELD_KINDS: Final = {
    "response_deadline": "date",
    "hearing_request_deadline": "date",
    "notice_date": "date",
    "case_number": "id",
    "office_phone": "phone",
    "income_on_file": "money",
    "income_limit": "money",
    "premium": "money",
    "household_size": "text",
    "ssn": "text",
    "document": "text",
    "due": "date",
}


@dataclass(frozen=True)
class Word:
    text: str
    box: Box  # pixels of the OCR'd image
    conf: float  # Tesseract's word confidence, 0-100 (diagnostic only)


@dataclass(frozen=True)
class Line:
    line_id: int
    words: tuple[Word, ...]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def box(self) -> Box:
        out = union_box([w.box for w in self.words])
        if out is None:  # pragma: no cover - lines always have words
            raise ValueError("empty line")
        return out

    def to_json(self) -> dict[str, Any]:
        return {
            "line_id": self.line_id,
            "words": [{"text": w.text, "box": list(w.box), "conf": w.conf} for w in self.words],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Line:
        return cls(
            int(data["line_id"]),
            tuple(Word(str(w["text"]), _box(w["box"]), float(w["conf"])) for w in data["words"]),
        )


def _box(values: Any) -> Box:
    x0, y0, x1, y1 = (float(v) for v in values)
    return (x0, y0, x1, y1)


def tesseract_lines(grey: np.ndarray, psm: int) -> list[Line]:
    """Words grouped into lines, in Tesseract's reading order."""
    data = pytesseract.image_to_data(
        grey, config=f"--psm {psm}", output_type=pytesseract.Output.DICT
    )
    grouped: dict[tuple[int, int, int], list[Word]] = {}
    for i, raw in enumerate(data["text"]):
        text = str(raw).strip()
        if not text:
            continue
        x, y, w, h = (int(data[k][i]) for k in ("left", "top", "width", "height"))
        key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
        grouped.setdefault(key, []).append(
            Word(text, (float(x), float(y), float(x + w), float(y + h)), float(data["conf"][i]))
        )
    return [Line(n, tuple(words)) for n, words in enumerate(grouped.values())]


# ------------------------------------------------------------------------- matching


def _clean(text: str) -> str:
    return " ".join(text.split()).strip(_EDGE_PUNCT).casefold()


def _normaliser(kind: str) -> Callable[[str], str]:
    def text(value: str) -> str:
        return _clean(value)

    table: dict[str, Callable[[str], str]] = {
        "date": normalize_date,
        "money": normalize_money,
        "phone": normalize_phone,
        "id": normalize_id,
        "text": text,
    }
    return table[kind]


def _key(value: str, kind: str) -> str | None:
    try:
        return str(_normaliser(kind)(value))
    except InvalidAnswerError:
        return None


def _search(lines: Sequence[Line], target: str, kind: str) -> Box | None:
    best: tuple[int, Box] | None = None
    for line in lines:
        words = line.words
        for i in range(len(words)):
            for j in range(i + 1, min(len(words), i + MAX_SPAN_WORDS) + 1):
                if best is not None and j - i >= best[0]:
                    break
                if _key(" ".join(w.text for w in words[i:j]), kind) == target:
                    box = union_box([w.box for w in words[i:j]])
                    if box is not None:
                        best = (j - i, box)
                    break
    return None if best is None else best[1]


def locate(value: str, kind: str, lines: Sequence[Line], cited: Sequence[int] = ()) -> Box | None:
    """Box of the shortest word run that states ``value``: cited lines first, then all."""
    target = _key(value, kind)
    if target is None or not target:
        target = _key(value, "text")
        kind = "text"
    if not target:
        return None
    wanted = set(cited)
    first = [line for line in lines if line.line_id in wanted]
    found = _search(first, target, kind) if first else None
    return found if found is not None else _search(lines, target, kind)


_SPACE_RE: Final = re.compile(r"\s+")


def line_tuples(lines: Sequence[Line]) -> list[tuple[int, str, Box]]:
    return [(line.line_id, _SPACE_RE.sub(" ", line.text), line.box) for line in lines]
