"""Suggested failure causes: a deadline answer is compared with printed text by its date."""

from __future__ import annotations

from dataclasses import replace

from noticewise.data.dataset.build import read_questions
from noticewise.data.dataset.schema import Question
from noticewise.evals.errors import causes_for
from noticewise.evals.metrics import Row
from noticewise.vision.schema import ABSENT, FIELD_NAMES, Extraction
from tests.data.dataset.conftest import Built


def _row(q: Question, prediction: object, outcome: str = "wrong") -> Row:
    return Row(
        question_id=q.question_id,
        item_id=q.item_id,
        notice_id=q.notice_id,
        split=q.split,
        source=q.source,
        condition=q.condition,
        layout=q.layout,
        type=q.type,
        kind=q.kind,
        answerable=q.answerable,
        unanswerable_reason=q.unanswerable_reason,
        prediction=prediction,
        confidence=1.0,
        outcome=outcome,
        dangerous=True,
        credit=0.0,
        date_ok=False,
        type_ok=True,
        iou=None,
        box=None,
    )


def _causes(q: Question, row: Row, page: list[str]) -> list[str]:
    extraction = Extraction(
        item_id=q.item_id,
        pipeline="vlm",
        fields=dict.fromkeys(FIELD_NAMES, ABSENT),
        schema_valid=True,
        raw_output="{}",
        cache_key="k",
        latency_s=0.0,
    )
    causes, _ = causes_for(row, q, extraction, None, "vlm", {}, 0, page)
    return causes


def test_a_deadline_equal_to_a_printed_distractor_is_a_wrong_field(built: Built) -> None:
    q = next(
        q
        for q in read_questions(built.out)
        if q.type == "response_deadline" and q.answerable and q.distractors
    )
    other = q.distractors[0].text
    row = _row(q, {"date": other, "deadline_type": q.answer["deadline_type"]})
    causes = _causes(q, row, [other, *q.answer_text])
    assert "wrong_field_chosen" in causes
    assert "hallucinated_value" not in causes
    assert "reading_failure" not in causes  # a different field, however similar it looks
    # the right date with the wrong deadline type is not a misread
    flipped = "postmarked_by" if q.answer["deadline_type"] == "received_by" else "received_by"
    typed = replace(
        row,
        prediction={"date": q.answer_text[0], "deadline_type": flipped},
        date_ok=True,
        type_ok=False,
    )
    assert _causes(q, typed, list(q.answer_text)) == ["wrong_deadline_type"]
    # a date printed nowhere on the page is still a hallucination
    unseen = replace(row, prediction={"date": "01/01/1999", "deadline_type": "received_by"})
    assert _causes(q, unseen, [other]) == ["hallucinated_value"]
