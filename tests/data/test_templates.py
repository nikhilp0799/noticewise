"""Every template renders, and every ground-truth box contains exactly its field's text.

Uses the session run: two notices per layout (see conftest).
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from noticewise.data.config import DataConfig, discover_layouts, load_layout_config
from noticewise.data.generate import RunResult
from noticewise.data.locate import open_pdf, page_rawdict, text_in_rect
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
            if other.role != "response_deadline":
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
