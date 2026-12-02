"""Per-photo quality signals: blur, non-planarity, OCR agreement.

- **Blur**: variance of the Laplacian of the sheet *rectified* to a fixed resolution, over
  the notice content box only, so photos taken at different distances compare fairly.
- **Non-planarity**: homographies fitted to marker subsets (each trifold panel, the left and
  right halves), each with its worst marker left out, are compared with the global
  homography over their own region. A flat sheet agrees everywhere; a folded or crumpled
  one does not, and a single curled corner cannot dominate the score.
- **OCR agreement**: each single-line field is rectified, cleaned (binarised, neighbouring
  ink at the crop edge removed, white border added) and read with Tesseract; the character
  error rate against the ground-truth text is a soft check of alignment. OCR
  makes its own mistakes, so this never rejects a photo on its own.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Final

import cv2
import numpy as np
import pytesseract

from noticewise.data.photos.config import PAGE_HEIGHT_IN, PAGE_WIDTH_IN, POINTS_PER_IN, OcrSettings
from noticewise.data.photos.detect import find_homography, project, rectify
from noticewise.data.photos.schema import OcrResult, Sheet

GRID_STEPS: Final = 6
MIN_SUBSET_MARKERS: Final = 4
CONTENT_ERODE_PX: Final = 5
HALF: Final = 0.5
PAGE_W_PT: Final = PAGE_WIDTH_IN * POINTS_PER_IN
PAGE_H_PT: Final = PAGE_HEIGHT_IN * POINTS_PER_IN


def blur_score(gray: np.ndarray, matrix: np.ndarray, sheet: Sheet, px_per_in: int) -> float:
    """Variance of the Laplacian over the content box of the rectified sheet."""
    scale = px_per_in / POINTS_PER_IN
    x0, y0, x1, y1 = sheet.content_box_pt
    size = (round((x1 - x0) * scale), round((y1 - y0) * scale))
    rect = rectify(gray, matrix, sheet.content_box_pt, size)
    # rectify() fills outside the photo with white: an all-black source marks what is inside
    inside = rectify(np.zeros_like(gray), matrix, sheet.content_box_pt, size) == 0
    mask = (
        cv2.erode(inside.astype(np.uint8), np.ones((CONTENT_ERODE_PX, CONTENT_ERODE_PX), np.uint8))
        > 0
    )
    if not mask.any():
        return 0.0
    lap = cv2.Laplacian(rect.astype(np.float64), cv2.CV_64F)
    return float(lap[mask].var())


@dataclass(frozen=True)
class Subset:
    name: str
    region_pt: tuple[float, float, float, float]
    marker_ids: frozenset[int]


def subsets(sheet: Sheet) -> list[Subset]:
    """The three trifold panels and the left/right halves, with their markers."""
    panels: dict[str, list[int]] = {"top": [], "middle": [], "bottom": []}
    left: list[int] = []
    right: list[int] = []
    for m in sheet.markers:
        cx = sum(p[0] for p in m.corners_pt) / 4
        panels[m.panel].append(m.id)
        if cx <= PAGE_W_PT / 2 + 1:
            left.append(m.id)
        if cx >= PAGE_W_PT / 2 - 1:
            right.append(m.id)
    bounds = {"top": 0.0, "middle": PAGE_H_PT / 3, "bottom": 2 * PAGE_H_PT / 3, "end": PAGE_H_PT}
    return [
        Subset(
            "top_panel", (0.0, bounds["top"], PAGE_W_PT, bounds["middle"]), frozenset(panels["top"])
        ),
        Subset(
            "middle_panel",
            (0.0, bounds["middle"], PAGE_W_PT, bounds["bottom"]),
            frozenset(panels["middle"]),
        ),
        Subset(
            "bottom_panel",
            (0.0, bounds["bottom"], PAGE_W_PT, bounds["end"]),
            frozenset(panels["bottom"]),
        ),
        Subset("left_half", (0.0, 0.0, PAGE_W_PT / 2, PAGE_H_PT), frozenset(left)),
        Subset("right_half", (PAGE_W_PT / 2, 0.0, PAGE_W_PT, PAGE_H_PT), frozenset(right)),
    ]


def non_planarity(
    matrix: np.ndarray,
    detected: dict[int, np.ndarray],
    sheet: Sheet,
) -> tuple[float, dict[str, float]]:
    """Largest disagreement (px) between a subset homography and the global one.

    Each subset with at least 4 detected markers gets a least-squares homography from its
    own marker corners, which is compared with the global homography on a grid over the
    subset's region. On real paper one curled corner used to dominate this score, so a
    subset with 5 or more markers is scored with its worst marker left out: every
    leave-one-marker-out fit is tried and the smallest disagreement is kept. A fold moves
    whole panels, so it survives the removal of any single marker; a lifted corner does
    not. (RANSAC subset fits were tried and rejected: on curled paper every marker is a few
    pixels off, RANSAC keeps 3 markers and the fit extrapolates; it scored real flat sheets
    higher than least squares did.) Returns the maximum and the value per subset.
    """
    corners = {m.id: np.asarray(m.corners_pt, dtype=np.float64) for m in sheet.markers}
    per_subset: dict[str, float] = {}
    for subset in subsets(sheet):
        ids = sorted(i for i in subset.marker_ids if i in detected)
        if len(ids) < MIN_SUBSET_MARKERS:
            continue
        candidates = (
            [ids] if len(ids) == MIN_SUBSET_MARKERS else [[i for i in ids if i != d] for d in ids]
        )
        scores = [
            _disagreement(matrix, corners, detected, keep, subset.region_pt) for keep in candidates
        ]
        valid = [v for v in scores if v is not None]
        if valid:
            per_subset[subset.name] = min(valid)
    return (max(per_subset.values()) if per_subset else 0.0), per_subset


def _disagreement(
    matrix: np.ndarray,
    corners: dict[int, np.ndarray],
    detected: dict[int, np.ndarray],
    ids: list[int],
    region_pt: tuple[float, float, float, float],
) -> float | None:
    src = np.vstack([corners[i] for i in ids])
    dst = np.vstack([detected[i] for i in ids])
    local, _ = find_homography(src, dst, 0)
    if local is None:
        return None
    x0, y0, x1, y1 = region_pt
    gx, gy = np.meshgrid(np.linspace(x0, x1, GRID_STEPS), np.linspace(y0, y1, GRID_STEPS))
    grid = np.column_stack([gx.ravel(), gy.ravel()])
    return float(np.linalg.norm(project(local, grid) - project(matrix, grid), axis=1).max())


def page_diagonal_px(matrix: np.ndarray) -> float:
    corners = project(
        matrix, np.array([[0, 0], [PAGE_W_PT, PAGE_H_PT], [PAGE_W_PT, 0], [0, PAGE_H_PT]])
    )
    return float(
        max(np.linalg.norm(corners[0] - corners[1]), np.linalg.norm(corners[2] - corners[3]))
    )


# ------------------------------------------------------------------------- OCR


def levenshtein(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def normalize_for_ocr(text: str) -> str:
    """Casefold, strip diacritics (Tesseract eng cannot read them), collapse whitespace."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.casefold().split())


def cer(truth: str, read: str) -> float:
    return levenshtein(truth, read) / max(1, len(truth))


def prepare_for_ocr(crop: np.ndarray, settings: OcrSettings) -> np.ndarray:
    """Clean a rectified field crop for single-line OCR.

    The crop is the field box plus padding, so it also catches slivers of the lines above
    and below and fragments of neighbouring words; Tesseract's single-line mode then often
    returns nothing. The crop is binarised (Otsu; light text on a dark band is inverted),
    ink that touches the crop edge is removed (it belongs to a neighbour: the field itself
    sits inside the padding), and a white border is added, which Tesseract needs.
    """
    _, binary = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if (binary == 0).mean() > HALF:
        binary = 255 - binary
    if settings.clear_edge_ink:
        ink = (binary == 0).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
        h, w = binary.shape
        for k in range(1, count):
            x, y, bw, bh = (int(v) for v in stats[k, :4])
            if x == 0 or y == 0 or x + bw >= w or y + bh >= h:
                binary[labels == k] = 255
    b = settings.white_border_px
    return cv2.copyMakeBorder(binary, b, b, b, b, cv2.BORDER_CONSTANT, value=255)


def ocr_field(
    gray: np.ndarray,
    matrix: np.ndarray,
    box_pt: tuple[float, float, float, float],
    truth: str,
    settings: OcrSettings,
) -> OcrResult:
    """Rectify one field box (sheet points) and read it with Tesseract."""
    pad = settings.padding_pt
    x0, y0, x1, y1 = box_pt
    scale = settings.px_per_in / POINTS_PER_IN
    rect = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    size = (max(8, round((rect[2] - rect[0]) * scale)), max(8, round((rect[3] - rect[1]) * scale)))
    crop = prepare_for_ocr(rectify(gray, matrix, rect, size), settings)
    read = " ".join(
        pytesseract.image_to_string(
            crop, lang=settings.language, config=f"--psm {settings.psm}"
        ).split()
    )
    return OcrResult(
        text=read,
        cer=round(cer(truth, read), 4),
        cer_normalized=round(cer(normalize_for_ocr(truth), normalize_for_ocr(read)), 4),
    )


def tesseract_version() -> str | None:
    """Installed Tesseract version, or None when the binary is missing."""
    try:
        return str(pytesseract.get_tesseract_version())
    except (pytesseract.TesseractNotFoundError, OSError):
        return None
