"""``configs/speech.yaml``: languages, models, selection stages, noise, splits and the freeze.

Like ``configs/eval.yaml``, the file has a hand-written part (hashed) and a frozen block
below the marker, written only by ``noticewise speech freeze``.
"""

from __future__ import annotations

import os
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

from noticewise.config import ROOT_CONTEXT_KEY, ConfigError, find_project_root
from noticewise.config import resolve_against_root as _resolve
from noticewise.evals.config import config_sha256
from noticewise.speech.numbers import LANGS

DEFAULT_SPEECH_CONFIG: Final = Path("configs") / "speech.yaml"
FROZEN_MARKER: Final = "# --- frozen: written by noticewise speech freeze; do not edit by hand ---"
Role = Literal["vad", "turn", "asr", "tts", "intent", "e2e", "synth_voices"]
EndOfTurn = str  # "silence_<ms>" or "smart_turn"
ANY_LANGUAGE: Final = "any"
Ablation = Literal["verbalizer_off", "silence_timeout", "language_auto", "whisper_4bit"]


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Paths(_Frozen):
    dataset: Path
    audio: Path
    recordings: Path
    public: Path
    noise: Path
    cache: Path
    runs: Path
    results: Path

    @field_validator("*", mode="after")
    @classmethod
    def _resolve(cls, value: Path, info: ValidationInfo) -> Path:
        return _resolve(value, info)


class SpeechModel(_Frozen):
    role: Role
    repo: str
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    licence: str
    languages: tuple[str, ...] = Field(min_length=1)
    size_gb: float = Field(gt=0)
    options: dict[str, Any] = Field(default_factory=dict)
    language_names: dict[str, str] = Field(default_factory=dict)
    voices: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    word_probabilities: bool = False
    tokens_per_second: float | None = Field(default=None, gt=0)  # a TTS codec's frame rate
    quantize_bits: int | None = None
    enabled: bool = True
    disabled_reason: str | None = None

    @model_validator(mode="after")
    def _disabled_has_reason(self) -> Self:
        if not self.enabled and not self.disabled_reason:
            raise ValueError("a disabled model needs a disabled_reason")
        return self

    def covers(self, lang: str) -> bool:
        return ANY_LANGUAGE in self.languages or lang in self.languages

    @property
    def model_id(self) -> str:
        return f"{self.repo}@{self.revision}"

    def generate_options(self, lang: str, voice: str | None = None) -> dict[str, Any]:
        """``options`` with ``{lang}``, ``{lang_name}`` and ``{voice}`` filled in."""
        values = {"lang": lang, "lang_name": self.language_names.get(lang, lang), "voice": voice}
        out: dict[str, Any] = {}
        for k, v in self.options.items():
            out[k] = v.format(**values) if isinstance(v, str) else v
        return out


class Stage(_Frozen):
    knob: Literal["asr", "end_of_turn"]
    values: tuple[str, ...] = Field(min_length=1)


class CascadePlan(_Frozen):
    vad: str
    intent: str
    tts: str
    stages: tuple[Stage, ...]
    base: dict[str, str]
    size_points: tuple[str, ...] = ()

    @field_validator("stages")
    @classmethod
    def _end_of_turn_values(cls, stages: tuple[Stage, ...]) -> tuple[Stage, ...]:
        for s in stages:
            if s.knob == "end_of_turn":
                for v in s.values:
                    if v != "smart_turn" and not (
                        v.startswith("silence_") and v.removeprefix("silence_").isdigit()
                    ):
                        raise ValueError(f"end_of_turn values are silence_<ms> or smart_turn: {v}")
        return stages


class WorkerSettings(_Frozen):
    """A model that runs in its own environment, as a subprocess worker."""

    python: Path  # the environment's interpreter
    startup_timeout_s: float = Field(gt=0)
    request_timeout_s: float = Field(gt=0)

    @field_validator("python", mode="after")
    @classmethod
    def _absolute(cls, value: Path, info: ValidationInfo) -> Path:
        """Absolute against the project root, without following symlinks: a virtual
        environment's ``python`` is a symlink to the base interpreter, and the resolved
        path would run outside the environment."""
        value = value.expanduser()
        if value.is_absolute():
            return value
        context = info.context if isinstance(info.context, dict) else {}
        root = context.get(ROOT_CONTEXT_KEY)
        base = Path(root) if root is not None else find_project_root()
        return Path(os.path.abspath(base / value))  # noqa: PTH100 - resolve() follows symlinks


class E2ePlan(_Frozen):
    model: str
    tts: str
    instruction: dict[str, str]
    worker: WorkerSettings


class Judges(_Frozen):
    second_family: dict[str, str]


class NoiseSettings(_Frozen):
    snr_db: tuple[float, ...] = Field(min_length=1)
    categories: tuple[str, ...] = Field(min_length=1)
    allowed_licences: tuple[str, ...] = Field(min_length=1)
    val_fraction: float = Field(gt=0, lt=1)
    salt: str = Field(min_length=4)


class SplitSettings(_Frozen):
    salt: str = Field(min_length=4)
    val_fraction: float = Field(gt=0, lt=1)
    public_per_language: dict[Literal["val", "test"], int]


class SyntheticChecks(_Frozen):
    """What a synthetic clip must pass to enter the dataset (``speech.data.checks``)."""

    seconds_per_char: tuple[float, float]
    pad_s: float = Field(ge=0)
    asr: tuple[str, ...] = Field(min_length=1)
    max_wer: float = Field(gt=0)
    flag_rejection_rate: float = Field(gt=0, lt=1)

    @field_validator("seconds_per_char")
    @classmethod
    def _range(cls, value: tuple[float, float]) -> tuple[float, float]:
        if not 0 < value[0] < value[1]:
            raise ValueError("seconds_per_char must be [min, max] with 0 < min < max")
        return value


class SyntheticSettings(_Frozen):
    voices_per_split: dict[Literal["val", "test"], int]
    checks: SyntheticChecks


class Selection(_Frozen):
    bootstrap_resamples: int = Field(ge=100)
    bootstrap_seed: int = Field(ge=0)
    interval: float = Field(gt=0.5, lt=1)
    tau_grid: tuple[float, ...] = Field(min_length=1)
    target_selective_risk: float = Field(gt=0, lt=1)
    sources: tuple[Literal["synthetic", "human", "public"], ...]


class TtsGuardSettings(_Frozen):
    """The hand-written half of the runaway guard; the calibrated half is frozen."""

    ratio_grid: tuple[float, ...] = Field(min_length=1)
    max_false_trips: float = Field(ge=0, lt=1)
    min_limit_s: float = Field(gt=0)
    cap_factor: float = Field(gt=1)
    retries: int = Field(ge=0, le=3)

    @field_validator("ratio_grid")
    @classmethod
    def _ascending(cls, grid: tuple[float, ...]) -> tuple[float, ...]:
        if list(grid) != sorted(set(grid)) or grid[0] <= 1:
            raise ValueError("ratio_grid must ascend, above 1")
        return grid


class TtsGuardCalibration(_Frozen):
    seconds_per_char: dict[str, float]
    ratio: float = Field(gt=1)
    note: str = ""


class Latency(_Frozen):
    utterances: int = Field(ge=1)
    cooldown_s: int = Field(ge=0)


class FrozenSpeech(_Frozen):
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    scorer_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    frozen_at: str
    cascade: dict[str, str]
    tau: float = Field(ge=0, lt=1)
    tau_note: str = ""
    tts_guard: TtsGuardCalibration


class SpeechConfig(_Frozen):
    version: int = Field(ge=1)
    languages: tuple[str, ...] = Field(min_length=1)
    paths: Paths
    models: dict[str, SpeechModel]
    cascade: CascadePlan
    e2e: E2ePlan
    judges: Judges
    noise: NoiseSettings
    splits: SplitSettings
    synthetic: SyntheticSettings
    selection: Selection
    ablations: tuple[Ablation, ...]
    tts_guard: TtsGuardSettings
    latency: Latency
    question_templates_es: dict[str, tuple[str, ...]]
    frozen: FrozenSpeech | None = None
    config_sha256: str = ""

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        unsupported = [lang for lang in self.languages if lang not in LANGS]
        if unsupported:
            raise ValueError(
                f"languages {unsupported} have no verbaliser or ITN yet (supported: {list(LANGS)})"
            )
        uses: list[tuple[str, Role]] = [
            (self.cascade.vad, "vad"),
            (self.cascade.intent, "intent"),
            (self.cascade.tts, "tts"),
            (self.e2e.model, "e2e"),
            (self.e2e.tts, "tts"),
        ]
        for stage in self.cascade.stages:
            if stage.knob == "asr":
                uses += [(v, "asr") for v in stage.values]
            elif "smart_turn" in stage.values:
                uses += [(k, "turn") for k, m in self.models.items() if m.role == "turn"]
        uses += [(k, "asr") for k in self.cascade.size_points]
        uses += [(k, "asr") for k in self.synthetic.checks.asr]
        problems = []
        for key, role in sorted(set(uses)):
            model = self.models.get(key)
            if model is None:
                problems.append(f"{key}: not declared")
                continue
            if model.role != role:
                problems.append(f"{key}: used as {role} but declared {model.role}")
            if not model.enabled:
                problems.append(f"{key}: disabled ({model.disabled_reason})")
            missing = [lang for lang in self.languages if not model.covers(lang)]
            if missing:
                problems.append(f"{key} does not cover {missing}")
        if problems:
            raise ValueError("; ".join(problems))
        known = {s.knob for s in self.cascade.stages}
        if set(self.cascade.base) != known:
            raise ValueError(f"cascade.base must set exactly the stage knobs {sorted(known)}")
        for s in self.cascade.stages:
            if self.cascade.base[s.knob] != s.values[0]:
                raise ValueError(f"the base {s.knob} must be the first value of its stage")
        if "es" in self.languages:
            from noticewise.speech.schema import QUESTION_TYPES

            absent = sorted(set(QUESTION_TYPES) - set(self.question_templates_es))
            if absent:
                raise ValueError(f"no Spanish question templates for {absent}")
        return self

    def model(self, key: str) -> SpeechModel:
        return self.models[key]

    def judge_for(self, asr_key: str) -> str:
        """The second ASR judge: a model of another family than ``asr_key``."""
        for family, judge in self.judges.second_family.items():
            if asr_key.startswith(family):
                return judge
        raise KeyError(f"no second judge for {asr_key}")


def split_text(text: str) -> tuple[str, str]:
    head, marker, tail = text.partition(FROZEN_MARKER)
    return head, (marker + tail) if marker else ""


def speech_config_sha256(text: str) -> str:
    return config_sha256(split_text(text)[0])


def load_speech_config(path: Path | None = None, *, root: Path | None = None) -> SpeechConfig:
    project_root = root if root is not None else find_project_root()
    file = path if path is not None else project_root / DEFAULT_SPEECH_CONFIG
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
    raw["config_sha256"] = speech_config_sha256(text)
    try:
        return SpeechConfig.model_validate(raw, context={ROOT_CONTEXT_KEY: project_root})
    except ValidationError as exc:
        raise ConfigError(f"{file} is invalid:\n{exc}") from exc
