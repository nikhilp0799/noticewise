"""Question generation: every type, evidence, distractors, and every unanswerable reason."""

from __future__ import annotations

from collections import Counter

import pytest

from noticewise.data.dataset.build import ITEMS_FILE, read_questions, read_splits
from noticewise.data.dataset.config import QUESTION_TYPES, load_dataset_config
from noticewise.data.dataset.questions import questions_for
from noticewise.data.dataset.schema import Item, ItemField, Question
from noticewise.evals.answers import normalize, score_question
from tests.conftest import REPO_ROOT
from tests.data.dataset.conftest import Built

SETTINGS = load_dataset_config(root=REPO_ROOT).questions


@pytest.fixture(scope="module")
def questions(built: Built) -> list[Question]:
    return read_questions(built.out)


def _q(questions: list[Question], item_id: str, qtype: str) -> Question:
    return next(q for q in questions if q.item_id == item_id and q.type == qtype)


def test_every_type_is_generated(questions: list[Question]) -> None:
    assert {q.type for q in questions} == set(QUESTION_TYPES)
    answerable = {q.type for q in questions if q.answerable}
    assert answerable == set(QUESTION_TYPES)


def test_every_answer_matches_its_printed_text(questions: list[Question]) -> None:
    for q in questions:
        if not q.answerable or q.kind in ("documents", "deadline"):
            continue
        assert normalize(q.kind, q.answer_text[0]) == normalize(q.kind, q.answer), q.question_id
        assert {e.text for e in q.evidence} >= {q.answer_text[0]}


def test_ground_truth_scores_as_correct(questions: list[Question]) -> None:
    for q in questions:
        outcome = score_question(q.model_dump(), q.answer if q.answerable else None).outcome
        assert outcome == ("correct" if q.answerable else "abstained")


def test_response_deadline_evidence_and_distractors(questions: list[Question]) -> None:
    q = _q(questions, "clean-s0-000000-p0", "response_deadline")
    assert q.answerable
    assert q.kind == "deadline"
    assert set(q.answer) == {"date", "deadline_type"}
    assert {e.role for e in q.evidence} == {"response_deadline"}
    roles = {d.role for d in q.distractors}
    assert "coverage_end_date" in roles
    assert "response_deadline" not in roles
    assert all(d.text not in q.answer_text for d in q.distractors)


def test_staggered_table_questions(questions: list[Question]) -> None:
    item = "clean-s0-000005-p0"
    rd = _q(questions, item, "response_deadline")
    assert {e.role for e in rd.evidence} == {"response_deadline", "item_deadline"}
    earliest = _q(questions, item, "earliest_item_deadline")
    assert earliest.answer == rd.answer["date"]
    per_item = [q for q in questions if q.item_id == item and q.type == "item_deadline"]
    assert len(per_item) >= 2
    assert len({q.params["document_index"] for q in per_item}) == len(per_item)
    for q in per_item:
        assert str(q.params["document"]) in q.question
        assert {d.role for d in q.distractors} <= {"item_deadline", "response_deadline"}
        assert all(d.text != q.answer_text[0] for d in q.distractors)
    assert not [
        q for q in questions if q.item_id == "clean-s0-000000-p0" and q.type == "item_deadline"
    ]


def test_lone_page_two_is_unanswerable(questions: list[Question]) -> None:
    # the real photo of s0-000000 page 2: the deadline is printed on page 1
    q = next(
        q
        for q in questions
        if q.source == "real_photo" and q.notice_id == "s0-000000" and q.type == "response_deadline"
    )
    assert not q.answerable
    assert q.unanswerable_reason == "other_page"
    assert q.answer is None
    assert q.evidence == ()
    assert q.withheld_answer is not None
    assert q.withheld_pages == (0,)
    clean = _q(questions, "clean-s0-000000-p1", "response_deadline")
    assert clean.unanswerable_reason == "other_page"


def test_ssn_cases(questions: list[Question]) -> None:
    layouts = {q.item_id: q.layout for q in questions}
    ssn = {q.item_id: q for q in questions if q.type == "ssn"}
    for item_id, q in ssn.items():
        layout = layouts[item_id]
        if layout in ("layout_a_letter", "layout_d_action_table"):
            assert q.unanswerable_reason == "not_printed"
            assert q.withheld_answer is None
    masked = ssn["clean-s0-000001-p0"]  # layout B prints XXX-XX-1234
    assert masked.unanswerable_reason == "ssn_masked"
    assert masked.withheld_answer is not None
    full = [q for q in ssn.values() if q.layout == "layout_c_prefilled_form" and q.answerable]
    assert full
    assert all(normalize("ssn", q.answer) == q.answer for q in full)


def test_real_photos_default_to_the_inpainted_image(
    built: Built, questions: list[Question]
) -> None:
    items, _ = read_splits(built.out, REPO_ROOT)
    photos = [i for i in items if i.source == "real_photo"]
    assert photos
    for item in photos:
        assert set(item.images) == {"original", "inpainted"}
        assert item.default_image == "inpainted"
        assert item.images["original"].path != item.images["inpainted"].path
    for q in questions:
        if q.source == "real_photo":
            assert q.image_variant == "inpainted"
            assert set(q.images) == {"original", "inpainted"}
            assert q.image_path == q.images["inpainted"]
        else:
            assert q.image_variant == "original"


def test_cropped_photo_has_cut_off_and_out_of_frame_questions(questions: list[Question]) -> None:
    cropped = [q for q in questions if q.condition == "partial_crop"]
    reasons = Counter(q.unanswerable_reason for q in cropped)
    assert reasons["out_of_frame"] + reasons["cut_off"] > 0


def _field(f: ItemField, **update: object) -> ItemField:
    return f.model_copy(update=update)


def test_visibility_decides_the_reason(built: Built) -> None:
    items, sources = read_splits(built.out, REPO_ROOT)
    item = next(i for i in items if i.item_id == "clean-s0-000000-p0")
    notice = sources[item.notice_id].notice
    rd_path = next(f.path for f in item.fields if f.role == "response_deadline")

    def ask(fields: tuple[ItemField, ...]) -> Question:
        changed = item.model_copy(update={"fields": fields})
        return next(
            q
            for q in questions_for(changed, notice, SETTINGS).questions
            if q.type == "response_deadline"
        )

    cut = tuple(
        _field(f, in_frame="partial", visible_fraction=0.6) if f.path == rd_path else f
        for f in item.fields
    )
    assert ask(cut).unanswerable_reason == "cut_off"
    gone = tuple(
        _field(f, in_frame="none", visible_fraction=0.0) if f.path == rd_path else f
        for f in item.fields
    )
    assert ask(gone).unanswerable_reason == "out_of_frame"


def test_partial_document_lists_are_dropped(built: Built) -> None:
    items, sources = read_splits(built.out, REPO_ROOT)
    item = next(
        i
        for i in items
        if i.source == "clean" and sum(f.role == "requested_document" for f in i.fields) >= 2
    )
    first = next(f.path for f in item.fields if f.role == "requested_document")
    fields = tuple(
        _field(f, in_frame="none", visible_fraction=0.0) if f.path == first else f
        for f in item.fields
    )
    generated = questions_for(
        item.model_copy(update={"fields": fields}), sources[item.notice_id].notice, SETTINGS
    )
    assert not [q for q in generated.questions if q.type == "requested_documents"]
    assert generated.dropped == [
        {"item_id": item.item_id, "type": "requested_documents", "reason": "partial list"}
    ]


def test_question_ids_and_wording_are_stable(built: Built, questions: list[Question]) -> None:
    ids = [q.question_id for q in questions]
    assert len(set(ids)) == len(ids)
    items, sources = read_splits(built.out, REPO_ROOT)
    item = items[0]
    again = questions_for(item, sources[item.notice_id].notice, SETTINGS).questions
    assert again == [q for q in questions if q.item_id == item.item_id]
    lines = (built.out / "splits" / ITEMS_FILE).read_text(encoding="utf-8").splitlines()
    assert Item.model_validate_json(lines[0]) == items[0]
