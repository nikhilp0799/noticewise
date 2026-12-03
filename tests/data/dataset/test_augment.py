"""Augmentation: boxes transform exactly (folds, crops and rotations included), train only."""

from __future__ import annotations

import random
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pytest

from noticewise.data.dataset.augment import (
    augment_item,
    box_parts,
    geometry_only,
    load_rgb,
    map_fields,
    sample,
    take_photo,
    variant_plan,
)
from noticewise.data.dataset.build import ITEMS_FILE
from noticewise.data.dataset.config import load_dataset_config
from noticewise.data.dataset.items import NoticeSource, load_notices, page_boxes
from noticewise.data.dataset.schema import Item
from noticewise.data.locate import open_pdf
from noticewise.data.pdfops import rasterize
from noticewise.data.photos.audit import RENDER_DPI, measure_shift
from noticewise.data.photos.config import POINTS_PER_IN
from noticewise.data.photos.printset import NOTICES_DIR, PrintsetResult
from noticewise.data.photos.simulate import Distortion, _lighting
from noticewise.data.schema import BBox
from tests.conftest import REPO_ROOT
from tests.data.dataset.conftest import Built

SETTINGS = load_dataset_config(root=REPO_ROOT).augment
CENTROID_TOLERANCE_PX = 0.1
SHIFT_TOLERANCE_PT = 0.25  # half a pixel of the 150 px/in render
MIN_RESPONSE = 0.3


@pytest.fixture(scope="module")
def staggered(printset: PrintsetResult) -> NoticeSource:
    """Layout F, page 1: the item table, so many boxes and every kind of field."""
    notices = load_notices([printset.out / NOTICES_DIR])
    return next(s for s in notices.values() if s.layout == "layout_f_staggered_table")


BOXES_PER_RECIPE = 6


def _quad_centroid(quad: np.ndarray) -> tuple[np.ndarray, float]:
    m = cv2.moments(quad.astype(np.float32))
    return np.array([m["m10"] / m["m00"], m["m01"] / m["m00"]]), float(m["m00"])


@pytest.mark.parametrize("recipe", sorted(SETTINGS.recipes))
def test_augmented_boxes_match_the_warped_pixels(
    recipe: str, staggered: NoticeSource, record_property: Callable[[str, object], None]
) -> None:
    """Paint one field box black on a white page, photograph it with the recipe's geometry,
    and compare the warped pixels with the box mapped through the recorded matrices."""
    sampled = sample(SETTINGS.recipes[recipe], SETTINGS, seed=11)
    geometry = type(sampled)(
        geometry_only(sampled.distortion), sampled.quarter_turns, sampled.params
    )
    page = np.full_like(load_rgb(staggered.run_dir / staggered.notice.png_paths[0]), 255)
    blank = take_photo(page, staggered.dpi, geometry, seed=11)
    fields = {(f.path, f.occurrence, f.line): f for f in map_fields(staggered, 0, blank)}
    scale = staggered.dpi / POINTS_PER_IN
    errors = []
    boxes = [
        pb
        for pb in page_boxes(staggered.notice, 0)
        if fields[(pb.path, pb.occurrence, pb.line)].in_frame == "full"
    ]
    assert len(boxes) >= BOXES_PER_RECIPE
    for pb in boxes[:: max(1, len(boxes) // BOXES_PER_RECIPE)][:BOXES_PER_RECIPE]:
        b = pb.box
        x0, x1 = round(b.x0 * scale), round(b.x1 * scale)
        y0, y1 = round(b.y0 * scale), round(b.y1 * scale)
        painted = page.copy()
        painted[y0:y1, x0:x1] = 0
        shot = take_photo(painted, staggered.dpi, geometry, seed=11)
        diff = np.abs(blank.image.astype(np.float64) - shot.image.astype(np.float64)).mean(axis=2)
        ys, xs = np.nonzero(diff)
        actual = np.array(
            [np.average(xs, weights=diff[ys, xs]), np.average(ys, weights=diff[ys, xs])]
        )
        # the exact painted pixels, in points (pixel i covers [i, i+1) / scale)
        rect = BBox(
            page=0, occurrence=0, x0=x0 / scale, y0=y0 / scale, x1=x1 / scale, y1=y1 / scale
        )
        parts = [shot.truth(p) for p in box_parts(rect, shot.panel_bounds_pt)]
        moments = [_quad_centroid(q) for q in parts]
        area = sum(a for _, a in moments)
        expected = sum(c * a for c, a in moments) / area
        errors.append(float(np.hypot(*(actual - expected))))
        # the recorded polygon is the projected outline of the field box itself
        recorded = np.array(fields[(pb.path, pb.occurrence, pb.line)].polygon_px)
        assert np.allclose(
            recorded[[0, 1]], shot.truth(np.array([[b.x0, b.y0], [b.x1, b.y0]])), atol=0.01
        )
        assert diff.sum() / 255 == pytest.approx(area, rel=0.02)
    record_property(f"augment_{recipe}_centroid_px", {"max": round(max(errors), 3)})
    assert max(errors) < CENTROID_TOLERANCE_PX


def test_fold_splits_boxes_at_the_crease(staggered: NoticeSource) -> None:
    sampled = sample(SETTINGS.recipes["trifold"], SETTINGS, seed=3)
    photo = take_photo(
        load_rgb(staggered.run_dir / staggered.notice.png_paths[0]), staggered.dpi, sampled, 3
    )
    crease = photo.panel_bounds_pt[1]
    box = BBox(page=0, occurrence=0, x0=100, y0=crease - 5, x1=200, y1=crease + 5)
    parts = box_parts(box, photo.panel_bounds_pt)
    assert len(parts) == 2
    assert parts[0][2, 1] == parts[1][0, 1] == crease


def test_phase_correlation_finds_no_shift(staggered: NoticeSource) -> None:
    """The 2B audit's method on an augmented photo: text sits where its boxes say."""
    sampled = sample(SETTINGS.recipes["perspective_mild"], SETTINGS, seed=5)
    photo = take_photo(
        load_rgb(staggered.run_dir / staggered.notice.png_paths[0]), staggered.dpi, sampled, 5
    )
    with open_pdf((staggered.run_dir / staggered.notice.pdf_path).read_bytes()) as doc:
        reference = cv2.cvtColor(rasterize(doc[0], RENDER_DPI), cv2.COLOR_RGB2GRAY).astype(
            np.float32
        )
    gray = cv2.cvtColor(photo.image, cv2.COLOR_RGB2GRAY)
    shifts = []
    for pb in page_boxes(staggered.notice, 0):
        b = pb.box
        found = measure_shift(gray, photo.homographies[0], reference, (b.x0, b.y0, b.x1, b.y1))
        if found is not None and found[2] > MIN_RESPONSE:
            shifts.append(np.hypot(found[0], found[1]))
    assert len(shifts) > 10
    assert float(np.median(shifts)) < SHIFT_TOLERANCE_PT


def test_lighting_off_draws_nothing_and_changes_nothing() -> None:
    rng = random.Random(1)  # noqa: S311 - test data
    state = rng.getstate()
    img = np.full((20, 30, 3), 100.0)
    out = _lighting(img, Distortion(), rng)
    assert out is img
    assert rng.getstate() == state
    lit = _lighting(img, Distortion(shadow_strength=0.5, illumination=0.3, tint=0.1), rng)
    assert lit.shape == img.shape
    assert lit[..., 0].mean() > lit[..., 2].mean()  # warm tint
    assert lit.mean() < img.mean()


def test_variants_differ_and_are_stable() -> None:
    plans = [variant_plan("s0-000002", 0, v, SETTINGS) for v in range(SETTINGS.variants_per_page)]
    assert len({name for name, _ in plans}) == SETTINGS.variants_per_page
    assert plans == [
        variant_plan("s0-000002", 0, v, SETTINGS) for v in range(SETTINGS.variants_per_page)
    ]


def test_augmented_items_are_train_only(
    built: Built, staggered: NoticeSource, tmp_path: Path
) -> None:
    lines = (built.out / "augmented" / ITEMS_FILE).read_text(encoding="utf-8").splitlines()
    augmented = [Item.model_validate_json(x) for x in lines]
    train_pages = 4  # s0-000002 and s0-000003, two pages each
    assert len(augmented) == train_pages * SETTINGS.variants_per_page
    assert {i.split for i in augmented} == {"train"}
    assert all(i.source == "augmented" and i.augmentation is not None for i in augmented)
    assert all(Path(i.image.path).is_file() for i in augmented)
    test_item = next(
        Item.model_validate_json(x)
        for x in (built.out / "splits" / ITEMS_FILE).read_text(encoding="utf-8").splitlines()
        if '"split":"test"' in x and '"source":"clean"' in x
    )
    with pytest.raises(ValueError, match="only clean train items"):
        augment_item(test_item, staggered, 0, SETTINGS, tmp_path, REPO_ROOT)
