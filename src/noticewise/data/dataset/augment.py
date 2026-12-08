"""Photo-like augmentations of clean train pages, with boxes mapped exactly.

The 2B simulator photographs the clean 2A page PNG instead of a printset sheet. It already
knows the exact page-point -> photo-pixel mapping (one homography per fold panel, crop and
quarter turns included), so every field box is mapped through the same matrices the
pixels were warped with. A box that crosses a fold crease is split at the crease and each
part mapped by its own panel; the panels agree along the crease, so the result is one exact
polygon.

Each variant's recipe and seed come from a hash of the notice, page and variant number, so
adding notices never changes an existing augmented image.
"""

from __future__ import annotations

import dataclasses
import hashlib
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

import cv2
import numpy as np
from PIL import Image

from noticewise.data.dataset.config import AugmentSettings, Recipe
from noticewise.data.dataset.items import (
    NoticeSource,
    bbox_of,
    image_ref,
    page_boxes,
    polygon,
    rel,
)
from noticewise.data.dataset.schema import Augmentation, Item, ItemField
from noticewise.data.photos.detect import project
from noticewise.data.photos.load import save_clean_jpeg
from noticewise.data.photos.simulate import (
    PAGE_H_PT,
    Distortion,
    SimulatedPhoto,
    photograph,
    rotate_photo,
)
from noticewise.data.schema import BBox

CROP_SIDES: Final = ("left", "top", "right", "bottom")
TRIFOLD_CREASES_PT: Final = (PAGE_H_PT / 3, 2 * PAGE_H_PT / 3)
MATRIX_DIGITS: Final = 9


def _seed(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:12], 16)


def variant_plan(
    notice_id: str, page: int, variant: int, settings: AugmentSettings
) -> tuple[str, int]:
    """(recipe name, seed) for one variant. The variants of a page use different recipes."""
    names = sorted(settings.recipes)
    start = _seed(f"augment-v{settings.version}:{notice_id}:{page}") % len(names)
    seed = _seed(f"augment-v{settings.version}:{notice_id}:{page}:{variant}")
    return names[(start + variant) % len(names)], seed


@dataclass(frozen=True)
class Sampled:
    distortion: Distortion
    quarter_turns: int
    params: dict[str, float | int]


def sample(recipe: Recipe, settings: AugmentSettings, seed: int) -> Sampled:
    """Draw one distortion from a recipe's ranges."""
    rng = random.Random(seed)  # noqa: S311 - synthetic data, not security

    def uni(r: tuple[float, float]) -> float:
        return round(rng.uniform(*r), 4) if r[0] != r[1] else r[0]

    params: dict[str, float | int] = {
        name: uni(getattr(recipe, name))
        for name in (
            "rotation_deg",
            "perspective",
            "blur_sigma",
            "noise_std",
            "brightness",
            "gamma",
            "shadow_strength",
            "shadow_coverage",
            "illumination",
            "tint",
            "fold_px",
        )
    }
    params["jpeg_quality"] = rng.randint(*recipe.jpeg_quality)
    params["quarter_turns"] = rng.randint(*recipe.quarter_turns)
    crop = dict.fromkeys(CROP_SIDES, 0.0)
    if recipe.crop_fraction[1] > 0:
        for side in rng.sample(CROP_SIDES, rng.randint(*recipe.crop_sides)):
            crop[side] = uni(recipe.crop_fraction)
            params[f"crop_{side}"] = crop[side]
    w, h = settings.canvas_px
    fold = float(params["fold_px"])
    d = Distortion(
        canvas=(w, h),
        sheet_height_px=settings.page_height_fraction * h,
        rotation_deg=float(params["rotation_deg"]),
        perspective=float(params["perspective"]),
        blur_sigma=float(params["blur_sigma"]),
        noise_std=float(params["noise_std"]),
        brightness=float(params["brightness"]),
        gamma=float(params["gamma"]),
        jpeg_quality=int(params["jpeg_quality"]),
        crop=(crop["left"], crop["top"], crop["right"], crop["bottom"]),
        creases_pt=TRIFOLD_CREASES_PT if fold > 0 else (),
        fold_px=fold,
        shadow_strength=float(params["shadow_strength"]),
        shadow_coverage=float(params["shadow_coverage"]),
        illumination=float(params["illumination"]),
        tint=float(params["tint"]),
    )
    return Sampled(d, int(params["quarter_turns"]), params)


def geometry_only(d: Distortion) -> Distortion:
    """The same geometry with every photometric effect off (for exactness checks)."""
    return dataclasses.replace(
        d,
        blur_sigma=0.0,
        noise_std=0.0,
        brightness=1.0,
        gamma=1.0,
        jpeg_quality=None,
        shadow_strength=0.0,
        illumination=0.0,
        tint=0.0,
    )


def take_photo(page_rgb: np.ndarray, dpi: int, sampled: Sampled, seed: int) -> SimulatedPhoto:
    photo = photograph(page_rgb, dpi, sampled.distortion, seed)
    return rotate_photo(photo, sampled.quarter_turns)


# ------------------------------------------------------------------------- exact boxes


def box_parts(box: BBox, bounds: list[float]) -> list[np.ndarray]:
    """The box split at the crease lines, as point rectangles (one per panel it touches)."""
    parts = []
    for k in range(len(bounds) - 1):
        top, bottom = max(box.y0, bounds[k]), min(box.y1, bounds[k + 1])
        if top < bottom:
            parts.append(
                np.array([[box.x0, top], [box.x1, top], [box.x1, bottom], [box.x0, bottom]])
            )
    return parts


def box_outline_pt(box: BBox, bounds: list[float]) -> np.ndarray:
    """The box outline in page points, with a vertex on each side where a crease crosses."""
    creases = [c for c in bounds[1:-1] if box.y0 < c < box.y1]
    right = [[box.x1, c] for c in creases]
    left = [[box.x0, c] for c in reversed(creases)]
    return np.array(
        [[box.x0, box.y0], [box.x1, box.y0], *right, [box.x1, box.y1], [box.x0, box.y1], *left]
    )


def _panel_matrix(photo: SimulatedPhoto, part: np.ndarray) -> np.ndarray:
    mid = float(part[:, 1].mean())
    return photo.homographies[sum(mid >= b for b in photo.panel_bounds_pt[1:-1])]


def part_visibility(quads: list[np.ndarray], width: int, height: int) -> tuple[str, float]:
    """In-frame state and visible area fraction of a polygon given as convex parts."""
    frame = np.array([[0, 0], [width, 0], [width, height], [0, height]], dtype=np.float32)
    total = inside = 0.0
    full = True
    for quad in quads:
        area = abs(float(cv2.contourArea(quad.astype(np.float32))))
        inter, _ = cv2.intersectConvexConvex(quad.astype(np.float32), frame)
        total += area
        inside += min(area, float(inter))
        full = full and all(0 <= x <= width and 0 <= y <= height for x, y in quad)
    if full and total > 0:
        return "full", 1.0
    fraction = inside / total if total > 0 else 0.0
    return ("none" if fraction == 0 else "partial"), round(fraction, 4)


def map_fields(source: NoticeSource, page: int, photo: SimulatedPhoto) -> tuple[ItemField, ...]:
    height, width = photo.image.shape[:2]
    bounds = photo.panel_bounds_pt
    out = []
    for pb in page_boxes(source.notice, page):
        outline = photo.truth(box_outline_pt(pb.box, bounds))
        quads = [project(_panel_matrix(photo, p), p) for p in box_parts(pb.box, bounds)]
        in_frame, fraction = part_visibility(quads, width, height)
        out.append(
            ItemField(
                path=pb.path,
                role=pb.role,
                text=pb.text,
                occurrence=pb.occurrence,
                line=pb.line,
                polygon_px=polygon(outline),
                bbox_px=bbox_of(outline),
                in_frame=in_frame,  # type: ignore[arg-type]
                visible_fraction=fraction,
            )
        )
    return tuple(out)


def load_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as img:
        return np.asarray(img.convert("RGB"))


def augment_item(
    clean: Item,
    source: NoticeSource,
    variant: int,
    settings: AugmentSettings,
    images_dir: Path,
    root: Path,
    *,
    final_images_dir: Path | None = None,
) -> Item:
    """One augmented variant of a clean train item; writes its JPEG to ``images_dir``."""
    if clean.source != "clean" or clean.split != "train":
        raise ValueError(f"only clean train items are augmented, got {clean.item_id}")
    recipe_name, seed = variant_plan(clean.notice_id, clean.page, variant, settings)
    return photographed_item(
        clean,
        source,
        recipe_name,
        seed,
        settings,
        images_dir,
        root,
        item_id=f"aug-{clean.notice_id}-p{clean.page}-v{variant}",
        item_source="augmented",
        final_images_dir=final_images_dir,
    )


def photographed_item(
    clean: Item,
    source: NoticeSource,
    recipe_name: str,
    seed: int,
    settings: AugmentSettings,
    images_dir: Path,
    root: Path,
    *,
    item_id: str,
    item_source: Literal["augmented", "simulated"],
    final_images_dir: Path | None = None,
) -> Item:
    """A simulated photo of a clean item with one recipe and seed, boxes mapped exactly.

    Train augmentation (``augmented``) and the Step 3 evaluation-only set (``simulated``)
    both use it, so the two are made the same way.
    """
    sampled = sample(settings.recipes[recipe_name], settings, seed)
    png = source.run_dir / source.notice.png_paths[clean.page]
    photo = take_photo(load_rgb(png), source.dpi, sampled, seed)
    written = images_dir / f"{item_id}.jpg"
    save_clean_jpeg(photo.image, written, settings.jpeg_quality)
    ref = image_ref(written, root)
    if final_images_dir is not None:
        ref = ref.model_copy(update={"path": rel(final_images_dir / written.name, root)})
    matrices = tuple(
        tuple(tuple(round(float(v), MATRIX_DIGITS) for v in row) for row in m)
        for m in photo.homographies
    )
    return Item.model_validate(
        clean.model_dump()
        | {
            "item_id": item_id,
            "source": item_source,
            "condition": recipe_name,
            "images": {"original": ref},
            "default_image": "original",
            "augmentation": Augmentation(
                recipe=recipe_name,
                seed=seed,
                params=sampled.params,
                quarter_turns=sampled.quarter_turns,
                panel_bounds_pt=tuple(photo.panel_bounds_pt),
                homographies=matrices,  # type: ignore[arg-type]
            ),
            "fields": map_fields(source, clean.page, photo),
        }
    )
