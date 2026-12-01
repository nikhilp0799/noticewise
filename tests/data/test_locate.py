"""Locating printed fields in a PDF: exact boxes, wrapped lines, and loud failures."""

from __future__ import annotations

from pathlib import Path

import pytest

from noticewise.data.locate import (
    Anchor,
    GroundTruthError,
    anchors_from_pages,
    locate_fields,
    open_pdf,
    text_in_rect,
)
from noticewise.data.render import render_pdf
from tests.conftest import REPO_ROOT

TEMPLATES = REPO_ROOT / "data" / "templates"
TOLERANCE = 3.0


def _html(body: str) -> str:
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<style>
@font-face {{ font-family: "NW Sans"; src: url("_fonts/bevietnampro/BeVietnamPro-Regular.ttf"); }}
@font-face {{ font-family: "NW Arabic"; src: url("_fonts/tajawal/Tajawal-Regular.ttf"); }}
@page {{ size: letter; margin: 54pt; }}
html {{ font-family: "NW Sans"; font-size: 11pt; }}
* {{ font-variant-ligatures: none; }}
.nw-nowrap {{ white-space: nowrap; }}
.narrow {{ width: 120pt; }}
.page {{ break-after: page; }}
</style></head><body>{body}</body></html>"""


def _span(key: str, k: int, text: str, nowrap: bool = True) -> str:
    cls = "nw-nowrap" if nowrap else ""
    return f'<span class="{cls}" id="nw--{key}--{k}">{text}</span>'


def _render(body: str) -> tuple[bytes, dict[str, list[Anchor]]]:
    pdf, pages = render_pdf(_html(body), TEMPLATES, "test")
    return pdf, anchors_from_pages(pages)


DEADLINE = "December 15, 2026"
LONG_DOC = "A letter from your employer that shows your gross pay"


def test_locates_single_line_and_repeated_fields() -> None:
    pdf, anchors = _render(
        f"<p>Send it by {_span('response_deadline', 0, DEADLINE)}.</p>"
        f"<p>Again: {_span('response_deadline', 1, DEADLINE)}</p>"
        f"<p>Case {_span('case_number', 0, 'WM-RN-12345678')}</p>"
    )
    texts = {"response_deadline": DEADLINE, "case_number": "WM-RN-12345678", "unused": "x"}
    with open_pdf(pdf) as doc:
        located = locate_fields(doc, anchors, texts, TOLERANCE)
        boxes = located["response_deadline"]
        assert [b.occurrence for b in boxes] == [0, 1]
        for box in boxes:
            assert text_in_rect(doc[box.page], box.rect) == DEADLINE
        # Trailing "." next to the first occurrence is not inside its box.
        assert text_in_rect(doc[0], located["case_number"][0].rect) == "WM-RN-12345678"
    assert "unused" not in located


def test_wrapped_field_gets_one_box_per_line_sharing_its_occurrence() -> None:
    pdf, anchors = _render(
        f'<div class="narrow">{_span("requested_document.0", 0, LONG_DOC, nowrap=False)}</div>'
    )
    with open_pdf(pdf) as doc:
        boxes = locate_fields(doc, anchors, {"requested_document.0": LONG_DOC}, TOLERANCE)[
            "requested_document.0"
        ]
        assert len(boxes) >= 2
        assert {b.occurrence for b in boxes} == {0}
        assert boxes[0].rect[1] < boxes[1].rect[1]  # second line is below the first
        rebuilt = " ".join(text_in_rect(doc[b.page], b.rect) for b in boxes)
    assert rebuilt == LONG_DOC


def test_multi_page_anchors_carry_their_page() -> None:
    pdf, anchors = _render(
        f'<div class="page">{_span("page_number.1", 0, "Page 1 of 2")}</div>'
        f"<div>{_span('page_number.2', 0, 'Page 2 of 2')}</div>"
    )
    texts = {"page_number.1": "Page 1 of 2", "page_number.2": "Page 2 of 2"}
    with open_pdf(pdf) as doc:
        located = locate_fields(doc, anchors, texts, TOLERANCE)
    assert located["page_number.1"][0].page == 0
    assert located["page_number.2"][0].page == 1


def test_unmarked_copy_of_a_field_fails() -> None:
    pdf, anchors = _render(
        f"<p>By {_span('response_deadline', 0, DEADLINE)}</p><p>Also {DEADLINE}</p>"
    )
    with (
        open_pdf(pdf) as doc,
        pytest.raises(GroundTruthError, match="printed 2 time\\(s\\) but marked 1"),
    ):
        locate_fields(doc, anchors, {"response_deadline": DEADLINE}, TOLERANCE)


def test_marked_text_that_is_not_printed_fails() -> None:
    pdf, anchors = _render(f"<p>By {_span('response_deadline', 0, DEADLINE)}</p>")
    with open_pdf(pdf) as doc, pytest.raises(GroundTruthError, match="printed 0 time"):
        locate_fields(doc, anchors, {"response_deadline": "December 16, 2026"}, TOLERANCE)


def test_match_far_from_its_anchor_fails() -> None:
    pdf, anchors = _render(f"<p>By {_span('response_deadline', 0, DEADLINE)}</p>")
    moved = {
        key: [Anchor(a.key, a.occurrence, a.page, (a.rect[0] + 40, *a.rect[1:])) for a in items]
        for key, items in anchors.items()
    }
    with open_pdf(pdf) as doc, pytest.raises(GroundTruthError, match="0 match\\(es\\)"):
        locate_fields(doc, moved, {"response_deadline": DEADLINE}, TOLERANCE)


def test_anchor_on_wrong_page_fails() -> None:
    pdf, anchors = _render(f"<p>By {_span('response_deadline', 0, DEADLINE)}</p>")
    wrong = {k: [Anchor(a.key, a.occurrence, 1, a.rect) for a in v] for k, v in anchors.items()}
    with open_pdf(pdf) as doc, pytest.raises(GroundTruthError, match="near its position on page 1"):
        locate_fields(doc, wrong, {"response_deadline": DEADLINE}, TOLERANCE)


def test_unknown_marked_field_fails() -> None:
    pdf, anchors = _render(f"<p>{_span('mystery', 0, 'abc')}</p>")
    with open_pdf(pdf) as doc, pytest.raises(GroundTruthError, match="unknown fields"):
        locate_fields(doc, anchors, {}, TOLERANCE)


def test_anchor_parsing() -> None:
    page = {"nw--case_number--0": (10.0, 20.0, 30.0, 40.0), "other-id": (0.0, 0.0, 1.0, 1.0)}
    anchors = anchors_from_pages([page])
    assert list(anchors) == ["case_number"]
    assert anchors["case_number"][0].rect == (7.5, 15.0, 22.5, 30.0)  # px -> pt
    with pytest.raises(GroundTruthError, match="malformed"):
        anchors_from_pages([{"nw--Bad Key--0": (0.0, 0.0, 1.0, 1.0)}])
    with pytest.raises(GroundTruthError, match=r"expected 0\.\.k-1"):
        anchors_from_pages([{"nw--case_number--1": (0.0, 0.0, 1.0, 1.0)}])


def test_render_pdf_is_deterministic(tmp_path: Path) -> None:
    body = f"<p>{_span('case_number', 0, 'WM-RN-1')}</p>"
    first, _ = render_pdf(_html(body), TEMPLATES, "same")
    second, _ = render_pdf(_html(body), TEMPLATES, "same")
    other_id, _ = render_pdf(_html(body), TEMPLATES, "different")
    assert first == second
    assert first != other_id  # the identifier seed reaches the PDF /ID
    (tmp_path / "x.pdf").write_bytes(first)


def test_phone_beside_right_to_left_text_on_the_same_baseline() -> None:
    """MuPDF merges everything on one baseline into a line in drawing order; next to Arabic
    text, a phone number's "(" and the space before it are drawn out of place. Lines with
    right-to-left text are read by position, so the number is found exactly once."""
    arabic = "اتصل على الرقم " * 6
    phone = "(802) 555-0147"
    body = (
        '<table style="width: 100%"><tr>'
        f'<td dir="rtl" style="font-family: \'NW Arabic\'">{arabic}</td>'
        '<td style="width: 1%; vertical-align: bottom">'
        f"{_span('language_line_phone', 0, phone)}</td>"
        "</tr></table>"
    )
    pdf, anchors = _render(body)
    with open_pdf(pdf) as doc:
        boxes = locate_fields(doc, anchors, {"language_line_phone": phone}, TOLERANCE)[
            "language_line_phone"
        ]
        assert len(boxes) == 1
        assert text_in_rect(doc[0], boxes[0].rect) == phone
