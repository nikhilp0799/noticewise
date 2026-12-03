"""Synthetic photos of printed sheets with a *known* sheet -> photo mapping.

Used by the tests (to measure where mapped boxes land) and by the demo. A sheet is
rasterised, warped by a chosen homography onto a textured background, and degraded with
blur, noise, brightness/gamma changes, a JPEG round-trip and an optional crop. A fold
splits the sheet at crease lines and warps each panel with its own homography (continuous
at the creases), which is what a real trifold looks like to the camera.

These photos are never mixed with real ones (they go to ``data/photos/simulated/``).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import cv2
import numpy as np
import pymupdf

from noticewise.data import pdfops
from noticewise.data.locate import open_pdf
from noticewise.data.photos.config import PAGE_HEIGHT_IN, PAGE_WIDTH_IN, POINTS_PER_IN
from noticewise.data.photos.detect import project

PAGE_W_PT: Final = PAGE_WIDTH_IN * POINTS_PER_IN
PAGE_H_PT: Final = PAGE_HEIGHT_IN * POINTS_PER_IN
MAX_PIXEL: Final = 255.0
SHADOW_SOFTNESS: Final = 0.02  # width of the shadow edge, as a fraction of the photo


@dataclass(frozen=True)
class Distortion:
    """How to photograph a sheet. Angles in degrees, sizes in pixels."""

    canvas: tuple[int, int] = (3000, 3000)  # photo width, height
    sheet_height_px: float = 2700.0  # sheet height before perspective (~245 px/in, like a phone)
    rotation_deg: float = 0.0
    perspective: float = 0.0  # max corner offset as a fraction of the sheet height
    blur_sigma: float = 0.0
    noise_std: float = 0.0
    brightness: float = 1.0
    gamma: float = 1.0
    jpeg_quality: int | None = None
    crop: tuple[float, float, float, float] = (
        0.0,
        0.0,
        0.0,
        0.0,
    )  # left, top, right, bottom fractions
    creases_pt: tuple[float, ...] = ()  # fold lines (sheet y, points)
    fold_px: float = 0.0  # displacement of each successive panel's far edge
    background: str = "noise"  # noise | stripes
    # Photometric only (no pixel moves). Off by default, and draw no random numbers when off,
    # so photos made without them are unchanged.
    shadow_strength: float = 0.0  # darkening of a soft-edged region (0 = off)
    shadow_coverage: float = 0.3  # fraction of the photo the shadow covers
    illumination: float = 0.0  # brightness falls by up to this across the photo (0 = off)
    tint: float = 0.0  # > 0 warmer (red up, blue down), < 0 cooler


@dataclass
class SimulatedPhoto:
    image: np.ndarray  # RGB uint8
    homographies: list[np.ndarray]  # one per panel, sheet points -> photo pixels
    panel_bounds_pt: list[float] = field(default_factory=list)  # y boundaries, len = panels + 1

    def truth(self, points_pt: np.ndarray) -> np.ndarray:
        """True photo position of sheet points (each uses the panel it lies in)."""
        out = np.empty((len(points_pt), 2))
        for i, (x, y) in enumerate(points_pt):
            panel = 0
            for k in range(1, len(self.panel_bounds_pt) - 1):
                if y >= self.panel_bounds_pt[k]:
                    panel = k
            out[i] = project(self.homographies[panel], np.array([[x, y]]))[0]
        return out


def render_sheet(printset_pdf: Path, sheet: int, px_per_in: int) -> np.ndarray:
    """Rasterise sheet ``sheet`` (1-based) of a printset PDF."""
    with open_pdf(printset_pdf.read_bytes()) as doc:
        page: pymupdf.Page = doc[sheet - 1]
        return pdfops.rasterize(page, px_per_in)


def _background(canvas: tuple[int, int], kind: str, rng: random.Random) -> np.ndarray:
    w, h = canvas
    gen = np.random.default_rng(rng.randrange(2**32))
    base = np.full((h, w, 3), (96, 88, 80), dtype=np.float64)
    if kind == "stripes":
        stripes = ((np.arange(w)[None, :] // 24) % 2) * 60.0
        base += stripes[..., None]
    base += gen.normal(0, 12, size=base.shape)
    return np.clip(base, 0, 255).astype(np.uint8)


def base_homography(d: Distortion, rng: random.Random) -> np.ndarray:
    """Sheet points -> photo pixels for a flat sheet."""
    w, h = d.canvas
    sh = d.sheet_height_px
    sw = sh * PAGE_W_PT / PAGE_H_PT
    cx, cy = w / 2, h / 2
    rect = np.array([[-sw / 2, -sh / 2], [sw / 2, -sh / 2], [sw / 2, sh / 2], [-sw / 2, sh / 2]])
    jitter = (
        np.array([[rng.uniform(-1, 1), rng.uniform(-1, 1)] for _ in range(4)]) * d.perspective * sh
    )
    theta = math.radians(d.rotation_deg)
    rot = np.array([[math.cos(theta), -math.sin(theta)], [math.sin(theta), math.cos(theta)]])
    dst = (rect + jitter) @ rot.T + np.array([cx, cy])
    src = np.array([[0, 0], [PAGE_W_PT, 0], [PAGE_W_PT, PAGE_H_PT], [0, PAGE_H_PT]])
    return cv2.getPerspectiveTransform(src.astype(np.float32), dst.astype(np.float32)).astype(
        np.float64
    )


def panel_homographies(
    base: np.ndarray, d: Distortion, rng: random.Random
) -> tuple[list[np.ndarray], list[float]]:
    """One homography per panel, agreeing with the previous panel along each crease."""
    bounds = [0.0, *sorted(d.creases_pt), PAGE_H_PT]
    mats = [base]
    for k in range(1, len(bounds) - 1):
        prev = mats[-1]
        y_crease, y_far = bounds[k], bounds[k + 1]
        src = np.array([[0, y_crease], [PAGE_W_PT, y_crease], [PAGE_W_PT, y_far], [0, y_far]])
        dst = project(prev, src)
        offset = np.array([rng.uniform(-1, 1), rng.uniform(0.5, 1)]) * d.fold_px
        dst[2:] += offset
        mats.append(
            cv2.getPerspectiveTransform(src.astype(np.float32), dst.astype(np.float32)).astype(
                np.float64
            )
        )
    return mats, bounds


def _directional(shape: tuple[int, int], angle: float) -> np.ndarray:
    """Position of every pixel along a direction, scaled to [0, 1]."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    proj = xx * math.cos(angle) + yy * math.sin(angle)
    span = float(proj.max() - proj.min())
    return (proj - proj.min()) / span if span > 0 else np.zeros_like(proj)


def _lighting(img: np.ndarray, d: Distortion, rng: random.Random) -> np.ndarray:
    """Uneven light, a soft shadow edge and a colour tint. Never moves a pixel."""
    if d.illumination > 0:
        ramp = _directional(img.shape[:2], rng.uniform(0, 2 * math.pi))
        img = img * (1 - d.illumination * ramp)[..., None]
    if d.shadow_strength > 0:
        ramp = _directional(img.shape[:2], rng.uniform(0, 2 * math.pi))
        edge = float(np.quantile(ramp, 1 - d.shadow_coverage))
        soft = 1 / (1 + np.exp(-(ramp - edge) / SHADOW_SOFTNESS))
        img = img * (1 - d.shadow_strength * soft)[..., None]
    if d.tint != 0:
        img = img * np.array([1 + d.tint, 1.0, 1 - d.tint])
    return img


def photograph(
    sheet_rgb: np.ndarray, sheet_px_per_in: int, d: Distortion, seed: int
) -> SimulatedPhoto:
    """Render one synthetic photo of a rasterised sheet."""
    rng = random.Random(seed)  # noqa: S311 - synthetic data
    scale = sheet_px_per_in / POINTS_PER_IN
    # sheet pixels -> sheet points; pixel i covers [i, i+1) / scale, so its centre (the
    # point OpenCV samples) is at (i + 0.5) / scale
    to_pt = np.array([[1 / scale, 0, 0.5 / scale], [0, 1 / scale, 0.5 / scale], [0, 0, 1.0]])
    mats, bounds = panel_homographies(base_homography(d, rng), d, rng)
    w, h = d.canvas
    out = _background(d.canvas, d.background, rng).astype(np.float64)
    for k, mat in enumerate(mats):
        y0, y1 = bounds[k] * scale, bounds[k + 1] * scale
        mask = np.zeros(sheet_rgb.shape[:2], dtype=np.uint8)
        mask[math.floor(y0) : math.ceil(y1), :] = 255
        warp = mat @ to_pt
        panel = cv2.warpPerspective(sheet_rgb, warp, (w, h), flags=cv2.INTER_LINEAR)
        pmask = (
            cv2.warpPerspective(mask, warp, (w, h), flags=cv2.INTER_LINEAR).astype(np.float64)[
                ..., None
            ]
            / 255
        )
        out = out * (1 - pmask) + panel.astype(np.float64) * pmask
    if d.brightness != 1.0 or d.gamma != 1.0:
        out = MAX_PIXEL * ((out / MAX_PIXEL) ** d.gamma) * d.brightness
    out = _lighting(out, d, rng)
    if d.blur_sigma > 0:
        out = np.asarray(cv2.GaussianBlur(out, (0, 0), d.blur_sigma), dtype=np.float64)
    if d.noise_std > 0:
        out = out + np.random.default_rng(seed).normal(0, d.noise_std, size=out.shape)
    img = np.clip(out, 0, 255).astype(np.uint8)
    if d.jpeg_quality is not None:
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, d.jpeg_quality])
        decoded = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED) if ok else None
        if decoded is not None:
            img = np.asarray(decoded, dtype=np.uint8)
    left, top, right, bottom = d.crop
    x0, y0 = round(left * w), round(top * h)
    x1, y1 = w - round(right * w), h - round(bottom * h)
    img = img[y0:y1, x0:x1].copy()
    shift = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], dtype=np.float64)
    return SimulatedPhoto(img, [shift @ m for m in mats], bounds)


def rotate_photo(photo: SimulatedPhoto, quarter_turns: int) -> SimulatedPhoto:
    """Rotate the photo itself by 90 degrees clockwise ``quarter_turns`` times."""
    img = photo.image
    mats = photo.homographies
    for _ in range(quarter_turns % 4):
        h = img.shape[0]
        img = np.ascontiguousarray(np.rot90(img, k=-1))
        turn = np.array([[0, -1, h - 1], [1, 0, 0], [0, 0, 1]], dtype=np.float64)
        mats = [turn @ m for m in mats]
    return SimulatedPhoto(img, mats, photo.panel_bounds_pt)


# Named distortions for the CLI demo: variant -> (condition folder, distortion)
VARIANTS: Final[dict[str, tuple[str, Distortion]]] = {
    "mild_tilt": (
        "tilted_30deg",
        Distortion(
            rotation_deg=4.0, perspective=0.04, blur_sigma=0.8, noise_std=3.0, jpeg_quality=90
        ),
    ),
    "strong_perspective": (
        "handheld_skew",
        Distortion(
            rotation_deg=-12.0,
            perspective=0.14,
            blur_sigma=1.0,
            noise_std=4.0,
            brightness=0.85,
            jpeg_quality=85,
        ),
    ),
    "trifold": (
        "trifold_creases",
        Distortion(
            rotation_deg=2.0,
            perspective=0.03,
            creases_pt=(PAGE_H_PT / 3, 2 * PAGE_H_PT / 3),
            fold_px=45.0,
            blur_sigma=0.8,
            noise_std=3.0,
            jpeg_quality=90,
        ),
    ),
}
