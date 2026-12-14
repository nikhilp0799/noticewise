"""Transcript to question type (decision 5): the text model's only job in the cascade.

``LlmIntent`` asks the Step 3 text model (Qwen3-4B) for ``{question_type, document}``
under a JSON schema whose enums are the 11 question types plus ``unclear`` and the
notice's own requested documents, so it can only name something that exists. It never
writes a date or an amount; the answer comes from ground truth.

``KeywordIntent`` is a rule-based matcher on English and Spanish keywords. It is the CI
stand-in for the model and a reference row in the report (how far plain keywords get).
"""

from __future__ import annotations

import difflib
import json
import time
from collections.abc import Sequence
from typing import Any, Final, Protocol

from noticewise.speech.numbers import Lang, fold
from noticewise.speech.schema import QUESTION_TYPES, UNCLEAR, Intent
from noticewise.speech.verbalize import say_text
from noticewise.vision.runtime import Generator, GenRequest

INTENT_MAX_TOKENS: Final = 96
DOCUMENT_MATCH: Final = 0.6

TYPE_GUIDE: Final = {
    "response_deadline": "when the response to the notice is due, received or postmarked",
    "hearing_request_deadline": "the last day to ask for a fair hearing or appeal",
    "requested_documents": "which documents or papers to send",
    "income_on_file": "the monthly household income the agency has on file",
    "income_limit": "the monthly income limit for the household",
    "premium": "the monthly premium (what the person pays each month)",
    "case_number": "the case number",
    "office_phone": "the office phone number to call",
    "ssn": "the Social Security number printed on the notice",
    "earliest_item_deadline": "which item in the table of requested items is due first",
    "item_deadline": "when one named requested document is due (set document)",
    UNCLEAR: "anything else, or speech that is not a clear question",
}

SYSTEM: Final = (
    "You route a spoken question about an official letter to one question type. The "
    "question was transcribed by speech recognition and may contain errors; it may be in "
    "English or Spanish. Choose the single best type. Set document only for item_deadline, "
    "to the requested document the person names; otherwise null. If the question is not "
    "clearly one of the types, answer unclear.\n\nTypes:\n"
    + "\n".join(f"- {k}: {v}" for k, v in TYPE_GUIDE.items())
)


class IntentModel(Protocol):
    name: str

    def classify(self, transcript: str, documents: Sequence[str], lang: Lang) -> Intent: ...


def intent_schema(documents: Sequence[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "question_type": {"type": "string", "enum": [*QUESTION_TYPES, UNCLEAR]},
            "document": {"anyOf": [{"type": "string", "enum": list(documents)}, {"type": "null"}]}
            if documents
            else {"type": "null"},
        },
        "required": ["question_type", "document"],
        "additionalProperties": False,
    }


def intent_request(transcript: str, documents: Sequence[str]) -> GenRequest:
    docs = "\n".join(f"- {d}" for d in documents) or "- (none)"
    user = f"Requested documents on this letter:\n{docs}\n\nSpoken question: {transcript}"
    return GenRequest(
        system=SYSTEM, user=user, schema=intent_schema(documents), max_tokens=INTENT_MAX_TOKENS
    )


def parse_intent(text: str, probs: Sequence[float]) -> Intent:
    try:
        data = json.loads(text)
        qtype = str(data["question_type"])
        doc = data.get("document")
    except (json.JSONDecodeError, KeyError, TypeError):
        return Intent(UNCLEAR, raw=text)
    if qtype not in (*QUESTION_TYPES, UNCLEAR):
        return Intent(UNCLEAR, raw=text)
    document = str(doc) if qtype == "item_deadline" and doc is not None else None
    return Intent(qtype, document, raw=text, confidence=min(probs) if probs else None)


class LlmIntent:
    """The text model behind the Step 3 generator interface."""

    def __init__(self, generator: Generator) -> None:
        self.generator = generator
        self.name = generator.spec.key
        self.last_latency_s = 0.0

    def classify(self, transcript: str, documents: Sequence[str], lang: Lang) -> Intent:
        del lang  # the prompt covers both languages; the model reads the transcript as is
        started = time.perf_counter()
        out = self.generator.generate(intent_request(transcript, documents))
        self.last_latency_s = time.perf_counter() - started
        return parse_intent(out.text, out.token_probs)


# ------------------------------------------------------------------------- keywords

KEYWORDS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    (
        "earliest_item_deadline",
        ("comes first", "earliest", "first item", "primera", "mas proxima", "primer documento"),
    ),
    ("hearing_request_deadline", ("hearing", "appeal", "audiencia", "apelar")),
    ("response_deadline", ("fecha limite", "matasellos", "postmark")),
    ("income_limit", ("limit", "limite")),
    ("income_on_file", ("income", "ingreso")),
    ("premium", ("premium", "each month", "prima", "cada mes")),
    ("case_number", ("case number", "numero de caso", "case")),
    ("office_phone", ("phone", "call", "telefono", "llamo", "llamar")),
    ("ssn", ("social security", "seguro social")),
    ("requested_documents", ("documents", "papers", "documentos", "papeles")),
    (
        "response_deadline",
        (
            "deadline",
            "respond",
            "response",
            "postmark",
            "due",
            "send",
            "responder",
            "respuesta",
            "matasellos",
            "fecha limite",
            "mandar",
            "vence",
        ),
    ),
)


def _mentioned(text: str, documents: Sequence[str], lang: Lang) -> str | None:
    """The document named in ``text`` (digits or number words), by fuzzy word windows."""
    best: tuple[float, str] | None = None
    tokens = text.split()
    for doc in documents:
        for name in {fold(doc), fold(say_text(doc, lang))}:
            if name in text:
                return doc
            n = len(name.split())
            for i in range(max(1, len(tokens) - n + 1)):
                window = " ".join(tokens[i : i + n])
                ratio = difflib.SequenceMatcher(None, window, name).ratio()
                if best is None or ratio > best[0]:
                    best = (ratio, doc)
    return best[1] if best is not None and best[0] >= DOCUMENT_MATCH else None


class KeywordIntent:
    name = "keywords"

    def classify(self, transcript: str, documents: Sequence[str], lang: Lang) -> Intent:
        text = " ".join(fold(transcript).replace("¿", " ").replace("?", " ").split())
        if not text:
            return Intent(UNCLEAR, raw=transcript)
        doc = _mentioned(text, documents, lang)
        if doc is not None:
            return Intent("item_deadline", doc, raw=transcript, confidence=1.0)
        for qtype, words in KEYWORDS:
            if any(w in text for w in words):
                return Intent(qtype, raw=transcript, confidence=1.0)
        return Intent(UNCLEAR, raw=transcript)
