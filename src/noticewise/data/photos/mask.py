"""Remove the printed fiducials from a photo before evaluation.

Markers, QR codes and the sheet footer exist only because of how the dataset is made;
an extraction model must never see them. ``inpaint_fiducials`` covers every one of them,
including markers the detector missed (their outline is projected through the homography),
dilates the mask a little to cover blur and print spread, and fills it with cv2.inpaint.
"""

from __future__ import annotations

from typing import Final

import cv2
import numpy as np

from noticewise.data.photos.schema import PhotoRecord

INPAINT_RADIUS_PX: Final = 5


def fiducial_mask(
    shape: tuple[int, int], record: PhotoRecord, padding_in: float, marker_size_in: float
) -> np.ndarray:
    """uint8 mask (255 = fiducial) of the photo's markers, QR codes and footer."""
    mask = np.zeros(shape, dtype=np.uint8)
    polygons = [m.polygon_px for m in record.markers] + [q.polygon_px for q in record.qr]
    if record.footer_px is not None:
        polygons.append(record.footer_px)
    for poly in polygons:
        pts = np.asarray(poly, dtype=np.float64).round().astype(np.int32).reshape(-1, 1, 2)
        cv2.fillPoly(mask, [pts], 255)
    sides = [
        float(np.linalg.norm(np.asarray(m.polygon_px[1]) - np.asarray(m.polygon_px[0])))
        for m in record.markers
    ]
    if sides:
        pad = max(1, round(np.median(sides) * padding_in / marker_size_in))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad + 1, 2 * pad + 1))
        mask = np.asarray(cv2.dilate(mask, kernel), dtype=np.uint8)
    return mask


def inpaint_fiducials(
    rgb: np.ndarray, record: PhotoRecord, padding_in: float, marker_size_in: float
) -> np.ndarray:
    """Copy of ``rgb`` with every fiducial region inpainted (Telea)."""
    mask = fiducial_mask(rgb.shape[:2], record, padding_in, marker_size_in)
    return np.asarray(cv2.inpaint(rgb, mask, INPAINT_RADIUS_PX, cv2.INPAINT_TELEA), dtype=np.uint8)
