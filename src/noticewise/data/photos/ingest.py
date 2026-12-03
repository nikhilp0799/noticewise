"""Ingest real photos of printed sheets and label them from the print ground truth.

For every file under ``<raw>/<condition>/``: decode it (stripping all metadata), find the
markers, fit the sheet -> photo homography, decode the QR to learn which notice and page it
is, map every ground-truth field into the photo, measure quality, apply the gates, and
write the curated image, an overlay and one record. The whole output directory is rebuilt
in a temporary sibling and swapped in, so re-running on the same raw folder gives the same
bytes and nothing stale survives.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Any, Final

import cv2
import numpy as np

from noticewise import __version__
from noticewise.data.photos.config import PAGE_HEIGHT_IN, PAGE_WIDTH_IN, POINTS_PER_IN, PhotosConfig
from noticewise.data.photos.detect import (
    HOLDOUT_MIN_FIT_MARKERS,
    HoldoutError,
    PhotoRejectedError,
    detect_markers,
    fit_homography,
    holdout_errors,
    hull_coverage,
    project,
    read_qr,
)
from noticewise.data.photos.fiducials import Payload, rect_quad
from noticewise.data.photos.load import (
    SUPPORTED_SUFFIXES,
    PhotoLoadError,
    load_photo,
    save_clean_jpeg,
)
from noticewise.data.photos.overlay import draw_overlay
from noticewise.data.photos.printset import MANIFEST_FILE as PRINTSET_MANIFEST
from noticewise.data.photos.printset import PRINT_GT_FILE
from noticewise.data.photos.quality import (
    blur_score,
    non_planarity,
    ocr_field,
    page_diagonal_px,
    tesseract_version,
)
from noticewise.data.photos.report import review_markdown
from noticewise.data.photos.schema import (
    ImageInfo,
    MappedField,
    MarkerObservation,
    OcrResult,
    PhotoRecord,
    PrintNotice,
    QrObservation,
    Quality,
    Sheet,
)
from noticewise.data.schema import AnyField, Notice

GROUND_TRUTH_FILE: Final = "photo_ground_truth.jsonl"
MANIFEST_FILE: Final = "ingest_manifest.json"
REVIEW_FILE: Final = "review.md"
OVERLAY_DIR: Final = "overlays"
PARTIAL_SENTINEL: Final = ".noticewise-ingest-partial"
ROUND: Final = 2
PAGE_AREA_PT2: Final = PAGE_WIDTH_IN * PAGE_HEIGHT_IN * POINTS_PER_IN**2
SECTIONS: Final = (
    "dates",
    "ids",
    "amounts",
    "quantities",
    "phones",
    "texts",
    "requested_documents",
)
LIBRARIES: Final = ("opencv-python-headless", "pillow", "pillow-heif", "pytesseract", "segno")


class IngestError(Exception):
    """Ingest could not run (no printsets, unsafe output directory, ...)."""


# ------------------------------------------------------------------------- printsets


@dataclass
class PrintsetIndex:
    printsets: dict[str, dict[str, PrintNotice]] = field(
        default_factory=dict
    )  # id -> notice id -> record
    layout: Sheet | None = None  # fiducial layout shared by every printset

    def add(self, directory: Path) -> None:
        records = [
            PrintNotice.model_validate_json(line)
            for line in (directory / PRINT_GT_FILE).read_text(encoding="utf-8").splitlines()
        ]
        if not records:
            return
        layout = records[0].sheets[0]
        if self.layout is not None and _layout_key(layout) != _layout_key(self.layout):
            raise IngestError(f"{directory} uses a different fiducial layout from other printsets")
        self.layout = layout
        self.printsets[records[0].printset_id] = {r.notice.notice_id: r for r in records}


def _layout_key(sheet: Sheet) -> tuple[Any, ...]:
    return (tuple((m.id, m.corners_pt) for m in sheet.markers), tuple(q.rect_pt for q in sheet.qr))


def load_printsets(paths: list[Path]) -> PrintsetIndex:
    index = PrintsetIndex()
    for path in sorted(paths):
        if (path / PRINT_GT_FILE).is_file() and (path / PRINTSET_MANIFEST).is_file():
            index.add(path)
    if index.layout is None:
        raise IngestError(
            "no printsets found: run `noticewise data printset` first, or pass --printset"
        )
    return index


def discover_printsets(root: Path) -> list[Path]:
    return [p for p in sorted(root.iterdir()) if p.is_dir()] if root.is_dir() else []


# ------------------------------------------------------------------------- fields


def notice_fields(notice: Notice) -> Iterator[tuple[str, str, AnyField]]:
    """(path, role, field) for every located field of a notice."""
    r = notice.recipient
    yield "recipient.name", r.name.role, r.name
    for i, line in enumerate(r.address_lines):
        yield f"recipient.address_lines[{i}]", line.role, line
    if r.ssn is not None:
        yield "recipient.ssn", "ssn", r.ssn
    for section in SECTIONS:
        for i, f in enumerate(getattr(notice.fields, section)):
            yield f"fields.{section}[{i}]", getattr(f, "role", "requested_document"), f


def _quad(points: np.ndarray) -> tuple[tuple[float, float], ...]:
    return tuple((round(float(x), ROUND), round(float(y), ROUND)) for x, y in points)


def visibility(quad: np.ndarray, width: int, height: int) -> tuple[str, float]:
    frame = np.array([[0, 0], [width, 0], [width, height], [0, height]], dtype=np.float32)
    area = abs(float(cv2.contourArea(quad.astype(np.float32))))
    if area <= 0:
        return "none", 0.0
    inter, _ = cv2.intersectConvexConvex(quad.astype(np.float32), frame)
    fraction = min(1.0, max(0.0, float(inter) / area))
    inside = all(0 <= x <= width and 0 <= y <= height for x, y in quad)
    if inside:
        return "full", 1.0
    return ("none" if fraction == 0 else "partial"), round(fraction, 4)


def map_fields(
    record: PrintNotice,
    page: int,
    matrix: np.ndarray,
    size: tuple[int, int],
    ocr: Any,
) -> list[MappedField]:
    width, height = size
    place = record.placement
    out: list[MappedField] = []
    for path, role, f in notice_fields(record.notice):
        lines_per_occurrence = Counter(b.occurrence for b in f.boxes if b.page == page)
        line_no: Counter[int] = Counter()
        for box in f.boxes:
            if box.page != page:
                continue
            x0, y0 = place.apply(box.x0, box.y0)
            x1, y1 = place.apply(box.x1, box.y1)
            quad = project(matrix, np.array(rect_quad((x0, y0, x1, y1))))
            in_frame, fraction = visibility(quad, width, height)
            single_line = lines_per_occurrence[box.occurrence] == 1
            result = ocr((x0, y0, x1, y1), f.text) if single_line and in_frame == "full" else None
            out.append(
                MappedField(
                    path=path,
                    role=role,
                    text=f.text,
                    occurrence=box.occurrence,
                    line=line_no[box.occurrence],
                    quad_px=_quad(quad),  # type: ignore[arg-type]
                    bbox_px=(
                        round(float(quad[:, 0].min()), ROUND),
                        round(float(quad[:, 1].min()), ROUND),
                        round(float(quad[:, 0].max()), ROUND),
                        round(float(quad[:, 1].max()), ROUND),
                    ),
                    in_frame=in_frame,  # type: ignore[arg-type]
                    visible_fraction=fraction,
                    ocr=result,
                )
            )
            line_no[box.occurrence] += 1
    return out


# ------------------------------------------------------------------------- one photo


@dataclass
class Processed:
    record: PhotoRecord
    image: np.ndarray | None  # curated pixels (None when rejected)
    overlay: np.ndarray | None


def _reject(base: dict[str, Any], reason: str, quality: Quality, **extra: Any) -> PhotoRecord:
    return PhotoRecord.model_validate(
        {**base, "status": "rejected", "reasons": [reason], "quality": quality, **extra}
    )


def process_photo(
    path: Path,
    raw_root: Path,
    condition: str,
    raw_bytes: bytes,
    cfg: PhotosConfig,
    index: PrintsetIndex,
    *,
    ocr_enabled: bool,
) -> Processed:
    settings = cfg.ingest
    sha = hashlib.sha256(raw_bytes).hexdigest()
    photo_id = f"ph_{sha[:12]}"
    split = "calibration" if photo_id in cfg.calibration.photo_ids else "evaluation"
    base: dict[str, Any] = {
        "photo_id": photo_id,
        "raw_sha256": sha,
        "source_file": path.relative_to(raw_root).as_posix(),
        "condition": condition,
        "split": split,
    }
    layout = index.layout
    if layout is None:  # pragma: no cover - load_printsets guarantees a layout
        raise IngestError("no fiducial layout")
    expected = len(layout.markers)
    empty_quality = Quality(markers_found=0, markers_expected=expected, hull_coverage=0.0)
    try:
        rgb = load_photo(path)
    except PhotoLoadError as exc:
        return Processed(_reject(base, str(exc), empty_quality), None, None)
    height, width = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    corners_pt = {m.id: np.asarray(m.corners_pt, dtype=np.float64) for m in layout.markers}
    try:
        found = detect_markers(gray, cfg.printset.dictionary, set(corners_pt))
    except PhotoRejectedError as exc:
        return Processed(_reject(base, str(exc), empty_quality), None, None)
    names = {m.id: m.name for m in layout.markers}
    centres = (
        np.array([corners_pt[i].mean(axis=0) for i in sorted(found)]) if found else np.empty((0, 2))
    )
    coverage = round(hull_coverage(centres, PAGE_AREA_PT2), 4)
    quality: dict[str, Any] = {
        "markers_found": len(found),
        "markers_expected": expected,
        "hull_coverage": coverage,
    }
    if len(found) < settings.min_markers or coverage < settings.min_hull_coverage:
        seen = ", ".join(names[i] for i in sorted(found)) or "none"
        reason = (
            f"too few markers to place the sheet: found {len(found)} ({seen}); "
            f"need {settings.min_markers} spanning {settings.min_hull_coverage:.0%} of the page"
        )
        overlay = draw_overlay(rgb, None, found, settings.overlay_long_side_px)
        return Processed(_reject(base, reason, Quality(**quality)), None, overlay)

    ids = sorted(found)
    try:
        h = fit_homography(
            np.vstack([corners_pt[i] for i in ids]),
            np.vstack([found[i] for i in ids]),
            settings.ransac_threshold_px,
        )
    except PhotoRejectedError as exc:
        return Processed(_reject(base, str(exc), Quality(**quality)), None, None)
    matrix = h.matrix
    holdout = {
        e.marker_id: e
        for e in holdout_errors(
            {i: corners_pt[i] for i in ids}, found, settings.ransac_threshold_px
        )
    }
    quality |= {
        "reprojection_rmse_px": round(h.rmse_px, 3),
        "reprojection_rmse_all_px": round(h.rmse_all_px, 3),
        "inlier_ratio": round(h.inliers / h.points, 4),
        **_holdout_summary(list(holdout.values())),
    }
    homography = tuple(tuple(round(float(v), 10) for v in row) for row in matrix)

    qr_results = read_qr(gray, matrix, layout, settings.qr_rectify_px, settings.qr_padding)
    payloads = [v for v in qr_results.values() if isinstance(v, Payload)]
    problems = [v for v in qr_results.values() if isinstance(v, str)]
    qr_reason: str | None = None
    if not payloads:
        qr_reason = "no QR code could be read: " + "; ".join(sorted(set(problems)))
    elif len({(p.printset_id, p.notice_id, p.page) for p in payloads}) > 1:
        qr_reason = "the two QR codes on the sheet disagree"
    payload = payloads[0] if payloads else None
    if qr_reason is None and payload is not None and payload.printset_id not in index.printsets:
        qr_reason = f"unknown printset {payload.printset_id}: pass its folder with --printset"
    if (
        qr_reason is None
        and payload is not None
        and payload.notice_id not in index.printsets[payload.printset_id]
    ):
        qr_reason = f"notice {payload.notice_id} is not in printset {payload.printset_id}"
    fiducials = _fiducial_observations(
        matrix, layout, found, qr_results, {i: e.error_pt for i, e in holdout.items()}
    )
    if qr_reason is not None or payload is None:
        overlay = draw_overlay(rgb, None, found, settings.overlay_long_side_px)
        return Processed(
            _reject(
                base,
                qr_reason or "no QR code",
                Quality(**quality),
                homography=homography,
                **fiducials,
            ),
            None,
            overlay,
        )

    record = index.printsets[payload.printset_id][payload.notice_id]
    sheet = record.sheets[payload.page]

    def ocr(box_pt: tuple[float, float, float, float], text: str) -> OcrResult | None:
        return ocr_field(gray, matrix, box_pt, text, cfg.ocr) if ocr_enabled else None

    fields = map_fields(record, payload.page, matrix, (width, height), ocr)
    nonplanar_px, _ = non_planarity(matrix, found, sheet)
    limit = max(
        settings.non_planarity_min_px, settings.non_planarity_fraction * page_diagonal_px(matrix)
    )
    cers = [f.ocr for f in fields if f.ocr is not None]
    in_frame = sum(f.in_frame == "full" for f in fields) / len(fields) if fields else 0.0
    quality |= {
        "blur_laplacian_var": round(blur_score(gray, matrix, sheet, settings.blur_px_per_in), 2),
        "non_planar": nonplanar_px > limit,
        "non_planarity_px": round(nonplanar_px, 2),
        "ocr_median_cer": round(statistics.median(c.cer for c in cers), 4) if cers else None,
        "ocr_median_cer_normalized": round(statistics.median(c.cer_normalized for c in cers), 4)
        if cers
        else None,
        "fields_in_frame_fraction": round(in_frame, 4),
    }
    q = Quality(**quality)
    reasons = _gate(q, cfg)
    status = "needs_review" if reasons else "accepted"
    image_name = f"{photo_id}.jpg"
    final = PhotoRecord.model_validate(
        {
            **base,
            "status": status,
            "reasons": reasons,
            "printset_id": payload.printset_id,
            "notice_id": payload.notice_id,
            "page": payload.page,
            "page_count": payload.pages,
            "image": ImageInfo(path=image_name, width=width, height=height),
            "overlay_path": f"{OVERLAY_DIR}/{image_name}",
            "homography": homography,
            "fields": fields,
            "quality": q,
            **fiducials,
        }
    )
    overlay = draw_overlay(rgb, final, found, settings.overlay_long_side_px)
    return Processed(final, rgb, overlay)


def _fiducial_observations(
    matrix: np.ndarray,
    layout: Sheet,
    found: dict[int, np.ndarray],
    qr_results: dict[str, Payload | str],
    holdout_pt: dict[int, float],
) -> dict[str, Any]:
    markers = [
        MarkerObservation(
            id=m.id,
            name=m.name,
            panel=m.panel,
            detected=m.id in found,
            polygon_px=_quad(
                found[m.id] if m.id in found else project(matrix, np.asarray(m.corners_pt))
            ),  # type: ignore[arg-type]
            holdout_error_pt=round(holdout_pt[m.id], 3) if m.id in holdout_pt else None,
        )
        for m in layout.markers
    ]
    qr = [
        QrObservation(
            slot=q.slot,
            decoded=isinstance(qr_results.get(q.slot), Payload),
            polygon_px=_quad(project(matrix, np.array(rect_quad(q.rect_pt)))),  # type: ignore[arg-type]
        )
        for q in layout.qr
    ]
    footer = _quad(project(matrix, np.array(rect_quad(layout.footer_rect_pt))))
    return {"markers": markers, "qr": qr, "footer_px": footer}


def _holdout_summary(errors: list[HoldoutError]) -> dict[str, float]:
    if not errors:
        return {}
    pt = [e.error_pt for e in errors]
    px = [e.error_px for e in errors]
    return {
        "holdout_median_pt": round(statistics.median(pt), 3),
        "holdout_max_pt": round(max(pt), 3),
        "holdout_median_px": round(statistics.median(px), 2),
        "holdout_max_px": round(max(px), 2),
    }


def _gate(q: Quality, cfg: PhotosConfig) -> list[str]:
    s = cfg.ingest
    reasons: list[str] = []
    if q.holdout_median_pt is None:
        reasons.append(
            f"box accuracy cannot be checked: {q.markers_found} markers found, "
            f"need {HOLDOUT_MIN_FIT_MARKERS + 1}"
        )
    elif q.holdout_median_pt > s.max_holdout_median_pt:
        reasons.append(
            f"boxes may be off: markers land {q.holdout_median_pt:.2f} pt (median) from where "
            f"the other markers put them > {s.max_holdout_median_pt} pt"
        )
    if q.blur_laplacian_var is not None and q.blur_laplacian_var < s.min_blur_laplacian_var:
        reasons.append(
            f"blurry: Laplacian variance {q.blur_laplacian_var:.1f} < {s.min_blur_laplacian_var}"
        )
    if q.non_planar:
        reasons.append(
            f"sheet is not flat (fold or crumple): subsets disagree by {q.non_planarity_px:.1f} px"
        )
    if (
        q.ocr_median_cer_normalized is not None
        and q.ocr_median_cer_normalized > s.max_median_ocr_cer
    ):
        reasons.append(
            f"OCR disagrees with ground truth: median CER {q.ocr_median_cer_normalized:.2f}"
        )
    if (
        q.fields_in_frame_fraction is not None
        and q.fields_in_frame_fraction < s.min_fields_in_frame
    ):
        reasons.append(f"only {q.fields_in_frame_fraction:.0%} of fields are fully in frame")
    return reasons


# ------------------------------------------------------------------------- run


@dataclass(frozen=True)
class IngestResult:
    out: Path
    counts: dict[str, int]
    records: list[PhotoRecord]
    skipped: list[dict[str, str]]


def _discover(
    raw: Path, conditions: tuple[str, ...]
) -> tuple[list[tuple[Path, str]], list[dict[str, str]]]:
    files: list[tuple[Path, str]] = []
    skipped: list[dict[str, str]] = []
    if not raw.is_dir():
        return files, skipped
    for entry in sorted(raw.iterdir()):
        if entry.name.startswith("."):
            continue
        if not entry.is_dir():
            skipped.append({"file": entry.name, "reason": "not inside a condition folder"})
            continue
        if entry.name not in conditions:
            skipped.append({"file": entry.name + "/", "reason": "unknown condition folder"})
            continue
        for item in sorted(entry.rglob("*")):
            if item.is_file() and not item.name.startswith("."):
                rel = item.relative_to(raw).as_posix()
                if item.suffix.lower() in SUPPORTED_SUFFIXES:
                    files.append((item, entry.name))
                else:
                    skipped.append(
                        {"file": rel, "reason": f"unsupported file type {item.suffix or '(none)'}"}
                    )
    return files, skipped


def _prepare(out: Path) -> Path:
    if out.exists() and any(out.iterdir()) and not (out / MANIFEST_FILE).is_file():
        raise IngestError(
            f"refusing to replace {out}: it has no {MANIFEST_FILE}, so ingest did not create it"
        )
    partial = out.with_name(out.name + ".partial")
    if partial.exists():
        if not (partial / PARTIAL_SENTINEL).is_file():
            raise IngestError(f"refusing to remove {partial}: it was not created by ingest")
        shutil.rmtree(partial)
    partial.mkdir(parents=True)
    (partial / PARTIAL_SENTINEL).touch()
    (partial / OVERLAY_DIR).mkdir()
    return partial


def _swap(partial: Path, out: Path) -> None:
    (partial / PARTIAL_SENTINEL).unlink()
    if out.exists():
        old = out.with_name(out.name + ".old")
        if old.exists():
            shutil.rmtree(old)
        out.rename(old)
        partial.rename(out)
        shutil.rmtree(old)
    else:
        partial.rename(out)


def propose_calibration(records: list[PhotoRecord], per_condition: int) -> list[str]:
    """Deterministic proposal: per condition, the usable photos with the smallest hash."""
    by_condition: dict[str, list[str]] = defaultdict(list)
    for r in records:
        if r.status != "rejected":
            by_condition[r.condition].append(r.photo_id)
    chosen: list[str] = []
    for condition in sorted(by_condition):
        ranked = sorted(
            by_condition[condition], key=lambda pid: hashlib.sha256(pid.encode()).hexdigest()
        )
        chosen += ranked[:per_condition]
    return sorted(chosen)


def _config_sha(cfg: PhotosConfig) -> str:
    dumped = cfg.model_dump(mode="json")
    for key in ("printsets_dir", "raw_dir", "curated_dir", "simulated_dir", "audit_dir"):
        dumped[key] = Path(dumped[key]).name
    return hashlib.sha256(
        json.dumps(dumped, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def ingest_photos(
    cfg: PhotosConfig,
    *,
    raw: Path | None = None,
    out: Path | None = None,
    printsets: list[Path] | None = None,
    ocr: bool | None = None,
) -> IngestResult:
    raw_dir = raw or cfg.raw_dir
    out_dir = out or cfg.curated_dir
    index = load_printsets(printsets if printsets else discover_printsets(cfg.printsets_dir))
    tesseract = tesseract_version()
    ocr_enabled = (cfg.ocr.enabled if ocr is None else ocr) and tesseract is not None
    files, skipped = _discover(raw_dir, cfg.capture.names)
    partial = _prepare(out_dir)
    records: list[PhotoRecord] = []
    seen: dict[str, str] = {}
    try:
        for path, condition in files:
            data = path.read_bytes()
            pid = f"ph_{hashlib.sha256(data).hexdigest()[:12]}"
            rel = path.relative_to(raw_dir).as_posix()
            if pid in seen:
                skipped.append({"file": rel, "reason": f"duplicate of {seen[pid]}"})
                continue
            seen[pid] = rel
            done = process_photo(
                path, raw_dir, condition, data, cfg, index, ocr_enabled=ocr_enabled
            )
            if done.image is not None and done.record.image is not None:
                save_clean_jpeg(
                    done.image, partial / done.record.image.path, cfg.ingest.jpeg_quality
                )
            if done.overlay is not None:
                save_clean_jpeg(
                    done.overlay, partial / OVERLAY_DIR / f"{pid}.jpg", cfg.ingest.jpeg_quality
                )
            records.append(done.record)
        records.sort(key=lambda r: r.photo_id)
        counts = {str(k): v for k, v in Counter(r.status for r in records).items()}
        (partial / GROUND_TRUTH_FILE).write_text(
            "".join(r.model_dump_json() + "\n" for r in records), encoding="utf-8"
        )
        proposal = propose_calibration(records, cfg.calibration.per_condition_proposal)
        manifest: dict[str, Any] = {
            "generator": "noticewise.data.photos.ingest",
            "noticewise_version": __version__,
            "provenance": cfg.provenance.model_dump(mode="json"),
            "ground_truth_accuracy": cfg.ground_truth_accuracy.model_dump(mode="json"),
            "photos_config_sha256": _config_sha(cfg),
            "thresholds": cfg.ingest.model_dump(mode="json"),
            "ocr": {**cfg.ocr.model_dump(mode="json"), "ran": ocr_enabled, "tesseract": tesseract},
            "calibration": {
                "photo_ids": list(cfg.calibration.photo_ids),
                "thresholds_calibrated": cfg.calibration.thresholds_calibrated,
                "proposed_photo_ids": proposal,
            },
            "printsets": sorted(index.printsets),
            "counts": {"photos": len(records), **counts, "skipped": len(skipped)},
            "by_condition": {
                c: dict(Counter(r.status for r in records if r.condition == c))
                for c in cfg.capture.names
            },
            "skipped": skipped,
            "libraries": {
                "python": platform.python_version(),
                **{lib: version(lib) for lib in LIBRARIES},
            },
        }
        (partial / MANIFEST_FILE).write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        (partial / REVIEW_FILE).write_text(
            review_markdown(records, skipped, cfg, manifest), encoding="utf-8"
        )
    except Exception:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    _swap(partial, out_dir)
    return IngestResult(out_dir, counts, records, skipped)
