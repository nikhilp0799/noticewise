"""Seeded fake values for one notice.

Every notice gets its own ``random.Random`` and its Faker instances are re-seeded, both from
``derive_seed(run_seed, index)``. That makes notice *i* independent of how many notices are
generated, and independent of process state: the seed comes from SHA-256, never from
Python's ``hash()``, which is randomized per process.

All values are fake by construction:

- SSN-like numbers use area 900-999 (never issued) and group 01-49 (never an ITIN group);
- phone numbers use 555-0100…555-0199, reserved for fiction, with the invented state's
  area codes (an office's main and TTY numbers share one);
- addresses use curated street names with residential suffixes, invented towns in an
  invented state, and unassigned ZIP codes;
- dates of birth are derived from the notice date, never from "today";
- household size, income limit, income and premium are drawn together, so they agree.
"""

from __future__ import annotations

import calendar
import hashlib
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from typing import Final

from faker import Faker

from noticewise.data.config import (
    DataConfig,
    HouseholdSpec,
    IdFormat,
    IntRange,
    Jurisdiction,
    NameSource,
    NoticeTypeConfig,
)
from noticewise.data.consistency import (
    household_rules,
    income_from_fraction,
    income_limit,
    premium_for,
)
from noticewise.data.schema import AmountRole, DateRole, DeadlineType, HouseholdRules

SEED_BYTES: Final = 8
SATURDAY: Final = 5
DAYS_PER_YEAR: Final = 365
SSN_AREA_MIN, SSN_AREA_MAX = 900, 999
SSN_GROUP_MIN, SSN_GROUP_MAX = 1, 49
SSN_SERIAL_MIN, SSN_SERIAL_MAX = 1, 9999
FICTIONAL_LINE_MIN, FICTIONAL_LINE_MAX = 100, 199
UNIT_NUMBER_MAX: Final = 40
UNIT_LETTERS: Final = "ABCD"
BUILDING_NUMBER_MAX: Final = 9999
OFFICE_STREET_NUMBER_MAX: Final = 999
BASIS_POINTS: Final = 10_000
MIN_STAGGERED_ITEMS: Final = 2


def derive_seed(run_seed: int, index: int) -> int:
    """Per-notice seed: first 8 bytes of SHA-256(``"<run_seed>:<index>"``)."""
    digest = hashlib.sha256(f"{run_seed}:{index}".encode("ascii")).digest()
    return int.from_bytes(digest[:SEED_BYTES], "big")


@dataclass(frozen=True)
class AmountValue:
    role: AmountRole
    label: str
    value: Decimal


@dataclass(frozen=True)
class DocumentValue:
    kind: str
    text: str


@dataclass(frozen=True)
class NoticeValues:
    """Everything a notice prints, before any layout decides how to print it."""

    recipient_name: str
    name_locale: str
    address_lines: tuple[str, ...]
    ssn: str
    dates: dict[DateRole, date]
    # One due date per requested document (same order) for staggered layouts, else empty.
    item_deadlines: tuple[date, ...]
    deadline_type: DeadlineType
    case_number: str
    reference_id: str
    form_number: str
    program_name: str
    agency_name: str
    office_name: str
    office_address: tuple[str, ...]
    office_phone: str  # E.164
    tty_phone: str  # E.164
    language_line_phone: str  # E.164
    requested_documents: tuple[DocumentValue, ...]
    household_size: int
    amounts: tuple[AmountValue, ...]
    household_rules: HouseholdRules


@cache
def _faker(locale: str) -> Faker:
    """One Faker per locale, reused across notices. Callers must re-seed before use."""
    return Faker(locale)


def fake_ssn(rng: random.Random) -> str:
    area = rng.randint(SSN_AREA_MIN, SSN_AREA_MAX)
    group = rng.randint(SSN_GROUP_MIN, SSN_GROUP_MAX)
    serial = rng.randint(SSN_SERIAL_MIN, SSN_SERIAL_MAX)
    return f"{area:03d}-{group:02d}-{serial:04d}"


def fake_phone(rng: random.Random, area_code: int, exclude: frozenset[str] = frozenset()) -> str:
    """E.164 number ``+1 <area> 555-01xx``, not in ``exclude``."""
    while True:
        line = rng.randint(FICTIONAL_LINE_MIN, FICTIONAL_LINE_MAX)
        number = f"+1{area_code}5550{line}"
        if number not in exclude:
            return number


def draw_phones(rng: random.Random, area_codes: tuple[int, ...]) -> tuple[str, str, str]:
    """(office, TTY, language line). Office and TTY share an area code; all three differ."""
    office_area = rng.choice(area_codes)
    office = fake_phone(rng, office_area)
    tty = fake_phone(rng, office_area, frozenset({office}))
    language = fake_phone(rng, rng.choice(area_codes), frozenset({office, tty}))
    return office, tty, language


def fake_id(rng: random.Random, fmt: IdFormat) -> str:
    return fmt.prefix + "".join(str(rng.randint(0, 9)) for _ in range(fmt.digits))


def fake_zip(rng: random.Random, jurisdiction: Jurisdiction) -> str:
    return f"{rng.randint(jurisdiction.zip_range.min, jurisdiction.zip_range.max):05d}"


def draw_street(rng: random.Random, jurisdiction: Jurisdiction, number_max: int) -> str:
    """``<number> <name> <suffix>`` with a residential suffix (St, Ave, Rd, …)."""
    name = rng.choice(jurisdiction.street_names)
    return f"{rng.randint(1, number_max)} {name} {rng.choice(jurisdiction.street_suffixes)}"


def draw_address(
    rng: random.Random, jurisdiction: Jurisdiction, town: str, zip_code: str
) -> tuple[str, ...]:
    lines = [draw_street(rng, jurisdiction, BUILDING_NUMBER_MAX)]
    if rng.random() < jurisdiction.unit_probability:
        unit = rng.choice(jurisdiction.unit_formats)
        lines.append(
            unit.format(n=rng.randint(1, UNIT_NUMBER_MAX), letter=rng.choice(UNIT_LETTERS))
        )
    lines.append(f"{town}, {jurisdiction.state_code} {zip_code}")
    return tuple(lines)


def draw_name(rng: random.Random, seed: int, sources: tuple[NameSource, ...]) -> tuple[str, str]:
    """(name, locale). The source is chosen by weight; Faker is re-seeded from ``seed``."""
    source = rng.choices(sources, weights=[s.weight for s in sources])[0]
    if source.kind == "lists":
        name = f"{rng.choice(source.given)} {rng.choice(source.family)}"
    else:
        fake = _faker(source.locale)
        fake.seed_instance(seed)
        if source.kind == "faker_romanized":
            name = f"{fake.first_romanized_name()} {fake.last_romanized_name()}"
        else:
            name = f"{fake.first_name()} {fake.last_name()}"
    return source.correct(name), source.locale


def next_business_day(day: date) -> date:
    """Move a Saturday or Sunday to the following Monday."""
    while day.weekday() >= SATURDAY:
        day += timedelta(days=1)
    return day


def month_end(day: date, months_after: int) -> date:
    """Last day of the month ``months_after`` months after ``day``'s month."""
    month_index = day.month - 1 + months_after
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return date(year, month, calendar.monthrange(year, month)[1])


def draw_notice_date(rng: random.Random, first: date, last: date) -> date:
    """Uniform weekday in [first, last]."""
    weekdays = [
        first + timedelta(days=offset)
        for offset in range((last - first).days + 1)
        if (first + timedelta(days=offset)).weekday() < SATURDAY
    ]
    if not weekdays:
        raise ValueError(f"no weekday between {first} and {last}")
    return rng.choice(weekdays)


def _bounds(r: IntRange) -> tuple[int, int]:
    return r.min, r.max


def draw_dates(
    rng: random.Random,
    spec: NoticeTypeConfig,
    first: date,
    last: date,
    item_count: int = 0,
) -> tuple[dict[DateRole, date], tuple[date, ...]]:
    """Notice dates, plus one due date per item when ``item_count`` ≥ 2 (staggered).

    Item due dates start at the response deadline and step forward by a configured gap
    (moved off weekends when business days are required); they are then shuffled across
    the items, so the earliest is not always the first row.
    """
    notice = draw_notice_date(rng, first, last)
    deadline = notice + timedelta(days=rng.randint(*_bounds(spec.response_deadline_days)))
    if spec.business_days_only:
        deadline = next_business_day(deadline)
    items: list[date] = []
    if item_count >= MIN_STAGGERED_ITEMS:
        items.append(deadline)
        while len(items) < item_count:
            step = items[-1] + timedelta(days=rng.randint(*_bounds(spec.item_deadline_gap_days)))
            items.append(next_business_day(step) if spec.business_days_only else step)
        rng.shuffle(items)
    latest = max([deadline, *items])
    printed = notice - timedelta(days=rng.randint(*_bounds(spec.printed_date_days_before_notice)))
    age_days = rng.randint(
        spec.recipient_age_years.min * DAYS_PER_YEAR, spec.recipient_age_years.max * DAYS_PER_YEAR
    )
    dates: dict[DateRole, date] = {
        "notice_date": notice,
        "printed_date": printed,
        "response_deadline": deadline,
        "hearing_request_deadline": notice + timedelta(days=spec.hearing_request_days),
        "coverage_end_date": month_end(
            latest, rng.randint(*_bounds(spec.coverage_end_months_after_deadline))
        ),
        "date_of_birth": notice - timedelta(days=age_days),
    }
    deadlines = {deadline, *items}
    clashes = [r for r, d in dates.items() if r != "response_deadline" and d in deadlines]
    if clashes:  # pragma: no cover - impossible with a validated NoticeTypeConfig
        raise ValueError(f"{clashes} coincide with a deadline")
    return dates, tuple(items)


def draw_documents(
    rng: random.Random, spec: NoticeTypeConfig, minimum: int = 1
) -> tuple[DocumentValue, ...]:
    kinds = sorted(spec.requested_documents.kinds)
    count_range = spec.requested_documents.count
    count = rng.randint(max(count_range.min, minimum), count_range.max)
    chosen = rng.sample(kinds, count)
    return tuple(
        DocumentValue(kind, rng.choice(spec.requested_documents.kinds[kind])) for kind in chosen
    )


def draw_household(
    rng: random.Random, spec: HouseholdSpec, notice_date: date, zip_code: str
) -> tuple[int, tuple[AmountValue, ...], HouseholdRules]:
    """Household size and the three amounts, drawn together so they are consistent. The
    table comes from the notice date's program year and the home ZIP code's rating area."""
    rules = household_rules(spec, notice_date, int(zip_code))
    size = rng.randint(*_bounds(spec.size))
    limit = income_limit(spec, rules, size)
    fraction = (
        Decimal(
            rng.randint(
                int(spec.income_fraction_of_limit.min * BASIS_POINTS),
                int(spec.income_fraction_of_limit.max * BASIS_POINTS),
            )
        )
        / BASIS_POINTS
    )
    income = income_from_fraction(limit, fraction)
    premium = premium_for(spec, rules, income, limit)
    values: dict[AmountRole, Decimal] = {
        "monthly_income_on_file": income,
        "monthly_income_limit": limit,
        "monthly_premium": premium,
    }
    amounts = tuple(AmountValue(role, spec.labels[role], value) for role, value in values.items())
    return size, amounts, rules


def draw_values(
    seed: int, cfg: DataConfig, notice_type: str, *, staggered: bool = False
) -> NoticeValues:
    """Draw every value for one notice from ``seed`` alone."""
    spec = cfg.notice_types[notice_type]
    jurisdiction = cfg.jurisdiction
    if staggered and spec.requested_documents.count.max < MIN_STAGGERED_ITEMS:
        raise ValueError("staggered layouts need notice types that request 2+ documents")
    rng = random.Random(seed)  # noqa: S311 - synthetic data, not security
    name, locale = draw_name(rng, seed, cfg.recipient_names)
    home_town = rng.choice(jurisdiction.towns)
    office_town = rng.choice(jurisdiction.towns)
    office_phone, tty_phone, language_phone = draw_phones(rng, jurisdiction.area_codes)
    documents = draw_documents(rng, spec, MIN_STAGGERED_ITEMS if staggered else 1)
    dates, item_deadlines = draw_dates(
        rng,
        spec,
        cfg.dates.notice_date_min,
        cfg.dates.notice_date_max,
        len(documents) if staggered else 0,
    )
    home_zip = fake_zip(rng, jurisdiction)
    address_lines = draw_address(rng, jurisdiction, home_town, home_zip)
    household_size, amounts, rules = draw_household(
        rng, spec.household, dates["notice_date"], home_zip
    )
    deadline_type: DeadlineType = (
        "postmarked_by" if rng.random() < spec.postmarked_by_probability else "received_by"
    )
    return NoticeValues(
        recipient_name=name,
        name_locale=locale,
        address_lines=address_lines,
        ssn=fake_ssn(rng),
        dates=dates,
        item_deadlines=item_deadlines,
        deadline_type=deadline_type,
        case_number=fake_id(rng, spec.case_number),
        reference_id=fake_id(rng, spec.reference_id),
        form_number=spec.form_number,
        program_name=spec.program_name,
        agency_name=jurisdiction.agency_name,
        office_name=f"{office_town} Benefits Office",
        office_address=(
            draw_street(rng, jurisdiction, OFFICE_STREET_NUMBER_MAX),
            f"{office_town}, {jurisdiction.state_code} {fake_zip(rng, jurisdiction)}",
        ),
        office_phone=office_phone,
        tty_phone=tty_phone,
        language_line_phone=language_phone,
        requested_documents=documents,
        household_size=household_size,
        amounts=amounts,
        household_rules=rules,
    )
