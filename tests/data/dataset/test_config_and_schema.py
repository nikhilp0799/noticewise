"""configs/dataset.yaml validation and the item/question record rules."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from noticewise.config import ROOT_CONTEXT_KEY, ConfigError
from noticewise.data.dataset.build import read_questions, read_splits
from noticewise.data.dataset.config import DatasetConfig, load_dataset_config
from noticewise.data.dataset.schema import Item, Question
from tests.conftest import REPO_ROOT
from tests.data.dataset.conftest import Built


def _raw() -> dict[str, Any]:
    return yaml.safe_load((REPO_ROOT / "configs" / "dataset.yaml").read_text(encoding="utf-8"))


def _validate(raw: dict[str, Any]) -> DatasetConfig:
    return DatasetConfig.model_validate(raw, context={ROOT_CONTEXT_KEY: REPO_ROOT})


def test_repo_config_loads() -> None:
    cfg = load_dataset_config(root=REPO_ROOT)
    assert cfg.split.held_out_layouts == ("layout_e_two_column",)
    assert cfg.out_dir == REPO_ROOT / "data" / "dataset"
    assert len(cfg.augment.recipes) >= cfg.augment.variants_per_page


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("split", "fractions"), {"train": 0.7, "val": 0.2, "test": 0.2}, "sum to 1"),
        (("split", "held_out_layouts"), ["Layout E"], "slugs"),
        (("augment", "variants_per_page"), 99, "cannot exceed"),
        (("augment", "canvas_px"), [50, 50], "too small"),
        (("augment", "recipes"), {"Bad Name": {}}, "slugs"),
        (("augment", "recipes", "trifold", "fold_px"), [60, 20], "low 60.0 is above high 20.0"),
        (("augment", "recipes", "trifold", "perspective"), [0, 0.6], "below 0.5"),
        (("augment", "recipes", "partial_crop", "crop_sides"), [1, 3], "crop_sides"),
        (("augment", "recipes", "rotated", "quarter_turns"), [0, 4], "quarter_turns"),
        (("augment", "recipes", "shadow", "shadow_strength"), [0, 1], "shadow_strength"),
        (("augment", "recipes", "shadow", "shadow_coverage"), [0, 0.5], "shadow_coverage"),
        (("augment", "recipes", "uneven_light", "illumination"), [0, 1], "illumination"),
        (("augment", "recipes", "dim_noisy", "jpeg_quality"), [0, 90], "jpeg_quality"),
        (("questions", "templates", "item_deadline"), ["When is it due?"], "{document}"),
        (("questions", "templates", "ssn"), [], "at least one template"),
    ],
)
def test_bad_configs_are_rejected(path: tuple[str, ...], value: Any, message: str) -> None:
    raw = _raw()
    node = raw
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ValidationError, match=message.replace("{", "\\{").replace("}", "\\}")):
        _validate(raw)


def test_every_question_type_needs_wording_and_distractors() -> None:
    raw = _raw()
    del raw["questions"]["distractor_roles"]["ssn"]
    with pytest.raises(ValidationError, match="missing \\['ssn'\\]"):
        _validate(raw)


def test_bad_config_file(tmp_path: Path) -> None:
    bad = tmp_path / "dataset.yaml"
    bad.write_text("out_dir: x\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="is invalid"):
        load_dataset_config(bad, root=REPO_ROOT)


def test_item_rules(built: Built) -> None:
    items, _ = read_splits(built.out, REPO_ROOT)
    clean = next(i for i in items if i.source == "clean")
    photo = next(i for i in items if i.source == "real_photo" and i.split != "calibration")
    base = clean.model_dump()
    bad: list[tuple[dict[str, Any], str]] = [
        ({**base, "default_image": "inpainted"}, "default image"),
        ({**base, "page": clean.page_count}, "outside the notice"),
        ({**base, "source": "augmented", "split": "train"}, "train only"),
        ({**base, "photo_id": "ph_000000000000"}, "exact boxes"),
        ({**base, "split": "calibration"}, "calibration split"),
        ({**base, "rule": "calibration_photo", "split": "calibration"}, "only real photos"),
        (
            {
                **photo.model_dump(),
                "images": {"original": photo.images["original"].model_dump()},
                "default_image": "original",
            },
            "both",
        ),
        ({**photo.model_dump(), "box_tolerance": "exact"}, "real-paper"),
        (
            {
                **base,
                "augmentation": {
                    "recipe": "x",
                    "seed": 1,
                    "params": {},
                    "quarter_turns": 0,
                    "panel_bounds_pt": [],
                    "homographies": [],
                },
            },
            "only augmented",
        ),
    ]
    for data, message in bad:
        with pytest.raises(ValidationError, match=message):
            Item.model_validate(data)


def test_question_rules(built: Built) -> None:
    questions = read_questions(built.out)
    yes = next(q for q in questions if q.answerable).model_dump()
    no = next(q for q in questions if not q.answerable).model_dump()
    for data, message in (
        ({**yes, "evidence": []}, "needs an answer and evidence"),
        ({**yes, "withheld_answer": "x"}, "withholds nothing"),
        ({**no, "answer": "2026-01-01"}, "has a reason and no answer"),
        ({**yes, "image_path": "elsewhere.png"}, "default variant"),
    ):
        with pytest.raises(ValidationError, match=message):
            Question.model_validate(data)
