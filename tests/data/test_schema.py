"""Ground-truth schema: a valid notice round-trips; every rule rejects a bad record."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from noticewise.data.schema import BBox, Notice


def _box(page: int = 0, occurrence: int = 0, x0: float = 50.0) -> dict[str, Any]:
    return {"page": page, "occurrence": occurrence, "x0": x0, "y0": 60.0, "x1": x0 + 40, "y1": 72.0}


def _field(text: str, value: Any, **extra: Any) -> dict[str, Any]:
    return {"text": text, "value": value, "boxes": [_box()], **extra}


def valid_notice() -> dict[str, Any]:
    return {
        "notice_id": "s0-000000",
        "index": 0,
        "seed": 123,
        "notice_type": "coverage_renewal_request",
        "template_id": "coverage_renewal_request/layout_a_letter",
        "template_version": "a" * 64,
        "language": "en",
        "page_count": 1,
        "pdf_path": "pdf/s0-000000.pdf",
        "png_paths": ["png/s0-000000_p0.png"],
        "recipient": {
            "name": _field("Ada Example", "Ada Example", role="recipient_name"),
            "address_lines": [
                _field("12 Elm St", "12 Elm St", role="address_line"),
                _field("Alder Falls, WM 00123", "Alder Falls, WM 00123", role="address_line"),
            ],
            "ssn": _field("XXX-XX-5678", "912-34-5678"),
        },
        "fields": {
            "deadline_type": "received_by",
            "dates": [
                _field("November 2, 2026", "2026-11-02", role="notice_date"),
                _field("November 30, 2026", "2026-11-30", role="response_deadline"),
                _field("January 31, 2027", "2027-01-31", role="hearing_request_deadline"),
                _field("December 31, 2026", "2026-12-31", role="coverage_end_date"),
            ],
            "ids": [
                _field("WM-RN-12345678", "WM-RN-12345678", role="case_number"),
                _field("Page 1 of 1", "1/1", role="page_number"),
            ],
            "amounts": [
                _field("$2,310.47", "2310.47", role="monthly_income_on_file", label="Income"),
                _field("$2,810.00", "2810.00", role="monthly_income_limit", label="Limit"),
            ],
            "quantities": [_field("3 people", 3, role="household_size")],
            "phones": [_field("(617) 555-0142", "+16175550142", role="office_phone")],
            "texts": [
                _field(
                    "Alder Falls Benefits Office", "Alder Falls Benefits Office", role="office_name"
                )
            ],
            "requested_documents": [
                _field(
                    "Pay stubs for the last 30 days",
                    "Pay stubs for the last 30 days",
                    kind="proof_of_income",
                ),
            ],
        },
    }


def test_valid_notice_round_trips() -> None:
    notice = Notice.model_validate(valid_notice())
    again = Notice.model_validate_json(notice.model_dump_json())
    assert again == notice
    assert notice.fields.response_deadline.text == "November 30, 2026"
    assert notice.fields.id("case_number") is not None
    assert len(list(notice.iter_fields())) == 16
    assert notice.fields.quantity("household_size") is not None
    assert notice.fields.deadline_type == "received_by"


def _set(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(d: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        node: Any = d
        for part in parents:
            node = node[int(part)] if part.isdigit() else node[part]
        if last.isdigit():
            node[int(last)] = value
        else:
            node[last] = value

    return mutate


def _append(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(d: dict[str, Any]) -> None:
        node: Any = d
        for part in path.split("."):
            node = node[part]
        node.append(value)

    return mutate


DATES = "fields.dates"


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (_set("surprise", 1), "Extra inputs are not permitted"),
        (_set("fields.dates.0.confidence", 0.9), "Extra inputs are not permitted"),
        (_set("fields.dates.0.boxes", [{**_box(), "x1": 10.0}]), "x0 < x1"),
        (_set("fields.dates.0.boxes", []), "at least 1 item"),
        (_set("fields.dates.0.boxes", [_box(occurrence=1)]), "numbered 0..k-1"),
        (_set("fields.dates.0.text", " November 2, 2026"), "whitespace-normalized"),
        (_set("fields.dates.0.text", "November 3, 2026"), "does not equal"),
        (
            _set(
                "fields.dates.1", _field("November 1, 2026", "2026-11-01", role="response_deadline")
            ),
            "after notice_date",
        ),
        (_set("fields.dates.1.text", "November 1, 2026"), "does not equal"),
        (
            _append(DATES, _field("November 30, 2026", "2026-11-30", role="printed_date")),
            "must differ from response_deadline",
        ),
        (
            _append(DATES, _field("11/30/2026", "2026-11-30", role="date_of_birth")),
            "must differ from response_deadline",
        ),
        (
            _append(DATES, _field("December 1, 2026", "2026-12-01", role="response_deadline")),
            "roles must be unique",
        ),
        (
            _set("fields.dates", [_field("November 2, 2026", "2026-11-02", role="notice_date")]),
            "missing required date roles: response_deadline",
        ),
        (_set("fields.ids.0.role", "reference_id"), "missing required id roles: case_number"),
        (_set("fields.ids.1.value", "2/1"), "does not match value"),
        (_set("fields.ids.1.text", "Page 2 of 1"), "does not match value"),
        (_set("fields.ids.0.value", "WM-RN-00000000"), "must equal its text"),
        (_set("fields.amounts.0.value", "2310.48"), "does not equal"),
        (_set("fields.amounts.0.value", "-1.00"), "greater than or equal to 0"),
        (_set("fields.phones.0.value", "+16175550242"), "fictional 555-01xx"),
        (_set("fields.phones.0.text", "(617) 555-0143"), "does not equal"),
        (_set("fields.deadline_type", "mailed_by"), "'received_by' or 'postmarked_by'"),
        (_set("fields.amounts.1.value", "2310.47"), "does not equal"),
        (
            _set(
                "fields.amounts.1",
                _field("$2,000.00", "2000.00", role="monthly_income_limit", label="L"),
            ),
            "must be below the income limit",
        ),
        (_set("fields.quantities.0.value", 4), "does not equal"),
        (
            _set("fields.quantities.0", _field("1 people", 1, role="household_size")),
            "does not equal",
        ),
        (
            _set("fields.quantities.0", _field("0 people", 0, role="household_size")),
            "greater than or equal to 1",
        ),
        (
            _append(DATES, _field("December 1, 2026", "2026-12-01", role="item_deadline")),
            "item is required for role 'item_deadline'",
        ),
        (
            _append(DATES, _field("December 1, 2026", "2026-12-01", role="printed_date", item=0)),
            "item is required for role 'item_deadline' and only for it",
        ),
        (_set("recipient.ssn.value", "899-34-5678"), "area 900-999 and group 01-49"),
        (_set("recipient.ssn.value", "912-50-5678"), "area 900-999 and group 01-49"),
        (_set("recipient.ssn.value", "912-34-0000"), "area 900-999 and group 01-49"),
        (_set("recipient.ssn.text", "XXX-XX-9999"), "full value or XXX-XX"),
        (_set("recipient.name.role", "office_name"), "recipient_name"),
        (_set("recipient.address_lines.0.role", "office_address_line"), "address_line"),
        (
            _append("fields.texts", _field("Ada Example", "Ada Example", role="recipient_name")),
            "belong in Recipient",
        ),
        (_set("fields.requested_documents", []), "at least 1 item"),
        (_set("fields.requested_documents.0.kind", "Proof of income"), "should match pattern"),
        (_set("fields.texts.0.value", "Other office"), "must equal its normalized text"),
        (_set("recipient.ssn.boxes", [_box(page=1)]), "on page 1"),
        (_set("png_paths", ["a.png", "b.png"]), "2 PNGs for 1 pages"),
        (_set("template_id", "other_type/layout_a"), "must start with the notice type"),
        (_set("language", "english"), "ISO 639-1"),
        (_set("notice_id", "notice-1"), "should match pattern"),
    ],
)
def test_rejects_bad_records(mutate: Callable[[dict[str, Any]], None], message: str) -> None:
    record = copy.deepcopy(valid_notice())
    mutate(record)
    with pytest.raises(ValidationError, match=message):
        Notice.model_validate(record)


def test_page_count_must_match_page_labels() -> None:
    record = valid_notice()
    record["fields"]["ids"][1] = _field("Page 1 of 2", "1/2", role="page_number")
    with pytest.raises(ValidationError, match="disagrees with page_count"):
        Notice.model_validate(record)


def test_repeatable_roles_and_multiple_occurrences() -> None:
    record = valid_notice()
    record["page_count"] = 2
    record["png_paths"] = ["p0.png", "p1.png"]
    record["fields"]["ids"][1] = _field("Page 1 of 2", "1/2", role="page_number")
    record["fields"]["ids"].append(
        {"text": "Page 2 of 2", "value": "2/2", "role": "page_number", "boxes": [_box(page=1)]}
    )
    deadline = record["fields"]["dates"][1]
    deadline["boxes"] = [_box(0, 0), _box(0, 1, x0=200), _box(1, 2)]
    notice = Notice.model_validate(record)
    assert {b.occurrence for b in notice.fields.response_deadline.boxes} == {0, 1, 2}


def test_bbox_is_frozen() -> None:
    box = BBox(page=0, occurrence=0, x0=1, y0=1, x1=2, y1=2)
    with pytest.raises(ValidationError, match="frozen"):
        box.x0 = 0  # type: ignore[misc]


def _with_items(*items: tuple[str, str, int]) -> dict[str, Any]:
    record = valid_notice()
    record["fields"]["requested_documents"].append(
        _field("A utility bill", "A utility bill", kind="proof_of_address")
    )
    record["fields"]["dates"].extend(
        _field(text, value, role="item_deadline", item=item) for text, value, item in items
    )
    return record


def test_item_deadlines_earliest_is_the_response_deadline() -> None:
    record = _with_items(
        ("November 30, 2026", "2026-11-30", 0), ("December 9, 2026", "2026-12-09", 1)
    )
    notice = Notice.model_validate(record)
    items = [d for d in notice.fields.dates if d.role == "item_deadline"]
    assert [(d.item, d.value.isoformat()) for d in items] == [(0, "2026-11-30"), (1, "2026-12-09")]


@pytest.mark.parametrize(
    ("items", "message"),
    [
        (
            (("December 2, 2026", "2026-12-02", 0), ("December 9, 2026", "2026-12-09", 1)),
            "earliest item deadline",
        ),
        (
            (("November 30, 2026", "2026-11-30", 0), ("November 30, 2026", "2026-11-30", 1)),
            "all be different dates",
        ),
        (
            (("November 30, 2026", "2026-11-30", 0), ("December 9, 2026", "2026-12-09", 0)),
            "repeat a document index",
        ),
        (
            (("November 30, 2026", "2026-11-30", 0), ("December 9, 2026", "2026-12-09", 5)),
            "do not match the documents",
        ),
        (
            (("November 30, 2026", "2026-11-30", 0), ("December 31, 2026", "2026-12-31", 1)),
            "collides with an item deadline",
        ),
    ],
)
def test_item_deadline_rules(items: tuple[tuple[str, str, int], ...], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Notice.model_validate(_with_items(*items))


def test_language_line_phone_role() -> None:
    record = valid_notice()
    record["fields"]["phones"].append(
        _field("(617) 555-0199", "+16175550199", role="language_line_phone")
    )
    notice = Notice.model_validate(record)
    assert {p.role for p in notice.fields.phones} == {"office_phone", "language_line_phone"}
