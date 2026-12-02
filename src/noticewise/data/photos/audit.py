"""Audit photo ground truth against the printed page: the *true* error of every field box.

Ingest maps each field box into a photo through one homography fitted to the margin
markers. On real paper that mapping is not exact (a sheet with lifted, curled edges is not
a plane), and the ingest gates only see the markers. The audit measures the boxes
themselves: for every field fully in frame, the field region plus padding is cut out of
the photo through the recorded homography and aligned, by phase correlation, with the
same region of ``printset.pdf`` rendered exactly. The shift between them is where the
printed text really sits relative to its box. From it come the error (points on the sheet,
pixels in the photo) and the IoU of the recorded box with the box moved onto the text.

The measurement has noise of its own. ``noise_check`` measures it on simulated photos of
flat sheets, whose true box error is about 0.05 px, so every report carries the floor below
which differences mean nothing. The audit never changes the ground truth.
"""

from __future__ import annotations

import json
import statistics
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import cv2
import numpy as np

from noticewise.data.photos.config import POINTS_PER_IN, PhotosConfig
from noticewise.data.photos.detect import project
from noticewise.data.photos.ingest import GROUND_TRUTH_FILE, discover_printsets, ingest_photos
from noticewise.data.photos.load import save_clean_jpeg
from noticewise.data.photos.printset import PRINT_GT_FILE
from noticewise.data.photos.schema import FieldAudit, PhotoAudit, PhotoRecord, PrintNotice
from noticewise.data.photos.simulate import VARIANTS, photograph, render_sheet

RENDER_DPI: Final = 300
PAD_PT: Final = 8.0  # context around each box; shifts up to this size can be measured
MIN_RESPONSE: Final = 0.15  # phase-correlation peak below which a shift is not trusted
MIN_CROP_PX: Final = 16
IOU_BARS: Final = (0.5, 0.75, 0.9)
PERCENTILE: Final = 95
NOISE_SHEETS: Final = (1, 2)
NOISE_VARIANTS: Final = ("mild_tilt", "strong_perspective")
NOISE_JPEG_QUALITY: Final = 92
FIELDS_FILE: Final = "audit_fields.jsonl"
PHOTOS_FILE: Final = "audit_photos.jsonl"
SUMMARY_FILE: Final = "audit_summary.json"
REPORT_FILE: Final = "audit.md"


class AuditError(Exception):
    """The audit could not run (no ingest output, missing printset, ...)."""


@dataclass(frozen=True)
class AuditResult:
    out: Path
    photos: list[PhotoAudit]
    fields: list[FieldAudit]
    summary: dict[str, Any]


# ------------------------------------------------------------------------- measurement


def local_scale(matrix: np.ndarray, x_pt: float, y_pt: float) -> float:
    """Photo pixels per sheet point at a sheet position (root of the Jacobian determinant)."""
    p = project(matrix, np.array([[x_pt, y_pt], [x_pt + 1, y_pt], [x_pt, y_pt + 1]]))
    jacobian = np.column_stack([p[1] - p[0], p[2] - p[0]])
    return float(np.sqrt(abs(np.linalg.det(jacobian))))


def _photo_crop(
    gray: np.ndarray, matrix: np.ndarray, origin_px: tuple[int, int], size: tuple[int, int]
) -> np.ndarray:
    """The photo resampled onto the render's pixel grid for one region.

    Render pixel (i, j) covers [i, i+1) / scale points, so its centre is at (i + 0.5) / scale;
    the photo is sampled at exactly those points.
    """
    scale = RENDER_DPI / POINTS_PER_IN
    (i0, j0), (w, h) = origin_px, size
    x0, y0 = (i0 + 0.5) / scale, (j0 + 0.5) / scale
    x1, y1 = x0 + w / scale, y0 + h / scale
    src = project(matrix, np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])).astype(np.float32)
    dst = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
    warp = cv2.getPerspectiveTransform(src, dst)
    out = cv2.warpPerspective(gray, warp, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)
    return np.asarray(out, dtype=np.float32)


def _standardise(a: np.ndarray) -> np.ndarray:
    a = a - a.mean()
    return np.asarray(a / (a.std() + 1e-6), dtype=np.float32)


def measure_shift(
    gray: np.ndarray, matrix: np.ndarray, reference: np.ndarray, box_pt: tuple[float, ...]
) -> tuple[float, float, float] | None:
    """(dx, dy) in sheet points of the photo's text relative to the render, and the peak.

    ``reference`` is the sheet rendered at ``RENDER_DPI`` as float grey; ``box_pt`` is the
    field box on the sheet. None when the padded box leaves the sheet render.
    """
    scale = RENDER_DPI / POINTS_PER_IN
    x0, y0, x1, y1 = box_pt
    i0, j0 = int((x0 - PAD_PT) * scale), int((y0 - PAD_PT) * scale)
    w, h = int((x1 - x0 + 2 * PAD_PT) * scale), int((y1 - y0 + 2 * PAD_PT) * scale)
    rows, cols = reference.shape
    if i0 < 0 or j0 < 0 or i0 + w > cols or j0 + h > rows or min(w, h) < MIN_CROP_PX:
        return None
    ref = reference[j0 : j0 + h, i0 : i0 + w]
    photo = _photo_crop(gray, matrix, (i0, j0), (w, h))
    window = cv2.createHanningWindow((w, h), cv2.CV_32F)
    (dx, dy), response = cv2.phaseCorrelate(_standardise(ref), _standardise(photo), window)
    return float(dx) / scale, float(dy) / scale, float(response)


def iou_after_shift(width: float, height: float, dx: float, dy: float) -> float:
    """IoU of a box with the same box moved by (dx, dy)."""
    inter = max(width - abs(dx), 0.0) * max(height - abs(dy), 0.0)
    union = 2 * width * height - inter
    return inter / union if union > 0 else 0.0


def audit_record(
    record: PhotoRecord, gray: np.ndarray, reference: np.ndarray
) -> tuple[PhotoAudit, list[FieldAudit]]:
    """Measure every fully-in-frame field box of one placed photo."""
    if record.homography is None:
        raise AuditError(f"{record.photo_id} has no homography")
    matrix = np.array(record.homography, dtype=np.float64)
    inverse = np.linalg.inv(matrix)
    fields: list[FieldAudit] = []
    unmeasured = 0
    for f in record.fields:
        if f.in_frame != "full":
            continue
        quad_pt = project(inverse, np.array(f.quad_px, dtype=np.float64))
        (x0, y0), (x1, y1) = quad_pt.min(axis=0), quad_pt.max(axis=0)
        shift = measure_shift(gray, matrix, reference, (x0, y0, x1, y1))
        if shift is None or shift[2] < MIN_RESPONSE:
            unmeasured += 1
            continue
        dx, dy, response = shift
        error_pt = float(np.hypot(dx, dy))
        fields.append(
            FieldAudit(
                photo_id=record.photo_id,
                path=f.path,
                role=f.role,
                occurrence=f.occurrence,
                line=f.line,
                dx_pt=round(dx, 3),
                dy_pt=round(dy, 3),
                error_pt=round(error_pt, 3),
                error_px=round(error_pt * local_scale(matrix, (x0 + x1) / 2, (y0 + y1) / 2), 2),
                iou=round(iou_after_shift(x1 - x0, y1 - y0, dx, dy), 4),
                response=round(response, 3),
            )
        )
    pt = [a.error_pt for a in fields]
    px = [a.error_px for a in fields]
    iou = [a.iou for a in fields]
    photo = PhotoAudit(
        photo_id=record.photo_id,
        source_file=record.source_file,
        condition=record.condition,
        split=record.split,
        status=record.status,
        fields_measured=len(fields),
        fields_unmeasured=unmeasured,
        error_median_pt=round(statistics.median(pt), 3) if pt else None,
        error_max_pt=max(pt) if pt else None,
        error_median_px=round(statistics.median(px), 2) if px else None,
        error_max_px=max(px) if px else None,
        iou_median=round(statistics.median(iou), 4) if iou else None,
        iou_min=min(iou) if iou else None,
        holdout_median_pt=record.quality.holdout_median_pt,
    )
    return photo, fields


# ------------------------------------------------------------------------- summary


def _spread(values: list[float], digits: int) -> dict[str, float] | None:
    if not values:
        return None
    return {
        "median": round(float(np.median(values)), digits),
        "p95": round(float(np.percentile(values, PERCENTILE)), digits),
        "max": round(max(values), digits),
    }


def summarise(fields: Iterable[FieldAudit]) -> dict[str, Any]:
    """Error and IoU distribution over measured fields."""
    items = list(fields)
    iou = [a.iou for a in items]
    return {
        "fields": len(items),
        "error_pt": _spread([a.error_pt for a in items], 3),
        "error_px": _spread([a.error_px for a in items], 2),
        "iou": None
        if not iou
        else {
            "median": round(float(np.median(iou)), 4),
            "p5": round(float(np.percentile(iou, 100 - PERCENTILE)), 4),
            "min": min(iou),
            "at_least": {
                str(bar): round(sum(v >= bar for v in iou) / len(iou), 4) for bar in IOU_BARS
            },
        },
    }


# ------------------------------------------------------------------------- run


@dataclass
class _Printsets:
    dirs: dict[str, Path]
    sheets: dict[tuple[str, str, int], int]  # (printset, notice, page) -> sheet number

    @classmethod
    def load(cls, paths: list[Path]) -> _Printsets:
        dirs: dict[str, Path] = {}
        sheets: dict[tuple[str, str, int], int] = {}
        for directory in paths:
            gt = directory / PRINT_GT_FILE
            if not gt.is_file():
                continue
            for line in gt.read_text(encoding="utf-8").splitlines():
                notice = PrintNotice.model_validate_json(line)
                dirs[notice.printset_id] = directory
                for s in notice.sheets:
                    sheets[(notice.printset_id, notice.notice.notice_id, s.page)] = s.sheet
        return cls(dirs, sheets)


def _audit(
    curated: Path, printsets: _Printsets
) -> tuple[list[PhotoAudit], list[FieldAudit], list[str]]:
    """Audit every placed photo; also returns the printsets the photos came from."""
    gt = curated / GROUND_TRUTH_FILE
    if not gt.is_file():
        raise AuditError(f"no {GROUND_TRUTH_FILE} in {curated}: run data ingest-photos first")
    renders: dict[tuple[str, int], np.ndarray] = {}
    photos: list[PhotoAudit] = []
    fields: list[FieldAudit] = []
    used: list[str] = []
    for line in gt.read_text(encoding="utf-8").splitlines():
        record = PhotoRecord.model_validate_json(line)
        if (
            record.homography is None
            or record.image is None
            or record.printset_id is None
            or record.notice_id is None
            or record.page is None
        ):
            continue
        key = (record.printset_id, record.notice_id, record.page)
        if key not in printsets.sheets:
            raise AuditError(
                f"{record.photo_id}: printset {record.printset_id} not found; pass --printset"
            )
        sheet = printsets.sheets[key]
        if (record.printset_id, sheet) not in renders:
            pdf = printsets.dirs[record.printset_id] / "printset.pdf"
            rgb = render_sheet(pdf, sheet, RENDER_DPI)
            renders[(record.printset_id, sheet)] = np.asarray(
                cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), dtype=np.float32
            )
        image = cv2.imread(str(curated / record.image.path), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise AuditError(f"cannot read {curated / record.image.path}")
        photo, measured = audit_record(record, image, renders[(record.printset_id, sheet)])
        photos.append(photo)
        fields += measured
        if record.printset_id not in used:
            used.append(record.printset_id)
    return photos, fields, used


def noise_check(cfg: PhotosConfig, printset_dir: Path, work: Path) -> dict[str, Any]:
    """The audit's own error: simulated flat photos (true box error ~0.05 px), audited."""
    raw = work / "raw"
    pdf = printset_dir / "printset.pdf"
    for sheet in NOISE_SHEETS:
        image = render_sheet(pdf, sheet, RENDER_DPI)
        for k, name in enumerate(NOISE_VARIANTS):
            condition, distortion = VARIANTS[name]
            photo = photograph(image, RENDER_DPI, distortion, seed=sheet * 10 + k)
            target = raw / condition / f"sheet{sheet:03d}_{name}.jpg"
            target.parent.mkdir(parents=True, exist_ok=True)
            save_clean_jpeg(photo.image, target, NOISE_JPEG_QUALITY)
    curated = work / "curated"
    ingest_photos(cfg, raw=raw, out=curated, printsets=[printset_dir], ocr=False)
    photos, fields, _ = _audit(curated, _Printsets.load([printset_dir]))
    return {
        "photos": len(photos),
        "sheets": list(NOISE_SHEETS),
        "variants": list(NOISE_VARIANTS),
        **summarise(fields),
    }


def audit_photos(
    cfg: PhotosConfig,
    *,
    curated: Path | None = None,
    printsets: list[Path] | None = None,
    out: Path | None = None,
    with_noise_check: bool = True,
) -> AuditResult:
    curated_dir = curated or cfg.curated_dir
    out_dir = out or cfg.audit_dir
    sets = _Printsets.load(printsets if printsets else discover_printsets(cfg.printsets_dir))
    photos, fields, used = _audit(curated_dir, sets)
    noise: dict[str, Any] | None = None
    if with_noise_check and used:
        with tempfile.TemporaryDirectory(prefix="noticewise-audit-noise-") as tmp:
            noise = noise_check(cfg, sets.dirs[used[0]], Path(tmp))
    split_of = {p.photo_id: p.split for p in photos}
    summary: dict[str, Any] = {
        "generator": "noticewise.data.photos.audit",
        "curated": curated_dir.name,
        "render_dpi": RENDER_DPI,
        "padding_pt": PAD_PT,
        "min_response": MIN_RESPONSE,
        "photos": len(photos),
        "fields_unmeasured": sum(p.fields_unmeasured for p in photos),
        "all": summarise(fields),
        "by_split": {
            split: summarise(a for a in fields if split_of[a.photo_id] == split)
            for split in ("calibration", "evaluation")
        },
        "noise_check": noise,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / FIELDS_FILE).write_text(
        "".join(a.model_dump_json() + "\n" for a in fields), encoding="utf-8"
    )
    (out_dir / PHOTOS_FILE).write_text(
        "".join(p.model_dump_json() + "\n" for p in photos), encoding="utf-8"
    )
    (out_dir / SUMMARY_FILE).write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (out_dir / REPORT_FILE).write_text(audit_markdown(photos, summary), encoding="utf-8")
    return AuditResult(out_dir, photos, fields, summary)


# ------------------------------------------------------------------------- report


def _v(value: float | None, spec: str) -> str:
    return "-" if value is None else format(value, spec)


def _summary_rows(name: str, s: dict[str, Any]) -> str:
    if not s["fields"]:
        return f"| {name} | 0 | - | - | - | - | - | - |"
    e, iou = s["error_pt"], s["iou"]
    return (
        f"| {name} | {s['fields']} | {e['median']:.2f} | {e['p95']:.2f} | {e['max']:.2f} | "
        f"{iou['median']:.3f} | {iou['min']:.3f} | {iou['at_least']['0.5']:.0%} / "
        f"{iou['at_least']['0.75']:.0%} / {iou['at_least']['0.9']:.0%} |"
    )


def audit_markdown(photos: list[PhotoAudit], summary: dict[str, Any]) -> str:
    lines = [
        "# Photo ground-truth audit",
        "",
        "True error of every mapped field box: the photo, rectified through the recorded",
        "homography, is aligned with the exact render of printset.pdf. Error is where the",
        "printed text sits relative to its box (sheet points); IoU is the recorded box against",
        "the box moved onto the text.",
        "",
        "| Fields | n | median pt | p95 pt | max pt | IoU median | IoU min | "
        "IoU >= 0.5 / 0.75 / 0.9 |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
        _summary_rows("all", summary["all"]),
        *(_summary_rows(k, v) for k, v in summary["by_split"].items()),
    ]
    noise = summary["noise_check"]
    if noise is not None:
        lines.append(_summary_rows("noise check (simulated)", noise))
        lines += [
            "",
            f"Noise check: {noise['photos']} simulated photos of flat sheets (true box error",
            "about 0.05 px) audited the same way. Errors at or below its maximum are the",
            "measurement's own noise, not ground-truth error.",
        ]
    lines += [
        "",
        f"{summary['fields_unmeasured']} fields could not be measured (weak alignment peak).",
        "",
        "## Per photo",
        "",
        "| Photo | Condition | Split | Status | fields | median px | max px | max pt | "
        "IoU median | IoU min | held-out pt |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for p in sorted(photos, key=lambda p: (p.condition, p.source_file)):
        lines.append(
            f"| `{p.photo_id}` ({p.source_file}) | {p.condition} | {p.split} | {p.status} | "
            f"{p.fields_measured} | {_v(p.error_median_px, '.1f')} | {_v(p.error_max_px, '.1f')}"
            f" | {_v(p.error_max_pt, '.2f')} | {_v(p.iou_median, '.3f')} | {_v(p.iou_min, '.3f')}"
            f" | {_v(p.holdout_median_pt, '.2f')} |"
        )
    return "\n".join(lines) + "\n"
