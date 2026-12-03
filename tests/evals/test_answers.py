"""The answer scorer that Step 3 and Step 8 reuse: normalisation, outcomes, aggregates."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from noticewise.data.formats import format_date, format_money, format_phone
from noticewise.evals.answers import (
    InvalidAnswerError,
    Score,
    is_abstention,
    normalize,
    normalize_date,
    normalize_deadline,
    normalize_documents,
    normalize_id,
    normalize_money,
    normalize_phone,
    normalize_ssn,
    score,
    score_question,
    summarize,
    summarize_by,
)

DEADLINE = {"date": "2026-12-15", "deadline_type": "received_by"}


@pytest.mark.parametrize(
    "text",
    [
        "2026-12-15",
        "12/15/2026",
        "12-15-2026",
        "December 15, 2026",
        "Dec. 15, 2026",
        "dec 15 2026",
        "Monday, December 15th, 2026",
        "15 December 2026",
        "by Sept. 15, 2026 at the latest".replace("Sept. 15, 2026", "Dec. 15, 2026"),
        "It is due 12/15/2026 and was printed 12/15/2026",  # the same date twice is one date
    ],
)
def test_dates_normalise_to_iso(text: str) -> None:
    assert normalize_date(text) == "2026-12-15"


def test_date_objects_and_september_spellings() -> None:
    assert normalize_date(date(2026, 9, 7)) == "2026-09-07"
    assert normalize_date("Sept. 7, 2026") == normalize_date("September 7, 2026") == "2026-09-07"


@pytest.mark.parametrize(
    "text",
    [
        "12/15/26",  # two-digit year
        "soon",
        "December 1 or December 15, 2026",  # hedging: two different dates
        "12/1/2026 or 12/15/2026",
        "02/30/2026",  # not a calendar date
        "",
    ],
)
def test_bad_dates_are_invalid(text: str) -> None:
    with pytest.raises(InvalidAnswerError):
        normalize_date(text)


def test_non_text_is_invalid() -> None:
    with pytest.raises(InvalidAnswerError, match="must be text"):
        normalize_date(20261215)


def test_deadline_forms() -> None:
    assert normalize_deadline(DEADLINE) == DEADLINE
    assert normalize_deadline("Must be postmarked by Dec. 15, 2026") == {
        "date": "2026-12-15",
        "deadline_type": "postmarked_by",
    }
    assert normalize_deadline("We must receive it by 12/15/2026")["deadline_type"] == "received_by"
    assert normalize_deadline("12/15/2026")["deadline_type"] is None
    assert normalize_deadline({"date": "12/15/2026", "deadline_type": "postmark"}) == {
        "date": "2026-12-15",
        "deadline_type": "postmarked_by",
    }


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("$1,650.00", "1650.00"),
        ("1650", "1650.00"),
        ("1,650.5", "1650.50"),
        ("USD 1650", "1650.00"),
    ],
)
def test_money(text: str, value: str) -> None:
    assert normalize_money(text) == value


def test_money_numbers_and_rejections() -> None:
    assert normalize_money(Decimal("15")) == normalize_money(15) == "15.00"
    for bad in ("-15.00", "fifteen", "15.005", True):
        with pytest.raises(InvalidAnswerError):
            normalize_money(bad)


def test_phone_id_ssn() -> None:
    assert normalize_phone("(207) 555-0123") == normalize_phone("1-207-555-0123") == "+12075550123"
    assert normalize_phone("+12075550123") == "+12075550123"
    assert normalize_id("wm-rn-12345678") == normalize_id("WMRN12345678") == "WMRN12345678"
    assert normalize_ssn("900 12 3456") == "900-12-3456"
    for kind, bad in (("phone", "555-0123"), ("id", "--"), ("ssn", "XXX-XX-3456")):
        with pytest.raises(InvalidAnswerError):
            normalize(kind, bad)  # type: ignore[arg-type]


def test_documents() -> None:
    expected = ("a utility bill dated in the last 60 days", "pay stubs for the last 30 days")
    assert (
        normalize_documents(
            ["Pay stubs for the last 30 days.", "A utility bill dated in the last 60 days"]
        )
        == expected
    )
    assert (
        normalize_documents(
            "Pay stubs for the last 30 days\nA utility bill dated in the last 60 days"
        )
        == expected
    )
    for bad in ([], "", 5):
        with pytest.raises(InvalidAnswerError):
            normalize_documents(bad)


@given(
    st.dates(min_value=date(2000, 1, 1), max_value=date(2099, 12, 31)),
    st.sampled_from(["long", "numeric", "abbrev"]),
)
def test_every_printed_date_normalises_to_its_value(value: date, style: str) -> None:
    assert normalize_date(format_date(value, style)) == value.isoformat()  # type: ignore[arg-type]


@given(st.decimals(min_value=0, max_value=99999, places=2, allow_nan=False, allow_infinity=False))
def test_every_printed_amount_normalises_to_its_value(value: Decimal) -> None:
    assert normalize_money(format_money(value)) == f"{value:.2f}"


@given(st.integers(200, 999), st.integers(0, 99), st.sampled_from(["paren", "dash"]))
def test_every_printed_phone_normalises_to_its_value(npa: int, line: int, style: str) -> None:
    e164 = f"+1{npa}55501{line:02d}"
    assert normalize_phone(format_phone(e164, style)) == e164  # type: ignore[arg-type]


# ------------------------------------------------------------------------- outcomes


def test_abstention_tokens() -> None:
    assert is_abstention(None)
    assert is_abstention("Insufficient   Evidence")
    assert not is_abstention("I can't tell")
    assert not is_abstention("")


def test_six_outcomes() -> None:
    assert score("date", "2026-12-15", True, "Dec. 15, 2026").outcome == "correct"
    assert score("date", "2026-12-15", True, "Dec. 16, 2026").outcome == "wrong"
    assert score("date", "2026-12-15", True, None).outcome == "missed"
    assert score("date", None, False, "insufficient evidence").outcome == "abstained"
    assert score("date", None, False, "Dec. 15, 2026").outcome == "unsupported"
    assert score("date", "2026-12-15", True, "I can't tell").outcome == "invalid"


def test_abstaining_on_an_answerable_question_is_missed_not_dangerous() -> None:
    """Illegible fields are labelled answerable until there is a legibility label; abstaining
    on them must count as a miss, never as a dangerous error."""
    for kind, truth in (("deadline", DEADLINE), ("date", "2026-12-15"), ("money", "15.00")):
        s = score(kind, truth, True, "insufficient evidence")  # type: ignore[arg-type]
        assert s.outcome == "missed"
        assert not s.dangerous
        assert s.credit == 0


def test_dangerous_errors() -> None:
    wrong_date = score("date", "2026-12-15", True, "12/22/2026")
    assert wrong_date.dangerous
    assert wrong_date.date_error_days == 7
    assert score("deadline", None, False, "12/15/2026").dangerous  # unsupported deadline
    assert not score("money", None, False, "$15.00").dangerous  # unsupported, not a date
    assert not score("money", "15.00", True, "$16.00").dangerous
    assert not score("date", "2026-12-15", True, "never").dangerous  # invalid is counted apart


def test_deadline_type_direction() -> None:
    unsafe = score(
        "deadline", DEADLINE, True, {"date": "2026-12-15", "deadline_type": "postmarked_by"}
    )
    assert unsafe.outcome == "wrong"
    assert unsafe.dangerous
    assert unsafe.parts == {"date": True, "deadline_type": False}
    postmark = {"date": "2026-12-15", "deadline_type": "postmarked_by"}
    safe = score("deadline", postmark, True, "received by December 15, 2026")
    assert safe.outcome == "wrong"
    assert not safe.dangerous
    right = score("deadline", DEADLINE, True, "They must receive it by Dec. 15, 2026")
    assert right.correct
    assert right.date_error_days == 0
    late = score("deadline", DEADLINE, True, "received by 12/20/2026")
    assert late.dangerous
    assert late.date_error_days == 5


def test_document_list_credit() -> None:
    truth = ["Pay stubs for the last 30 days", "A signed lease or rental agreement"]
    assert score("documents", truth, True, list(reversed(truth))).correct
    partial = score("documents", truth, True, ["pay stubs for the last 30 days."])
    assert partial.outcome == "wrong"
    assert partial.credit == pytest.approx(2 / 3, abs=1e-3)
    assert score("documents", truth, True, ["something else"]).credit == 0


def _q(kind: str, answer: Any, answerable: bool, qtype: str = "t") -> dict[str, Any]:
    return {"kind": kind, "answer": answer, "answerable": answerable, "type": qtype}


def test_summaries() -> None:
    rows: list[tuple[dict[str, Any], Score]] = []
    cases = [
        (_q("date", "2026-12-15", True, "a"), "12/15/2026"),  # correct
        (_q("date", "2026-12-15", True, "a"), "12/16/2026"),  # wrong, dangerous
        (_q("date", "2026-12-15", True, "a"), None),  # missed
        (_q("date", None, False, "b"), None),  # abstained
        (_q("money", None, False, "b"), "$5.00"),  # unsupported, not dangerous
        (_q("id", "WM-RN-1", True, "b"), "??"),  # invalid
    ]
    for q, pred in cases:
        rows.append((q, score_question(q, pred)))
    s = summarize(rows)
    assert s["outcomes"] == {
        "correct": 1,
        "wrong": 1,
        "missed": 1,
        "abstained": 1,
        "unsupported": 1,
        "invalid": 1,
    }
    assert s["accuracy"] == pytest.approx(1 / 4, abs=1e-4)
    assert s["coverage"] == pytest.approx(3 / 4, abs=1e-4)
    assert s["abstention_recall"] == pytest.approx(1 / 2, abs=1e-4)
    assert s["abstention_precision"] == pytest.approx(1 / 2, abs=1e-4)
    assert s["dangerous"] == 1
    assert s["dangerous_rate"] == pytest.approx(1 / 4, abs=1e-4)
    assert s["invalid_rate"] == pytest.approx(1 / 6, abs=1e-4)
    by = summarize_by(rows, "type")
    assert set(by) == {"a", "b"}
    assert by["a"]["questions"] == 3
    empty = summarize([])
    assert empty["accuracy"] is None
    assert empty["mean_credit"] is None
