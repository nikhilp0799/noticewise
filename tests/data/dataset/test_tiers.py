"""Label-quality tiers of real photos: which reasons make a photo value-only, and when a
photo with off boxes is held because a field could sit across the edge of the frame."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from noticewise.data.dataset.build import read_questions, read_splits
from noticewise.data.dataset.schema import Item, Question
from noticewise.data.dataset.tiers import (
    frame_margin_px,
    label_tier,
    max_errors,
    reason_kind,
)
from noticewise.data.photos.config import PhotosConfig
from noticewise.data.photos.ingest import _gate
from noticewise.data.photos.schema import PhotoRecord, Quality
from tests.conftest import REPO_ROOT
from tests.data.dataset.conftest import Built

H = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
OFF = "boxes may be off: markers land 7.07 pt (median) from where the other markers put them"
CURL = "sheet is not flat (fold or crumple): subsets disagree by 53.2 px"


def _field(box: tuple[float, float, float, float], in_frame: str = "full") -> dict[str, Any]:
    x0, y0, x1, y1 = box
    return {
        "path": "fields.dates[0]",
        "role": "notice_date",
        "text": "May 1, 2026",
        "occurrence": 0,
        "line": 0,
        "quad_px": ((x0, y0), (x1, y0), (x1, y1), (x0, y1)),
        "bbox_px": box,
        "in_frame": in_frame,
        "visible_fraction": 1.0 if in_frame == "full" else 0.5,
    }


def _record(**update: Any) -> PhotoRecord:
    record: dict[str, Any] = {
        "photo_id": "ph_0123456789ab",
        "raw_sha256": "a" * 64,
        "source_file": "dim/IMG_1.HEIC",
        "condition": "dim",
        "split": "evaluation",
        "status": "needs_review",
        "reasons": [OFF, CURL],
        "printset_id": "0123abcd",
        "notice_id": "s0-000001",
        "page": 0,
        "page_count": 1,
        "image": {"path": "ph_0123456789ab.jpg", "width": 1000, "height": 800},
        "homography": H,
        "fields": [_field((100.0, 120.0, 300.0, 140.0)), _field((600.0, 500.0, 900.0, 700.0))],
        "quality": {"markers_found": 14, "markers_expected": 14, "hull_coverage": 0.8},
    }
    record.update(update)
    return PhotoRecord.model_validate(record)


def test_every_gate_reason_is_classified(photos_cfg: PhotosConfig) -> None:
    """Each reason the 2B gate writes maps to a kind; only blur is not geometry."""
    s = photos_cfg.ingest
    unchecked = Quality(markers_found=3, markers_expected=14, hull_coverage=0.2)
    bad = Quality(
        markers_found=14,
        markers_expected=14,
        hull_coverage=0.8,
        holdout_median_pt=s.max_holdout_median_pt + 1,
        blur_laplacian_var=s.min_blur_laplacian_var / 2,
        non_planar=True,
        non_planarity_px=120.0,
        ocr_median_cer_normalized=s.max_median_ocr_cer + 0.1,
        fields_in_frame_fraction=s.min_fields_in_frame / 2,
    )
    kinds = {
        r.split(":")[0]: reason_kind(r) for q in (unchecked, bad) for r in _gate(q, photos_cfg)
    }
    assert sorted(kinds.values()) == [
        "box_error",
        "box_error",
        "box_error",
        "framing",
        "other",
        "reading",
    ]
    assert kinds["blurry"] == "other"
    assert reason_kind("only a few of the markers") == "other"  # framing needs its wording
    assert reason_kind("someone dropped it") == "other"


def test_tiers() -> None:
    assert label_tier(_record(status="accepted", reasons=[]), None).tier == "full"
    rejected = _record(
        status="rejected",
        reasons=["no QR code could be read: QR not decoded"],
        fields=[],
        notice_id=None,
        printset_id=None,
        page=None,
        page_count=None,
        image=None,
        homography=None,
    )
    decision = label_tier(rejected, None)
    assert decision.tier == "rejected"
    assert "QR" in decision.why
    assert label_tier(_record(), 38.0).tier == "value_only"
    assert label_tier(_record(reasons=["blurry: Laplacian variance 12.0 < 40"]), 3.0).tier == "held"
    # framing only, boxes accurate: no margin needed and no audit needed
    framing = _record(reasons=["only 62% of fields are fully in frame"])
    assert label_tier(framing, None).tier == "value_only"


def test_off_boxes_need_a_safe_margin() -> None:
    record = _record()
    assert frame_margin_px(record) == 100.0  # left edge of the first field, bottom of the second
    assert label_tier(record, None).why == "box error was never measured (2B audit)"
    near = label_tier(record, 100.0)
    assert near.tier == "held"
    assert "100 px from the frame edge" in near.why
    cut = _record(fields=[_field((0.0, 10.0, 50.0, 30.0), in_frame="partial")])
    assert frame_margin_px(cut) is None
    assert label_tier(cut, 1.0).tier == "held"
    assert frame_margin_px(_record(fields=[])) is None


def test_max_errors() -> None:
    assert max_errors([("a", 1.0), ("b", 3.0), ("a", 4.5), ("a", 2.0)]) == {"a": 4.5, "b": 3.0}


def test_items_and_questions_carry_a_matching_tier(built: Built) -> None:
    items, _ = read_splits(built.out, REPO_ROOT)
    photo = next(i for i in items if i.source == "real_photo").model_dump()
    with pytest.raises(ValidationError, match="full \\(accepted\\) or value_only"):
        Item.model_validate({**photo, "status": "accepted", "label_tier": "value_only"})
    clean = next(i for i in items if i.source == "clean").model_dump()
    with pytest.raises(ValidationError, match="only real photos have a label tier"):
        Item.model_validate({**clean, "label_tier": "full"})
    question = next(q for q in read_questions(built.out) if q.source == "real_photo")
    with pytest.raises(ValidationError, match="carry a label tier"):
        Question.model_validate({**question.model_dump(), "label_tier": None})
