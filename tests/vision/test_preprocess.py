"""Page detection, warp, orientation and deskew, measured against known page corners."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from noticewise.data.photos.simulate import Distortion, photograph
from noticewise.evals.run import true_page_corners
from noticewise.vision.pipeline import load_rgb
from noticewise.vision.preprocess import (
    Options,
    _quarter_turn_matrix,
    corner_error,
    detect_page,
    order_corners,
    osd_turns,
    preprocess,
    skew_angle,
    to_grey,
    turn,
)
from tests.conftest import REPO_ROOT
from tests.fixtures.evals import EvalWorkspace

CORNER_LIMIT_PX = 12.0


def _clean_page(ws: EvalWorkspace) -> np.ndarray:
    item = next(i for i in ws.items.values() if i.source == "clean")
    return load_rgb(REPO_ROOT / item.image.path)


def test_clean_pages_pass_through_unchanged(eval_ws: EvalWorkspace) -> None:
    rgb = _clean_page(eval_ws)
    pre = preprocess(rgb)
    assert not pre.page_found
    assert pre.quarter_turns == 0
    assert pre.skew_deg == 0.0
    assert pre.image.shape == rgb.shape[:2]
    np.testing.assert_allclose(pre.matrix, np.eye(3), atol=1e-9)


def test_simulated_photos_find_the_page(eval_ws: EvalWorkspace) -> None:
    """Every simulated photo whose page is fully in frame is found within the limit."""
    checked = 0
    for item in eval_ws.items.values():
        if item.source != "simulated":
            continue
        truth = true_page_corners(item, eval_ws.built_source(item.notice_id))
        assert truth is not None
        inside = bool(
            truth[:, 0].min() > 0
            and truth[:, 1].min() > 0
            and truth[:, 0].max() < item.image.width
            and truth[:, 1].max() < item.image.height
        )
        if not inside or item.condition in ("trifold", "perspective_strong"):
            continue
        quad = detect_page(to_grey(load_rgb(REPO_ROOT / item.image.path)))
        error = corner_error(quad, truth)
        assert error is not None, item.item_id
        assert error < CORNER_LIMIT_PX, (item.item_id, error)
        checked += 1
    assert checked >= 3


def test_inpainted_photo_is_handled_like_the_original(eval_ws: EvalWorkspace) -> None:
    """Preprocessing never uses the fiducials: the inpainted copy gives the same page."""
    photo = next(i for i in eval_ws.items.values() if i.source == "real_photo")
    quads = []
    for variant in ("original", "inpainted"):
        quads.append(detect_page(to_grey(load_rgb(REPO_ROOT / photo.images[variant].path))))
    if quads[0] is None:
        assert quads[1] is None
    else:
        assert quads[1] is not None
        assert corner_error(quads[0], quads[1]) is not None
        assert float(np.abs(order_corners(quads[0]) - order_corners(quads[1])).max()) < 15


def test_rotated_photo_is_turned_upright_and_boxes_map_back(eval_ws: EvalWorkspace) -> None:
    page = _clean_page(eval_ws)
    photo = photograph(page, 150, Distortion(canvas=(1800, 1400), sheet_height_px=1250.0), seed=3)
    rotated = cv2.rotate(photo.image, cv2.ROTATE_90_CLOCKWISE)
    pre = preprocess(rotated)
    assert pre.page_found
    assert pre.image.shape == (1650, 1275)
    # A point through the matrix and back lands where it started.
    pts = np.array([[100.0, 200.0], [900.0, 1400.0]])
    forward = cv2.perspectiveTransform(pts.reshape(-1, 1, 2), pre.matrix).reshape(-1, 2)
    np.testing.assert_allclose(pre.to_original(forward), pts, atol=1e-6)
    box = pre.box_to_original((10.0, 20.0, 30.0, 40.0))
    assert box[0] < box[2]
    assert box[1] < box[3]


@pytest.mark.parametrize("turns", [0, 1, 2, 3])
def test_quarter_turn_matrix_matches_cv2_rotate(turns: int) -> None:
    img = np.zeros((40, 60), np.uint8)
    img[5, 7] = 255
    turned = turn(img, turns)
    y, x = np.argwhere(turned == 255)[0]
    mapped = _quarter_turn_matrix(turns, (60, 40)) @ np.array([7.5, 5.5, 1.0])
    assert abs(mapped[0] - (x + 0.5)) <= 1
    assert abs(mapped[1] - (y + 0.5)) <= 1


def test_osd_turns_a_sideways_page_upright(eval_ws: EvalWorkspace) -> None:
    grey = to_grey(_clean_page(eval_ws))
    sideways = cv2.rotate(grey, cv2.ROTATE_90_COUNTERCLOCKWISE)
    turns = osd_turns(sideways)
    assert turns == 3
    assert osd_turns(np.full((50, 50), 255, np.uint8)) == 0


def test_deskew_and_binarize(eval_ws: EvalWorkspace) -> None:
    grey = to_grey(_clean_page(eval_ws))
    h, w = grey.shape
    tilted = cv2.warpAffine(
        grey, cv2.getRotationMatrix2D((w / 2, h / 2), -2.0, 1.0), (w, h), borderValue=255
    )
    assert skew_angle(tilted) == pytest.approx(2.0, abs=0.6)
    assert skew_angle(np.full((200, 200), 255, np.uint8)) == 0.0
    pre = preprocess(tilted, Options(binarize=True))
    assert set(np.unique(pre.image)) <= {0, 255}
    assert abs(pre.skew_deg) > 1.0


def test_corner_error() -> None:
    quad = np.array([[0, 0], [10, 0], [10, 10], [0, 10]], dtype=float)
    assert corner_error(None, quad) is None
    assert corner_error(quad + np.array([3.0, 4.0]), quad) == 5.0
