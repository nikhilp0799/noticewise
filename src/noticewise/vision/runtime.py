"""Model loading and constrained generation.

``Generator`` is the only thing the pipelines call. The MLX implementations below run on
Apple silicon (the ``models`` extra); CI never imports them and uses
``noticewise.vision.fake.FakeGenerator`` instead.

Decoding is greedy and constrained to the output JSON schema by llguidance (the
processor mlx-vlm ships, which also works as an mlx-lm logits processor). Every generated
token's probability is recorded from the logits *after* the schema mask, the distribution
the token was actually chosen from.
"""

from __future__ import annotations

import importlib.metadata
import math
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal, Protocol

RUNTIME_PACKAGES: Final = ("mlx", "mlx-lm", "mlx-vlm", "llguidance")


@dataclass(frozen=True)
class ModelSpec:
    key: str
    repo: str
    revision: str
    kind: Literal["text", "vision"]
    pixels_per_token: int = 32
    grounding: bool = True  # False: its boxes are not calibrated, so they are dropped
    chat_template_kwargs: dict[str, Any] = field(default_factory=dict)

    @property
    def model_id(self) -> str:
        return f"{self.repo}@{self.revision}"


@dataclass(frozen=True)
class GenRequest:
    system: str
    user: str
    schema: dict[str, Any]
    max_tokens: int
    image: Path | None = None  # already resized to the token budget
    item_id: str = ""  # for fakes and progress output only; never part of a cache key


@dataclass(frozen=True)
class GenOutput:
    text: str
    token_texts: tuple[str, ...]
    token_probs: tuple[float, ...]
    prompt_tokens: int
    generation_tokens: int
    latency_s: float
    peak_memory_gb: float | None
    finish_reason: str | None

    def to_json(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "token_texts": list(self.token_texts),
            "token_probs": list(self.token_probs),
            "prompt_tokens": self.prompt_tokens,
            "generation_tokens": self.generation_tokens,
            "latency_s": self.latency_s,
            "peak_memory_gb": self.peak_memory_gb,
            "finish_reason": self.finish_reason,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> GenOutput:
        return cls(
            text=str(data["text"]),
            token_texts=tuple(data["token_texts"]),
            token_probs=tuple(float(p) for p in data["token_probs"]),
            prompt_tokens=int(data["prompt_tokens"]),
            generation_tokens=int(data["generation_tokens"]),
            latency_s=float(data["latency_s"]),
            peak_memory_gb=data.get("peak_memory_gb"),
            finish_reason=data.get("finish_reason"),
        )


class Generator(Protocol):
    spec: ModelSpec

    def generate(self, request: GenRequest) -> GenOutput: ...


def runtime_versions(packages: Iterable[str] = RUNTIME_PACKAGES) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for name in packages:
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = None
    return out


class ModelsUnavailableError(RuntimeError):
    """The MLX runtime is not installed (only Apple silicon has it)."""


def _require_mlx() -> None:
    try:
        import mlx.core  # noqa: F401
    except ImportError as exc:
        raise ModelsUnavailableError(
            "MLX is not installed; real models run on Apple silicon with: uv sync --extra models"
        ) from exc


def _prob(logprobs: Any, token: int) -> float:
    return math.exp(float(logprobs[token].item()))


class MlxTextGenerator:  # pragma: no cover - needs Apple silicon and downloaded weights
    """A text model through mlx-lm."""

    def __init__(self, spec: ModelSpec) -> None:
        _require_mlx()
        from mlx_lm import load

        self.spec = spec
        self.model, self.tokenizer = load(spec.repo, revision=spec.revision)

    def generate(self, request: GenRequest) -> GenOutput:
        import mlx.core as mx
        from mlx_lm import stream_generate
        from mlx_lm.sample_utils import make_sampler
        from mlx_vlm.structured import build_json_schema_logits_processor

        messages = [
            {"role": "system", "content": request.system},
            {"role": "user", "content": request.user},
        ]
        prompt = self.tokenizer.apply_chat_template(
            messages,
            add_generation_prompt=True,
            tokenize=False,
            **self.spec.chat_template_kwargs,
        )
        processor = build_json_schema_logits_processor(self.tokenizer._tokenizer, request.schema)
        mx.reset_peak_memory()
        started = time.perf_counter()
        texts: list[str] = []
        probs: list[float] = []
        last: Any = None
        for response in stream_generate(
            self.model,
            self.tokenizer,
            prompt,
            max_tokens=request.max_tokens,
            sampler=make_sampler(temp=0.0),
            logits_processors=[processor],
        ):
            texts.append(response.text)
            probs.append(_prob(response.logprobs, response.token))
            last = response
        return GenOutput(
            text="".join(texts),
            token_texts=tuple(texts),
            token_probs=tuple(probs),
            prompt_tokens=int(last.prompt_tokens) if last else 0,
            generation_tokens=int(last.generation_tokens) if last else 0,
            latency_s=round(time.perf_counter() - started, 3),
            peak_memory_gb=round(float(mx.get_peak_memory()) / 1e9, 3),
            finish_reason=None if last is None else last.finish_reason,
        )


class MlxVisionGenerator:  # pragma: no cover - needs Apple silicon and downloaded weights
    """A vision-language model through mlx-vlm."""

    def __init__(self, spec: ModelSpec) -> None:
        _require_mlx()
        from mlx_vlm import load

        self.spec = spec
        self.model, self.processor = load(spec.repo, revision=spec.revision)

    def generate(self, request: GenRequest) -> GenOutput:
        import mlx.core as mx
        from mlx_vlm.generate import stream_generate
        from mlx_vlm.prompt_utils import apply_chat_template
        from mlx_vlm.structured import build_json_schema_logits_processor

        if request.image is None:
            raise ValueError("a vision model needs an image")
        prompt = apply_chat_template(
            self.processor,
            self.model.config,
            [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            num_images=1,
            **self.spec.chat_template_kwargs,
        )
        processor = build_json_schema_logits_processor(self.processor.tokenizer, request.schema)
        mx.reset_peak_memory()
        started = time.perf_counter()
        texts: list[str] = []
        probs: list[float] = []
        last: Any = None
        for response in stream_generate(
            self.model,
            self.processor,
            prompt,
            image=[str(request.image)],
            max_tokens=request.max_tokens,
            temperature=0.0,
            logits_processors=[processor],
            **self.spec.chat_template_kwargs,
        ):
            texts.append(response.text)
            probs.append(_prob(response.logprobs, response.token))
            last = response
        return GenOutput(
            text="".join(texts),
            token_texts=tuple(texts),
            token_probs=tuple(probs),
            prompt_tokens=int(last.prompt_tokens) if last else 0,
            generation_tokens=int(last.generation_tokens) if last else 0,
            latency_s=round(time.perf_counter() - started, 3),
            peak_memory_gb=round(float(mx.get_peak_memory()) / 1e9, 3),
            finish_reason=None if last is None else last.finish_reason,
        )


def load_generator(spec: ModelSpec) -> Generator:  # pragma: no cover - real models only
    if spec.kind == "text":
        return MlxTextGenerator(spec)
    return MlxVisionGenerator(spec)
