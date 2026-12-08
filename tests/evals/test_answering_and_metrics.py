"""Answer mapping from extractions, scoring rows, metrics, intervals, curves and tau."""

from __future__ import annotations

from typing import Any

import pytest

from noticewise.data.dataset.schema import Question
from noticewise.evals.answering import answer
from noticewise.evals.metrics import (
    Row,
    apply_policy,
    bootstrap_interval,
    calibration,
    choose_tau,
    evidence_iou,
    iou,
    per_notice,
    ratio_metrics,
    risk_coverage,
    score_one,
    summarize,
    with_interval,
)
from noticewise.evals.run import load_eval_set
from noticewise.vision.schema import (
    ABSENT,
    FIELD_NAMES,
    DocumentReading,
    Extraction,
    FieldReading,
)
from tests.conftest import REPO_ROOT
from tests.fixtures.evals import EvalWorkspace

ROLE_FIELDS = {
    "response_deadline": "response_deadline",
    "hearing_request_deadline": "hearing_request_deadline",
    "notice_date": "notice_date",
    "case_number": "case_number",
    "office_phone": "office_phone",
    "monthly_income_on_file": "income_on_file",
    "monthly_income_limit": "income_limit",
    "monthly_premium": "premium",
    "household_size": "household_size",
    "ssn": "ssn",
}


def oracle(ws: EvalWorkspace, item_id: str, **overrides: FieldReading) -> Extraction:
    """An extraction built from ground truth: every visible field read correctly."""
    item = ws.items[item_id]
    notice = ws.notices[item.notice_id]
    fields = dict.fromkeys(FIELD_NAMES, ABSENT)
    for f in item.fields:
        name = ROLE_FIELDS.get(f.role)
        if name and f.in_frame == "full" and fields[name].state == "absent":
            fields[name] = FieldReading(state="read", value=f.text, box=f.bbox_px, confidence=0.99)
    shown = {f.path for f in item.fields if f.role == "item_deadline" and f.in_frame == "full"}
    due = {
        d.item: d.text
        for k, d in enumerate(notice.fields.dates)
        if d.role == "item_deadline" and f"fields.dates[{k}]" in shown
    }
    docs = []
    seen = set()
    for f in item.fields:
        if f.role == "requested_document" and f.in_frame == "full" and f.path not in seen:
            seen.add(f.path)
            index = int(f.path.rsplit("[", 1)[1].rstrip("]"))
            docs.append(
                DocumentReading(
                    text=f.text,
                    due=due.get(index),
                    box=f.bbox_px,
                    confidence=0.9,
                    due_confidence=0.95,
                )
            )
    fields |= overrides
    return Extraction(
        item_id=item_id,
        pipeline="oracle",
        fields=fields,
        documents=tuple(docs),
        deadline_type=notice.fields.deadline_type,
        deadline_type_confidence=0.97,
        schema_valid=True,
        raw_output="",
        cache_key="k",
        latency_s=0.0,
    )


@pytest.fixture(scope="module")
def questions(eval_ws: EvalWorkspace) -> dict[str, list[Question]]:
    out: dict[str, list[Question]] = {}
    for split in ("val", "test", "test_unseen_layout"):
        out |= load_eval_set(eval_ws.cfg, split, REPO_ROOT).questions
    return out


def test_an_oracle_extraction_answers_every_question(
    eval_ws: EvalWorkspace, questions: dict[str, list[Question]]
) -> None:
    types = set()
    for item_id, qs in questions.items():
        extraction = oracle(eval_ws, item_id)
        for q in qs:
            row = score_one(q, extraction)
            expected = "correct" if q.answerable else "abstained"
            assert row.outcome == expected, (item_id, q.type, row.prediction, q.answer)
            types.add(q.type)
    assert {"response_deadline", "item_deadline", "earliest_item_deadline", "ssn"} <= types


def _first(questions: dict[str, list[Question]], qtype: str, answerable: bool = True) -> Question:
    return next(
        q for qs in questions.values() for q in qs if q.type == qtype and q.answerable == answerable
    )


def test_corruptions_give_their_outcomes(
    eval_ws: EvalWorkspace, questions: dict[str, list[Question]]
) -> None:
    q = _first(questions, "hearing_request_deadline")
    wrong = FieldReading(state="read", value="January 1, 2031", box=None, confidence=0.9)
    row = score_one(q, oracle(eval_ws, q.item_id, hearing_request_deadline=wrong))
    assert (row.outcome, row.dangerous, row.stated) == ("wrong", True, True)
    unreadable = FieldReading(state="unreadable", value=None, box=None, confidence=0.6)
    row = score_one(q, oracle(eval_ws, q.item_id, hearing_request_deadline=unreadable))
    assert (row.outcome, row.dangerous, row.confidence) == ("missed", False, 0.6)
    q = _first(questions, "case_number")
    row = score_one(q, oracle(eval_ws, q.item_id).model_copy(update={"schema_valid": False}))
    assert row.outcome == "missed"
    masked = FieldReading(state="read", value="XXX-XX-1234", box=None, confidence=0.9)
    q = next(q for qs in questions.values() for q in qs if q.type == "ssn")
    row = score_one(q, oracle(eval_ws, q.item_id, ssn=masked))
    assert row.prediction is None


def test_documents_match_by_normaliser_then_similarity(
    eval_ws: EvalWorkspace, questions: dict[str, list[Question]]
) -> None:
    q = _first(questions, "item_deadline")
    base = oracle(eval_ws, q.item_id)
    typo = tuple(replace_text(d, d.text.replace("e", "c", 1)) for d in base.documents)
    assert answer(q, base.model_copy(update={"documents": typo})).prediction is not None
    gone = tuple(replace_text(d, "Something else entirely") for d in base.documents)
    assert answer(q, base.model_copy(update={"documents": gone})).prediction is None
    q = _first(questions, "earliest_item_deadline")
    no_docs = oracle(eval_ws, q.item_id).model_copy(update={"documents": ()})
    rd = no_docs.fields["response_deadline"]
    assert answer(q, no_docs).prediction == rd.value  # the response deadline is the first
    nothing = no_docs.model_copy(update={"fields": {**no_docs.fields, "response_deadline": ABSENT}})
    assert answer(q, nothing).prediction is None
    q = _first(questions, "requested_documents")
    assert answer(q, base.model_copy(update={"documents": ()})).prediction is None


def replace_text(doc: DocumentReading, text: str) -> DocumentReading:
    return doc.model_copy(update={"text": text})


def _row(**kw: Any) -> Row:
    base: dict[str, Any] = {
        "question_id": "q_000000000000",
        "item_id": "i",
        "notice_id": "n1",
        "split": "test",
        "source": "clean",
        "condition": "clean",
        "layout": "l",
        "type": "hearing_request_deadline",
        "kind": "date",
        "answerable": True,
        "unanswerable_reason": None,
        "prediction": "x",
        "confidence": 0.9,
        "outcome": "correct",
        "dangerous": False,
        "credit": 1.0,
        "date_ok": None,
        "type_ok": None,
        "iou": 0.8,
        "box": (0.0, 0.0, 1.0, 1.0),
    }
    return Row(**(base | kw))


def _rows() -> list[Row]:
    return [
        _row(notice_id="n1"),
        _row(
            notice_id="n1", outcome="wrong", dangerous=True, credit=0.0, confidence=0.95, iou=None
        ),
        _row(
            notice_id="n2", outcome="missed", prediction=None, credit=0.0, confidence=None, iou=None
        ),
        _row(
            notice_id="n2",
            answerable=False,
            outcome="unsupported",
            dangerous=True,
            credit=0.0,
            confidence=0.4,
            iou=None,
        ),
        _row(
            notice_id="n3",
            kind="money",
            type="premium",
            outcome="invalid",
            credit=0.0,
            confidence=0.3,
        ),
        _row(
            notice_id="n3",
            type="response_deadline",
            kind="deadline",
            outcome="wrong",
            credit=0.0,
            date_ok=True,
            type_ok=False,
            confidence=0.6,
        ),
    ]


def test_summary_definitions() -> None:
    s = summarize(_rows(), 0.8)
    assert s["deadline_questions"] == 5
    assert s["wrong_deadlines_stated"] == 0.6  # wrong, unsupported, wrong type over 5
    assert s["deadline_accuracy"] == 0.25
    assert s["dangerous_rate"] == 0.4
    assert s["confidently_wrong"] == 0.2  # only the 0.95 wrong date
    assert s["deadline_type_wrong"] == 1.0
    assert s["accuracy"] == 0.2
    assert s["iou_median"] == 0.8
    assert s["outcomes"]["invalid"] == 1


def test_policy_turns_low_confidence_answers_into_abstentions() -> None:
    rows = apply_policy(_rows(), 0.7)
    s = summarize(rows, 0.8)
    assert s["wrong_deadlines_stated"] == 0.2  # only the 0.95 wrong date stays
    unsupported = rows[3]
    assert (unsupported.outcome, unsupported.credit, unsupported.dangerous) == (
        "abstained",
        1.0,
        False,
    )
    assert apply_policy(_rows(), 0.0) == _rows()


def test_bootstrap_is_deterministic_and_brackets_the_point() -> None:
    rows = _rows() * 5
    metric = ratio_metrics(0.8)["wrong_deadlines_stated"]
    parts = per_notice(rows, metric)
    a = bootstrap_interval(parts, resamples=200, seed=1, level=0.95)
    assert a == bootstrap_interval(parts, resamples=200, seed=1, level=0.95)
    lo, hi = a
    assert lo is not None
    assert hi is not None
    assert lo <= 0.6 <= hi
    assert bootstrap_interval({}, resamples=10, seed=0, level=0.9) == (None, None)
    assert bootstrap_interval({"n": (0.0, 0.0)}, resamples=10, seed=0, level=0.9) == (None, None)
    block = with_interval(rows, "accuracy", confident=0.8, resamples=50, seed=0, level=0.9)
    assert block["value"] == 0.2


def test_risk_coverage_and_calibration() -> None:
    curve = risk_coverage(_rows())
    assert curve[0]["coverage"] == 0.8
    assert curve[-1]["coverage"] in (0.0, None)
    coverages = [p["coverage"] or 0 for p in curve]
    assert coverages == sorted(coverages, reverse=True)
    cal = calibration(_rows())
    assert cal["stated"] == 5
    assert sum(b["n"] for b in cal["bins"]) == 5
    assert 0 <= cal["ece"] <= 1
    assert calibration([])["ece"] is None


def test_choose_tau() -> None:
    tau, note = choose_tau(_rows(), (0.0, 0.5, 0.7, 0.99), 0.02)
    assert tau == 0.99
    assert "at tau 0.99" in note
    rows = [r for r in _rows() if r.outcome == "correct"]
    assert choose_tau(rows, (0.0, 0.5), 0.02)[0] == 0.0
    tau, note = choose_tau([_row(outcome="wrong", confidence=1.0)], (0.0, 0.5), 0.02)
    assert "no tau reached" in note


def test_iou_and_evidence(questions: dict[str, list[Question]]) -> None:
    assert iou((0, 0, 2, 2), (1, 1, 3, 3)) == pytest.approx(1 / 7, abs=1e-4)
    assert iou((0, 0, 0, 0), (0, 0, 0, 0)) == 0.0
    q = _first(questions, "case_number")
    e = q.evidence[0].bbox_px
    assert evidence_iou(q, e) == 1.0
    assert evidence_iou(q, None) is None
    docs = _first(questions, "requested_documents")
    assert (evidence_iou(docs, docs.evidence[0].bbox_px) or 0) > 0
