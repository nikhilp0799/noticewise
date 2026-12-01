"""Seeded fake values: ranges that guarantee nothing real is generated, and date rules."""

from __future__ import annotations

import hashlib
import random
import re
from datetime import date, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from noticewise.data.config import DataConfig, IntRange
from noticewise.data.fakes import (
    derive_seed,
    draw_dates,
    draw_values,
    fake_phone,
    fake_ssn,
    month_end,
    next_business_day,
)
from noticewise.data.schema import FICTIONAL_PHONE_RE, SSN_RE

CRR = "coverage_renewal_request"
seeds = st.integers(min_value=0, max_value=2**63 - 1)


def test_derive_seed_is_sha256_not_hash() -> None:
    expected = int.from_bytes(hashlib.sha256(b"0:0").digest()[:8], "big")
    assert derive_seed(0, 0) == expected
    assert derive_seed(0, 1) != derive_seed(1, 0)


@given(seed=seeds)
def test_ssn_is_never_issued(seed: int) -> None:
    ssn = fake_ssn(random.Random(seed))  # noqa: S311
    area, group, serial = (int(p) for p in ssn.split("-"))
    assert 900 <= area <= 999
    assert 1 <= group <= 49
    assert serial >= 1
    assert SSN_RE.match(ssn)


@given(seed=seeds)
def test_phone_is_fictional_and_distinct(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311
    first = fake_phone(rng, (617, 802))
    second = fake_phone(rng, (617,), exclude=first)
    for number in (first, second):
        assert FICTIONAL_PHONE_RE.match(number)
        assert 100 <= int(number[-3:]) <= 199
    assert first != second


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 5), date(2026, 12, 7)),  # Saturday -> Monday
        (date(2026, 12, 6), date(2026, 12, 7)),  # Sunday -> Monday
        (date(2026, 12, 7), date(2026, 12, 7)),  # Monday stays
    ],
)
def test_next_business_day(day: date, expected: date) -> None:
    assert next_business_day(day) == expected


def test_month_end_crosses_years() -> None:
    assert month_end(date(2026, 11, 15), 1) == date(2026, 12, 31)
    assert month_end(date(2026, 12, 15), 2) == date(2027, 2, 28)
    assert month_end(date(2027, 12, 1), 2) == date(2028, 2, 29)


@settings(max_examples=300)
@given(seed=seeds)
def test_date_rules(data_cfg: DataConfig, seed: int) -> None:
    spec = data_cfg.notice_types[CRR]
    window = data_cfg.dates
    dates = draw_dates(
        random.Random(seed),  # noqa: S311
        spec,
        window.notice_date_min,
        window.notice_date_max,
    )
    notice, deadline = dates["notice_date"], dates["response_deadline"]
    assert window.notice_date_min <= notice <= window.notice_date_max
    assert notice.weekday() < 5
    offset = (deadline - notice).days
    rng = spec.response_deadline_days
    assert rng.min <= offset <= rng.max + 2
    assert deadline.weekday() < 5
    assert dates["hearing_request_deadline"] == notice + timedelta(days=spec.hearing_request_days)
    assert dates["coverage_end_date"] > deadline
    assert (dates["coverage_end_date"] + timedelta(days=1)).day == 1  # last day of a month
    assert 0 <= (notice - dates["printed_date"]).days <= 3
    age_years = (notice - dates["date_of_birth"]).days / 365
    assert spec.recipient_age_years.min <= age_years <= spec.recipient_age_years.max + 1
    # Every other date is distinct from the response deadline.
    others = [d for role, d in dates.items() if role != "response_deadline"]
    assert deadline not in others


@settings(max_examples=50)
@given(seed=seeds)
def test_draw_values_is_deterministic_and_fake(data_cfg: DataConfig, seed: int) -> None:
    spec = data_cfg.notice_types[CRR]
    args = (
        spec,
        data_cfg.jurisdiction,
        data_cfg.dates.notice_date_min,
        data_cfg.dates.notice_date_max,
    )
    first, again = draw_values(seed, *args), draw_values(seed, *args)
    assert first == again
    assert SSN_RE.match(first.ssn)
    assert FICTIONAL_PHONE_RE.match(first.office_phone)
    assert FICTIONAL_PHONE_RE.match(first.tty_phone)
    assert first.office_phone != first.tty_phone
    assert first.case_number.startswith(spec.case_number.prefix)
    zip_code = int(re.findall(r"\d{5}$", first.address_lines[-1])[0])
    assert 100 <= zip_code <= 499
    assert first.address_lines[-1].split(",")[0] in data_cfg.jurisdiction.towns
    assert not first.address_lines[0].startswith("0")
    count = spec.requested_documents.count
    assert count.min <= len(first.requested_documents) <= count.max
    assert len({d.kind for d in first.requested_documents}) == len(first.requested_documents)


def test_empty_weekday_window_is_an_error(data_cfg: DataConfig) -> None:
    saturday = date(2026, 12, 5)
    with pytest.raises(ValueError, match="no weekday"):
        draw_dates(
            random.Random(0),  # noqa: S311
            data_cfg.notice_types[CRR],
            saturday,
            saturday + timedelta(days=1),
        )


def test_int_range_rejects_inverted() -> None:
    with pytest.raises(ValueError, match="must not exceed"):
        IntRange(min=2, max=1)
