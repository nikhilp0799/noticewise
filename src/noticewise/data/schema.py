"""Ground-truth schema for synthetic notices.

Every printed value is a *field* with three parts:

- ``text``: exactly what is printed on the page (whitespace-normalized);
- ``value``: the normalized meaning (ISO date, ``Decimal`` amount, E.164 phone, …);
- ``boxes``: where it is printed, in PDF points with the origin at the page's top-left.

A field printed more than once has one group of boxes per *occurrence*. A long field that
wraps (an address line, a requested document) has one box per printed line, all sharing
the same ``occurrence`` number.

Every field carries a **role** (``response_deadline``, ``hearing_request_deadline``,
``case_number``, ``page_number``, …). All roles are real ground truth. Which of them is the
"answer" and which are "distractors" is decided by an eval question later, never here.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from noticewise.config import LanguageCode
from noticewise.data.formats import (
    SSN_MASK_PREFIX,
    normalize_space,
    parse_date,
    parse_money,
    parse_phone,
)

DateRole = Literal[
    "response_deadline",
    "hearing_request_deadline",
    "coverage_end_date",
    "notice_date",
    "printed_date",
    "date_of_birth",
    "item_deadline",
]
IdRole = Literal["case_number", "reference_id", "form_number", "page_number"]
AmountRole = Literal["monthly_income_on_file", "monthly_income_limit", "monthly_premium"]
PhoneRole = Literal["office_phone", "tty_phone", "language_line_phone"]
QuantityRole = Literal["household_size"]
DeadlineType = Literal["received_by", "postmarked_by"]
TextRole = Literal[
    "office_name", "program_name", "office_address_line", "recipient_name", "address_line"
]

# Roles that may appear more than once in a notice; every other role appears at most once.
REPEATABLE_ROLES: Final = frozenset(
    {"page_number", "address_line", "office_address_line", "item_deadline"}
)
# Roles every notice must contain exactly once.
REQUIRED_DATE_ROLES: Final = ("response_deadline", "notice_date")
REQUIRED_ID_ROLES: Final = ("case_number",)
REQUIRED_PHONE_ROLES: Final = ("office_phone",)
REQUIRED_TEXT_ROLES: Final = ("office_name",)

# Area 900-999 is never issued as an SSN; groups 01-49 are never used for ITINs either.
SSN_RE: Final = re.compile(r"^9\d{2}-(?:0[1-9]|[1-4]\d)-(?!0000)\d{4}$")
# NANP numbers 555-0100 … 555-0199 are reserved for fictional use.
FICTIONAL_PHONE_RE: Final = re.compile(r"^\+1[2-9]\d{2}55501\d{2}$")
PAGE_LABEL_RE: Final = re.compile(r"^Page (\d+) of (\d+)$")
PAGE_VALUE_RE: Final = re.compile(r"^(\d+)/(\d+)$")
HOUSEHOLD_RE: Final = re.compile(r"^(\d+) (person|people)$")
NOTICE_ID_RE: Final = r"^s\d+-\d{6}$"
SLUG_RE: Final = r"^[a-z][a-z0-9_]*$"


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BBox(_Frozen):
    """A box in PDF points, origin top-left. ``page`` and ``occurrence`` are 0-based."""

    page: int = Field(ge=0)
    occurrence: int = Field(ge=0)
    x0: float = Field(ge=0)
    y0: float = Field(ge=0)
    x1: float
    y1: float

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if not (self.x0 < self.x1 and self.y0 < self.y1):
            raise ValueError(
                f"box must have x0 < x1 and y0 < y1, got ({self.x0}, {self.y0}, "
                f"{self.x1}, {self.y1})"
            )
        return self


class _Located(_Frozen):
    text: str = Field(min_length=1)
    boxes: tuple[BBox, ...] = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def _text_normalized(cls, value: str) -> str:
        if value != normalize_space(value):
            raise ValueError("text must be whitespace-normalized (single spaces, no padding)")
        return value

    @field_validator("boxes")
    @classmethod
    def _occurrences_contiguous(cls, value: tuple[BBox, ...]) -> tuple[BBox, ...]:
        seen = sorted({box.occurrence for box in value})
        if seen != list(range(len(seen))):
            raise ValueError(f"box occurrences must be numbered 0..k-1, got {seen}")
        return value


class DateField(_Located):
    role: DateRole
    value: date
    # For role "item_deadline": index of the requested document this date belongs to.
    item: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _text_encodes_value(self) -> Self:
        if parse_date(self.text) != self.value:
            raise ValueError(f"printed date {self.text!r} does not equal {self.value}")
        if (self.role == "item_deadline") != (self.item is not None):
            raise ValueError("item is required for role 'item_deadline' and only for it")
        return self


class IdField(_Located):
    role: IdRole
    value: str = Field(min_length=1)

    @model_validator(mode="after")
    def _text_encodes_value(self) -> Self:
        if self.role == "page_number":
            label = PAGE_LABEL_RE.match(self.text)
            value = PAGE_VALUE_RE.match(self.value)
            if not (label and value and label.groups() == value.groups()):
                raise ValueError(f"page label {self.text!r} does not match value {self.value!r}")
            page, total = (int(g) for g in value.groups())
            if not 1 <= page <= total:
                raise ValueError(f"page number {page} is outside 1..{total}")
        elif self.value != self.text:
            raise ValueError(f"{self.role} value {self.value!r} must equal its text")
        return self


class MoneyField(_Located):
    role: AmountRole
    label: str = Field(min_length=1)
    value: Decimal = Field(ge=0, decimal_places=2)

    @model_validator(mode="after")
    def _text_encodes_value(self) -> Self:
        if parse_money(self.text) != self.value:
            raise ValueError(f"printed amount {self.text!r} does not equal {self.value}")
        return self


class QuantityField(_Located):
    role: QuantityRole
    value: int = Field(ge=1)

    @model_validator(mode="after")
    def _text_encodes_value(self) -> Self:
        match = HOUSEHOLD_RE.match(self.text)
        if not match or int(match[1]) != self.value or (match[2] == "person") != (self.value == 1):
            raise ValueError(f"printed household size {self.text!r} does not equal {self.value}")
        return self


class PhoneField(_Located):
    role: PhoneRole
    value: str

    @model_validator(mode="after")
    def _fictional_and_consistent(self) -> Self:
        if not FICTIONAL_PHONE_RE.match(self.value):
            raise ValueError(f"phone {self.value!r} is not in the fictional 555-01xx range")
        if parse_phone(self.text) != self.value:
            raise ValueError(f"printed phone {self.text!r} does not equal {self.value}")
        return self


class SSNField(_Located):
    role: Literal["ssn"] = "ssn"
    value: str

    @model_validator(mode="after")
    def _never_issued_and_consistent(self) -> Self:
        if not SSN_RE.match(self.value):
            raise ValueError("SSN-like value must have area 900-999 and group 01-49")
        if self.text not in (self.value, SSN_MASK_PREFIX + self.value[-4:]):
            raise ValueError("printed SSN must be the full value or XXX-XX-<last 4>")
        return self


class TextField(_Located):
    role: TextRole
    value: str = Field(min_length=1)

    @model_validator(mode="after")
    def _value_is_text(self) -> Self:
        if self.value != self.text:
            raise ValueError(f"{self.role} value must equal its normalized text")
        return self


class RequestedDocument(_Located):
    kind: str = Field(pattern=SLUG_RE)
    value: str = Field(min_length=1)

    @model_validator(mode="after")
    def _value_is_text(self) -> Self:
        if self.value != self.text:
            raise ValueError("requested document value must equal its normalized text")
        return self


class Recipient(_Frozen):
    name: TextField
    address_lines: tuple[TextField, ...] = Field(min_length=1)
    ssn: SSNField | None = None

    @model_validator(mode="after")
    def _roles(self) -> Self:
        if self.name.role != "recipient_name":
            raise ValueError("recipient name must have role 'recipient_name'")
        if any(line.role != "address_line" for line in self.address_lines):
            raise ValueError("recipient address lines must have role 'address_line'")
        return self


def _check_roles(kind: str, roles: list[str], required: tuple[str, ...]) -> None:
    counts = Counter(roles)
    repeated = sorted(r for r, c in counts.items() if c > 1 and r not in REPEATABLE_ROLES)
    if repeated:
        raise ValueError(f"{kind} roles must be unique, repeated: {', '.join(repeated)}")
    missing = [r for r in required if counts[r] == 0]
    if missing:
        raise ValueError(f"missing required {kind} roles: {', '.join(missing)}")


class NoticeFields(_Frozen):
    # How the response deadline is worded: the agency must *receive* the items by the date,
    # or the envelope must be *postmarked* by it. Not a printed field: it is the meaning of
    # the wording around the deadline.
    deadline_type: DeadlineType
    dates: tuple[DateField, ...]
    ids: tuple[IdField, ...]
    amounts: tuple[MoneyField, ...] = ()
    quantities: tuple[QuantityField, ...] = ()
    phones: tuple[PhoneField, ...]
    texts: tuple[TextField, ...]
    requested_documents: tuple[RequestedDocument, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _roles_and_dates(self) -> Self:
        _check_roles("date", [f.role for f in self.dates], REQUIRED_DATE_ROLES)
        _check_roles("id", [f.role for f in self.ids], REQUIRED_ID_ROLES)
        _check_roles("amount", [f.role for f in self.amounts], ())
        _check_roles("quantity", [f.role for f in self.quantities], ())
        _check_roles("phone", [f.role for f in self.phones], REQUIRED_PHONE_ROLES)
        _check_roles("text", [f.role for f in self.texts], REQUIRED_TEXT_ROLES)
        if any(f.role in ("recipient_name", "address_line") for f in self.texts):
            raise ValueError("recipient fields belong in Recipient, not NoticeFields.texts")
        deadline = self.date("response_deadline")
        notice_date = self.date("notice_date")
        if deadline is None or notice_date is None:  # pragma: no cover - checked above
            raise ValueError("response_deadline and notice_date are required")
        if deadline.value <= notice_date.value:
            raise ValueError("response_deadline must be after notice_date")
        items = [d for d in self.dates if d.role == "item_deadline"]
        for other in self.dates:
            if other.role in ("response_deadline", "item_deadline"):
                continue
            if other.value == deadline.value or other.text == deadline.text:
                raise ValueError(
                    f"{other.role} ({other.text}) must differ from response_deadline "
                    f"({deadline.text}) so the target date is unambiguous"
                )
            if any(other.value == item.value for item in items):
                raise ValueError(f"{other.role} ({other.text}) collides with an item deadline")
        if items:
            self._check_item_deadlines(items, deadline)
        self._check_amounts()
        return self

    def _check_item_deadlines(self, items: list[DateField], deadline: DateField) -> None:
        indexes = [item.item for item in items]
        if len(set(indexes)) != len(indexes):
            raise ValueError(f"item deadlines repeat a document index: {indexes}")
        if any(i is None or i >= len(self.requested_documents) for i in indexes):
            raise ValueError(f"item deadline indexes {indexes} do not match the documents")
        values = [item.value for item in items]
        if len(set(values)) != len(values):
            raise ValueError("item deadlines must all be different dates")
        if min(values) != deadline.value:
            raise ValueError(
                f"response_deadline ({deadline.text}) must be the earliest item deadline"
            )

    def _check_amounts(self) -> None:
        income = self.amount("monthly_income_on_file")
        limit = self.amount("monthly_income_limit")
        if income is not None and limit is not None and income.value >= limit.value:
            raise ValueError(
                f"income on file ({income.text}) must be below the income limit ({limit.text})"
            )

    def amount(self, role: AmountRole) -> MoneyField | None:
        return next((f for f in self.amounts if f.role == role), None)

    def quantity(self, role: QuantityRole) -> QuantityField | None:
        return next((f for f in self.quantities if f.role == role), None)

    def date(self, role: DateRole) -> DateField | None:
        return next((f for f in self.dates if f.role == role), None)

    def id(self, role: IdRole) -> IdField | None:
        return next((f for f in self.ids if f.role == role), None)

    @property
    def response_deadline(self) -> DateField:
        found = self.date("response_deadline")
        if found is None:  # pragma: no cover - the validator guarantees it exists
            raise RuntimeError("validated NoticeFields without a response_deadline")
        return found


AnyField = (
    DateField
    | IdField
    | MoneyField
    | QuantityField
    | PhoneField
    | SSNField
    | TextField
    | RequestedDocument
)


class HouseholdRules(_Frozen):
    """The income-limit and premium table a notice was generated with (rules version 2+).

    Version 1 notices (the printed and photographed printset) used one table for every
    notice and record nothing here.
    """

    version: int = Field(ge=2)
    program_year: int = Field(ge=2000, le=2100)
    rating_area: int = Field(ge=0)


class Notice(_Frozen):
    """One generated notice: its files, and every printed field with its boxes."""

    notice_id: str = Field(pattern=NOTICE_ID_RE)
    index: int = Field(ge=0)
    seed: int = Field(ge=0)
    notice_type: str = Field(pattern=SLUG_RE)
    template_id: str = Field(pattern=r"^[a-z][a-z0-9_]*/[a-z][a-z0-9_]*$")
    template_version: str = Field(pattern=r"^[0-9a-f]{64}$")
    language: LanguageCode
    page_count: int = Field(ge=1)
    pdf_path: str = Field(min_length=1)
    png_paths: tuple[str, ...] = Field(min_length=1)
    recipient: Recipient
    fields: NoticeFields
    household_rules: HouseholdRules | None = None  # None: household rules version 1

    def iter_fields(self) -> Iterator[AnyField]:
        """Every located field in the notice, recipient fields included."""
        yield self.recipient.name
        yield from self.recipient.address_lines
        if self.recipient.ssn is not None:
            yield self.recipient.ssn
        f = self.fields
        yield from f.dates
        yield from f.ids
        yield from f.amounts
        yield from f.quantities
        yield from f.phones
        yield from f.texts
        yield from f.requested_documents

    @model_validator(mode="after")
    def _pages_consistent(self) -> Self:
        if len(self.png_paths) != self.page_count:
            raise ValueError(f"{len(self.png_paths)} PNGs for {self.page_count} pages")
        if not self.template_id.startswith(f"{self.notice_type}/"):
            raise ValueError("template_id must start with the notice type")
        for field in self.iter_fields():
            for box in field.boxes:
                if box.page >= self.page_count:
                    raise ValueError(
                        f"{field.text!r} has a box on page {box.page}, "
                        f"but the notice has {self.page_count} page(s)"
                    )
        for page_id in (i for i in self.fields.ids if i.role == "page_number"):
            total = int(page_id.value.split("/")[1])
            if total != self.page_count:
                raise ValueError(f"{page_id.text!r} disagrees with page_count {self.page_count}")
        return self
