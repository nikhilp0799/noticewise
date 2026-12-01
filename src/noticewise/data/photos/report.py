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
    if q.reprojection_rmse_px is not None:
        parts.append(f"reprojection {q.reprojection_rmse_px:.2f} px")
    if q.blur_laplacian_var is not None:
        parts.append(f"blur {q.blur_laplacian_var:.1f}")
    if q.non_planarity_px is not None:
        parts.append(f"non-planarity {q.non_planarity_px:.1f} px")
    if q.ocr_median_cer_normalized is not None:
        parts.append(f"OCR CER {q.ocr_median_cer_normalized:.2f}")
    if q.fields_in_frame_fraction is not None:
        parts.append(f"fields in frame {q.fields_in_frame_fraction:.0%}")
    return " · ".join(parts)


def review_markdown(
    records: list[PhotoRecord],
    skipped: list[dict[str, str]],
    cfg: PhotosConfig,
    manifest: dict[str, Any],
) -> str:
    lines = ["# Photo ingest review", ""]
    calibrated = cfg.calibration.thresholds_calibrated
    lines += [
        f"{len(records)} photos ingested, {len(skipped)} files skipped. Gate thresholds are "
        + ("**calibrated**." if calibrated else "**not calibrated yet** (starting values)."),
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
    proposal = manifest["calibration"]["proposed_photo_ids"]
    if not cfg.calibration.photo_ids and proposal:
        lines += [
            "## Calibration subset (proposed)",
            "",
            "No calibration subset is recorded yet. To fix this one, copy these ids into",
            "`configs/photos.yaml` under `calibration.photo_ids`, then tune the gates on",
            "them only:",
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
    if skipped:
        lines += ["## Skipped files", ""]
        lines += [f"- `{s['file']}`: {s['reason']}" for s in skipped]
        lines.append("")
    return "\n".join(lines)
