"""Turn drawn values into a rendered notice: printed fields → HTML → PDF (+ anchors) → PNGs.

Templates print fields only through ``f(key)``, which wraps the printed text in a span with
id ``nw--<key>--<k>`` (``k`` counts occurrences) and ``white-space: nowrap`` for short
fields (dates, IDs, phones, amounts, SSN). Long fields (address lines, requested documents,
names) may wrap; :mod:`noticewise.data.locate` then returns one box per printed line.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Final, Literal

import jinja2
import weasyprint
from markupsafe import Markup, escape

from noticewise.data.config import TEMPLATE_FILE, LayoutConfig
from noticewise.data.fakes import NoticeValues
from noticewise.data.formats import (
    format_date,
    format_money,
    format_page_label,
    format_phone,
    format_ssn,
)
from noticewise.data.locate import open_pdf

FieldKind = Literal["date", "id", "money", "quantity", "phone", "ssn", "name", "text", "document"]
# Short fields never wrap. Names never wrap either: hyphenated names ("Jean-Baptiste") could
# otherwise break after the hyphen and no longer match their text.
NOWRAP_KINDS: Final = frozenset({"date", "id", "money", "quantity", "phone", "ssn", "name"})
PDF_IDENTIFIER_BYTES: Final = 16
PNG_FORMAT: Final = "png"


@dataclass(frozen=True)
class PrintedField:
    """One field as a specific layout prints it."""

    key: str
    kind: FieldKind
    role: str
    text: str
    value: date | Decimal | int | str
    label: str | None = None  # money fields
    doc_kind: str | None = None  # requested documents
    item: int | None = None  # item deadlines: index of their requested document


@dataclass(frozen=True)
class RenderedNotice:
    pdf: bytes
    page_anchors: list[dict[str, tuple[float, float, float, float]]]
    pngs: list[bytes]
    page_count: int


def build_printed_fields(values: NoticeValues, layout: LayoutConfig) -> dict[str, PrintedField]:
    """Every field a layout *may* print, keyed by template key, with layout-specific text."""
    fields: list[PrintedField] = []
    for date_role, day in values.dates.items():
        fields.append(
            PrintedField(date_role, "date", date_role, format_date(day, layout.date_format), day)
        )
    for i, day in enumerate(values.item_deadlines):
        text = format_date(day, layout.date_format)
        fields.append(
            PrintedField(f"item_deadline.{i}", "date", "item_deadline", text, day, item=i)
        )
    people = "person" if values.household_size == 1 else "people"
    fields.append(
        PrintedField(
            "household_size",
            "quantity",
            "household_size",
            f"{values.household_size} {people}",
            values.household_size,
        )
    )
    for id_role, text in (
        ("case_number", values.case_number),
        ("reference_id", values.reference_id),
        ("form_number", values.form_number),
    ):
        fields.append(PrintedField(id_role, "id", id_role, text, text))
    for page in range(1, layout.pages + 1):
        label = format_page_label(page, layout.pages)
        fields.append(
            PrintedField(
                f"page_number.{page}", "id", "page_number", label, f"{page}/{layout.pages}"
            )
        )
    for amount in values.amounts:
        fields.append(
            PrintedField(
                amount.role,
                "money",
                amount.role,
                format_money(amount.value),
                amount.value,
                label=amount.label,
            )
        )
    for phone_role, e164 in (
        ("office_phone", values.office_phone),
        ("tty_phone", values.tty_phone),
        ("language_line_phone", values.language_line_phone),
    ):
        fields.append(
            PrintedField(
                phone_role, "phone", phone_role, format_phone(e164, layout.phone_format), e164
            )
        )
    if layout.ssn_display != "none":
        fields.append(
            PrintedField(
                "ssn", "ssn", "ssn", format_ssn(values.ssn, layout.ssn_display), values.ssn
            )
        )
    for text_role, text in (
        ("office_name", values.office_name),
        ("program_name", values.program_name),
    ):
        fields.append(PrintedField(text_role, "text", text_role, text, text))
    name = values.recipient_name
    fields.append(PrintedField("recipient_name", "name", "recipient_name", name, name))
    for i, line in enumerate(values.address_lines):
        fields.append(PrintedField(f"address_line.{i}", "text", "address_line", line, line))
    for i, line in enumerate(values.office_address):
        fields.append(
            PrintedField(f"office_address_line.{i}", "text", "office_address_line", line, line)
        )
    for i, doc in enumerate(values.requested_documents):
        fields.append(
            PrintedField(
                f"requested_document.{i}",
                "document",
                "requested_document",
                doc.text,
                doc.text,
                doc_kind=doc.kind,
            )
        )
    return {f.key: f for f in fields}


@dataclass
class FieldMarker:
    """The ``f(key)`` template function: marks each printed occurrence of a field."""

    fields: dict[str, PrintedField]
    counts: Counter[str] = field(default_factory=Counter)

    def __call__(self, key: str) -> Markup:
        if key not in self.fields:
            raise jinja2.UndefinedError(f"template printed unknown field {key!r}")
        printed = self.fields[key]
        occurrence = self.counts[key]
        self.counts[key] += 1
        nowrap = " nw-nowrap" if printed.kind in NOWRAP_KINDS else ""
        return Markup(
            '<span class="nw-f nw-{kind}{nowrap}" id="nw--{key}--{k}">{text}</span>'
        ).format(kind=printed.kind, nowrap=nowrap, key=key, k=occurrence, text=escape(printed.text))


def make_environment(templates_dir: Path) -> jinja2.Environment:
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(templates_dir),
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
    )


def render_html(
    env: jinja2.Environment,
    notice_type: str,
    layout_id: str,
    layout: LayoutConfig,
    values: NoticeValues,
    fields: dict[str, PrintedField],
) -> tuple[str, FieldMarker]:
    marker = FieldMarker(fields)

    def keys_with(prefix: str) -> list[str]:
        """Keys of a list field (``address_line.0``, ``address_line.1``, …) in order."""
        matching = (k for k in fields if k.startswith(prefix))
        return sorted(matching, key=lambda k: int(k.rsplit(".", 1)[1]))

    template = env.get_template(f"{notice_type}/{layout_id}/{TEMPLATE_FILE}")
    html = template.render(
        f=marker,
        has=lambda key: key in fields,
        label=lambda key: fields[key].label,
        pages=layout.pages,
        page_label=lambda page: marker(f"page_number.{page}"),
        address_lines=keys_with("address_line."),
        office_address_lines=keys_with("office_address_line."),
        requested_documents=keys_with("requested_document."),
        amounts=[f.key for f in fields.values() if f.kind == "money"],
        deadline_type=values.deadline_type,
        staggered=bool(values.item_deadlines),
        agency_name=values.agency_name,
        created=values.dates["printed_date"].isoformat(),
        title=f"{values.program_name} renewal notice",
    )
    return html, marker


def render_pdf(
    html: str, base_dir: Path, identifier_seed: str
) -> tuple[bytes, list[dict[str, tuple[float, float, float, float]]]]:
    """HTML → PDF bytes plus each page's anchors. Output is byte-stable for the same input."""
    document = weasyprint.HTML(string=html, base_url=f"{base_dir.as_posix()}/").render()
    identifier = hashlib.sha256(identifier_seed.encode("utf-8")).digest()[:PDF_IDENTIFIER_BYTES]
    pdf = document.write_pdf(pdf_identifier=identifier)
    anchors = [dict(page.anchors) for page in document.pages]
    return pdf, anchors


def render_pngs(pdf: bytes, dpi: int) -> list[bytes]:
    with open_pdf(pdf) as doc:
        return [page.get_pixmap(dpi=dpi).tobytes(PNG_FORMAT) for page in doc]


def render_notice(
    env: jinja2.Environment,
    templates_dir: Path,
    notice_type: str,
    layout_id: str,
    layout: LayoutConfig,
    values: NoticeValues,
    fields: dict[str, PrintedField],
    *,
    dpi: int,
    identifier_seed: str,
) -> RenderedNotice:
    html, _ = render_html(env, notice_type, layout_id, layout, values, fields)
    pdf, anchors = render_pdf(html, templates_dir / notice_type / layout_id, identifier_seed)
    return RenderedNotice(pdf, anchors, render_pngs(pdf, dpi), len(anchors))
