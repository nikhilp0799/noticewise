"""Evaluation questions generated from ground truth, per item.

Each question has a type, a kind (how its answer is normalised and scored, see
``noticewise.evals.answers``), the answer, its evidence (the field lines that state it, as
seen in this image) and its distractors (other visible fields that are plausible wrong
answers *for this question*).

A question is answerable when some occurrence of its evidence is fully in frame. Otherwise
the correct answer is "insufficient evidence", for one of these reasons:

- ``other_page``: the field is printed on another page of the notice;
- ``ssn_masked``: only the last four digits of the SSN are printed;
- ``not_printed``: the notice prints no SSN at all;
- ``out_of_frame``: the field is on this page but entirely outside the image;
- ``cut_off``: the field is only partly inside the image.

A ``requested_documents`` question with only some documents visible has no well-defined
answer and is dropped (and counted).
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Final

from noticewise.data.dataset.config import QuestionSettings
from noticewise.data.dataset.schema import (
    Evidence,
    Item,
    ItemField,
    Question,
    UnanswerableReason,
)
from noticewise.data.photos.ingest import notice_fields
from noticewise.data.schema import AnyField, DateField, Notice
from noticewise.evals.answers import Kind

# Visibility of a field in an image, best first.
RANK: Final = {"answerable": 0, "cut_off": 1, "out_of_frame": 2, "other_page": 3}
AMOUNT_TYPES: Final = {
    "income_on_file": "monthly_income_on_file",
    "income_limit": "monthly_income_limit",
    "premium": "monthly_premium",
}


@dataclass(frozen=True)
class Spec:
    """What one question asks, before looking at the image."""

    type: str
    kind: Kind
    evidence_paths: tuple[str, ...]
    answer: Any
    answer_text: tuple[str, ...]
    params: dict[str, str | int] = field(default_factory=dict)
    forced_reason: UnanswerableReason | None = None  # e.g. a masked SSN


@dataclass
class Generated:
    questions: list[Question]
    dropped: list[dict[str, str]]


# ------------------------------------------------------------------------- visibility


def _occurrences(item: Item) -> dict[str, dict[int, list[ItemField]]]:
    out: dict[str, dict[int, list[ItemField]]] = defaultdict(lambda: defaultdict(list))
    for f in item.fields:
        out[f.path][f.occurrence].append(f)
    return out


def _status(occurrences: dict[int, list[ItemField]] | None) -> str:
    if not occurrences:
        return "other_page"
    if any(all(f.in_frame == "full" for f in lines) for lines in occurrences.values()):
        return "answerable"
    if any(f.visible_fraction > 0 for lines in occurrences.values() for f in lines):
        return "cut_off"
    return "out_of_frame"


def _evidence(f: ItemField) -> Evidence:
    return Evidence(
        path=f.path,
        role=f.role,
        text=f.text,
        occurrence=f.occurrence,
        line=f.line,
        polygon_px=f.polygon_px,
        bbox_px=f.bbox_px,
        in_frame=f.in_frame,
        visible_fraction=f.visible_fraction,
    )


def _visible_lines(occurrences: dict[int, list[ItemField]]) -> list[ItemField]:
    """Lines of the occurrences that are fully in frame."""
    return [
        f
        for _, lines in sorted(occurrences.items())
        if all(x.in_frame == "full" for x in lines)
        for f in lines
    ]


# ------------------------------------------------------------------------- specs


def _paths(notice: Notice) -> dict[str, list[tuple[str, AnyField]]]:
    out: dict[str, list[tuple[str, AnyField]]] = defaultdict(list)
    for path, role, f in notice_fields(notice):
        out[role].append((path, f))
    return out


def _date_spec(qtype: str, path: str, f: DateField) -> Spec:
    return Spec(qtype, "date", (path,), f.value.isoformat(), (f.text,))


def specs_for(notice: Notice) -> Iterator[Spec]:
    """Every question that can be asked about a notice, independent of the image."""
    by_role = _paths(notice)
    items = sorted(
        ((p, f) for p, f in by_role.get("item_deadline", []) if isinstance(f, DateField)),
        key=lambda pf: pf[1].value,
    )
    (rd_path, rd), *_ = by_role["response_deadline"]
    if not isinstance(rd, DateField):  # pragma: no cover - the schema guarantees it
        raise TypeError("response_deadline is not a date field")
    rd_evidence = (rd_path, items[0][0]) if items else (rd_path,)
    yield Spec(
        "response_deadline",
        "deadline",
        rd_evidence,
        {"date": rd.value.isoformat(), "deadline_type": notice.fields.deadline_type},
        (rd.text,),
    )
    for path, f in by_role.get("hearing_request_deadline", []):
        if isinstance(f, DateField):
            yield _date_spec("hearing_request_deadline", path, f)
    docs = by_role["requested_document"]
    yield Spec(
        "requested_documents",
        "documents",
        tuple(p for p, _ in docs),
        [f.text for _, f in docs],
        tuple(f.text for _, f in docs),
    )
    for qtype, role in AMOUNT_TYPES.items():
        for path, f in by_role.get(role, []):
            yield Spec(qtype, "money", (path,), f"{f.value:.2f}", (f.text,))
    for path, f in by_role["case_number"]:
        yield Spec("case_number", "id", (path,), f.text, (f.text,))
    for path, f in by_role["office_phone"]:
        yield Spec("office_phone", "phone", (path,), str(f.value), (f.text,))
    ssn = notice.recipient.ssn
    if ssn is None:
        yield Spec("ssn", "ssn", (), None, (), forced_reason="not_printed")
    elif ssn.text == ssn.value:
        yield Spec("ssn", "ssn", ("recipient.ssn",), ssn.value, (ssn.text,))
    else:
        yield Spec("ssn", "ssn", ("recipient.ssn",), None, (ssn.text,), forced_reason="ssn_masked")
    if items:
        path, earliest = items[0]
        yield Spec(
            "earliest_item_deadline",
            "date",
            (path, rd_path),
            earliest.value.isoformat(),
            (earliest.text,),
        )
    documents = dict(docs)
    doc_paths = [p for p, _ in docs]
    for path, f in sorted(items, key=lambda pf: pf[1].item or 0):
        if f.item is None:  # pragma: no cover - the schema requires it on item deadlines
            raise TypeError("item_deadline without an item index")
        doc = documents[doc_paths[f.item]]
        yield Spec(
            "item_deadline",
            "date",
            (path,),
            f.value.isoformat(),
            (f.text,),
            params={"document_index": f.item, "document": doc.text},
        )


def _withheld(spec: Spec, notice: Notice) -> tuple[Any, tuple[int, ...]]:
    if spec.type == "ssn" and notice.recipient.ssn is not None:
        ssn = notice.recipient.ssn
        return ssn.value, tuple(sorted({b.page for b in ssn.boxes}))
    if spec.forced_reason == "not_printed":
        return None, ()
    fields = {p: f for p, _, f in notice_fields(notice)}
    pages = {b.page for p in spec.evidence_paths for b in fields[p].boxes}
    return spec.answer, tuple(sorted(pages))


# ------------------------------------------------------------------------- questions


def _ids(item_id: str, spec: Spec, settings: QuestionSettings) -> tuple[str, str]:
    key = f"{item_id}|{spec.type}|{json.dumps(spec.params, sort_keys=True)}"
    digest = hashlib.sha256(key.encode()).hexdigest()
    templates = settings.templates[spec.type]
    text = templates[int(digest[12:20], 16) % len(templates)]
    return "q_" + digest[:12], text.format(**spec.params)


def _distractors(item: Item, spec: Spec, settings: QuestionSettings) -> tuple[Evidence, ...]:
    """Visible fields of the listed roles that would be a *wrong* answer: a field printing the
    same text as the answer is not a distractor."""
    roles = set(settings.distractor_roles[spec.type])
    return tuple(
        _evidence(f)
        for f in item.fields
        if f.role in roles
        and f.path not in spec.evidence_paths
        and f.in_frame != "none"
        and f.text not in spec.answer_text
    )


def _judge(spec: Spec, occ: dict[str, dict[int, list[ItemField]]]) -> tuple[str, list[ItemField]]:
    """(status, evidence lines) for one spec on one image. ``dropped`` for partial lists."""
    statuses = {p: _status(occ.get(p)) for p in spec.evidence_paths}
    if spec.type == "requested_documents":
        if all(s == "answerable" for s in statuses.values()):
            return "answerable", [f for p in spec.evidence_paths for f in _visible_lines(occ[p])]
        if any(s == "answerable" for s in statuses.values()):
            return "dropped", []
        return min(statuses.values(), key=RANK.__getitem__), []
    best = min(statuses.values(), key=RANK.__getitem__) if statuses else "other_page"
    if best != "answerable":
        return best, []
    lines = [
        f
        for p in spec.evidence_paths
        if statuses[p] == "answerable"
        for f in _visible_lines(occ[p])
    ]
    return "answerable", lines


def questions_for(item: Item, notice: Notice, settings: QuestionSettings) -> Generated:
    occ = _occurrences(item)
    image_paths = {k: v.path for k, v in item.images.items()}
    out: list[Question] = []
    dropped: list[dict[str, str]] = []
    for spec in specs_for(notice):
        status, lines = _judge(spec, occ)
        if status == "dropped":
            dropped.append({"item_id": item.item_id, "type": spec.type, "reason": "partial list"})
            continue
        reason: str | None = None if status == "answerable" else status
        if spec.forced_reason is not None and (
            status == "answerable" or spec.forced_reason == "not_printed"
        ):
            reason = spec.forced_reason
        qid, text = _ids(item.item_id, spec, settings)
        answerable = reason is None
        withheld, pages = (None, ()) if answerable else _withheld(spec, notice)
        out.append(
            Question(
                question_id=qid,
                item_id=item.item_id,
                notice_id=item.notice_id,
                split=item.split,
                source=item.source,
                condition=item.condition,
                layout=item.layout,
                image_variant=item.default_image,
                image_path=item.image.path,
                images=image_paths,
                type=spec.type,
                kind=spec.kind,
                params=spec.params,
                question=text,
                answerable=answerable,
                unanswerable_reason=reason,  # type: ignore[arg-type]
                answer=spec.answer if answerable else None,
                answer_text=spec.answer_text if answerable else (),
                evidence=tuple(_evidence(f) for f in lines) if answerable else (),
                distractors=_distractors(item, spec, settings),
                withheld_answer=withheld,
                withheld_pages=pages,
                box_tolerance=item.box_tolerance,
                label_tier=item.label_tier,
            )
        )
    return Generated(out, dropped)
