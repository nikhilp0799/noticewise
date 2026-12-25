"""OpenCV preprocessing for pipeline A: find the page, flatten it, turn it upright.

Nothing here uses the 2B fiducial markers, so a photo with its markers inpainted is
handled exactly like the original. Every step records its transform, and the product
``matrix`` maps original-image pixels to preprocessed pixels, so OCR boxes map back.

1. **Page detection:** two views of the downscaled, blurred grey image (bright pixels by
   Otsu's threshold, and closed Canny edges, which survive a strong shadow); in each, the
   largest contours' convex hulls simplified to 4 corners (a folded page needs a coarser
   tolerance), covering 25-98 % of the image with corner angles within 90 +/- 35 degrees
   and every corner clear of the image edge. The largest valid outline wins. A clean
   render (the page *is* the image) and a photo whose page runs off the frame find no such
   polygon, so they keep the whole image and record ``page_found: false``.
2. **Perspective warp** of a found page to a letter page at 150 px/in (1275 x 1650), the
   resolution of the clean renders.
3. **Orientation:** a quarter turn when the page is wider than tall, then Tesseract's
   orientation detection (OSD) for upside-down pages, applied only when confident.
4. **Deskew:** the median angle of long near-horizontal Hough lines on the text, within
   +/- 5 degrees.
5. **Binarisation** (optional, a val knob): adaptive Gaussian threshold after a median blur.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Final

import cv2
import numpy as np
import pytesseract

PAGE_PX: Final = (1275, 1650)  # letter at 150 px/in, portrait (width, height)
DETECT_MAX_SIDE: Final = 1000
MIN_PAGE_FRACTION: Final = 0.25
MAX_PAGE_FRACTION: Final = 0.98
MAX_CORNER_ANGLE_ERROR: Final = 35.0
LETTER_ASPECT: Final = 11 / 8.5
ASPECT_TOLERANCE: Final = 0.15  # relative; perspective changes the apparent ratio a little
APPROX_EPSILONS: Final = (0.02, 0.03, 0.04, 0.05, 0.06)
BORDER_MARGIN: Final = 0.005  # a corner this close to the image edge is not a page corner
MAX_SKEW_DEG: Final = 5.0
MIN_SKEW_DEG: Final = 0.2
FALLBACK_MAX_SIDE: Final = 2200
OSD_MIN_CONFIDENCE: Final = 2.0
ADAPTIVE_BLOCK: Final = 31
ADAPTIVE_C: Final = 15
_ROTATE_RE: Final = re.compile(r"Rotate:\s*(\d+)")
_OSD_CONF_RE: Final = re.compile(r"Orientation confidence:\s*([\d.]+)")


@dataclass(frozen=True)
class Options:
    detect_page: bool = True
    orient: bool = True
    deskew: bool = True
    binarize: bool = False


@dataclass(frozen=True)
class Preprocessed:
    image: np.ndarray  # grey uint8, ready for OCR
    matrix: np.ndarray  # 3x3, original pixels -> preprocessed pixels
    page_found: bool
    quad: np.ndarray | None  # 4x2 page corners in original pixels (TL, TR, BR, BL)
    quarter_turns: int  # counter-clockwise turns applied after the warp
    skew_deg: float

    def to_original(self, points: np.ndarray) -> np.ndarray:
        """Map (n, 2) preprocessed-pixel points back to the original image."""
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, np.linalg.inv(self.matrix)).reshape(-1, 2)

    def box_to_original(
        self, box: tuple[float, float, float, float]
    ) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = box
        pts = self.to_original(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]))
        return (
            round(float(pts[:, 0].min()), 2),
            round(float(pts[:, 1].min()), 2),
            round(float(pts[:, 0].max()), 2),
            round(float(pts[:, 1].max()), 2),
        )


def to_grey(rgb: np.ndarray) -> np.ndarray:
    return rgb if rgb.ndim == 2 else cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)


def order_corners(points: np.ndarray) -> np.ndarray:
    """Top-left, top-right, bottom-right, bottom-left (image coordinates)."""
    pts = np.asarray(points, dtype=np.float64).reshape(4, 2)
    total = pts.sum(axis=1)
    diff = pts[:, 1] - pts[:, 0]
    return np.array(
        [
            pts[int(np.argmin(total))],
            pts[int(np.argmin(diff))],
            pts[int(np.argmax(total))],
            pts[int(np.argmax(diff))],
        ]
    )


def _angles_ok(quad: np.ndarray) -> bool:
    for i in range(4):
        a, b, c = quad[i - 1], quad[i], quad[(i + 1) % 4]
        u, v = a - b, c - b
        cos = float(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v) + 1e-9))
        angle = math.degrees(math.acos(max(-1.0, min(1.0, cos))))
        if abs(angle - 90) > MAX_CORNER_ANGLE_ERROR:
            return False
    return True


def _letter_shaped(quad: np.ndarray) -> bool:
    """Mean long side over mean short side close to a letter page's 11 / 8.5: an outline
    that took in part of the table around the page is not."""
    # Plain floats: numpy 2.4's stubs (the Python 3.11 lock) can't divide its scalar by
    # what max() and min() return for two of them.
    horizontal = float(np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2
    vertical = float(np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2
    ratio = max(horizontal, vertical) / max(1e-9, min(horizontal, vertical))
    return bool(abs(ratio / LETTER_ASPECT - 1) <= ASPECT_TOLERANCE)


def _inside(quad: np.ndarray, width: int, height: int) -> bool:
    """Every corner clear of the image edge: a region cut by the frame (a page running off
    the photo, or white space below a full-width band on a clean render) is not a page."""
    mx, my = BORDER_MARGIN * width, BORDER_MARGIN * height
    xs, ys = quad[:, 0], quad[:, 1]
    return bool(
        xs.min() > mx and ys.min() > my and xs.max() < width - mx and ys.max() < height - my
    )


def _quad_from(contour: np.ndarray, scale: float, width: int, height: int) -> np.ndarray | None:
    """A 4-corner page outline from one contour, or None. A folded page's hull has more
    than 4 vertices, so the tolerance grows until 4 remain."""
    hull = cv2.convexHull(contour)
    perimeter = cv2.arcLength(hull, True)
    for epsilon in APPROX_EPSILONS:
        approx = cv2.approxPolyDP(hull, epsilon * perimeter, True)
        if len(approx) == 4:
            quad = order_corners(approx.reshape(4, 2) / scale)
            if _angles_ok(quad) and _inside(quad, width, height) and _letter_shaped(quad):
                return quad
            return None
        if len(approx) < 4:
            return None
    return None


def _masks(small: np.ndarray) -> list[np.ndarray]:
    """Two views of where the page is: bright pixels (Otsu) and closed edges (Canny). A
    strong shadow splits the bright view; the edge view still follows the paper's edge."""
    blurred = cv2.GaussianBlur(small, (7, 7), 0)
    _, bright = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    edges = cv2.Canny(blurred, 30, 90)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    return [bright, edges]


def detect_page(grey: np.ndarray) -> np.ndarray | None:
    """The page's 4 corners in ``grey``'s pixels, or None: the largest valid outline found
    in either view."""
    height, width = grey.shape[:2]
    scale = min(1.0, DETECT_MAX_SIDE / max(height, width))
    small = cv2.resize(grey, (round(width * scale), round(height * scale)))
    area = float(small.shape[0] * small.shape[1])
    best: tuple[float, np.ndarray] | None = None
    for mask in _masks(small):
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:3]:
            fraction = cv2.contourArea(cv2.convexHull(contour)) / area
            if not MIN_PAGE_FRACTION <= fraction <= MAX_PAGE_FRACTION:
                continue
            quad = _quad_from(contour, scale, width, height)
            if quad is not None and (best is None or fraction > best[0]):
                best = (fraction, quad)
    return None if best is None else best[1]


def _warp(quad: np.ndarray) -> tuple[np.ndarray, tuple[int, int]]:
    top = np.linalg.norm(quad[1] - quad[0])
    side = np.linalg.norm(quad[3] - quad[0])
    w, h = PAGE_PX if side >= top else PAGE_PX[::-1]
    dst = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
    return cv2.getPerspectiveTransform(quad.astype(np.float32), dst).astype(np.float64), (w, h)


def _scale(factor: float) -> np.ndarray:
    return np.array([[factor, 0, 0], [0, factor, 0], [0, 0, 1]], dtype=np.float64)


def _quarter_turn_matrix(turns: int, size: tuple[int, int]) -> np.ndarray:
    """Counter-clockwise quarter turns of a ``size`` (w, h) image, as cv2.rotate does."""
    w, h = size
    turns %= 4
    if turns == 0:
        return np.eye(3)
    if turns == 1:  # ROTATE_90_COUNTERCLOCKWISE: (x, y) -> (y, w - x)
        return np.array([[0, 1, 0], [-1, 0, w], [0, 0, 1]], dtype=np.float64)
    if turns == 2:
        return np.array([[-1, 0, w], [0, -1, h], [0, 0, 1]], dtype=np.float64)
    return np.array([[0, -1, h], [1, 0, 0], [0, 0, 1]], dtype=np.float64)


_ROTATIONS: Final = {
    1: cv2.ROTATE_90_COUNTERCLOCKWISE,
    2: cv2.ROTATE_180,
    3: cv2.ROTATE_90_CLOCKWISE,
}


def turn(image: np.ndarray, turns: int) -> np.ndarray:
    turns %= 4
    return image if turns == 0 else cv2.rotate(image, _ROTATIONS[turns])


def osd_turns(grey: np.ndarray) -> int:
    """Counter-clockwise quarter turns that make the text upright, from Tesseract OSD; 0 when
    OSD fails or is not confident."""
    try:
        osd = pytesseract.image_to_osd(grey)
    except pytesseract.TesseractError:
        return 0
    rotate, conf = _ROTATE_RE.search(osd), _OSD_CONF_RE.search(osd)
    if rotate is None or conf is None or float(conf[1]) < OSD_MIN_CONFIDENCE:
        return 0
    # OSD's "Rotate: r" is the clockwise rotation that makes the text upright.
    return (-int(rotate[1]) // 90) % 4


def skew_angle(grey: np.ndarray) -> float:
    """Dominant text-line angle in degrees (positive = clockwise), 0 when unclear."""
    _, ink = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = cv2.dilate(ink, np.ones((3, 25), np.uint8))
    min_len = grey.shape[1] // 6
    lines = cv2.HoughLinesP(
        cv2.Canny(ink, 50, 150), 1, math.pi / 720, 150, minLineLength=min_len, maxLineGap=10
    )
    if lines is None:
        return 0.0
    angles = [math.degrees(math.atan2(y1 - y0, x1 - x0)) for x0, y0, x1, y1 in lines.reshape(-1, 4)]
    near = [a for a in angles if abs(a) <= MAX_SKEW_DEG]
    return float(np.median(near)) if near else 0.0


def _rotation(angle_deg: float, size: tuple[int, int]) -> np.ndarray:
    w, h = size
    affine = cv2.getRotationMatrix2D((w / 2, h / 2), angle_deg, 1.0)
    return np.vstack([affine, [0, 0, 1]])


def preprocess(rgb: np.ndarray, options: Options = Options()) -> Preprocessed:
    grey = to_grey(rgb)
    height, width = grey.shape[:2]
    quad = detect_page(grey) if options.detect_page else None
    if quad is not None:
        matrix, size = _warp(quad)
        image = cv2.warpPerspective(grey, matrix, size, flags=cv2.INTER_AREA, borderValue=255)
    else:
        factor = min(1.0, FALLBACK_MAX_SIDE / max(height, width))
        matrix = _scale(factor)
        size = (round(width * factor), round(height * factor))
        image = grey if factor == 1.0 else cv2.resize(grey, size, interpolation=cv2.INTER_AREA)
    turns = 0
    if options.orient:
        if quad is not None and size[0] > size[1]:
            turns = 1
        turns = (turns + osd_turns(turn(image, turns))) % 4
        if turns:
            matrix = _quarter_turn_matrix(turns, size) @ matrix
            image = turn(image, turns)
            size = (image.shape[1], image.shape[0])
    skew = 0.0
    if options.deskew:
        skew = skew_angle(image)
        if abs(skew) >= MIN_SKEW_DEG:
            rotation = _rotation(skew, size)
            image = cv2.warpAffine(
                image, rotation[:2], size, flags=cv2.INTER_LINEAR, borderValue=255
            )
            matrix = rotation @ matrix
        else:
            skew = 0.0
    if options.binarize:
        image = cv2.adaptiveThreshold(
            cv2.medianBlur(image, 3),
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            ADAPTIVE_BLOCK,
            ADAPTIVE_C,
        )
    return Preprocessed(image, matrix, quad is not None, quad, turns, round(skew, 3))


def corner_error(found: np.ndarray | None, truth: np.ndarray) -> float | None:
    """Largest distance between found and true page corners (original pixels)."""
    if found is None:
        return None
    return round(
        float(np.linalg.norm(order_corners(found) - order_corners(truth), axis=1).max()), 2
    )
