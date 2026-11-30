"""Logging with PII redaction.

Letters carry Social Security numbers, phone numbers, card numbers and case IDs. Log lines
are redacted after formatting, so the message, its arguments and any traceback are all
covered. Dates and money amounts are deliberately kept: they are what a deadline or a bill
is about, and they do not identify a person on their own.

Rules, applied in this order (earlier rules win where patterns overlap):

=========  =====================================================================
``EMAIL``  ``name@domain.tld``
``CARD``   13-19 digits, contiguous or in 4-4-4-4(-3) / 4-6-5 groups, Luhn-valid
``ID``     the same shapes when *not* Luhn-valid, and any run of 10+ digits
``PHONE``  NANP numbers with separators or parentheses, optional ``+1``;
           ``+``-prefixed international numbers
``SSN``    nine digits as ``ddd-dd-dddd``, ``ddd dd dddd`` or ``ddddddddd``,
           matched even when glued to neighbouring digits
=========  =====================================================================

Known gaps (by design, to keep dates and amounts intact): 7-digit local phone numbers and
ID numbers shorter than 9 digits are not redacted.
"""

from __future__ import annotations

import logging
import re
import sys
from typing import TYPE_CHECKING, Final, TextIO

if TYPE_CHECKING:
    from noticewise.config import LoggingSettings

TAG_EMAIL: Final = "[EMAIL]"
TAG_CARD: Final = "[CARD]"
TAG_ID: Final = "[ID]"
TAG_PHONE: Final = "[PHONE]"
TAG_SSN: Final = "[SSN]"

LOGGER_NAME: Final = "noticewise"
LOG_FORMAT: Final = "%(asctime)s %(levelname)s %(name)s: %(message)s"

# ASCII-only character classes throughout: ``\d`` would also match non-ASCII digits.
_EMAIL_RE: Final = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")

_CARD_RE: Final = re.compile(
    r"(?<![0-9])(?:"
    r"[0-9]{13,19}"
    r"|[0-9]{4}(?P<s1>[ -])[0-9]{4}(?P=s1)[0-9]{4}(?P=s1)[0-9]{1,4}(?:(?P=s1)[0-9]{1,3})?"
    r"|[0-9]{4}(?P<s2>[ -])[0-9]{6}(?P=s2)[0-9]{5}"
    r")(?![0-9])"
)

_PHONE_RE: Final = re.compile(
    r"(?<![0-9])(?:"
    # North American: (617) 555-1234, 617-555-1234, 617.555.1234, +1 617 555 1234
    r"(?:\+?1[ .-]?)?(?:\([0-9]{3}\)[ .-]?|[0-9]{3}[ .-])[0-9]{3}[ .-][0-9]{4}"
    # International with an explicit +country code: +44 20 7946 0958
    r"|\+[0-9]{1,3}(?:[ .-]?[0-9]){6,12}"
    r")(?![0-9])"
)

_LONG_ID_RE: Final = re.compile(r"(?<![0-9])[0-9]{10,}(?![0-9])")

# Unanchored on purpose: "0123-45-6789" still loses its SSN. Runs of 10+ digits are already
# gone by the time this runs, so this only ever sees runs of at most 9 digits.
_SSN_RE: Final = re.compile(r"[0-9]{3}[- ]?[0-9]{2}[- ]?[0-9]{4}")

_LUHN_DOUBLE_THRESHOLD: Final = 9


def luhn_valid(digits: str) -> bool:
    """Return True if ``digits`` (ASCII digits only) passes the Luhn checksum."""
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > _LUHN_DOUBLE_THRESHOLD:
                value -= _LUHN_DOUBLE_THRESHOLD
        total += value
    return total % 10 == 0


def _card_or_id(match: re.Match[str]) -> str:
    digits = re.sub(r"[ -]", "", match.group(0))
    return TAG_CARD if luhn_valid(digits) else TAG_ID


def redact(text: str) -> str:
    """Replace emails, card numbers, phone numbers, long IDs and SSNs with tags."""
    text = _EMAIL_RE.sub(TAG_EMAIL, text)
    text = _CARD_RE.sub(_card_or_id, text)
    text = _PHONE_RE.sub(TAG_PHONE, text)
    text = _LONG_ID_RE.sub(TAG_ID, text)
    return _SSN_RE.sub(TAG_SSN, text)


class PIIRedactingFormatter(logging.Formatter):
    """A ``logging.Formatter`` that redacts the fully formatted record, traceback included."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def configure_logging(settings: LoggingSettings, stream: TextIO | None = None) -> logging.Logger:
    """Configure the ``noticewise`` logger from config. Safe to call more than once."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(settings.level)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    formatter = (
        PIIRedactingFormatter(LOG_FORMAT) if settings.redact_pii else logging.Formatter(LOG_FORMAT)
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    return logger
