"""Tests for PII redaction in noticewise.log."""

from __future__ import annotations

import io
import logging
import re
import sys
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from noticewise.config import LoggingSettings
from noticewise.log import (
    LOGGER_NAME,
    TAG_CARD,
    TAG_EMAIL,
    TAG_ID,
    TAG_PHONE,
    TAG_SSN,
    PIIRedactingFormatter,
    configure_logging,
    luhn_valid,
    redact,
)

# --------------------------------------------------------------------- examples


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("mail jane.doe+benefits@example.org now", f"mail {TAG_EMAIL} now"),
        ("SSN 123-45-6789.", f"SSN {TAG_SSN}."),
        ("SSN 123 45 6789", f"SSN {TAG_SSN}"),
        ("SSN 123456789", f"SSN {TAG_SSN}"),
        ("ssn:123-45-6789x", f"ssn:{TAG_SSN}x"),
        ("call (617) 555-1234", f"call {TAG_PHONE}"),
        ("call 617-555-1234", f"call {TAG_PHONE}"),
        ("call 617.555.1234", f"call {TAG_PHONE}"),
        ("call +1 617 555 1234", f"call {TAG_PHONE}"),
        ("call +44 20 7946 0958", f"call {TAG_PHONE}"),
        ("card 4111 1111 1111 1111", f"card {TAG_CARD}"),
        ("card 4111-1111-1111-1111", f"card {TAG_CARD}"),
        ("card 4111111111111111", f"card {TAG_CARD}"),
        ("amex 3782 822463 10005", f"amex {TAG_CARD}"),
        ("not luhn 4111 1111 1111 1112", f"not luhn {TAG_ID}"),
        ("case 1234567890", f"case {TAG_ID}"),
        ("case 98765432101234567890123", f"case {TAG_ID}"),
    ],
)
def test_redacts(text: str, expected: str) -> None:
    assert redact(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Respond by 2026-12-15.",
        "Respond by 12/15/2026.",
        "Respond by 15-12-2026.",
        "Respond by December 15, 2026 at 10:30.",
        "Amount due: $1,234.56",
        "Amount due: $45",
        "Premium USD 12,345,678.90 per year",
        "Household of 4, income $2,500.00/month, 3 children",
        "Notice dated 2026-11-29 for $310.00 due 2026-12-15",
        "Page 2 of 3, form 1040",
    ],
)
def test_keeps_dates_amounts_and_plain_text(text: str) -> None:
    assert redact(text) == text


def test_luhn() -> None:
    assert luhn_valid("4111111111111111")
    assert luhn_valid("378282246310005")
    assert not luhn_valid("4111111111111112")


# --------------------------------------------------------------------- properties

_SSN_SEPARATORS = st.sampled_from(["-", " ", ""])
ssns = st.builds(
    lambda area, group, serial, sep: f"{area:03d}{sep}{group:02d}{sep}{serial:04d}",
    st.integers(0, 999),
    st.integers(0, 99),
    st.integers(0, 9999),
    _SSN_SEPARATORS,
)
_NINE_ASCII_DIGITS = re.compile(r"[0-9]{9}")


@given(prefix=st.text(), ssn=ssns, suffix=st.text())
def test_ssn_never_survives_redaction(prefix: str, ssn: str, suffix: str) -> None:
    out = redact(prefix + ssn + suffix)
    assert ssn not in out
    assert ssn.replace("-", "").replace(" ", "") not in out
    # Stronger invariant: no nine consecutive ASCII digits survive at all.
    assert _NINE_ASCII_DIGITS.search(out) is None


@given(
    due=st.dates(min_value=date(1900, 1, 1), max_value=date(2199, 12, 31)),
    cents=st.integers(min_value=0, max_value=99_999_999_99),
    us_format=st.booleans(),
)
def test_dates_and_amounts_survive_redaction(due: date, cents: int, us_format: bool) -> None:
    when = due.strftime("%m/%d/%Y") if us_format else due.isoformat()
    text = f"Respond by {when} and pay ${cents / 100:,.2f}."
    assert redact(text) == text


@given(st.text())
def test_redaction_is_idempotent(text: str) -> None:
    once = redact(text)
    assert redact(once) == once


# --------------------------------------------------------------------- logging integration


def _record(msg: str, *args: object) -> logging.LogRecord:
    return logging.LogRecord("t", logging.INFO, __file__, 1, msg, args, None)


def test_formatter_redacts_message_and_args() -> None:
    formatter = PIIRedactingFormatter("%(message)s")
    out = formatter.format(_record("user %s ssn %s", "a@b.io", "123-45-6789"))
    assert out == f"user {TAG_EMAIL} ssn {TAG_SSN}"


def test_formatter_redacts_tracebacks() -> None:
    formatter = PIIRedactingFormatter("%(message)s")
    try:
        raise ValueError("bad ssn 123-45-6789")
    except ValueError:
        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed", None, sys.exc_info())
    out = formatter.format(record)
    assert "ValueError" in out
    assert "123-45-6789" not in out


@pytest.mark.parametrize("redact_pii", [True, False])
def test_configure_logging_respects_redact_flag(redact_pii: bool) -> None:
    stream = io.StringIO()
    logger = configure_logging(LoggingSettings(level="INFO", redact_pii=redact_pii), stream)
    configure_logging(LoggingSettings(level="INFO", redact_pii=redact_pii), stream)  # idempotent
    assert logger.name == LOGGER_NAME
    assert len(logger.handlers) == 1
    logger.debug("hidden 123-45-6789")
    logger.info("ssn %s", "123-45-6789")
    out = stream.getvalue()
    assert "hidden" not in out
    assert out.count("\n") == 1
    assert ("123-45-6789" in out) is not redact_pii
