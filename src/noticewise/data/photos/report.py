"""``review.md``: what to look at after an ingest run."""

from __future__ import annotations

from collections import Counter
from typing import Any

from noticewise.data.photos.config import PhotosConfig
from noticewise.data.photos.schema import PhotoRecord

STATUSES = ("accepted", "needs_review", "rejected")
ORDER = {"rejected": 0, "needs_review": 1, "accepted": 2}


def _metrics(r: PhotoRecord) -> str:
    q = r.quality
    parts = [f"markers {q.markers_found}/{q.markers_expected}", f"hull {q.hull_coverage:.2f}"]
    if q.holdout_median_pt is not None and q.holdout_max_pt is not None:
        parts.append(f"held-out {q.holdout_median_pt:.2f} pt median, {q.holdout_max_pt:.2f} max")
    if q.reprojection_rmse_all_px is not None:
        parts.append(f"RMSE all {q.reprojection_rmse_all_px:.2f} px")
    if q.blur_laplacian_var is not None:
        parts.append(f"blur {q.blur_laplacian_var:.1f}")
    if q.non_planarity_px is not None:
        parts.append(f"non-planarity {q.non_planarity_px:.1f} px")
    if q.ocr_median_cer_normalized is not None:
        parts.append(f"OCR CER {q.ocr_median_cer_normalized:.2f}")
    if q.fields_in_frame_fraction is not None:
        parts.append(f"fields in frame {q.fields_in_frame_fraction:.0%}")
    return " · ".join(parts)


def _calibration_state(cfg: PhotosConfig) -> str:
    c = cfg.calibration
    if c.thresholds_calibrated:
        return "Gate thresholds are **calibrated**."
    if c.photo_ids:
        return (
            f"Gate thresholds are **partly calibrated**: set on {len(c.photo_ids)} recorded "
            "calibration photos, not yet confirmed on real folds (`thresholds_calibrated: "
            "false`)."
        )
    return "Gate thresholds are **not calibrated yet** (starting values)."


def _accuracy_note(cfg: PhotosConfig) -> str:
    a = cfg.ground_truth_accuracy
    return (
        f"Box ground truth on real paper is accurate to about {a.real_paper_box_error_median_pt}"
        f" pt (median) and {a.real_paper_box_error_worst_pt} pt (worst field), measured on "
        f"{a.measured_on}. Evaluate box predictions at IoU >= {a.evaluation_iou}."
    )


def _fmt(value: float | None, spec: str) -> str:
    return "-" if value is None else format(value, spec)


def _box_accuracy(records: list[PhotoRecord], cfg: PhotosConfig) -> list[str]:
    """Every placed photo with its held-out marker error, the box-accuracy gate."""
    placed = [r for r in records if r.homography is not None]
    if not placed:
        return []
    limit = cfg.ingest.max_holdout_median_pt
    lines = [
        "## Box accuracy (held-out markers)",
        "",
        "Each marker is predicted from the other markers and compared with where it was",
        f"detected. The gate is the median over markers (limit {limit} pt). For the true",
        "error of every field box, run `noticewise data audit-photos`.",
        "",
        "| Photo | Condition | Split | Status | median pt | max pt | median px | max px |",
        "|---|---|---|---|---:|---:|---:|---:|",
    ]
    for r in sorted(placed, key=lambda r: (r.condition, r.source_file)):
        q = r.quality
        lines.append(
            f"| `{r.photo_id}` ({r.source_file}) | {r.condition} | {r.split} | {r.status} | "
            f"{_fmt(q.holdout_median_pt, '.2f')} | {_fmt(q.holdout_max_pt, '.2f')} | "
            f"{_fmt(q.holdout_median_px, '.1f')} | {_fmt(q.holdout_max_px, '.1f')} |"
        )
    return [*lines, ""]


def review_markdown(
    records: list[PhotoRecord],
    skipped: list[dict[str, str]],
    cfg: PhotosConfig,
    manifest: dict[str, Any],
) -> str:
    lines = ["# Photo ingest review", ""]
    lines += [
        f"{len(records)} photos ingested, {len(skipped)} files skipped. {_calibration_state(cfg)}",
        "",
        _accuracy_note(cfg),
        "",
        "| Condition | accepted | needs review | rejected |",
        "|---|---:|---:|---:|",
    ]
    for condition in cfg.capture.names:
        c = Counter(r.status for r in records if r.condition == condition)
        if c:
            lines.append(
                f"| {condition} | {c['accepted']} | {c['needs_review']} | {c['rejected']} |"
            )
    total = Counter(r.status for r in records)
    lines += [
        f"| **all** | {total['accepted']} | {total['needs_review']} | {total['rejected']} |",
        "",
    ]
    covered = {r.condition for r in records if r.split == "calibration"}
    condition_of = {r.photo_id: r.condition for r in records}
    proposal = [
        pid
        for pid in manifest["calibration"]["proposed_photo_ids"]
        if condition_of.get(pid) not in covered
    ]
    if proposal:
        lines += [
            "## Calibration subset (proposed)",
            "",
            "These conditions have no calibration photo recorded yet. To fix one, copy these",
            "ids into `configs/photos.yaml` under `calibration.photo_ids`; tune the gates on",
            "the calibration photos only:",
            "",
            "```",
            *proposal,
            "```",
            "",
        ]
    flagged = sorted(
        (r for r in records if r.status != "accepted"),
        key=lambda r: (ORDER[r.status], r.condition, r.photo_id),
    )
    lines += ["## Photos that need attention", ""]
    if not flagged:
        lines += ["None.", ""]
    for r in flagged:
        lines += [
            f"### `{r.photo_id}`: {r.status} ({r.condition})",
            "",
            f"Source: `{r.source_file}`",
            "",
        ]
        lines += [f"- {reason}" for reason in r.reasons]
        lines += ["", _metrics(r), ""]
        if r.overlay_path or (r.status == "rejected" and r.quality.markers_found):
            overlay = r.overlay_path or f"overlays/{r.photo_id}.jpg"
            lines += [f'<a href="{overlay}"><img src="{overlay}" width="360"></a>', ""]
    lines += _box_accuracy(records, cfg)
    if skipped:
        lines += ["## Skipped files", ""]
        lines += [f"- `{s['file']}`: {s['reason']}" for s in skipped]
        lines.append("")
    return "\n".join(lines)
