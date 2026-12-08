"""Pipeline B, ``vlm``: a vision-language model reads the image directly.

The image is resized to a fixed image-token budget before the model sees it: Qwen3-VL turns
each 32 x 32 pixel block into one token, so the resized width and height are multiples of
32 and the token count is exact (``image_tokens``). The model's processor then leaves the
image alone (its own limit is far above every budget used here). No other preprocessing.

Boxes come back as ``bbox_2d`` on a 0-1000 scale relative to the image, so they convert
to original pixels without knowing the resize.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from PIL import Image, ImageOps

from noticewise.data.dataset.schema import ImageRef, Item
from noticewise.vision.pipeline import Prepared, VlmSettings, base_key_parts, canonical_sha256
from noticewise.vision.prompts import sha256, vlm_prompt
from noticewise.vision.runtime import GenOutput, GenRequest, ModelSpec
from noticewise.vision.schema import (
    ABSENT,
    BOX_SCALE,
    FIELD_NAMES,
    Box,
    DocumentReading,
    Extraction,
    TokenTrace,
    deadline_type_of,
    output_schema,
    parse_output,
    reading,
)

BOX_VALUES: Final = 4


@dataclass(frozen=True)
class Resized:
    path: Path
    width: int
    height: int
    tokens: int
    original: tuple[int, int]


def resized_size(width: int, height: int, tokens: int, block: int) -> tuple[int, int]:
    """(w, h), multiples of ``block``, keeping the aspect ratio, with at most ``tokens``
    blocks (and as close to it as rounding allows)."""
    scale = math.sqrt(tokens * block * block / (width * height))
    w = max(1, math.floor(width * scale / block))
    h = max(1, math.floor(height * scale / block))
    while (w + 1) * h <= tokens and (w + 1) / h <= width / height:
        w += 1
    while w * (h + 1) <= tokens and w / (h + 1) >= width / height:
        h += 1
    return w * block, h * block


def to_pixels(locator: tuple[int, ...], size: tuple[int, int] | None) -> Box | None:
    """A 0-1000 ``bbox_2d`` as original-image pixels; None unless it is a proper box (or
    ``size`` is None: the model's boxes are not used)."""
    if size is None or len(locator) != BOX_VALUES:
        return None
    x0, y0, x1, y1 = locator
    if x1 <= x0 or y1 <= y0:
        return None
    w, h = size
    return (
        round(x0 / BOX_SCALE * w, 2),
        round(y0 / BOX_SCALE * h, 2),
        round(x1 / BOX_SCALE * w, 2),
        round(y1 / BOX_SCALE * h, 2),
    )


class VlmExtractor:
    name: Final = "vlm"

    def __init__(
        self,
        settings: VlmSettings,
        spec: ModelSpec,
        *,
        root: Path,
        resized_dir: Path,
        max_tokens: int,
    ) -> None:
        self.settings = settings
        self.spec = spec
        self.root = root
        self.resized_dir = resized_dir
        self.max_tokens = max_tokens
        self.schema = output_schema("bbox_2d")

    def resize(self, image: ImageRef) -> Resized:
        block = self.spec.pixels_per_token
        w, h = resized_size(image.width, image.height, self.settings.image_tokens, block)
        out = self.resized_dir / f"{image.sha256[:20]}-{w}x{h}.png"
        if not out.is_file():
            out.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(self.root / image.path) as img:
                upright = ImageOps.exif_transpose(img).convert("RGB")
                upright.resize((w, h), Image.Resampling.LANCZOS).save(out)
        return Resized(out, w, h, (w // block) * (h // block), (image.width, image.height))

    def prepare(self, item: Item, image: ImageRef) -> Prepared:
        resized = self.resize(image)
        system, user = vlm_prompt(self.settings.prompt)
        request = GenRequest(
            system=system,
            user=user,
            schema=self.schema,
            max_tokens=self.max_tokens,
            image=resized.path,
            item_id=item.item_id,
        )
        parts = base_key_parts(self.name, self.spec, self.settings, image, self.max_tokens)
        parts["prompt_sha256"] = sha256(system, user)
        parts["schema_sha256"] = canonical_sha256(self.schema)
        parts["resized"] = [resized.width, resized.height]
        return Prepared(request, parts, resized)

    def parse(
        self, item: Item, prepared: Prepared, output: GenOutput, cache_key: str
    ) -> Extraction:
        resized: Resized = prepared.context
        size = resized.original if self.spec.grounding else None
        parsed = parse_output(
            output.text, TokenTrace(output.token_texts, output.token_probs), "bbox_2d"
        )
        fields = dict.fromkeys(FIELD_NAMES, ABSENT)
        for name, raw in parsed.fields.items():
            fields[name] = reading(raw, to_pixels(raw.locator, size))
        documents = tuple(
            DocumentReading(
                text=doc.text,
                due=doc.due or None,
                box=to_pixels(doc.locator, size),
                confidence=doc.confidence,
                due_confidence=doc.due_confidence,
            )
            for doc in parsed.documents
        )
        return Extraction(
            item_id=item.item_id,
            pipeline=self.settings.slug(),
            fields=fields,
            documents=documents,
            deadline_type=deadline_type_of(parsed),
            deadline_type_confidence=parsed.deadline_type_confidence,
            schema_valid=parsed.valid,
            raw_output=output.text,
            cache_key=cache_key,
            latency_s=output.latency_s,
            peak_memory_gb=output.peak_memory_gb,
            prompt_tokens=output.prompt_tokens,
            generation_tokens=output.generation_tokens,
            image_tokens=resized.tokens,
        )
