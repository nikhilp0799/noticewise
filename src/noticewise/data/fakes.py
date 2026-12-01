"""Seeded fake values for one notice.

Every notice gets its own ``random.Random`` and ``Faker`` instance, seeded from
``derive_seed(run_seed, index)``. That makes notice *i* independent of how many notices are
generated, and independent of process state: the seed comes from SHA-256, never from
Python's ``hash()``, which is randomized per process.

All values are fake by construction:

- SSN-like numbers use area 900-999 (never issued) and group 01-49 (never an ITIN group);
- phone numbers use 555-0100…555-0199, reserved for fiction;
- addresses use invented towns in an invented state, with unassigned ZIP codes;
- dates of birth are derived from the notice date, never from "today".
"""

from __future__ import annotations

import calendar
import hashlib
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from faker import Faker

from noticewise.data.config import (
    AmountSpec,
    IdFormat,
    IntRange,
    Jurisdiction,
    MoneyRange,
    NoticeTypeConfig,
)
from noticewise.data.schema import AmountRole, DateRole

FAKER_LOCALE: Final = "en_US"
SEED_BYTES: Final = 8
SATURDAY: Final = 5
DAYS_PER_YEAR: Final = 365
SSN_AREA_MIN, SSN_AREA_MAX = 900, 999
SSN_GROUP_MIN, SSN_GROUP_MAX = 1, 49
SSN_SERIAL_MIN, SSN_SERIAL_MAX = 1, 9999
FICTIONAL_LINE_MIN, FICTIONAL_LINE_MAX = 100, 199
APARTMENT_PROBABILITY: Final = 0.3
APARTMENT_MAX: Final = 40
OFFICE_STREET_NUMBER_MAX: Final = 999
BUILDING_NUMBER_MAX: Final = 9999
CENTS: Final = 100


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
    address_lines: tuple[str, ...]
    ssn: str
    dates: dict[DateRole, date]
    case_number: str
    reference_id: str
    form_number: str
    program_name: str
    agency_name: str
    office_name: str
    office_address: tuple[str, ...]
    office_phone: str  # E.164
    tty_phone: str  # E.164
    requested_documents: tuple[DocumentValue, ...]
    amounts: tuple[AmountValue, ...]


def fake_ssn(rng: random.Random) -> str:
    area = rng.randint(SSN_AREA_MIN, SSN_AREA_MAX)
    group = rng.randint(SSN_GROUP_MIN, SSN_GROUP_MAX)
    serial = rng.randint(SSN_SERIAL_MIN, SSN_SERIAL_MAX)
    return f"{area:03d}-{group:02d}-{serial:04d}"


def fake_phone(rng: random.Random, area_codes: tuple[int, ...], exclude: str = "") -> str:
    """E.164 number in the fictional 555-01xx range, different from ``exclude``."""
    while True:
        line = rng.randint(FICTIONAL_LINE_MIN, FICTIONAL_LINE_MAX)
        number = f"+1{rng.choice(area_codes)}5550{line}"
        if number != exclude:
            return number


def fake_id(rng: random.Random, fmt: IdFormat) -> str:
    return fmt.prefix + "".join(str(rng.randint(0, 9)) for _ in range(fmt.digits))


def fake_zip(rng: random.Random, jurisdiction: Jurisdiction) -> str:
    return f"{rng.randint(jurisdiction.zip_range.min, jurisdiction.zip_range.max):05d}"


def fake_money(rng: random.Random, spec: MoneyRange) -> Decimal:
    if spec.whole_dollars:
        return Decimal(rng.randint(int(spec.min), int(spec.max))).quantize(Decimal("0.01"))
    cents = rng.randint(int(spec.min * CENTS), int(spec.max * CENTS))
    return (Decimal(cents) / CENTS).quantize(Decimal("0.01"))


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


def draw_dates(
    rng: random.Random, spec: NoticeTypeConfig, first: date, last: date
) -> dict[DateRole, date]:
    notice = draw_notice_date(rng, first, last)
    deadline = notice + timedelta(days=rng.randint(*_bounds(spec.response_deadline_days)))
    if spec.business_days_only:
        deadline = next_business_day(deadline)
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
            deadline, rng.randint(*_bounds(spec.coverage_end_months_after_deadline))
        ),
        "date_of_birth": notice - timedelta(days=age_days),
    }
    clashes = [r for r, d in dates.items() if r != "response_deadline" and d == deadline]
    if clashes:  # pragma: no cover - impossible with a validated NoticeTypeConfig
        raise ValueError(f"{clashes} coincide with the response deadline {deadline}")
    return dates


def _bounds(r: IntRange) -> tuple[int, int]:
    return r.min, r.max


def draw_documents(rng: random.Random, spec: NoticeTypeConfig) -> tuple[DocumentValue, ...]:
    kinds = sorted(spec.requested_documents.kinds)
    count = rng.randint(*_bounds(spec.requested_documents.count))
    chosen = rng.sample(kinds, count)
    return tuple(
        DocumentValue(kind, rng.choice(spec.requested_documents.kinds[kind])) for kind in chosen
    )


def draw_amounts(rng: random.Random, specs: tuple[AmountSpec, ...]) -> tuple[AmountValue, ...]:
    return tuple(AmountValue(s.role, s.label, fake_money(rng, s.range)) for s in specs)


def draw_street(rng: random.Random, fake: Faker) -> str:
    """``<number> <street>``. The number comes from ``rng``: Faker's building numbers can
    have leading zeros ("090"), which no real address has."""
    return f"{rng.randint(1, BUILDING_NUMBER_MAX)} {fake.street_name()}"


def draw_values(
    seed: int,
    spec: NoticeTypeConfig,
    jurisdiction: Jurisdiction,
    first_notice_date: date,
    last_notice_date: date,
) -> NoticeValues:
    """Draw every value for one notice from ``seed`` alone."""
    rng = random.Random(seed)  # noqa: S311 - synthetic data, not security
    fake = Faker(FAKER_LOCALE)
    fake.seed_instance(seed)

    home_town = rng.choice(jurisdiction.towns)
    address = [draw_street(rng, fake)]
    if rng.random() < APARTMENT_PROBABILITY:
        address.append(f"Apt {rng.randint(1, APARTMENT_MAX)}")
    address.append(f"{home_town}, {jurisdiction.state_code} {fake_zip(rng, jurisdiction)}")

    office_town = rng.choice(jurisdiction.towns)
    office_phone = fake_phone(rng, jurisdiction.area_codes)
    return NoticeValues(
        recipient_name=f"{fake.first_name()} {fake.last_name()}",
        address_lines=tuple(address),
        ssn=fake_ssn(rng),
        dates=draw_dates(rng, spec, first_notice_date, last_notice_date),
        case_number=fake_id(rng, spec.case_number),
        reference_id=fake_id(rng, spec.reference_id),
        form_number=spec.form_number,
        program_name=spec.program_name,
        agency_name=jurisdiction.agency_name,
        office_name=f"{office_town} Benefits Office",
        office_address=(
            f"{rng.randint(1, OFFICE_STREET_NUMBER_MAX)} {fake.street_name()}",
            f"{office_town}, {jurisdiction.state_code} {fake_zip(rng, jurisdiction)}",
        ),
        office_phone=office_phone,
        tty_phone=fake_phone(rng, jurisdiction.area_codes, exclude=office_phone),
        requested_documents=draw_documents(rng, spec),
        amounts=draw_amounts(rng, spec.amounts),
    )
