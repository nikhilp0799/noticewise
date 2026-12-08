"""Scoring rows, aggregate metrics, bootstrap intervals, risk-coverage and calibration.

Definitions (plan section 6 and change C1):

- **deadline questions:** every question of kind ``date`` or ``deadline``;
- **stated:** an answer that is not an abstention (the user would hear it);
- **wrong deadlines stated:** deadline questions with a stated answer that is not correct
  (``wrong``, ``unsupported`` or ``invalid``) over all deadline questions. No confidence
  threshold enters it;
- **accuracy:** mean credit over answerable questions (a document list earns its F1);
- **dangerous rate:** dangerous outcomes over deadline questions (2C rule: wrong or
  unsupported dates, and postmarked-by answered for received-by);
- **selective risk (deadlines):** wrong deadlines stated over deadlines stated;
- **confidently wrong** (secondary): wrong or unsupported deadlines with confidence at
  least the threshold, over deadline questions;
- **box IoU:** for correct answers with a box, the best IoU against one printed
  occurrence of the evidence (all evidence for a document list).

Intervals resample *notices* with replacement (pages and questions of one notice are not
independent) and take the percentile interval.
"""

from __future__ import annotations

import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any, Final

from noticewise.data.dataset.schema import Evidence, Question
from noticewise.evals.answering import answer
from noticewise.evals.answers import DATE_KINDS, OUTCOMES, Score, score
from noticewise.vision.schema import Box, Extraction

IOU_HIT: Final = 0.5
CALIBRATION_BINS: Final = 10
RISK_COVERAGE_STEPS: Final = 100
STATED_WRONG: Final = frozenset({"wrong", "unsupported", "invalid"})
SOURCE_LABELS: Final = {
    "clean": "clean",
    "real_photo": "real photo",
    "simulated": "simulated photo (synthetic)",
}


@dataclass(frozen=True)
class Row:
    """One scored question."""

    question_id: str
    item_id: str
    notice_id: str
    split: str
    source: str
    condition: str
    layout: str
    type: str
    kind: str
    answerable: bool
    unanswerable_reason: str | None
    prediction: Any
    confidence: float | None
    outcome: str
    dangerous: bool
    credit: float
    date_ok: bool | None
    type_ok: bool | None
    iou: float | None
    box: Box | None

    @property
    def stated(self) -> bool:
        return self.prediction is not None

    @property
    def deadline(self) -> bool:
        return self.kind in DATE_KINDS

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Row:
        box = data.get("box")
        return cls(**{**data, "box": None if box is None else tuple(box)})


@dataclass(frozen=True)
class ItemRow:
    """One extracted image: the cost side."""

    item_id: str
    notice_id: str
    split: str
    source: str
    condition: str
    layout: str
    schema_valid: bool
    prompt_tokens: int
    generation_tokens: int
    image_tokens: int | None
    peak_memory_gb: float | None
    latency_s: float
    page_found: bool | None
    corner_error_px: float | None
    unsupported_by_text: int

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


# ------------------------------------------------------------------------- scoring


def iou(a: Box, b: Box) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return round(inter / union, 4) if union > 0 else 0.0


def _union(evidence: Iterable[Evidence]) -> Box | None:
    boxes = [e.bbox_px for e in evidence]
    if not boxes:
        return None
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def evidence_iou(question: Question, box: Box | None) -> float | None:
    if box is None or not question.evidence:
        return None
    if question.type == "requested_documents":
        whole = _union(question.evidence)
        return None if whole is None else iou(box, whole)
    occurrences: dict[tuple[str, int], list[Evidence]] = defaultdict(list)
    for e in question.evidence:
        occurrences[(e.path, e.occurrence)].append(e)
    scores = [iou(box, u) for lines in occurrences.values() if (u := _union(lines)) is not None]
    return max(scores) if scores else None


def score_one(question: Question, extraction: Extraction) -> Row:
    ans = answer(question, extraction)
    s: Score = score(question.kind, question.answer, question.answerable, ans.prediction)
    return Row(
        question_id=question.question_id,
        item_id=question.item_id,
        notice_id=question.notice_id,
        split=question.split,
        source=question.source,
        condition=question.condition,
        layout=question.layout,
        type=question.type,
        kind=question.kind,
        answerable=question.answerable,
        unanswerable_reason=question.unanswerable_reason,
        prediction=ans.prediction,
        confidence=ans.confidence,
        outcome=s.outcome,
        dangerous=s.dangerous,
        credit=s.credit,
        date_ok=s.parts.get("date"),
        type_ok=s.parts.get("deadline_type"),
        iou=evidence_iou(question, ans.box) if question.answerable else None,
        box=ans.box,
    )


def with_policy(row: Row, tau: float) -> Row:
    """The row under the abstention policy: a stated answer with confidence below ``tau``
    becomes "insufficient evidence"."""
    if not row.stated or tau <= 0:
        return row
    if row.confidence is not None and row.confidence >= tau:
        return row
    return replace(
        row,
        prediction=None,
        outcome="missed" if row.answerable else "abstained",
        dangerous=False,
        credit=0.0 if row.answerable else 1.0,
        date_ok=None,
        type_ok=None,
        iou=None,
        box=None,
    )


def apply_policy(rows: Iterable[Row], tau: float) -> list[Row]:
    return [with_policy(r, tau) for r in rows]


# ------------------------------------------------------------------------- aggregates

RatioParts = tuple[float, float]
RowMetric = Callable[[Sequence[Row]], RatioParts]


def _wrong_stated(r: Row) -> bool:
    return r.deadline and r.stated and r.outcome in STATED_WRONG


def ratio_metrics(confident: float) -> dict[str, RowMetric]:
    """Every rate as (numerator, denominator) over rows, so notices can be resampled."""

    def count(pred: Callable[[Row], bool], den: Callable[[Row], bool]) -> RowMetric:
        def parts(rows: Sequence[Row]) -> RatioParts:
            return float(sum(pred(r) for r in rows)), float(sum(den(r) for r in rows))

        return parts

    def accuracy(rows: Sequence[Row]) -> RatioParts:
        answerable = [r for r in rows if r.answerable]
        return sum(r.credit for r in answerable), float(len(answerable))

    return {
        "wrong_deadlines_stated": count(_wrong_stated, lambda r: r.deadline),
        "deadline_accuracy": count(
            lambda r: r.deadline and r.answerable and r.outcome == "correct",
            lambda r: r.deadline and r.answerable,
        ),
        "accuracy": accuracy,
        "exact_accuracy": count(
            lambda r: r.answerable and r.outcome == "correct", lambda r: r.answerable
        ),
        "dangerous_rate": count(lambda r: r.dangerous, lambda r: r.deadline),
        "abstention_rate": count(lambda r: not r.stated, lambda _r: True),
        "missed_rate": count(lambda r: r.outcome == "missed", lambda r: r.answerable),
        "unsupported_rate": count(lambda r: r.outcome == "unsupported", lambda r: not r.answerable),
        "abstention_recall": count(lambda r: r.outcome == "abstained", lambda r: not r.answerable),
        "invalid_rate": count(lambda r: r.outcome == "invalid", lambda _r: True),
        "deadline_selective_risk": count(_wrong_stated, lambda r: r.deadline and r.stated),
        "deadline_coverage": count(lambda r: r.deadline and r.stated, lambda r: r.deadline),
        "confidently_wrong": count(
            lambda r: (
                r.deadline
                and r.outcome in ("wrong", "unsupported")
                and r.confidence is not None
                and r.confidence >= confident
            ),
            lambda r: r.deadline,
        ),
        "deadline_type_wrong": count(
            lambda r: r.type == "response_deadline" and r.date_ok is True and r.type_ok is False,
            lambda r: r.type == "response_deadline" and r.answerable,
        ),
        "box_hit_rate": count(
            lambda r: r.outcome == "correct" and r.iou is not None and r.iou >= IOU_HIT,
            lambda r: r.outcome == "correct" and r.iou is not None,
        ),
    }


def _rate(parts: RatioParts) -> float | None:
    num, den = parts
    return round(num / den, 4) if den else None


def summarize(rows: Sequence[Row], confident: float) -> dict[str, Any]:
    out: dict[str, Any] = {name: _rate(fn(rows)) for name, fn in ratio_metrics(confident).items()}
    ious = [r.iou for r in rows if r.outcome == "correct" and r.iou is not None]
    outcomes = Counter(r.outcome for r in rows)
    out |= {
        "questions": len(rows),
        "answerable": sum(r.answerable for r in rows),
        "deadline_questions": sum(r.deadline for r in rows),
        "notices": len({r.notice_id for r in rows}),
        "items": len({r.item_id for r in rows}),
        "outcomes": {o: outcomes[o] for o in OUTCOMES},
        "dangerous": sum(r.dangerous for r in rows),
        "wrong_deadlines_stated_count": sum(_wrong_stated(r) for r in rows),
        "iou_median": round(statistics.median(ious), 4) if ious else None,
    }
    return out


def summarize_items(items: Sequence[ItemRow]) -> dict[str, Any]:
    def med(values: list[float]) -> float | None:
        return round(statistics.median(values), 3) if values else None

    peaks = [i.peak_memory_gb for i in items if i.peak_memory_gb is not None]
    tokens = [float(i.image_tokens) for i in items if i.image_tokens is not None]
    found = [i.page_found for i in items if i.page_found is not None]
    corners = [i.corner_error_px for i in items if i.corner_error_px is not None]
    return {
        "items": len(items),
        "schema_valid_rate": _rate((sum(i.schema_valid for i in items), len(items))),
        "mean_input_tokens": round(statistics.fmean(i.prompt_tokens for i in items), 1)
        if items
        else None,
        "median_generation_tokens": med([float(i.generation_tokens) for i in items]),
        "image_tokens_median": med(tokens),
        "peak_memory_gb_max": max(peaks) if peaks else None,
        "page_found_rate": _rate((sum(found), len(found))),
        "corner_error_px_median": med(corners),
        "unsupported_by_text": sum(i.unsupported_by_text for i in items),
    }


def group(rows: Iterable[Row], *keys: str) -> dict[tuple[str, ...], list[Row]]:
    out: dict[tuple[str, ...], list[Row]] = defaultdict(list)
    for r in rows:
        out[tuple(str(getattr(r, k)) for k in keys)].append(r)
    return dict(sorted(out.items()))


# ------------------------------------------------------------------------- bootstrap


def bootstrap_interval(
    by_notice: dict[str, RatioParts],
    *,
    resamples: int,
    seed: int,
    level: float,
) -> tuple[float | None, float | None]:
    """Percentile interval of sum(num) / sum(den) over notices resampled with replacement."""
    notices = sorted(by_notice)
    if not notices:
        return None, None
    rng = random.Random(seed)  # noqa: S311 - resampling, not security
    values = []
    for _ in range(resamples):
        num = den = 0.0
        for _ in notices:
            n, d = by_notice[notices[rng.randrange(len(notices))]]
            num += n
            den += d
        if den:
            values.append(num / den)
    if not values:
        return None, None
    values.sort()
    tail = (1 - level) / 2
    lo = values[int(tail * (len(values) - 1))]
    hi = values[round((1 - tail) * (len(values) - 1))]
    return round(lo, 4), round(hi, 4)


def per_notice(rows: Sequence[Row], metric: RowMetric) -> dict[str, RatioParts]:
    grouped: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        grouped[r.notice_id].append(r)
    return {n: metric(rs) for n, rs in grouped.items()}


def with_interval(
    rows: Sequence[Row], name: str, *, confident: float, resamples: int, seed: int, level: float
) -> dict[str, float | None]:
    metric = ratio_metrics(confident)[name]
    lo, hi = bootstrap_interval(
        per_notice(rows, metric), resamples=resamples, seed=seed, level=level
    )
    return {"value": _rate(metric(rows)), "lo": lo, "hi": hi}


# ------------------------------------------------------------------------- curves


def risk_coverage(rows: Sequence[Row]) -> list[dict[str, float | int | None]]:
    """Deadline answers kept when abstaining below each confidence threshold."""
    deadline = [r for r in rows if r.deadline]
    out: list[dict[str, float | int | None]] = []
    for step in range(RISK_COVERAGE_STEPS + 1):
        tau = step / RISK_COVERAGE_STEPS
        kept = [with_policy(r, tau) for r in deadline]
        stated = [r for r in kept if r.stated]
        wrong = sum(_wrong_stated(r) for r in stated)
        out.append(
            {
                "tau": tau,
                "stated": len(stated),
                "coverage": _rate((len(stated), len(deadline))),
                "risk": _rate((wrong, len(stated))),
                "wrong_deadlines_stated": _rate((wrong, len(deadline))),
            }
        )
    return out


def calibration(rows: Sequence[Row], bins: int = CALIBRATION_BINS) -> dict[str, Any]:
    """Reliability table and expected calibration error over every stated answer."""
    stated = [r for r in rows if r.stated and r.confidence is not None]
    table = []
    ece = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        members = [
            r
            for r in stated
            if r.confidence is not None
            and (lo <= r.confidence < hi or (b == bins - 1 and r.confidence == 1.0))
        ]
        if not members:
            table.append({"lo": lo, "hi": hi, "n": 0, "confidence": None, "accuracy": None})
            continue
        conf = statistics.fmean(r.confidence or 0.0 for r in members)
        acc = statistics.fmean(r.outcome == "correct" for r in members)
        ece += len(members) / len(stated) * abs(acc - conf)
        table.append(
            {
                "lo": lo,
                "hi": hi,
                "n": len(members),
                "confidence": round(conf, 4),
                "accuracy": round(acc, 4),
            }
        )
    return {"stated": len(stated), "ece": round(ece, 4) if stated else None, "bins": table}


def choose_tau(rows: Sequence[Row], grid: Sequence[float], target: float) -> tuple[float, str]:
    """The smallest tau whose deadline selective risk is at most ``target`` (change C1)."""
    risks = []
    for tau in grid:
        kept = apply_policy([r for r in rows if r.deadline], tau)
        stated = [r for r in kept if r.stated]
        risk = sum(_wrong_stated(r) for r in stated) / len(stated) if stated else 0.0
        risks.append((tau, risk, len(stated)))
        if risk <= target:
            return tau, f"val deadline selective risk {risk:.4f} at tau {tau} (target {target})"
    tau, risk, _ = min(risks, key=lambda t: (t[1], t[0]))
    return tau, (
        f"no tau reached the target {target}; lowest val deadline selective risk "
        f"{risk:.4f} at tau {tau}"
    )
