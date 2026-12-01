"""Printing and parsing of dates, money, phones and SSNs."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from noticewise.data.formats import (
    format_date,
    format_money,
    format_page_label,
    format_phone,
    format_ssn,
    normalize_space,
    parse_date,
    parse_money,
    parse_phone,
)


@pytest.mark.parametrize(
    ("style", "expected"),
    [
        ("long", "December 5, 2026"),
        ("numeric", "12/05/2026"),
        ("abbrev", "Dec. 5, 2026"),
    ],
)
def test_format_date_styles(style: str, expected: str) -> None:
    assert format_date(date(2026, 12, 5), style) == expected  # type: ignore[arg-type]


def test_abbrev_keeps_short_months_whole() -> None:
    assert format_date(date(2026, 6, 1), "abbrev") == "June 1, 2026"
    assert format_date(date(2026, 9, 1), "abbrev") == "Sept. 1, 2026"


@given(day=st.dates(), style=st.sampled_from(["long", "numeric", "abbrev"]))
def test_dates_round_trip(day: date, style: str) -> None:
    assert parse_date(format_date(day, style)) == day  # type: ignore[arg-type]


@pytest.mark.parametrize("text", ["2026-12-05", "Decembr 5, 2026", "13/45/2026", ""])
def test_parse_date_rejects(text: str) -> None:
    with pytest.raises(ValueError, match="unrecognised date"):
        parse_date(text)


@given(cents=st.integers(min_value=0, max_value=10**10))
def test_money_round_trip(cents: int) -> None:
    value = (Decimal(cents) / 100).quantize(Decimal("0.01"))
    assert parse_money(format_money(value)) == value


def test_money_format() -> None:
    assert format_money(Decimal("2310.4")) == "$2,310.40"
    with pytest.raises(ValueError, match="unrecognised money"):
        parse_money("2,310.40")


@given(
    area=st.integers(200, 999), line=st.integers(100, 199), style=st.sampled_from(["paren", "dash"])
)
def test_phone_round_trip(area: int, line: int, style: str) -> None:
    e164 = f"+1{area}5550{line}"
    assert parse_phone(format_phone(e164, style)) == e164  # type: ignore[arg-type]


def test_phone_formats_and_rejects() -> None:
    assert format_phone("+16175550142", "paren") == "(617) 555-0142"
    assert format_phone("+16175550142", "dash") == "617-555-0142"
    with pytest.raises(ValueError, match="unrecognised phone"):
        parse_phone("617 555 0142")


def test_ssn_display() -> None:
    assert format_ssn("912-34-5678", "full") == "912-34-5678"
    assert format_ssn("912-34-5678", "masked") == "XXX-XX-5678"
    with pytest.raises(ValueError, match="not printed"):
        format_ssn("912-34-5678", "none")


def test_page_label_and_whitespace() -> None:
    assert format_page_label(1, 2) == "Page 1 of 2"
    assert normalize_space("  a \n b\t c ") == "a b c"
