"""The worst failures of a run, with crops and rule-suggested causes (plan section 7).

Failures are ranked dangerous first, then by higher confidence, then wrong before the
other outcomes, at most three per notice. Each gets a crop around its evidence and its
predicted box and a list of suggested causes; the causes are reviewed by hand in the
report, and any change is marked there. A values-only photo (data/dataset/tiers.py) gets
no truth box in its crop: its mapped boxes are off the text.

Causes (A = pipeline A only):

- ``schema_or_format``: the output was not the schema's JSON, or the value would not
  normalise;
- ``cross_page_answer``: a question whose answer is on another page was answered (the
  note says whether it equals the withheld answer);
- ``wrong_field_chosen``: the prediction equals one of the question's distractors (for a
  deadline, its date);
- ``wrong_deadline_type``: right date, received-by and postmarked-by confused;
- ``abstained_on_legible``: a miss on a field that is fully in the image;
- ``reading_failure``: a near miss (character error at most 0.3, labelled OCR misread for A
  and visual misread for B; an exact read is not one) that is not another printed field,
  or for A the oracle-text row answers the same question on the clean render of the same
  page (change C3);
- ``field_choice_independent_of_reading`` (A): the oracle-text row gives the same wrong
  value on the clean render of the same page;
- ``hallucinated_value``: the value (for a deadline, its date) is printed in no field of the
  page;
- ``preprocessing_failure`` (A): a photo whose page was not found, or found with a corner
  error above 20 px.
"""

from __future__ import annotations

import difflib
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from PIL import Image, ImageDraw, ImageOps

from noticewise.data.dataset.schema import Item, Question
from noticewise.evals.answers import InvalidAnswerError, normalize
from noticewise.evals.metrics import ItemRow, Row
from noticewise.vision.schema import Box, Extraction

WORST: Final = 20
PER_NOTICE: Final = 3
NEAR_MISS_CER: Final = 0.3
CORNER_LIMIT_PX: Final = 20.0
CROP_PAD: Final = 40
CROP_MAX_W: Final = 600
CROP_QUALITY: Final = 80


@dataclass(frozen=True)
class Failure:
    row: Row
    causes: tuple[str, ...]
    notes: tuple[str, ...]
    crop: str | None


def rank_key(row: Row) -> tuple[bool, float, bool, str]:
    return (not row.dangerous, -(row.confidence or 0.0), row.outcome != "wrong", row.question_id)


def worst(rows: Sequence[Row], n: int = WORST, per_notice: int = PER_NOTICE) -> list[Row]:
    failures = sorted((r for r in rows if r.outcome not in ("correct", "abstained")), key=rank_key)
    out: list[Row] = []
    seen: Counter[str] = Counter()
    for r in failures:
        if seen[r.notice_id] >= per_notice:
            continue
        seen[r.notice_id] += 1
        out.append(r)
        if len(out) == n:
            break
    return out


def _canon(kind: str, value: Any) -> str | None:
    try:
        return json.dumps(normalize(kind, value), sort_keys=True, default=list)  # type: ignore[arg-type]
    except (InvalidAnswerError, TypeError, ValueError):
        return None


def _printed_key(kind: str, value: Any) -> str | None:
    """A value compared with printed text: a deadline answer is a date plus a deadline type,
    and only its date can be printed (a distractor or a line of the page is a plain date)."""
    if kind == "deadline":
        return _canon("date", value.get("date") if isinstance(value, dict) else value)
    return _canon(kind, value)


def _text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("date", ""))
    if isinstance(value, list):
        return "; ".join(map(str, value))
    return "" if value is None else str(value)


def cer(a: str, b: str) -> float:
    a, b = " ".join(a.lower().split()), " ".join(b.lower().split())
    if not b:
        return 1.0
    return round(1 - difflib.SequenceMatcher(None, a, b).ratio(), 4)


OracleKey = tuple[str, int, str, str]


def oracle_key(row: Row, question: Question, page: int) -> OracleKey:
    """The same question about the same page, whichever image of it was read."""
    return (row.notice_id, page, row.type, json.dumps(question.params, sort_keys=True))


def causes_for(
    row: Row,
    question: Question,
    extraction: Extraction,
    item_row: ItemRow | None,
    pipeline: str,
    oracle: dict[OracleKey, Row],
    page: int,
    page_texts: Sequence[str],
) -> tuple[list[str], list[str]]:
    causes: list[str] = []
    notes: list[str] = []
    pred = _canon(row.kind, row.prediction) if row.stated else None
    shown = _printed_key(row.kind, row.prediction) if row.stated else None
    if not extraction.schema_valid or row.outcome == "invalid":
        causes.append("schema_or_format")
    if not row.answerable and row.stated:
        causes.append(
            "cross_page_answer"
            if row.unanswerable_reason == "other_page"
            else "answered_unanswerable"
        )
        same = pred is not None and pred == _canon(row.kind, question.withheld_answer)
        notes.append(f"equals the withheld answer: {same}")
    if row.stated and shown is not None:
        distractors = {_printed_key(row.kind, d.text) for d in question.distractors}
        if shown in distractors:
            causes.append("wrong_field_chosen")
    if row.type == "response_deadline" and row.date_ok and not row.type_ok:
        causes.append("wrong_deadline_type")
    if row.outcome == "missed":
        causes.append("abstained_on_legible")
    truth = " ".join(question.answer_text)
    if (
        row.stated
        and row.answerable
        and truth
        and "wrong_field_chosen" not in causes  # another printed field, not a misread
        and 0 < cer(_text(row.prediction), truth) <= NEAR_MISS_CER  # the same text read right
    ):
        causes.append("reading_failure")
        notes.append(("OCR" if pipeline == "ocr_llm" else "visual") + " near miss")
    reference = oracle.get(oracle_key(row, question, page))
    if pipeline == "ocr_llm" and reference is not None:
        if reference.outcome == "correct" and "reading_failure" not in causes:
            causes.append("reading_failure")
            notes.append("the oracle text answers it on the clean render")
        elif reference.stated and _canon(row.kind, reference.prediction) == pred:
            causes.append("field_choice_independent_of_reading")
    if row.stated and shown is not None and row.outcome != "correct":
        printed = {_printed_key(row.kind, t) for t in page_texts}
        if shown not in printed and "reading_failure" not in causes:
            causes.append("hallucinated_value")
    if pipeline == "ocr_llm" and item_row is not None and item_row.source != "clean":
        err = item_row.corner_error_px
        if item_row.page_found is False or (err is not None and err > CORNER_LIMIT_PX):
            causes.append("preprocessing_failure")
    return causes or ["unexplained"], notes


TRUTH_COLOR: Final = (0, 160, 0)
PREDICTION_COLOR: Final = (220, 0, 0)


def crop(image: Path, truth: Box | None, prediction: Box | None, out: Path) -> None:
    """The page around both boxes: truth in green, prediction in red. Either may be
    missing (unanswerable or values-only questions have no truth box to draw)."""
    with Image.open(image) as img:
        page = ImageOps.exif_transpose(img).convert("RGB")
    boxes = [b for b in (truth, prediction) if b is not None]
    if boxes:
        x0 = max(0, int(min(b[0] for b in boxes)) - CROP_PAD)
        y0 = max(0, int(min(b[1] for b in boxes)) - CROP_PAD)
        x1 = min(page.width, int(max(b[2] for b in boxes)) + CROP_PAD)
        y1 = min(page.height, int(max(b[3] for b in boxes)) + CROP_PAD)
    else:
        x0, y0, x1, y1 = 0, 0, page.width, page.height
    draw = ImageDraw.Draw(page)
    if truth is not None:
        draw.rectangle(truth, outline=TRUTH_COLOR, width=4)
    if prediction is not None:
        draw.rectangle(prediction, outline=PREDICTION_COLOR, width=4)
    region = page.crop((x0, y0, max(x1, x0 + 1), max(y1, y0 + 1)))
    if region.width > CROP_MAX_W:
        region = region.resize(
            (CROP_MAX_W, max(1, round(region.height * CROP_MAX_W / region.width)))
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    region.save(out, "JPEG", quality=CROP_QUALITY)


def analyse(
    rows: Sequence[Row],
    questions: dict[str, Question],
    extractions: dict[str, Extraction],
    items: dict[str, Item],
    item_rows: dict[str, ItemRow],
    pipeline: str,
    oracle_rows: Sequence[Row],
    root: Path,
    crops_dir: Path | None,
    *,
    n: int = WORST,
) -> list[Failure]:
    oracle = {
        oracle_key(r, questions[r.question_id], items[r.item_id].page): r
        for r in oracle_rows
        if r.question_id in questions and r.item_id in items
    }
    out = []
    for rank, row in enumerate(worst(rows, n), start=1):
        q = questions[row.question_id]
        item = items[row.item_id]
        texts = [f.text for f in item.fields]
        causes, notes = causes_for(
            row,
            q,
            extractions[row.item_id],
            item_rows.get(row.item_id),
            pipeline,
            oracle,
            item.page,
            texts,
        )
        path = None
        value_only = q.label_tier == "value_only"
        if value_only:
            notes.append("values-only photo: no truth box drawn")
        if crops_dir is not None:
            evidence = [] if value_only else [e.bbox_px for e in q.evidence]
            union = (
                (
                    min(b[0] for b in evidence),
                    min(b[1] for b in evidence),
                    max(b[2] for b in evidence),
                    max(b[3] for b in evidence),
                )
                if evidence
                else None
            )
            name = f"{pipeline}_{rank:02d}_{row.question_id}.jpg"
            crop(root / q.image_path, union, row.box, crops_dir / name)
            path = name
        out.append(Failure(row, tuple(causes), tuple(notes), path))
    return out
