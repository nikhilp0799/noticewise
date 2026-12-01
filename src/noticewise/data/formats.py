"""How values are printed on a notice, and how printed text is read back.

Month names are spelled out here instead of using ``strftime('%B')``, so output never
depends on the machine's locale. Every formatter has a parser, so the schema can check that
a field's printed ``text`` really encodes its normalized ``value``.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Final, Literal

DateFormat = Literal["long", "numeric", "abbrev"]
PhoneFormat = Literal["paren", "dash"]
SsnDisplay = Literal["full", "masked", "none"]

MONTHS: Final = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
# AP-style abbreviations: short months are written out in full.
MONTH_ABBREVS: Final = (
    "Jan.",
    "Feb.",
    "March",
    "April",
    "May",
    "June",
    "July",
    "Aug.",
    "Sept.",
    "Oct.",
    "Nov.",
    "Dec.",
)
SSN_MASK_PREFIX: Final = "XXX-XX-"

_NUMERIC_DATE_RE: Final = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_WORD_DATE_RE: Final = re.compile(r"^(.+?) (\d{1,2}), (\d{4})$")
_MONEY_RE: Final = re.compile(r"^\$(\d{1,3}(?:,\d{3})*)\.(\d{2})$")
_PHONE_PAREN_RE: Final = re.compile(r"^\((\d{3})\) (\d{3})-(\d{4})$")
_PHONE_DASH_RE: Final = re.compile(r"^(\d{3})-(\d{3})-(\d{4})$")


def format_date(value: date, style: DateFormat) -> str:
    """``long``: December 5, 2026 · ``numeric``: 12/05/2026 · ``abbrev``: Dec. 5, 2026."""
    if style == "numeric":
        return f"{value.month:02d}/{value.day:02d}/{value.year:04d}"
    names = MONTHS if style == "long" else MONTH_ABBREVS
    return f"{names[value.month - 1]} {value.day}, {value.year:04d}"


def parse_date(text: str) -> date:
    """Inverse of :func:`format_date` for any style. Raises ValueError if unrecognised."""
    try:
        numeric = _NUMERIC_DATE_RE.match(text)
        if numeric:
            month, day, year = (int(g) for g in numeric.groups())
            return date(year, month, day)
        word = _WORD_DATE_RE.match(text)
        if word:
            name, day_text, year_text = word.groups()
            for names in (MONTHS, MONTH_ABBREVS):
                if name in names:
                    return date(int(year_text), names.index(name) + 1, int(day_text))
    except ValueError as exc:  # e.g. 02/30/2026: right shape, impossible date
        raise ValueError(f"unrecognised date text {text!r}: {exc}") from exc
    raise ValueError(f"unrecognised date text {text!r}")


def format_money(value: Decimal) -> str:
    """$2,310.47 (always two decimals, comma thousands separator)."""
    return f"${value:,.2f}"


def parse_money(text: str) -> Decimal:
    match = _MONEY_RE.match(text)
    if not match:
        raise ValueError(f"unrecognised money text {text!r}")
    return Decimal(f"{match.group(1).replace(',', '')}.{match.group(2)}")


def format_phone(e164: str, style: PhoneFormat) -> str:
    """``+16175550142`` → ``(617) 555-0142`` (paren) or ``617-555-0142`` (dash)."""
    digits = e164.removeprefix("+1")
    area, exchange, line = digits[:3], digits[3:6], digits[6:]
    if style == "paren":
        return f"({area}) {exchange}-{line}"
    return f"{area}-{exchange}-{line}"


def parse_phone(text: str) -> str:
    """Printed US phone number → E.164 (``+1`` + 10 digits)."""
    match = _PHONE_PAREN_RE.match(text) or _PHONE_DASH_RE.match(text)
    if not match:
        raise ValueError(f"unrecognised phone text {text!r}")
    return "+1" + "".join(match.groups())


def format_ssn(value: str, display: SsnDisplay) -> str:
    """Full ``912-34-5678`` or masked ``XXX-XX-5678``. ``none`` is not printable."""
    if display == "full":
        return value
    if display == "masked":
        return SSN_MASK_PREFIX + value[-4:]
    raise ValueError("an SSN with display 'none' is not printed")


def format_page_label(page: int, total: int) -> str:
    """1-based page label: ``Page 1 of 2``."""
    return f"Page {page} of {total}"


def normalize_space(text: str) -> str:
    """Collapse runs of whitespace to one space and strip the ends."""
    return " ".join(text.split())
