"""``configs/dataset.yaml``: sources, split rules, augmentation recipes, question wording."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from noticewise.config import (
    ROOT_CONTEXT_KEY,
    ConfigError,
    find_project_root,
    read_yaml_mapping,
)
from noticewise.config import resolve_against_root as _resolve
from noticewise.data.schema import SLUG_RE

DEFAULT_DATASET_CONFIG: Final = Path("configs") / "dataset.yaml"
QUESTION_TYPES: Final = (
    "response_deadline",
    "hearing_request_deadline",
    "requested_documents",
    "income_on_file",
    "income_limit",
    "premium",
    "case_number",
    "office_phone",
    "ssn",
    "earliest_item_deadline",
    "item_deadline",
)
MODEL_SPLITS: Final = ("train", "val", "test", "test_unseen_layout")
FRACTION_TOLERANCE: Final = 1e-9

PhotoTier = Literal["full", "value_only"]  # see data/dataset/tiers.py
FloatRange = tuple[float, float]
IntRange = tuple[int, int]


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Sources(_Frozen):
    synthetic_runs: tuple[Path, ...] = ()
    printsets: tuple[Path, ...] = ()
    curated_photos: Path | None = None
    audit: Path | None = None
    # Label-quality tiers of real photos that become items (data/dataset/tiers.py).
    photo_tiers: tuple[PhotoTier, ...] = ("full",)

    @field_validator("synthetic_runs", "printsets", mode="after")
    @classmethod
    def _resolve_many(cls, value: tuple[Path, ...], info: ValidationInfo) -> tuple[Path, ...]:
        return tuple(_resolve(v, info) for v in value)

    @field_validator("curated_photos", "audit", mode="after")
    @classmethod
    def _resolve_one(cls, value: Path | None, info: ValidationInfo) -> Path | None:
        return None if value is None else _resolve(value, info)


class Fractions(_Frozen):
    train: float = Field(gt=0, lt=1)
    val: float = Field(ge=0, lt=1)
    test: float = Field(gt=0, lt=1)

    @model_validator(mode="after")
    def _sum_to_one(self) -> Self:
        if abs(self.train + self.val + self.test - 1) > FRACTION_TOLERANCE:
            raise ValueError("split fractions must sum to 1")
        return self


class SplitSettings(_Frozen):
    version: int = Field(ge=1)
    salt: str = Field(min_length=8)
    fractions: Fractions
    held_out_layouts: tuple[str, ...] = ()

    @field_validator("held_out_layouts")
    @classmethod
    def _slugs(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        bad = [v for v in value if not re.match(SLUG_RE, v)]
        if bad:
            raise ValueError(f"layout names must be slugs like layout_e_two_column: {bad}")
        return value


def _ordered(value: tuple[float, float] | tuple[int, int], name: str) -> None:
    if value[0] > value[1]:
        raise ValueError(f"{name}: low {value[0]} is above high {value[1]}")


class Recipe(_Frozen):
    """Parameter ranges for one kind of augmented photo. Defaults leave a setting off."""

    rotation_deg: FloatRange = (0.0, 0.0)
    perspective: FloatRange = (0.0, 0.0)
    blur_sigma: FloatRange = (0.0, 0.0)
    noise_std: FloatRange = (0.0, 0.0)
    brightness: FloatRange = (1.0, 1.0)
    gamma: FloatRange = (1.0, 1.0)
    jpeg_quality: IntRange = (95, 95)
    shadow_strength: FloatRange = (0.0, 0.0)
    shadow_coverage: FloatRange = (0.3, 0.3)
    illumination: FloatRange = (0.0, 0.0)
    tint: FloatRange = (0.0, 0.0)
    fold_px: FloatRange = (0.0, 0.0)
    crop_fraction: FloatRange = (0.0, 0.0)
    crop_sides: IntRange = (1, 1)
    quarter_turns: IntRange = (0, 0)

    @model_validator(mode="after")
    def _ranges(self) -> Self:
        for name in type(self).model_fields:
            _ordered(getattr(self, name), name)
        if not (0 <= self.perspective[1] < 0.5 and 0 <= self.crop_fraction[1] < 0.5):
            raise ValueError("perspective and crop_fraction must stay below 0.5")
        if not (self.crop_sides[0] >= 1 and self.crop_sides[1] <= 2):
            raise ValueError("crop_sides must be within 1..2")
        if not (self.quarter_turns[0] >= 0 and self.quarter_turns[1] <= 3):
            raise ValueError("quarter_turns must be within 0..3")
        if not (self.shadow_strength[0] >= 0 and self.shadow_strength[1] < 1):
            raise ValueError("shadow_strength must be within [0, 1)")
        if not (self.shadow_coverage[0] > 0 and self.shadow_coverage[1] < 1):
            raise ValueError("shadow_coverage must be within (0, 1)")
        if not (self.illumination[0] >= 0 and self.illumination[1] < 1):
            raise ValueError("illumination must be within [0, 1)")
        if not (self.jpeg_quality[0] >= 1 and self.jpeg_quality[1] <= 100):
            raise ValueError("jpeg_quality must be within 1..100")
        return self


class AugmentSettings(_Frozen):
    version: int = Field(ge=1)
    variants_per_page: int = Field(ge=0)
    canvas_px: tuple[int, int]
    page_height_fraction: float = Field(gt=0.2, le=1)
    jpeg_quality: int = Field(ge=50, le=100)
    recipes: dict[str, Recipe] = Field(min_length=1)

    @field_validator("recipes")
    @classmethod
    def _names(cls, value: dict[str, Recipe]) -> dict[str, Recipe]:
        bad = [k for k in value if not re.match(SLUG_RE, k)]
        if bad:
            raise ValueError(f"recipe names must be slugs: {bad}")
        return value

    @model_validator(mode="after")
    def _variants_fit(self) -> Self:
        if self.variants_per_page > len(self.recipes):
            raise ValueError("variants_per_page cannot exceed the number of recipes")
        if min(self.canvas_px) < 100:
            raise ValueError("canvas_px is too small")
        return self


class QuestionSettings(_Frozen):
    version: int = Field(ge=1)
    templates: dict[str, tuple[str, ...]]
    distractor_roles: dict[str, tuple[str, ...]]
    # A question type whose test answers also occur in train more often than this is
    # listed in the questions manifest as memorisable.
    overlap_flag_above: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def _every_type(self) -> Self:
        for name, table in (
            ("templates", self.templates),
            ("distractor_roles", self.distractor_roles),
        ):
            if set(table) != set(QUESTION_TYPES):
                missing = sorted(set(QUESTION_TYPES) - set(table))
                extra = sorted(set(table) - set(QUESTION_TYPES))
                raise ValueError(
                    f"{name} must cover every question type: missing {missing}, unknown {extra}"
                )
        if any(not t for t in self.templates.values()):
            raise ValueError("every question type needs at least one template")
        if not all("{document}" in t for t in self.templates["item_deadline"]):
            raise ValueError("item_deadline templates must contain {document}")
        return self


class ShootListSettings(_Frozen):
    photos_per_condition: int = Field(ge=1)
    splits: tuple[Literal["test", "test_unseen_layout", "val", "train"], ...] = Field(min_length=1)


class DatasetConfig(_Frozen):
    out_dir: Path
    sources: Sources
    split: SplitSettings
    augment: AugmentSettings
    questions: QuestionSettings
    shoot_list: ShootListSettings

    @field_validator("out_dir", mode="after")
    @classmethod
    def _resolve_out(cls, value: Path, info: ValidationInfo) -> Path:
        return _resolve(value, info)


def load_dataset_config(path: Path | None = None, *, root: Path | None = None) -> DatasetConfig:
    project_root = root if root is not None else find_project_root()
    config_path = path if path is not None else project_root / DEFAULT_DATASET_CONFIG
    raw = read_yaml_mapping(config_path)
    try:
        return DatasetConfig.model_validate(raw, context={ROOT_CONTEXT_KEY: project_root})
    except ValidationError as exc:
        raise ConfigError(f"{config_path} is invalid:\n{exc}") from exc
