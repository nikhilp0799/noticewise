"""Seeded fake values: ranges that guarantee nothing real is generated, date rules,
residential addresses, phones that share an office area code, consistent amounts."""

from __future__ import annotations

import hashlib
import random
import re
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from noticewise.data.config import RESIDENTIAL_SUFFIXES, DataConfig, IntRange
from noticewise.data.consistency import (
    ConsistencyError,
    cost_factor,
    household_rules,
    income_limit,
    premium_for,
)
from noticewise.data.fakes import (
    derive_seed,
    draw_dates,
    draw_household,
    draw_name,
    draw_phones,
    draw_values,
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
def test_office_and_tty_share_an_area_code(data_cfg: DataConfig, seed: int) -> None:
    codes = data_cfg.jurisdiction.area_codes
    office, tty, language = draw_phones(random.Random(seed), codes)  # noqa: S311
    for number in (office, tty, language):
        assert FICTIONAL_PHONE_RE.match(number)
        assert int(number[2:5]) in codes
    assert office[:5] == tty[:5]
    assert len({office, tty, language}) == 3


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
@given(seed=seeds, item_count=st.sampled_from([0, 2, 3, 4]))
def test_date_rules(data_cfg: DataConfig, seed: int, item_count: int) -> None:
    spec = data_cfg.notice_types[CRR]
    window = data_cfg.dates
    dates, items = draw_dates(
        random.Random(seed),  # noqa: S311
        spec,
        window.notice_date_min,
        window.notice_date_max,
        item_count,
    )
    notice, deadline = dates["notice_date"], dates["response_deadline"]
    assert window.notice_date_min <= notice <= window.notice_date_max
    assert notice.weekday() < 5
    offset = (deadline - notice).days
    assert spec.response_deadline_days.min <= offset <= spec.response_deadline_days.max + 2
    assert deadline.weekday() < 5
    assert dates["hearing_request_deadline"] == notice + timedelta(days=spec.hearing_request_days)
    assert dates["coverage_end_date"] > max([deadline, *items])
    assert (dates["coverage_end_date"] + timedelta(days=1)).day == 1  # last day of a month
    assert 0 <= (notice - dates["printed_date"]).days <= 3
    age_years = (notice - dates["date_of_birth"]).days / 365
    assert spec.recipient_age_years.min <= age_years <= spec.recipient_age_years.max + 1
    others = [d for role, d in dates.items() if role != "response_deadline"]
    assert deadline not in others
    if item_count:
        assert len(items) == item_count
        assert len(set(items)) == item_count  # every item has a different due date
        assert min(items) == deadline  # the response deadline is the earliest item
        assert all(d.weekday() < 5 for d in items)
        assert not set(items) & set(others)
    else:
        assert items == ()


@settings(max_examples=300)
@given(
    seed=seeds,
    notice_date=st.dates(date(2026, 1, 1), date(2027, 12, 31)),
    zip_code=st.integers(100, 499),
)
def test_household_amounts_are_consistent(
    data_cfg: DataConfig, seed: int, notice_date: date, zip_code: int
) -> None:
    spec = data_cfg.notice_types[CRR].household
    size, amounts, rules = draw_household(
        random.Random(seed),  # noqa: S311
        spec,
        notice_date,
        f"{zip_code:05d}",
    )
    assert rules == household_rules(spec, notice_date, zip_code)
    assert rules.program_year == notice_date.year
    assert rules.rating_area == zip_code // spec.rating_areas.zips_per_area
    by_role = {a.role: a.value for a in amounts}
    limit = by_role["monthly_income_limit"]
    income = by_role["monthly_income_on_file"]
    assert spec.size.min <= size <= spec.size.max
    assert limit == income_limit(spec, rules, size)
    assert income < limit
    fraction = income / limit
    assert (
        spec.income_fraction_of_limit.min - Decimal("0.001")
        <= fraction
        <= spec.income_fraction_of_limit.max
    )
    assert by_role["monthly_premium"] == premium_for(spec, rules, income, limit)
    for amount in amounts:
        assert amount.value == amount.value.quantize(Decimal("0.01"))
        assert amount.label == spec.labels[amount.role]


def test_premium_is_a_rising_share_of_income(data_cfg: DataConfig) -> None:
    spec = data_cfg.notice_types[CRR].household
    rules = household_rules(spec, date(2026, 6, 1), 250)
    limit = Decimal("2000.00")
    assert premium_for(spec, rules, Decimal("100.00"), limit) == Decimal("0.00")
    incomes = [limit * Decimal(r) / 100 for r in range(1, 100)]
    premiums = [premium_for(spec, rules, i, limit) for i in incomes]
    assert premiums == sorted(premiums)
    top = spec.program_years[2026].premium_tiers[-1].percent_of_income
    assert premiums[-1] == (incomes[-1] * top / 100).quantize(Decimal("0.01"))
    with pytest.raises(ConsistencyError, match="not below the limit"):
        premium_for(spec, rules, limit, limit)


def test_limits_vary_by_rating_area_and_program_year(data_cfg: DataConfig) -> None:
    """Version 1 had one limit per household size; now each area and year has its own."""
    spec = data_cfg.notice_types[CRR].household
    areas = range(100 // spec.rating_areas.zips_per_area, 500 // spec.rating_areas.zips_per_area)
    factors = [cost_factor(spec, a) for a in areas]
    assert all(
        spec.rating_areas.cost_factor.min <= f <= spec.rating_areas.cost_factor.max for f in factors
    )
    assert len(set(factors)) > len(factors) * 0.9
    limits = {
        income_limit(spec, household_rules(spec, date(year, 3, 1), zip_code), 3)
        for year in spec.program_years
        for zip_code in range(100, 500)
    }
    assert len(limits) > len(spec.program_years) * len(areas) * 0.9
    with pytest.raises(ConsistencyError, match="no household program year"):
        household_rules(spec, date(2030, 1, 1), 250)


@settings(max_examples=60)
@given(seed=seeds, staggered=st.booleans())
def test_draw_values_is_deterministic_and_fake(
    data_cfg: DataConfig, seed: int, staggered: bool
) -> None:
    spec = data_cfg.notice_types[CRR]
    jur = data_cfg.jurisdiction
    first = draw_values(seed, data_cfg, CRR, staggered=staggered)
    assert first == draw_values(seed, data_cfg, CRR, staggered=staggered)
    assert SSN_RE.match(first.ssn)
    assert first.case_number.startswith(spec.case_number.prefix)
    street = first.address_lines[0].split()
    assert street[0].isdigit()
    assert not street[0].startswith("0")
    assert street[-1] in RESIDENTIAL_SUFFIXES
    assert " ".join(street[1:-1]) in jur.street_names
    assert first.office_address[0].split()[-1] in RESIDENTIAL_SUFFIXES
    assert len(first.address_lines) in (2, 3)
    if len(first.address_lines) == 3:
        assert re.match(r"^(Apt|Unit) \d+[A-D]?$", first.address_lines[1])
    zip_code = int(re.findall(r"\d{5}$", first.address_lines[-1])[0])
    assert 100 <= zip_code <= 499
    assert first.address_lines[-1].split(",")[0] in jur.towns
    count = spec.requested_documents.count
    assert max(count.min, 2 if staggered else 1) <= len(first.requested_documents) <= count.max
    assert len(first.item_deadlines) == (len(first.requested_documents) if staggered else 0)
    assert first.deadline_type in ("received_by", "postmarked_by")


def test_name_sources_and_deadline_types_are_all_used(data_cfg: DataConfig) -> None:
    values = [draw_values(derive_seed(5, i), data_cfg, CRR) for i in range(400)]
    locales = Counter(v.name_locale for v in values)
    assert set(locales) == {s.locale for s in data_cfg.recipient_names}
    accented = [v.recipient_name for v in values if any(ord(c) > 127 for c in v.recipient_name)]
    assert len(accented) > 40
    vietnamese = [v.recipient_name for v in values if v.name_locale == "vi_VN"]
    assert not any(name.startswith(("John ", "Jane ")) for name in vietnamese)
    types = Counter(v.deadline_type for v in values)
    assert 0.25 < types["postmarked_by"] / len(values) < 0.45
    assert sum(len(v.address_lines) == 3 for v in values) / len(values) > 0.15


def test_es_mx_misspelling_is_corrected(data_cfg: DataConfig) -> None:
    source = next(s for s in data_cfg.recipient_names if s.locale == "es_MX")
    assert source.correct("Ana Rodríquez") == "Ana Rodríguez"
    assert source.correct("Rodríquez Rodríquez") == "Rodríguez Rodríguez"
    assert source.correct("Ana Rodríquezz") == "Ana Rodríquezz"  # whole words only
    assert source.correct("Alta  Gracia Palacios") == "Alta Gracia Palacios"  # Faker's double space
    names = [draw_name(random.Random(i), derive_seed(3, i), (source,))[0] for i in range(3000)]  # noqa: S311
    surnames = Counter(n.split(" ")[-1] for n in names)
    assert surnames["Rodríquez"] == 0
    assert surnames["Rodríguez"] > 0


def test_staggered_needs_two_documents(data_cfg: DataConfig) -> None:
    spec = data_cfg.notice_types[CRR]
    one_doc = spec.model_copy(
        update={
            "requested_documents": spec.requested_documents.model_copy(
                update={"count": IntRange(min=1, max=1)}
            )
        }
    )
    cfg = data_cfg.model_copy(update={"notice_types": {CRR: one_doc}})
    with pytest.raises(ValueError, match="2\\+ documents"):
        draw_values(1, cfg, CRR, staggered=True)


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
