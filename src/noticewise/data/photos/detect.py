"""Find the sheet in a photo: ArUco markers -> homography -> rectified QR codes.

Every sheet carries the same marker layout, so the homography (sheet points -> photo
pixels) can be estimated before anything is known about which notice is in the photo.
Marker ids encode position, so the photo's rotation (90/180/270 degrees, upside down)
does not matter. The QR zones are then rectified through the homography and decoded
upright, which is far more robust than looking for a small, tilted QR in a 12 MP photo.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Final

import cv2
import numpy as np

from noticewise.data.photos.fiducials import Payload, PayloadError, decode_payload, dictionary
from noticewise.data.photos.schema import Sheet

CLAHE_CLIP: Final = 2.0
CLAHE_TILE: Final = 8
QR_UPSCALE: Final = 1.5
UNSHARP_SIGMA: Final = 3.0
ADAPTIVE_BLOCK_DIVISOR: Final = 12
RANSAC_MAX_ITERS: Final = 5000
RANSAC_CONFIDENCE: Final = 0.999
CORNERS_PER_MARKER: Final = 4


class PhotoRejectedError(Exception):
    """The photo cannot be linked to ground truth; the message is the reason."""


@dataclass(frozen=True)
class Homography:
    matrix: np.ndarray  # 3x3, sheet points -> photo pixels
    inliers: int
    points: int
    rmse_px: float


def detect_markers(
    gray: np.ndarray, dictionary_name: str, known_ids: set[int]
) -> dict[int, np.ndarray]:
    """Marker id -> 4x2 corner array (ArUco order), sub-pixel refined.

    A second pass on a contrast-equalised image is used when it finds more markers.
    Two markers with the same id mean two sheets in the frame: rejected.
    """
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector = cv2.aruco.ArucoDetector(dictionary(dictionary_name), params)
    clahe = cv2.createCLAHE(clipLimit=CLAHE_CLIP, tileGridSize=(CLAHE_TILE, CLAHE_TILE))
    best: dict[int, np.ndarray] = {}
    for image in (gray, clahe.apply(gray)):
        corners, ids, _ = detector.detectMarkers(image)
        found: dict[int, np.ndarray] = {}
        if ids is not None:
            for marker_id, quad in zip(ids.flatten().tolist(), corners, strict=True):
                if marker_id not in known_ids:
                    continue
                if marker_id in found:
                    raise PhotoRejectedError(
                        f"marker {marker_id} appears twice: more than one sheet in the frame"
                    )
                found[int(marker_id)] = np.asarray(quad, dtype=np.float64).reshape(
                    CORNERS_PER_MARKER, 2
                )
        if len(found) > len(best):
            best = found
        if len(best) == len(known_ids):
            break
    return best


def find_homography(
    src: np.ndarray, dst: np.ndarray, method: int, threshold: float = 0.0
) -> tuple[np.ndarray | None, np.ndarray | None]:
    """``cv2.findHomography`` with an honest return type.

    OpenCV's stubs declare an array, but the call returns ``None`` for degenerate input
    (for example collinear points); typing it as optional keeps those checks meaningful.
    """
    result: Any = cv2.findHomography(
        src, dst, method, threshold, maxIters=RANSAC_MAX_ITERS, confidence=RANSAC_CONFIDENCE
    )
    return result[0], result[1]


def fit_homography(sheet_pts: np.ndarray, photo_pts: np.ndarray, threshold_px: float) -> Homography:
    """RANSAC homography refined on its inliers; RMSE over the inliers."""
    cv2.setRNGSeed(0)
    matrix, mask = find_homography(sheet_pts, photo_pts, cv2.RANSAC, threshold_px)
    if matrix is None or mask is None:
        raise PhotoRejectedError("homography could not be estimated from the markers")
    inlier = mask.ravel().astype(bool)
    projected = project(matrix, sheet_pts[inlier])
    rmse = float(np.sqrt(np.mean(np.sum((projected - photo_pts[inlier]) ** 2, axis=1))))
    return Homography(matrix, int(inlier.sum()), len(sheet_pts), rmse)


def project(matrix: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Apply a homography to an (n, 2) array."""
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(pts, matrix).reshape(-1, 2)


def hull_coverage(centres_pt: np.ndarray, page_area_pt2: float) -> float:
    if len(centres_pt) < 3:
        return 0.0
    hull = cv2.convexHull(centres_pt.astype(np.float32))
    return float(cv2.contourArea(hull)) / page_area_pt2


def rectify(
    image: np.ndarray,
    matrix: np.ndarray,
    rect_pt: tuple[float, float, float, float],
    size_px: tuple[int, int],
) -> np.ndarray:
    """Warp the sheet rectangle ``rect_pt`` of the photo into an upright ``size_px`` image."""
    x0, y0, x1, y1 = rect_pt
    w, h = size_px
    src = project(matrix, np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])).astype(np.float32)
    dst = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
    warp = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(image, warp, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)


def _decode_one(img: np.ndarray) -> str:
    for detector in (cv2.QRCodeDetectorAruco(), cv2.QRCodeDetector()):
        text, _, _ = detector.detectAndDecode(img)
        if text:
            return str(text)
    return ""


def _variants(crop: np.ndarray) -> Iterator[np.ndarray]:
    """The rectified QR as-is, sharpened, and binarised (adaptive, Otsu)."""
    yield crop
    soft = cv2.GaussianBlur(crop, (0, 0), UNSHARP_SIGMA)
    yield cv2.addWeighted(crop, 2.0, soft, -1.0, 0)
    block = (crop.shape[0] // ADAPTIVE_BLOCK_DIVISOR) | 1
    yield cv2.adaptiveThreshold(
        crop, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 5
    )
    yield cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]


def read_qr(
    gray: np.ndarray, matrix: np.ndarray, sheet: Sheet, side_px: int, padding: float
) -> dict[str, Payload | str]:
    """Decode each QR slot. Value: the verified payload, or the reason it failed."""
    results: dict[str, Payload | str] = {}
    for qr in sheet.qr:
        x0, y0, x1, y1 = qr.rect_pt
        pad = (x1 - x0) * padding
        zone = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        text = ""
        for size in (side_px, round(side_px * QR_UPSCALE)):
            for variant in _variants(rectify(gray, matrix, zone, (size, size))):
                text = _decode_one(variant)
                if text:
                    break
            if text:
                break
        if not text:
            results[qr.slot] = "QR not decoded"
            continue
        try:
            results[qr.slot] = decode_payload(text)
        except PayloadError as exc:
            results[qr.slot] = str(exc)
    return results
