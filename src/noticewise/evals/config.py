"""``configs/eval.yaml``: models, val selection stages, ablations and the frozen settings.

The file has two parts. Everything above the frozen marker is written by hand and hashed
(``config_sha256``); the block below it is written only by ``noticewise eval freeze``. A
test run is refused unless the frozen block exists and was frozen from the current hash.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Final, Literal, Self

import yaml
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
)
from noticewise.config import resolve_against_root as _resolve
from noticewise.vision.pipeline import OcrLlmSettings, PipelineName, VlmSettings
from noticewise.vision.runtime import ModelSpec

DEFAULT_EVAL_CONFIG: Final = Path("configs") / "eval.yaml"
FROZEN_MARKER: Final = "# --- frozen: written by noticewise eval freeze; do not edit by hand ---"
SPLIT_NAMES: Final = {"val": "val", "test": "test", "unseen": "test_unseen_layout"}
CliSplit = Literal["val", "test", "unseen"]


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Paths(_Frozen):
    dataset: Path
    simulated: Path
    cache: Path
    runs: Path
    results: Path
    tracking_uri: str
    # The 2B curated photos, for the real photos' fiducial homographies. None: the
    # curated_photos source of configs/dataset.yaml.
    curated_photos: Path | None = None

    @field_validator("dataset", "simulated", "cache", "runs", "results", mode="after")
    @classmethod
    def _resolve(cls, value: Path, info: ValidationInfo) -> Path:
        return _resolve(value, info)

    @field_validator("curated_photos", mode="after")
    @classmethod
    def _resolve_optional(cls, value: Path | None, info: ValidationInfo) -> Path | None:
        return None if value is None else _resolve(value, info)


class ModelEntry(_Frozen):
    repo: str
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    kind: Literal["text", "vision"]
    pixels_per_token: int = Field(default=32, ge=8)
    # False when the model's boxes did not match the truth on the val check pages: it is
    # then scored on values only and its boxes are dropped.
    grounding: bool = True
    licence: str
    chat_template_kwargs: dict[str, Any] = Field(default_factory=dict)

    def spec(self, key: str) -> ModelSpec:
        return ModelSpec(
            key=key,
            repo=self.repo,
            revision=self.revision,
            kind=self.kind,
            pixels_per_token=self.pixels_per_token,
            grounding=self.grounding,
            chat_template_kwargs=dict(self.chat_template_kwargs),
        )


class Stage(_Frozen):
    """One knob tried on val; the other knobs keep the winners of the earlier stages."""

    knob: str
    values: tuple[Any, ...] = Field(min_length=1)


class OcrLlmPlan(_Frozen):
    base: OcrLlmSettings
    stages: tuple[Stage, ...]

    @model_validator(mode="after")
    def _knobs(self) -> Self:
        known = set(OcrLlmSettings.model_fields) - {"pipeline", "text_source"}
        bad = [s.knob for s in self.stages if s.knob not in known]
        if bad:
            raise ValueError(f"unknown ocr_llm knobs {bad}; choose from {sorted(known)}")
        return self


class VlmPlan(_Frozen):
    base: VlmSettings
    stages: tuple[Stage, ...]
    size_point: str  # a smaller model run at the frozen settings, reported as a reference

    @model_validator(mode="after")
    def _knobs(self) -> Self:
        known = set(VlmSettings.model_fields) - {"pipeline"}
        bad = [s.knob for s in self.stages if s.knob not in known]
        if bad:
            raise ValueError(f"unknown vlm knobs {bad}; choose from {sorted(known)}")
        return self


class Selection(_Frozen):
    bootstrap_resamples: int = Field(ge=100)
    bootstrap_seed: int = Field(ge=0)
    interval: float = Field(gt=0.5, lt=1)
    tau_grid: tuple[float, ...] = Field(min_length=1)
    target_selective_risk: float = Field(gt=0, lt=1)
    confident_threshold: float = Field(gt=0, lt=1)
    # Sources pooled for selection: clean pages and simulated photos (both synthetic). The
    # few real val photos are reported but never pooled with simulated ones (change C5).
    sources: tuple[Literal["clean", "simulated", "real_photo"], ...]

    @field_validator("tau_grid")
    @classmethod
    def _grid(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if list(value) != sorted(set(value)) or value[0] != 0 or value[-1] >= 1:
            raise ValueError("tau_grid must be increasing, start at 0 and stay below 1")
        return value


class Ablations(_Frozen):
    """Declared before the test run, run once on test and unseen-layout, never used to
    choose anything (decision 8)."""

    ocr_llm: tuple[Literal["no_preprocessing", "photo_original", "oracle_text"], ...]
    vlm: tuple[Literal["resolution_sweep", "photo_original", "size_point"], ...]


class SimulatedSettings(_Frozen):
    version: int = Field(ge=1)
    salt: str = Field(min_length=8)
    splits: tuple[Literal["val", "test", "test_unseen_layout"], ...]


class Latency(_Frozen):
    pages: int = Field(ge=1)
    cooldown_s: int = Field(ge=0)
    split: Literal["val"] = "val"


class FrozenPipeline(_Frozen):
    settings: dict[str, Any]
    tau: float = Field(ge=0, lt=1)
    tau_note: str = ""


class FrozenBlock(_Frozen):
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    # The scoring code (answer normalisation, answer mapping, metrics) when frozen: a test
    # run is refused if it changed, as for the config.
    scorer_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    frozen_at: str
    ocr_llm: FrozenPipeline | None = None
    vlm: FrozenPipeline | None = None


class EvalConfig(_Frozen):
    version: int = Field(ge=1)
    paths: Paths
    max_tokens: int = Field(ge=64)
    models: dict[str, ModelEntry]
    ocr_llm: OcrLlmPlan
    vlm: VlmPlan
    selection: Selection
    ablations: Ablations
    simulated: SimulatedSettings
    latency: Latency
    frozen: FrozenBlock | None = None
    config_sha256: str = ""  # of the hand-written part; filled in by the loader

    @model_validator(mode="after")
    def _models_exist(self) -> Self:
        used = {self.ocr_llm.base.model, self.vlm.base.model, self.vlm.size_point}
        for stage in (*self.ocr_llm.stages, *self.vlm.stages):
            if stage.knob == "model":
                used |= set(map(str, stage.values))
        missing = sorted(used - set(self.models))
        if missing:
            raise ValueError(f"models used but not declared: {missing}")
        if self.models[self.ocr_llm.base.model].kind != "text":
            raise ValueError("pipeline A needs a text model")
        b_models = {self.vlm.base.model, self.vlm.size_point}
        for stage in self.vlm.stages:
            if stage.knob == "model":
                b_models |= set(map(str, stage.values))
        not_vision = sorted(m for m in b_models if self.models[m].kind != "vision")
        if not_vision:
            raise ValueError(f"pipeline B needs vision models, not {not_vision}")
        return self

    def spec(self, key: str) -> ModelSpec:
        return self.models[key].spec(key)

    def plan(self, pipeline: PipelineName) -> OcrLlmPlan | VlmPlan:
        return self.ocr_llm if pipeline == "ocr_llm" else self.vlm


def split_config_text(text: str) -> tuple[str, str]:
    """(hand-written part, frozen part) of the config file's text."""
    head, marker, tail = text.partition(FROZEN_MARKER)
    return head, (marker + tail) if marker else ""


def config_sha256(text: str) -> str:
    """Hash of the hand-written part; trailing blank lines do not count (freezing rewrites
    them before the marker)."""
    return hashlib.sha256((split_config_text(text)[0].rstrip() + "\n").encode()).hexdigest()


def config_path(root: Path, path: Path | None = None) -> Path:
    return path if path is not None else root / DEFAULT_EVAL_CONFIG


def load_eval_config(path: Path | None = None, *, root: Path | None = None) -> EvalConfig:
    project_root = root if root is not None else find_project_root()
    file = config_path(project_root, path)
    try:
        text = file.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(f"{file} not found") from exc
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{file} is not valid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{file} must be a mapping")
    raw["config_sha256"] = config_sha256(text)
    try:
        return EvalConfig.model_validate(raw, context={ROOT_CONTEXT_KEY: project_root})
    except ValidationError as exc:
        raise ConfigError(f"{file} is invalid:\n{exc}") from exc
