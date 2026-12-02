"""The ground-truth audit: true box error measured against the exact render."""

from __future__ import annotations

import shutil
import statistics
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from noticewise.data.photos.audit import (
    FIELDS_FILE,
    PHOTOS_FILE,
    REPORT_FILE,
    SUMMARY_FILE,
    AuditError,
    audit_photos,
    iou_after_shift,
    noise_check,
)
from noticewise.data.photos.config import PhotosConfig
from noticewise.data.photos.detect import project
from noticewise.data.photos.ingest import GROUND_TRUTH_FILE, IngestResult
from noticewise.data.photos.printset import PrintsetResult
from noticewise.data.photos.schema import PhotoRecord
from noticewise.data.photos.simulate import Distortion, photograph
from tests.data.photos.conftest import SHEET_DPI, Ingest

FLAT = Distortion(
    rotation_deg=3.0, perspective=0.05, blur_sigma=0.7, noise_std=2.0, jpeg_quality=92
)
NOISE_MAX_PX = 1.0  # measured 0.73 px on the real-pilot printset
SHIFT_PT = (2.0, -1.0)
SHIFT_TOLERANCE_PT = 0.15


@pytest.fixture
def ingested(run_ingest: Ingest, sheet_image: Callable[[int], np.ndarray]) -> IngestResult:
    photos = [
        (f"sheet{s}.jpg", photograph(sheet_image(s), SHEET_DPI, FLAT, seed=200 + s).image)
        for s in (1, 4)
    ]
    return run_ingest({"flat_daylight": photos})


def test_simulated_boxes_audit_as_exact(
    record_property: Callable[[str, object], None],
    photos_cfg: PhotosConfig,
    printset: PrintsetResult,
    ingested: IngestResult,
    tmp_path: Path,
) -> None:
    out = tmp_path / "audit"
    result = audit_photos(
        photos_cfg,
        curated=ingested.out,
        printsets=[printset.out],
        out=out,
        with_noise_check=False,
    )
    assert len(result.photos) == 2
    assert len(result.fields) > 20
    errors = [f.error_px for f in result.fields]
    record_property("audit_error_px", {"median": statistics.median(errors), "max": max(errors)})
    assert max(errors) < NOISE_MAX_PX
    assert min(f.iou for f in result.fields) > 0.95
    assert result.summary["all"]["iou"]["at_least"]["0.5"] == 1.0
    assert result.summary["noise_check"] is None
    assert result.summary["by_split"]["evaluation"]["fields"] == len(result.fields)
    lines = (out / FIELDS_FILE).read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(result.fields)
    assert len((out / PHOTOS_FILE).read_text(encoding="utf-8").splitlines()) == 2
    assert (out / SUMMARY_FILE).is_file()
    report = (out / REPORT_FILE).read_text(encoding="utf-8")
    assert "## Per photo" in report
    assert result.photos[0].photo_id in report


def _shifted(record: PhotoRecord, shift_pt: tuple[float, float]) -> PhotoRecord:
    """The record as if ingest had fitted a homography off by ``shift_pt`` on the sheet."""
    assert record.homography is not None
    true = np.array(record.homography)
    move = np.array([[1, 0, shift_pt[0]], [0, 1, shift_pt[1]], [0, 0, 1]], dtype=np.float64)
    wrong = true @ move
    inverse = np.linalg.inv(true)
    fields = []
    for f in record.fields:
        box_pt = project(inverse, np.array(f.quad_px))
        quad = tuple(tuple(float(v) for v in p) for p in project(wrong, box_pt))
        fields.append(f.model_copy(update={"quad_px": quad}))
    return record.model_copy(
        update={
            "homography": tuple(tuple(float(v) for v in row) for row in wrong),
            "fields": tuple(fields),
        }
    )


def test_audit_recovers_a_known_box_shift(
    photos_cfg: PhotosConfig, printset: PrintsetResult, ingested: IngestResult, tmp_path: Path
) -> None:
    curated = tmp_path / "curated-shifted"
    shutil.copytree(ingested.out, curated)
    records = [_shifted(r, SHIFT_PT) for r in ingested.records]
    (curated / GROUND_TRUTH_FILE).write_text(
        "".join(r.model_dump_json() + "\n" for r in records), encoding="utf-8"
    )
    result = audit_photos(
        photos_cfg,
        curated=curated,
        printsets=[printset.out],
        out=tmp_path / "audit",
        with_noise_check=False,
    )
    # boxes drawn 2 pt right and 1 pt up: the text sits 2 pt left of and 1 pt below them
    dx = statistics.median(f.dx_pt for f in result.fields)
    dy = statistics.median(f.dy_pt for f in result.fields)
    assert dx == pytest.approx(-SHIFT_PT[0], abs=SHIFT_TOLERANCE_PT)
    assert dy == pytest.approx(-SHIFT_PT[1], abs=SHIFT_TOLERANCE_PT)
    assert all(f.iou < 1 for f in result.fields)


def test_noise_check_measures_the_audit_floor(
    record_property: Callable[[str, object], None],
    photos_cfg: PhotosConfig,
    printset: PrintsetResult,
    tmp_path: Path,
) -> None:
    noise = noise_check(photos_cfg, printset.out, tmp_path)
    record_property("audit_noise_px", noise["error_px"])
    assert noise["photos"] == 4
    assert noise["fields"] > 20
    assert noise["error_px"]["max"] < NOISE_MAX_PX


def test_audit_errors(photos_cfg: PhotosConfig, ingested: IngestResult, tmp_path: Path) -> None:
    with pytest.raises(AuditError, match="run data ingest-photos first"):
        audit_photos(photos_cfg, curated=tmp_path / "none", printsets=[tmp_path])
    with pytest.raises(AuditError, match="not found; pass --printset"):
        audit_photos(photos_cfg, curated=ingested.out, printsets=[tmp_path])


def test_iou_after_shift() -> None:
    assert iou_after_shift(10, 10, 0, 0) == 1.0
    assert iou_after_shift(10, 10, 10, 0) == 0.0
    assert iou_after_shift(10, 10, 5, 0) == pytest.approx(1 / 3)
    assert iou_after_shift(0, 0, 0, 0) == 0.0
