"""Overlay images for human review: mapped field boxes and fiducials drawn on the photo."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import cv2
import numpy as np

if TYPE_CHECKING:
    from noticewise.data.photos.schema import PhotoRecord

# RGB colours per field section.
COLOURS: Final = {
    "dates": (220, 40, 40),
    "ids": (30, 90, 220),
    "amounts": (20, 150, 60),
    "quantities": (20, 150, 60),
    "phones": (150, 50, 190),
    "texts": (230, 130, 0),
    "requested_documents": (0, 150, 160),
    "recipient": (200, 0, 120),
}
DETECTED: Final = (0, 200, 0)
MISSING: Final = (255, 0, 0)
QR_COLOUR: Final = (0, 120, 255)
STATUS_COLOUR: Final = {
    "accepted": (0, 140, 0),
    "needs_review": (230, 140, 0),
    "rejected": (200, 0, 0),
}
BANNER_PX: Final = 34
FONT: Final = cv2.FONT_HERSHEY_SIMPLEX


def _section(path: str) -> str:
    return "recipient" if path.startswith("recipient") else path.split(".")[1].split("[")[0]


def _poly(
    img: np.ndarray, quad: object, scale: float, colour: tuple[int, int, int], thickness: int
) -> None:
    pts = (np.asarray(quad, dtype=np.float64) * scale).round().astype(np.int32).reshape(-1, 1, 2)
    cv2.polylines(
        img, [pts], isClosed=True, color=colour, thickness=thickness, lineType=cv2.LINE_AA
    )


def draw_overlay(
    rgb: np.ndarray,
    record: PhotoRecord | None,
    detected: dict[int, np.ndarray],
    long_side: int,
) -> np.ndarray:
    """Downscaled copy of the photo with boxes, markers, QR outlines and a status banner."""
    h, w = rgb.shape[:2]
    scale = min(1.0, long_side / max(h, w))
    img = (
        cv2.resize(rgb, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
        if scale < 1
        else rgb.copy()
    )
    for quad in detected.values():
        _poly(img, quad, scale, DETECTED, 3)
    if record is not None:
        for m in record.markers:
            if not m.detected:
                _poly(img, m.polygon_px, scale, MISSING, 2)
        for code in record.qr:
            _poly(img, code.polygon_px, scale, QR_COLOUR, 2)
        for f in record.fields:
            colour = COLOURS.get(_section(f.path), (0, 0, 0))
            _poly(img, f.quad_px, scale, colour, 2)
            if _section(f.path) == "dates" and f.line == 0:
                x, y = (np.asarray(f.quad_px[0]) * scale).round().astype(int)
                cv2.putText(img, f.role, (int(x), int(y) - 4), FONT, 0.45, colour, 1, cv2.LINE_AA)
        status = record.status
        q = record.quality
        text = (
            f"{record.photo_id} {status} | {record.condition} | "
            f"markers {q.markers_found}/{q.markers_expected} | "
            f"held-out {q.holdout_median_pt} pt | "
            f"blur {q.blur_laplacian_var} | nonplanar {q.non_planarity_px}"
        )
    else:
        status, text = "rejected", f"rejected | markers {len(detected)}"
    cv2.rectangle(img, (0, 0), (img.shape[1], BANNER_PX), STATUS_COLOUR[status], thickness=-1)
    cv2.putText(img, text[:150], (8, 23), FONT, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    return img
