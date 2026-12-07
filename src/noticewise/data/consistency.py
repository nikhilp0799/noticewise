"""Internal consistency of a notice's numbers, checked against the notice-type rules.

The schema can check rules that need nothing but the notice itself (income below the limit,
earliest item deadline = response deadline). Rules that depend on configuration (the income
limit tables, the premium tiers) live here, and are used both to *generate* amounts and to
*check* every generated notice, so the two can never drift apart.

Household rules version 2: the table depends on the program year (the notice date's year)
and the rating area of the home ZIP code, so the same household size gets a different
limit in each area and year. Every input is printed on the notice.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Final

from noticewise.data.config import HouseholdSpec, ProgramYear
from noticewise.data.schema import HouseholdRules, Notice

CENT: Final = Decimal("0.01")
FACTOR_STEP: Final = Decimal("0.001")
HASH_HEX: Final = 16
ZIP_RE: Final = re.compile(r"\b(\d{5})$")


class ConsistencyError(ValueError):
    """A notice's numbers contradict each other or the notice-type rules."""


def rating_area(spec: HouseholdSpec, zip_code: int) -> int:
    return zip_code // spec.rating_areas.zips_per_area


def cost_factor(spec: HouseholdSpec, area: int) -> Decimal:
    """The area's fixed cost factor, to 0.001, from a salted hash of the area number."""
    areas = spec.rating_areas
    digest = hashlib.sha256(f"{areas.salt}:{area}".encode()).hexdigest()[:HASH_HEX]
    u = Decimal(int(digest, 16)) / Decimal(16**HASH_HEX)
    span = areas.cost_factor.max - areas.cost_factor.min
    return (areas.cost_factor.min + u * span).quantize(FACTOR_STEP, rounding=ROUND_HALF_UP)


def household_rules(spec: HouseholdSpec, notice_date: date, zip_code: int) -> HouseholdRules:
    if notice_date.year not in spec.program_years:
        raise ConsistencyError(f"no household program year for {notice_date.year}")
    return HouseholdRules(
        version=spec.rules_version,
        program_year=notice_date.year,
        rating_area=rating_area(spec, zip_code),
    )


def _year(spec: HouseholdSpec, rules: HouseholdRules) -> ProgramYear:
    return spec.program_years[rules.program_year]


def income_limit(spec: HouseholdSpec, rules: HouseholdRules, household_size: int) -> Decimal:
    """Monthly income limit for a household of ``household_size`` people under ``rules``."""
    year = _year(spec, rules)
    base = year.income_limit_base + year.income_limit_per_additional_person * (household_size - 1)
    return (base * cost_factor(spec, rules.rating_area)).quantize(CENT, rounding=ROUND_HALF_UP)


def income_from_fraction(limit: Decimal, fraction: Decimal) -> Decimal:
    """``fraction`` of ``limit``, rounded down to the cent and always below the limit."""
    income = (limit * fraction).quantize(CENT, rounding=ROUND_DOWN)
    return min(income, limit - CENT)


def premium_for(
    spec: HouseholdSpec, rules: HouseholdRules, income: Decimal, limit: Decimal
) -> Decimal:
    """The first tier whose income ratio is above ``income / limit``: its % of income."""
    ratio = income / limit
    for tier in _year(spec, rules).premium_tiers:
        if ratio < tier.below_income_ratio:
            return (income * tier.percent_of_income / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    raise ConsistencyError(f"income {income} is not below the limit {limit}")


def _printed_zip(notice: Notice) -> int | None:
    lines = notice.recipient.address_lines
    match = ZIP_RE.search(lines[-1].text) if lines else None
    return int(match.group(1)) if match else None


def _check_rules(notice: Notice, spec: HouseholdSpec) -> HouseholdRules:
    """The recorded rules, checked against the printed notice date and home ZIP code."""
    where = notice.notice_id
    rules = notice.household_rules
    if rules is None or rules.version != spec.rules_version:
        found = 1 if rules is None else rules.version
        raise ConsistencyError(
            f"{where}: household rules version {found}, expected {spec.rules_version}"
        )
    if rules.program_year not in spec.program_years:
        raise ConsistencyError(f"{where}: no household program year {rules.program_year}")
    notice_date = notice.fields.date("notice_date")
    if notice_date is not None and notice_date.value.year != rules.program_year:
        raise ConsistencyError(
            f"{where}: program year {rules.program_year} but the notice is dated "
            f"{notice_date.value.isoformat()}"
        )
    zip_code = _printed_zip(notice)
    if zip_code is not None and rating_area(spec, zip_code) != rules.rating_area:
        raise ConsistencyError(
            f"{where}: rating area {rules.rating_area} but the home ZIP code {zip_code:05d} "
            f"is in area {rating_area(spec, zip_code)}"
        )
    return rules


def check_notice(notice: Notice, spec: HouseholdSpec) -> None:
    """Raise :class:`ConsistencyError` if the printed amounts break the household rules.

    The recorded table must match the printed notice date and home ZIP code, and every
    amount that is printed is checked against the others that are printed: the limit
    against the household size, the income against the limit, the premium against the
    tier the income falls in.
    """
    rules = _check_rules(notice, spec)
    fields = notice.fields
    size = fields.quantity("household_size")
    income = fields.amount("monthly_income_on_file")
    limit = fields.amount("monthly_income_limit")
    premium = fields.amount("monthly_premium")
    where = notice.notice_id
    if size is not None and limit is not None:
        expected = income_limit(spec, rules, size.value)
        if limit.value != expected:
            raise ConsistencyError(
                f"{where}: limit {limit.text} does not match a household of {size.value} "
                f"(expected ${expected:,.2f})"
            )
    if income is not None and limit is not None:
        if income.value >= limit.value:
            raise ConsistencyError(f"{where}: income {income.text} is not below {limit.text}")
        if premium is not None:
            expected_premium = premium_for(spec, rules, income.value, limit.value)
            if premium.value != expected_premium:
                raise ConsistencyError(
                    f"{where}: premium {premium.text} does not match income {income.text} "
                    f"against limit {limit.text} (expected ${expected_premium:,.2f})"
                )
