"""The common interface of both document-reading pipelines (Step 3).

Each pipeline turns one image into an ``Extraction``: every field with a ``state``
(``read``, ``unreadable`` or ``absent``), the value as printed, its box in original-image
pixels and a confidence from token probabilities. Questions are then answered from the
extraction by fixed code (``noticewise.evals.answering``), never by a model.

The model writes a flat JSON object (``output_schema``). A field it cannot find is written
as the value ``NOT_ON_PAGE`` and one it cannot read as ``ILLEGIBLE``: asking for a separate
state key before the value made both small models commit to "absent" before reading.

**Confidence** (fixed before any run, plan change C1): the minimum, over the tokens whose
text overlaps the value's characters, of the probability of the generated token under the
decoder's distribution at that step (after the JSON-schema mask). A sentinel value gets
the confidence of its own tokens.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from noticewise.vision.jsonspan import JsonSpanError, Node, Span, parse

FIELD_NAMES: Final = (
    "response_deadline",
    "hearing_request_deadline",
    "notice_date",
    "case_number",
    "office_phone",
    "income_on_file",
    "income_limit",
    "premium",
    "household_size",
    "ssn",
)
NOT_ON_PAGE: Final = "NOT_ON_PAGE"
ILLEGIBLE: Final = "ILLEGIBLE"
DEADLINE_TYPES: Final = ("received_by", "postmarked_by", "not_stated")
MAX_VALUE_CHARS: Final = 80
MAX_DOCUMENT_CHARS: Final = 160
MAX_DUE_CHARS: Final = 40
MAX_DOCUMENTS: Final = 8
MAX_LINE_REFS: Final = 4
BOX_SCALE: Final = 1000
MAX_LINE_ID: Final = 999

State = Literal["read", "unreadable", "absent"]
BoxKey = Literal["lines", "bbox_2d"]
Box = tuple[float, float, float, float]


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FieldReading(_Frozen):
    state: State
    value: str | None  # as printed; None unless state == "read"
    box: Box | None  # original-image pixels, x0 y0 x1 y1
    confidence: float | None = Field(default=None, ge=0, le=1)
    readable: bool = True  # derived: state != "unreadable"

    @model_validator(mode="before")
    @classmethod
    def _derive(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data = {**data, "readable": data.get("state") != "unreadable"}
        return data

    @model_validator(mode="after")
    def _value_only_when_read(self) -> Self:
        if (self.state == "read") != (self.value is not None):
            raise ValueError("a field has a value exactly when its state is 'read'")
        return self


ABSENT: Final = FieldReading(state="absent", value=None, box=None)


class DocumentReading(_Frozen):
    text: str
    due: str | None  # the document's own due date, as printed
    box: Box | None
    confidence: float | None = Field(default=None, ge=0, le=1)
    due_confidence: float | None = Field(default=None, ge=0, le=1)


class Extraction(_Frozen):
    item_id: str
    pipeline: str
    fields: dict[str, FieldReading]  # every name in FIELD_NAMES
    documents: tuple[DocumentReading, ...] = ()
    deadline_type: Literal["received_by", "postmarked_by"] | None = None
    deadline_type_confidence: float | None = None
    schema_valid: bool
    raw_output: str
    cache_key: str
    latency_s: float
    peak_memory_gb: float | None = None
    prompt_tokens: int = 0
    generation_tokens: int = 0
    image_tokens: int | None = None
    # Diagnostics: pipeline A's page detection and values it could not find in the OCR text.
    page_found: bool | None = None
    page_quad: tuple[tuple[float, float], ...] | None = None
    unsupported_by_text: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _every_field(self) -> Self:
        if set(self.fields) != set(FIELD_NAMES):
            raise ValueError(f"fields must be exactly {list(FIELD_NAMES)}")
        return self


# ------------------------------------------------------------------------- output schema


def _locator(box_key: BoxKey) -> dict[str, Any]:
    if box_key == "lines":
        item: dict[str, Any] = {"type": "integer", "minimum": 0, "maximum": MAX_LINE_ID}
    else:
        item = {"type": "integer", "minimum": 0, "maximum": BOX_SCALE}
    return {"type": "array", "items": item, "maxItems": MAX_LINE_REFS}


def output_schema(box_key: BoxKey) -> dict[str, Any]:
    """The JSON schema both pipelines decode against. Flat: no ``anyOf`` or ``$ref``.

    Pipeline A cites the OCR line ids a value came from (``lines``); pipeline B gives a
    box on the 0-1000 scale (``bbox_2d``, Qwen's native grounding key).
    """
    value = {"type": "string", "maxLength": MAX_VALUE_CHARS}
    field = {
        "type": "object",
        "properties": {"value": value, box_key: _locator(box_key)},
        "required": ["value", box_key],
        "additionalProperties": False,
    }
    document = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "maxLength": MAX_DOCUMENT_CHARS},
            "due": {"type": "string", "maxLength": MAX_DUE_CHARS},
            box_key: _locator(box_key),
        },
        "required": ["text", "due", box_key],
        "additionalProperties": False,
    }
    properties: dict[str, Any] = {"response_deadline": field}
    properties["deadline_type"] = {"enum": list(DEADLINE_TYPES)}
    for name in FIELD_NAMES[1:]:
        properties[name] = field
    properties["documents"] = {"type": "array", "items": document, "maxItems": MAX_DOCUMENTS}
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


# ------------------------------------------------------------------------- confidence


@dataclass(frozen=True)
class TokenTrace:
    """Generated token texts and the probability of each, in order."""

    texts: tuple[str, ...]
    probs: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.texts) != len(self.probs):
            raise ValueError("one probability per token")


def span_confidence(trace: TokenTrace, start: int, end: int) -> float | None:
    """Minimum probability over the tokens whose text overlaps ``[start, end)``.

    An empty span uses the token that produced the character at ``start`` (its closing
    quote). ``None`` when the trace does not cover the span (no token information).
    """
    end = max(end, start + 1)
    probs = []
    pos = 0
    for text, prob in zip(trace.texts, trace.probs, strict=True):
        first, last = pos, pos + len(text)
        # A token with no text yet (a partly decoded character) belongs to what follows.
        if (last > first and first < end and last > start) or (
            last == first and start <= first < end
        ):
            probs.append(prob)
        pos = last
    return round(min(probs), 6) if probs else None


# ------------------------------------------------------------------------- parsing


@dataclass(frozen=True)
class RawField:
    value: str
    confidence: float | None
    locator: tuple[int, ...]  # line ids (A) or a 0-1000 box (B)


@dataclass(frozen=True)
class RawDocument:
    text: str
    due: str
    confidence: float | None
    due_confidence: float | None
    locator: tuple[int, ...]


@dataclass(frozen=True)
class ParsedOutput:
    valid: bool
    fields: dict[str, RawField]
    documents: tuple[RawDocument, ...]
    deadline_type: str | None
    deadline_type_confidence: float | None


INVALID: Final = ParsedOutput(False, {}, (), None, None)


def _ints(node: Node | None) -> tuple[int, ...]:
    if not isinstance(node, list):
        return ()
    return tuple(int(v) for v in node if isinstance(v, int) and not isinstance(v, bool))


def _span(node: Node | None) -> Span | None:
    return node if isinstance(node, Span) else None


def parse_output(text: str, trace: TokenTrace, box_key: BoxKey) -> ParsedOutput:
    """Values, confidences and locators from one raw model output; ``valid`` is False when
    the output is not the expected JSON (for example cut off at ``max_tokens``)."""
    try:
        root = parse(text)
    except JsonSpanError:
        return INVALID
    if not isinstance(root, dict):
        return INVALID
    fields: dict[str, RawField] = {}
    for name in FIELD_NAMES:
        node = root.get(name)
        span = _span(node.get("value")) if isinstance(node, dict) else None
        if not isinstance(node, dict) or span is None:
            return INVALID
        conf = span_confidence(trace, span.start, span.end)
        fields[name] = RawField(span.value.strip(), conf, _ints(node.get(box_key)))
    docs: list[RawDocument] = []
    raw_docs = root.get("documents")
    for node in raw_docs if isinstance(raw_docs, list) else []:
        if not isinstance(node, dict):
            continue
        text_span, due_span = _span(node.get("text")), _span(node.get("due"))
        if text_span is None or state_of(text_span.value) != "read":
            continue
        due = due_span.value.strip() if due_span is not None else ""
        if state_of(due) != "read":
            due = ""
        docs.append(
            RawDocument(
                text_span.value.strip(),
                due,
                span_confidence(trace, text_span.start, text_span.end),
                None
                if due_span is None or not due
                else span_confidence(trace, due_span.start, due_span.end),
                _ints(node.get(box_key)),
            )
        )
    dtype = _span(root.get("deadline_type"))
    return ParsedOutput(
        True,
        fields,
        tuple(docs),
        None if dtype is None else dtype.value,
        None if dtype is None else span_confidence(trace, dtype.start, dtype.end),
    )


def state_of(value: str) -> State:
    upper = value.strip().upper()
    if upper == NOT_ON_PAGE or not upper:
        return "absent"
    if upper == ILLEGIBLE:
        return "unreadable"
    return "read"


def reading(raw: RawField, box: Box | None) -> FieldReading:
    state = state_of(raw.value)
    return FieldReading(
        state=state,
        value=raw.value if state == "read" else None,
        box=box if state == "read" else None,
        confidence=raw.confidence,
    )


def union_box(boxes: Sequence[Box]) -> Box | None:
    if not boxes:
        return None
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def deadline_type_of(parsed: ParsedOutput) -> Literal["received_by", "postmarked_by"] | None:
    if parsed.deadline_type == "received_by":
        return "received_by"
    if parsed.deadline_type == "postmarked_by":
        return "postmarked_by"
    return None
