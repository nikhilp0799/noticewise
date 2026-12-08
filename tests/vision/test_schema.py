"""The output schema, the span parser and confidence from token probabilities."""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError

from noticewise.vision.jsonspan import JsonSpanError, Span, parse, plain
from noticewise.vision.schema import (
    ABSENT,
    FIELD_NAMES,
    ILLEGIBLE,
    NOT_ON_PAGE,
    Extraction,
    FieldReading,
    TokenTrace,
    output_schema,
    parse_output,
    span_confidence,
    state_of,
    union_box,
)


def test_parse_records_string_spans() -> None:
    text = '{"a": "xy", "b": [1, 2.5, true, null, "q\\"z"], "c": {}}'
    node = parse(text)
    assert isinstance(node, dict)
    a = node["a"]
    assert isinstance(a, Span)
    assert text[a.start : a.end] == "xy"
    assert plain(node) == {"a": "xy", "b": [1, 2.5, True, None, 'q"z'], "c": {}}
    assert parse("[]") == []


@pytest.mark.parametrize("bad", ['{"a": 1', '{"a" 1}', '"open', "[1,]", "{} x", "-", '{"a": tru}'])
def test_parse_rejects_broken_json(bad: str) -> None:
    with pytest.raises(JsonSpanError):
        parse(bad)


def _walk(node: Any) -> list[str]:
    keys = []
    if isinstance(node, dict):
        keys += list(node)
        for v in node.values():
            keys += _walk(v)
    elif isinstance(node, list):
        for v in node:
            keys += _walk(v)
    return keys


@pytest.mark.parametrize("box_key", ["lines", "bbox_2d"])
def test_output_schema_is_flat(box_key: Any) -> None:
    schema = output_schema(box_key)
    keys = set(_walk(schema))
    assert not keys & {"anyOf", "oneOf", "$ref", "allOf"}
    assert list(schema["properties"])[:2] == ["response_deadline", "deadline_type"]
    assert set(FIELD_NAMES) < set(schema["properties"])
    assert schema["properties"]["case_number"]["required"] == ["value", box_key]


def test_span_confidence_is_the_minimum_over_overlapping_tokens() -> None:
    trace = TokenTrace(("ab", "cd", "", "ef"), (0.9, 0.5, 0.7, 0.99))
    assert span_confidence(trace, 0, 2) == 0.9
    assert span_confidence(trace, 1, 3) == 0.5  # "b" and "c"
    assert span_confidence(trace, 4, 6) == 0.7  # the empty token belongs to what follows
    assert span_confidence(trace, 4, 4) == 0.7  # empty span: the token at its start
    assert span_confidence(trace, 10, 12) is None
    with pytest.raises(ValueError, match="one probability"):
        TokenTrace(("a",), ())


def _output(fields: dict[str, str], docs: list[dict[str, Any]] | None = None) -> str:
    obj: dict[str, Any] = {
        "response_deadline": {"value": fields.get("response_deadline", NOT_ON_PAGE), "lines": [3]}
    }
    obj["deadline_type"] = "received_by"
    for name in FIELD_NAMES[1:]:
        obj[name] = {"value": fields.get(name, NOT_ON_PAGE), "lines": []}
    obj["documents"] = docs or []
    return json.dumps(obj)


def test_parse_output_values_states_and_documents() -> None:
    text = _output(
        {"response_deadline": "June 1, 2026", "premium": ILLEGIBLE},
        [
            {"text": "Pay stubs", "due": "June 1, 2026", "lines": [4]},
            {"text": NOT_ON_PAGE, "due": "", "lines": []},
            {"text": "Lease", "due": NOT_ON_PAGE, "lines": []},
        ],
    )
    trace = TokenTrace(tuple(text), tuple(0.5 if c == "J" else 0.99 for c in text))
    parsed = parse_output(text, trace, "lines")
    assert parsed.valid
    assert parsed.fields["response_deadline"].value == "June 1, 2026"
    assert parsed.fields["response_deadline"].confidence == 0.5
    assert parsed.fields["response_deadline"].locator == (3,)
    assert state_of(parsed.fields["premium"].value) == "unreadable"
    assert [(d.text, d.due) for d in parsed.documents] == [
        ("Pay stubs", "June 1, 2026"),
        ("Lease", ""),
    ]
    assert parsed.documents[1].due_confidence is None
    assert parsed.deadline_type == "received_by"


@pytest.mark.parametrize(
    "text", ["", '{"response_deadline": ', "[1]", '{"response_deadline": {"value": 3}}']
)
def test_parse_output_marks_invalid_output(text: str) -> None:
    assert not parse_output(text, TokenTrace((), ()), "lines").valid


def test_state_of_sentinels() -> None:
    assert state_of(" not_on_page ") == "absent"
    assert state_of("") == "absent"
    assert state_of(ILLEGIBLE) == "unreadable"
    assert state_of("12/01/2026") == "read"


def test_field_reading_derives_readable_and_checks_values() -> None:
    assert FieldReading(state="unreadable", value=None, box=None).readable is False
    assert ABSENT.readable is True
    with pytest.raises(ValidationError, match="exactly when"):
        FieldReading(state="read", value=None, box=None)
    with pytest.raises(ValidationError, match="exactly when"):
        FieldReading(state="absent", value="x", box=None)


def test_extraction_needs_every_field() -> None:
    with pytest.raises(ValidationError, match="fields must be exactly"):
        Extraction(
            item_id="x",
            pipeline="p",
            fields={"ssn": ABSENT},
            schema_valid=True,
            raw_output="",
            cache_key="k",
            latency_s=0.0,
        )


def test_union_box() -> None:
    assert union_box([]) is None
    assert union_box([(1, 2, 3, 4), (0, 3, 5, 3.5)]) == (0, 2, 5, 4)
