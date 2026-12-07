"""Every template renders, and every ground-truth box contains exactly its field's text.

Uses the session run: two notices per layout (see conftest).
"""

from __future__ import annotations

import random
import re
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

import pytest

from noticewise.data.config import DataConfig, discover_layouts, load_layout_config
from noticewise.data.consistency import ConsistencyError, check_notice
from noticewise.data.fakes import NoticeValues, derive_seed, draw_household, draw_values
from noticewise.data.generate import RunResult, generate_notice, load_layouts
from noticewise.data.locate import open_pdf, page_rawdict, text_in_rect
from noticewise.data.render import make_environment
from noticewise.data.schema import Notice
from tests.data.conftest import SESSION_RUN_N

CRR = "coverage_renewal_request"
COMMITTED_FONT_PREFIX = "NW-"
SSN_SHAPED = re.compile(r"(?<![0-9])([0-9]{3})-([0-9]{2})-([0-9]{4})(?![0-9])")


def _pdf_text(run: RunResult, notice: Notice) -> str:
    with open_pdf((run.out / notice.pdf_path).read_bytes()) as doc:
        return " ".join(
            "".join(
                c["c"]
                for b in page_rawdict(p)["blocks"]
                if b.get("type") == 0
                for line in b["lines"]
                for s in line["spans"]
                for c in s["chars"]
            )
            for p in doc
        )


def test_every_layout_renders_with_declared_page_count(
    data_cfg: DataConfig, session_notices: list[Notice]
) -> None:
    layouts = discover_layouts(data_cfg.templates_dir, CRR)
    counts = Counter(n.template_id for n in session_notices)
    assert counts == {f"{CRR}/{layout}": SESSION_RUN_N // len(layouts) for layout in layouts}
    for notice in session_notices:
        layout = load_layout_config(data_cfg.templates_dir / notice.template_id)
        assert notice.page_count == layout.pages
        assert len(notice.png_paths) == layout.pages


def test_files_exist_and_pngs_match_dpi(
    data_cfg: DataConfig, session_run: RunResult, session_notices: list[Notice]
) -> None:
    for notice in session_notices:
        assert (session_run.out / notice.pdf_path).is_file()
        for png in notice.png_paths:
            data = (session_run.out / png).read_bytes()
            assert data.startswith(b"\x89PNG")
            width = int.from_bytes(data[16:20], "big")
            assert width == round(8.5 * data_cfg.render.dpi)  # US Letter at the configured DPI


def test_every_box_contains_exactly_its_field_text(
    session_run: RunResult, session_notices: list[Notice]
) -> None:
    checked = 0
    for notice in session_notices:
        with open_pdf((session_run.out / notice.pdf_path).read_bytes()) as doc:
            for field in notice.iter_fields():
                by_occurrence: dict[int, list[str]] = defaultdict(list)
                for box in field.boxes:
                    rect = (box.x0, box.y0, box.x1, box.y1)
                    by_occurrence[box.occurrence].append(text_in_rect(doc[box.page], rect))
                for occurrence, lines in by_occurrence.items():
                    assert " ".join(lines) == field.text, (notice.notice_id, field.text, occurrence)
                    checked += 1
    # Not vacuous: every notice prints well over 20 field occurrences.
    assert checked >= 20 * len(session_notices), checked


def test_only_committed_fonts_are_embedded(
    session_run: RunResult, session_notices: list[Notice]
) -> None:
    seen: set[str] = set()
    for notice in session_notices:
        with open_pdf((session_run.out / notice.pdf_path).read_bytes()) as doc:
            for page in doc:
                seen |= {font[3].split("+")[-1] for font in page.get_fonts()}
    assert seen
    assert all(name.startswith(COMMITTED_FONT_PREFIX) for name in seen), seen


def test_other_dates_never_equal_the_response_deadline(session_notices: list[Notice]) -> None:
    for notice in session_notices:
        deadline = notice.fields.response_deadline
        for other in notice.fields.dates:
            if other.role not in ("response_deadline", "item_deadline"):
                assert other.value != deadline.value
                assert other.text != deadline.text


def test_hearing_deadline_is_labelled_ground_truth_where_printed(
    session_notices: list[Notice],
) -> None:
    roles = Counter(d.role for n in session_notices for d in n.fields.dates)
    assert roles["response_deadline"] == len(session_notices)
    assert roles["hearing_request_deadline"] == len(session_notices)  # every layout prints it
    assert roles["coverage_end_date"] == len(session_notices)


def test_every_ssn_shaped_string_in_every_pdf_is_never_issued(
    session_run: RunResult, session_notices: list[Notice]
) -> None:
    found = 0
    for notice in session_notices:
        for area, group, serial in SSN_SHAPED.findall(_pdf_text(session_run, notice)):
            found += 1
            assert 900 <= int(area) <= 999, (notice.notice_id, area)
            assert 1 <= int(group) <= 49, (notice.notice_id, group)
            assert int(serial) >= 1
    # The pre-filled form prints the full number; other layouts mask or omit it.
    assert found >= 1
    for notice in session_notices:
        if notice.recipient.ssn is not None:
            assert 900 <= int(notice.recipient.ssn.value[:3]) <= 999


def test_every_notice_is_internally_consistent(
    data_cfg: DataConfig, session_notices: list[Notice]
) -> None:
    household = data_cfg.notice_types[CRR].household
    for notice in session_notices:
        check_notice(notice, household)  # raises ConsistencyError on any contradiction
        fields = notice.fields
        size = fields.quantity("household_size")
        income = fields.amount("monthly_income_on_file")
        limit = fields.amount("monthly_income_limit")
        assert size is not None
        assert income is not None
        assert limit is not None
        assert income.value < limit.value


def test_consistency_check_rejects_a_contradiction(
    data_cfg: DataConfig, session_notices: list[Notice]
) -> None:
    household = data_cfg.notice_types[CRR].household
    notice = session_notices[0]
    data = notice.model_dump(mode="json")
    size = data["fields"]["quantities"][0]
    bigger = size["value"] % 6 + 1
    size.update(value=bigger, text=f"{bigger} {'person' if bigger == 1 else 'people'}")
    tampered = Notice.model_validate(data)
    with pytest.raises(ConsistencyError, match="does not match a household"):
        check_notice(tampered, household)
    data = notice.model_dump(mode="json")
    premium = next(a for a in data["fields"]["amounts"] if a["role"] == "monthly_premium")
    premium.update(value="999.00", text="$999.00")
    with pytest.raises(ConsistencyError, match="premium"):
        check_notice(Notice.model_validate(data), household)
    rules = notice.household_rules
    assert rules is not None
    for change, message in (
        (None, "household rules version 1"),
        ({**rules.model_dump(), "program_year": 2031}, "no household program year 2031"),
        ({**rules.model_dump(), "program_year": rules.program_year ^ 1}, "but the notice is dated"),
        ({**rules.model_dump(), "rating_area": rules.rating_area + 1}, "but the home ZIP code"),
    ):
        data = notice.model_dump(mode="json")
        data["household_rules"] = change
        with pytest.raises(ConsistencyError, match=message):
            check_notice(Notice.model_validate(data), household)


def test_deadline_wording_matches_deadline_type(
    session_run: RunResult, session_notices: list[Notice]
) -> None:
    types = {n.fields.deadline_type for n in session_notices}
    for notice in session_notices:
        text = _pdf_text(session_run, notice).lower()
        if notice.fields.deadline_type == "postmarked_by":
            assert "postmark" in text, notice.notice_id
        else:
            assert "postmark" not in text, notice.notice_id
    assert types == {"received_by", "postmarked_by"}


def test_staggered_layout_records_every_item_deadline(session_notices: list[Notice]) -> None:
    staggered = [n for n in session_notices if n.template_id.endswith("layout_f_staggered_table")]
    assert staggered
    for notice in staggered:
        items = [d for d in notice.fields.dates if d.role == "item_deadline"]
        documents = notice.fields.requested_documents
        assert len(documents) >= 2
        assert sorted(d.item for d in items if d.item is not None) == list(range(len(documents)))
        assert len({d.value for d in items}) == len(items)
        assert min(d.value for d in items) == notice.fields.response_deadline.value
    others = [n for n in session_notices if n not in staggered]
    assert all(d.role != "item_deadline" for n in others for d in n.fields.dates)


def test_boilerplate_prints_the_language_line_once_per_tagline(
    session_notices: list[Notice],
) -> None:
    for notice in session_notices:
        phones = {p.role: p for p in notice.fields.phones}
        line = phones["language_line_phone"]
        assert len({b.occurrence for b in line.boxes}) == 7  # English + six languages
        assert phones["office_phone"].value[:5] == phones["tty_phone"].value[:5]
        assert len({p.value for p in phones.values()}) == 3


def _worst_case(cfg: DataConfig, staggered: bool) -> NoticeValues:
    """Draw values with the most content (4 documents, a unit line), then make every
    long field as long as the config allows: longest wordings, town, name and street."""
    spec = cfg.notice_types[CRR]
    jur = cfg.jurisdiction
    for index in range(2000):
        values = draw_values(derive_seed(99, index), cfg, CRR, staggered=staggered)
        if (
            len(values.requested_documents) == spec.requested_documents.count.max
            and len(values.address_lines) == 3
        ):
            break
    else:  # pragma: no cover - 2000 draws always contain such a notice
        raise AssertionError("no worst-case draw found")
    longest_docs = tuple(
        replace(doc, text=max(spec.requested_documents.kinds[doc.kind], key=len))
        for doc in values.requested_documents
    )
    town = max(jur.towns, key=len)
    names = [n for s in cfg.recipient_names for n in (*s.given, *s.family)]
    long_name = f"{max(names, key=len)} {max(names, key=len)}"
    street = f"9999 {max(jur.street_names, key=len)} {max(jur.street_suffixes, key=len)}"
    # The household table follows the printed ZIP code, so redraw it for 00499.
    size, amounts, rules = draw_household(
        random.Random(0),  # noqa: S311
        spec.household,
        values.dates["notice_date"],
        "00499",
    )
    return replace(
        values,
        household_size=size,
        amounts=amounts,
        household_rules=rules,
        recipient_name=long_name,
        requested_documents=longest_docs,
        address_lines=(street, "Apt 40D", f"{town}, {jur.state_code} 00499"),
        office_name=f"{town} Benefits Office",
        office_address=(street, f"{town}, {jur.state_code} 00499"),
    )


@pytest.mark.parametrize(
    "layout_id",
    [
        "layout_a_letter",
        "layout_b_summary_box",
        "layout_c_prefilled_form",
        "layout_d_action_table",
        "layout_e_two_column",
        "layout_f_staggered_table",
    ],
)
def test_worst_case_content_fits_the_declared_pages(
    data_cfg: DataConfig, layout_id: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    layout = next(x for x in load_layouts(data_cfg, [CRR])[CRR] if x.layout_id == layout_id)
    worst = _worst_case(data_cfg, layout.config.staggered_deadlines)
    monkeypatch.setattr("noticewise.data.generate.draw_values", lambda *_args, **_kwargs: worst)
    generated = generate_notice(
        data_cfg, make_environment(data_cfg.templates_dir), layout, run_seed=0, index=0
    )
    assert generated.notice.page_count == layout.config.pages
    assert generated.notice.recipient.name.text == worst.recipient_name
    (tmp_path / "worst.pdf").write_bytes(generated.pdf)
