"""Internal consistency of a notice's numbers, checked against the notice-type rules.

The schema can check rules that need nothing but the notice itself (income below the limit,
earliest item deadline = response deadline). Rules that depend on configuration (the income
limit formula, the premium tier table) live here, and are used both to *generate* amounts
and to *check* every generated notice, so the two can never drift apart.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, Decimal
from typing import Final

from noticewise.data.config import HouseholdSpec
from noticewise.data.schema import Notice

CENT: Final = Decimal("0.01")


class ConsistencyError(ValueError):
    """A notice's numbers contradict each other or the notice-type rules."""


def income_limit(spec: HouseholdSpec, household_size: int) -> Decimal:
    """Monthly income limit for a household of ``household_size`` people."""
    extra = spec.income_limit_per_additional_person * (household_size - 1)
    return (spec.income_limit_base + extra).quantize(CENT)


def income_from_fraction(limit: Decimal, fraction: Decimal) -> Decimal:
    """``fraction`` of ``limit``, rounded down to the cent and always below the limit."""
    income = (limit * fraction).quantize(CENT, rounding=ROUND_DOWN)
    return min(income, limit - CENT)


def premium_for(spec: HouseholdSpec, income: Decimal, limit: Decimal) -> Decimal:
    """The premium of the first tier whose income ratio is above ``income / limit``."""
    ratio = income / limit
    for tier in spec.premium_tiers:
        if ratio < tier.below_income_ratio:
            return tier.premium.quantize(CENT)
    raise ConsistencyError(f"income {income} is not below the limit {limit}")


def check_notice(notice: Notice, spec: HouseholdSpec) -> None:
    """Raise :class:`ConsistencyError` if the printed amounts break the household rules.

    Every amount that is printed is checked against the others that are printed: the
    limit against the household size, the income against the limit, the premium against
    the tier the income falls in.
    """
    fields = notice.fields
    size = fields.quantity("household_size")
    income = fields.amount("monthly_income_on_file")
    limit = fields.amount("monthly_income_limit")
    premium = fields.amount("monthly_premium")
    where = notice.notice_id
    if size is not None and limit is not None:
        expected = income_limit(spec, size.value)
        if limit.value != expected:
            raise ConsistencyError(
                f"{where}: limit {limit.text} does not match a household of {size.value} "
                f"(expected ${expected:,.2f})"
            )
    if income is not None and limit is not None:
        if income.value >= limit.value:
            raise ConsistencyError(f"{where}: income {income.text} is not below {limit.text}")
        if premium is not None:
            expected_premium = premium_for(spec, income.value, limit.value)
            if premium.value != expected_premium:
                raise ConsistencyError(
                    f"{where}: premium {premium.text} does not match income {income.text} "
                    f"against limit {limit.text} (expected ${expected_premium:,.2f})"
                )
