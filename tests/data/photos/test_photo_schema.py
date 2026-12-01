"""PhotoRecord status rules: what accepted, needs-review and rejected records must carry."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from noticewise.data.photos.schema import PhotoRecord

QUAD = ((0.0, 0.0), (10.0, 0.0), (10.0, 5.0), (0.0, 5.0))
H = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def _base(**update: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "photo_id": "ph_0123456789ab",
        "raw_sha256": "a" * 64,
        "source_file": "dim/IMG_1.HEIC",
        "condition": "dim",
        "split": "evaluation",
        "status": "accepted",
        "printset_id": "0123abcd",
        "notice_id": "s0-000001",
        "page": 0,
        "page_count": 1,
        "image": {"path": "ph_0123456789ab.jpg", "width": 100, "height": 80},
        "homography": H,
        "fields": [
            {
                "path": "fields.dates[0]",
                "role": "notice_date",
                "text": "May 1, 2026",
                "occurrence": 0,
                "line": 0,
                "quad_px": QUAD,
                "bbox_px": (0.0, 0.0, 10.0, 5.0),
                "in_frame": "full",
                "visible_fraction": 1.0,
            }
        ],
        "quality": {"markers_found": 14, "markers_expected": 14, "hull_coverage": 0.8},
    }
    record.update(update)
    return record


def test_valid_records() -> None:
    assert PhotoRecord.model_validate(_base()).status == "accepted"
    review = PhotoRecord.model_validate(_base(status="needs_review", reasons=["blurry"]))
    assert review.reasons == ("blurry",)
    rejected = _base(
        status="rejected", reasons=["QR checksum mismatch"], fields=[], homography=None
    )
    assert PhotoRecord.model_validate(rejected).fields == ()


@pytest.mark.parametrize(
    ("update", "message"),
    [
        ({"status": "rejected", "fields": []}, "at least one reason"),
        ({"status": "rejected", "reasons": ["x"]}, "has no mapped fields"),
        ({"homography": None}, "3x3 homography"),
        ({"homography": H[:2]}, "3x3 homography"),
        ({"notice_id": None}, "identity and image"),
        ({"status": "needs_review"}, "needs-review photo needs"),
        ({"photo_id": "IMG_0001"}, "should match pattern"),
        ({"split": "train"}, "Input should be"),
        ({"surprise": 1}, "Extra inputs are not permitted"),
    ],
)
def test_invalid_records(update: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        PhotoRecord.model_validate(_base(**update))
