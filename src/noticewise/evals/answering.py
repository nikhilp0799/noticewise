"""Answer every question from an extraction, by fixed code (decision 5).

Each question type maps to one extracted field; no model ever sees a question:

- ``response_deadline``: the response deadline's date and the deadline type;
- dates, amounts, the case number and the phone: their field's value as printed;
- ``ssn``: the printed SSN, but a masked one (fewer than 9 digits) is an abstention;
- ``requested_documents``: every extracted document's text;
- ``item_deadline``: the due date of the extracted document whose normalised text equals
  the question's document (2C normaliser), else the closest one with a similarity of at
  least 0.85, else an abstention;
- ``earliest_item_deadline``: the earliest of the extracted documents' due dates and the
  response deadline (notices with item deadlines make the first one the response
  deadline, so 2C counts that line as evidence too).

A field that is not ``read`` gives "insufficient evidence". The answer's confidence is the
minimum over the values it was built from (change C1).
"""

from __future__ import annotations

import contextlib
import difflib
import re
from dataclasses import dataclass
from typing import Any, Final

from noticewise.data.dataset.schema import Question
from noticewise.evals.answers import InvalidAnswerError, normalize_date, normalize_document
from noticewise.vision.schema import Box, DocumentReading, Extraction, union_box

QUESTION_FIELDS: Final = {
    "response_deadline": "response_deadline",
    "hearing_request_deadline": "hearing_request_deadline",
    "income_on_file": "income_on_file",
    "income_limit": "income_limit",
    "premium": "premium",
    "case_number": "case_number",
    "office_phone": "office_phone",
    "ssn": "ssn",
}
DOCUMENT_MATCH: Final = 0.85
SSN_DIGITS: Final = 9


@dataclass(frozen=True)
class Answer:
    prediction: Any  # None means "insufficient evidence"
    confidence: float | None  # None for an abstention the model never stated
    box: Box | None


ABSTAIN: Final = Answer(None, None, None)


def _min(*values: float | None) -> float | None:
    known = [v for v in values if v is not None]
    return min(known) if known else None


def _field(extraction: Extraction, name: str) -> Answer:
    f = extraction.fields[name]
    if f.state != "read":
        return Answer(None, f.confidence, None)
    return Answer(f.value, f.confidence, f.box)


def _document(docs: tuple[DocumentReading, ...], wanted: str) -> DocumentReading | None:
    target = normalize_document(wanted)
    names = [normalize_document(d.text) for d in docs]
    for doc, name in zip(docs, names, strict=True):
        if name == target:
            return doc
    scored = [
        (difflib.SequenceMatcher(None, name, target).ratio(), i) for i, name in enumerate(names)
    ]
    best = max(scored, default=None)
    if best is None or best[0] < DOCUMENT_MATCH:
        return None
    return docs[best[1]]


def _dated(docs: tuple[DocumentReading, ...]) -> list[tuple[str, DocumentReading]]:
    out = []
    for doc in docs:
        if doc.due is None:
            continue
        try:
            out.append((normalize_date(doc.due), doc))
        except InvalidAnswerError:
            continue
    return out


def answer(question: Question, extraction: Extraction) -> Answer:
    """The answer to one question from one extraction."""
    qtype = question.type
    if not extraction.schema_valid:
        return ABSTAIN
    if qtype == "response_deadline":
        base = _field(extraction, "response_deadline")
        if base.prediction is None:
            return base
        return Answer(
            {"date": base.prediction, "deadline_type": extraction.deadline_type},
            _min(base.confidence, extraction.deadline_type_confidence),
            base.box,
        )
    if qtype == "ssn":
        base = _field(extraction, "ssn")
        digits = re.sub(r"\D", "", base.prediction or "")
        if base.prediction is not None and len(digits) < SSN_DIGITS:
            return Answer(None, base.confidence, None)
        return base
    if qtype in QUESTION_FIELDS:
        return _field(extraction, QUESTION_FIELDS[qtype])
    docs = extraction.documents
    if qtype == "requested_documents":
        if not docs:
            return ABSTAIN
        return Answer(
            [d.text for d in docs],
            _min(*(d.confidence for d in docs)),
            union_box([d.box for d in docs if d.box is not None]),
        )
    if qtype == "item_deadline":
        doc = _document(docs, str(question.params["document"]))
        if doc is None or doc.due is None:
            return ABSTAIN
        return Answer(doc.due, _min(doc.confidence, doc.due_confidence), None)
    if qtype == "earliest_item_deadline":
        candidates = [(iso, d.due, d.due_confidence) for iso, d in _dated(docs)]
        rd = extraction.fields["response_deadline"]
        if rd.state == "read" and rd.value is not None:
            with contextlib.suppress(InvalidAnswerError):
                candidates.append((normalize_date(rd.value), rd.value, rd.confidence))
        if not candidates:
            return ABSTAIN
        _, text, _ = min(candidates, key=lambda c: c[0])
        return Answer(text, _min(*(c[2] for c in candidates)), None)
    raise ValueError(f"no answer rule for question type {qtype!r}")
