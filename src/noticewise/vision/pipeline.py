"""What both pipelines share: settings, the prepare/parse protocol and image loading.

A pipeline is split in two so the expensive model call sits between them and can be cached:

- ``prepare(item, image)`` does every deterministic step (preprocessing, OCR, resizing,
  building the prompt) and returns the generation request and its cache-key parts;
- ``parse(item, prepared, output)`` turns the model's raw output into an ``Extraction``.

Parsing is cheap code, so cached raw outputs are parsed again on every run: improving the
parser never needs a model.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field

from noticewise.data.dataset.schema import ImageRef, Item
from noticewise.vision.prompts import TextPrompt, VlmPrompt
from noticewise.vision.runtime import GenOutput, GenRequest, ModelSpec, runtime_versions
from noticewise.vision.schema import Extraction

PipelineName = Literal["ocr_llm", "vlm"]


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class OcrLlmSettings(_Frozen):
    pipeline: Literal["ocr_llm"] = "ocr_llm"
    model: str
    prompt: TextPrompt = "plain"
    psm: Literal[3, 6] = 3
    binarize: bool = False
    preprocess: bool = True
    text_source: Literal["ocr", "oracle"] = "ocr"

    def slug(self) -> str:
        if self.text_source == "oracle":
            return f"oracle_text-{self.model}-{self.prompt}"
        pre = "pre" if self.preprocess else "nopre"
        return f"ocr_llm-{self.model}-{self.prompt}-psm{self.psm}-bin{int(self.binarize)}-{pre}"


class VlmSettings(_Frozen):
    pipeline: Literal["vlm"] = "vlm"
    model: str
    prompt: VlmPrompt = "schema"
    image_tokens: int = Field(ge=64, le=4096)

    def slug(self) -> str:
        return f"vlm-{self.model}-{self.prompt}-t{self.image_tokens}"


Settings = OcrLlmSettings | VlmSettings


@dataclass(frozen=True)
class Prepared:
    request: GenRequest
    key_parts: dict[str, Any]
    context: Any  # pipeline-specific: OCR lines and transforms, or the resize


class Extractor(Protocol):
    @property
    def name(self) -> PipelineName: ...

    @property
    def spec(self) -> ModelSpec: ...

    def prepare(self, item: Item, image: ImageRef) -> Prepared: ...

    def parse(
        self, item: Item, prepared: Prepared, output: GenOutput, cache_key: str
    ) -> Extraction: ...


def canonical_sha256(obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def base_key_parts(
    pipeline: str, spec: ModelSpec, settings: Settings, image: ImageRef, max_tokens: int
) -> dict[str, Any]:
    """Cache-key parts every pipeline shares (the plan's key, section 5)."""
    return {
        "pipeline": pipeline,
        "model_repo": spec.repo,
        "model_revision": spec.revision,
        "chat_template_kwargs": spec.chat_template_kwargs,
        "runtime": runtime_versions(),
        "settings": settings.model_dump(mode="json"),
        "image_sha256": image.sha256,
        "max_tokens": max_tokens,
        "decoding": "greedy",
    }


def load_rgb(path: Path) -> np.ndarray:
    """An image as RGB uint8, turned upright by its EXIF orientation."""
    with Image.open(path) as img:
        upright = ImageOps.exif_transpose(img)
        return np.asarray(upright.convert("RGB"))
