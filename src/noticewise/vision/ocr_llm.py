"""Pipeline A, ``ocr_llm``: OpenCV preprocessing, Tesseract, then a text model.

The text model sees numbered OCR lines (``plain``) or the same lines with their position
(``layout``), and answers in the output JSON citing the line ids each value came from.
Boxes come from the OCR words that state the value, mapped back through the preprocessing
transforms to original-image pixels. With ``text_source: oracle`` (plan change C3) the
lines come from the PDF instead of Tesseract, on clean pages only.

OCR is cached on its own (keyed by the image, the preprocessing options, the page
segmentation mode and the Tesseract version), so prompt variants reuse it.
"""

from __future__ import annotations

import functools
import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np
import pytesseract

from noticewise.data.dataset.items import NoticeSource
from noticewise.data.dataset.schema import ImageRef, Item
from noticewise.evals.cache import JsonCache
from noticewise.vision import ocr as ocr_module
from noticewise.vision import preprocess as preprocess_module
from noticewise.vision.ocr import FIELD_KINDS, Line, line_tuples, locate, tesseract_lines
from noticewise.vision.oracle import pdf_lines
from noticewise.vision.pipeline import (
    OcrLlmSettings,
    Prepared,
    base_key_parts,
    canonical_sha256,
    load_rgb,
)
from noticewise.vision.preprocess import Options, preprocess
from noticewise.vision.prompts import sha256, text_lines, text_prompt
from noticewise.vision.runtime import GenOutput, GenRequest, ModelSpec
from noticewise.vision.schema import (
    ABSENT,
    FIELD_NAMES,
    DocumentReading,
    Extraction,
    TokenTrace,
    deadline_type_of,
    output_schema,
    parse_output,
    reading,
    state_of,
)

OCR_FORMAT: Final = 1  # bump when the cached OCR record changes shape


@dataclass(frozen=True)
class PageText:
    lines: tuple[Line, ...]
    matrix: np.ndarray  # original pixels -> the pixels the lines are in
    size: tuple[int, int]  # (w, h) of the image the lines are in
    page_found: bool | None
    quad: tuple[tuple[float, float], ...] | None

    def box_to_original(
        self, box: tuple[float, float, float, float]
    ) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = box
        pts = np.array([[x0, y0, 1], [x1, y0, 1], [x1, y1, 1], [x0, y1, 1]], dtype=np.float64)
        back = (np.linalg.inv(self.matrix) @ pts.T).T
        back = back[:, :2] / back[:, 2:3]
        return (
            round(float(np.min(back[:, 0])), 2),
            round(float(np.min(back[:, 1])), 2),
            round(float(np.max(back[:, 0])), 2),
            round(float(np.max(back[:, 1])), 2),
        )


@functools.cache
def tesseract_version() -> str:
    return str(pytesseract.get_tesseract_version())


@functools.cache
def ocr_code_sha256() -> str:
    """Hash of the preprocessing and OCR code: changing either invalidates cached OCR."""
    digest = hashlib.sha256()
    for module in (preprocess_module, ocr_module):
        digest.update(Path(str(module.__file__)).read_bytes())
    return digest.hexdigest()


class OcrLlmExtractor:
    name: Final = "ocr_llm"

    def __init__(
        self,
        settings: OcrLlmSettings,
        spec: ModelSpec,
        *,
        root: Path,
        ocr_cache: JsonCache,
        max_tokens: int,
        notices: Mapping[str, NoticeSource] | None = None,
    ) -> None:
        self.settings = settings
        self.spec = spec
        self.root = root
        self.ocr_cache = ocr_cache
        self.max_tokens = max_tokens
        self.notices = notices or {}
        self.schema = output_schema("lines")

    # ------------------------------------------------------------------ page text

    def _ocr(self, image: ImageRef) -> PageText:
        options = Options(
            detect_page=self.settings.preprocess,
            orient=self.settings.preprocess,
            deskew=self.settings.preprocess,
            binarize=self.settings.binarize,
        )
        parts = {
            "format": OCR_FORMAT,
            "image_sha256": image.sha256,
            "options": options.__dict__,
            "psm": self.settings.psm,
            "tesseract": tesseract_version(),
            "code": ocr_code_sha256(),
        }

        def compute() -> dict[str, Any]:
            pre = preprocess(load_rgb(self.root / image.path), options)
            lines = tesseract_lines(pre.image, self.settings.psm)
            return {
                "lines": [line.to_json() for line in lines],
                "matrix": pre.matrix.tolist(),
                "size": [int(pre.image.shape[1]), int(pre.image.shape[0])],
                "page_found": pre.page_found,
                "quad": None if pre.quad is None else pre.quad.tolist(),
                "quarter_turns": pre.quarter_turns,
                "skew_deg": pre.skew_deg,
            }

        _, record, _ = self.ocr_cache.get_or_compute(parts, compute)
        quad = record["quad"]
        return PageText(
            tuple(Line.from_json(x) for x in record["lines"]),
            np.array(record["matrix"], dtype=np.float64),
            (int(record["size"][0]), int(record["size"][1])),
            bool(record["page_found"]),
            None if quad is None else tuple((float(x), float(y)) for x, y in quad),
        )

    def _oracle(self, item: Item, image: ImageRef) -> PageText:
        if item.source != "clean":
            raise ValueError(f"oracle text runs on clean pages only, not {item.item_id}")
        src = self.notices[item.notice_id]
        pdf = src.run_dir / src.notice.pdf_path
        lines = pdf_lines(pdf, item.page, src.dpi)
        return PageText(tuple(lines), np.eye(3), (image.width, image.height), None, None)

    def page_text(self, item: Item, image: ImageRef) -> PageText:
        if self.settings.text_source == "oracle":
            return self._oracle(item, image)
        return self._ocr(image)

    # ------------------------------------------------------------------ protocol

    def prepare(self, item: Item, image: ImageRef) -> Prepared:
        text = self.page_text(item, image)
        user_text = text_lines(line_tuples(text.lines), text.size, self.settings.prompt)
        system, user = text_prompt(user_text)
        request = GenRequest(
            system=system,
            user=user,
            schema=self.schema,
            max_tokens=self.max_tokens,
            item_id=item.item_id,
        )
        parts = base_key_parts(self.name, self.spec, self.settings, image, self.max_tokens)
        parts["prompt_sha256"] = sha256(system, user)
        parts["schema_sha256"] = canonical_sha256(self.schema)
        return Prepared(request, parts, text)

    def parse(
        self, item: Item, prepared: Prepared, output: GenOutput, cache_key: str
    ) -> Extraction:
        text: PageText = prepared.context
        parsed = parse_output(
            output.text, TokenTrace(output.token_texts, output.token_probs), "lines"
        )
        fields = dict.fromkeys(FIELD_NAMES, ABSENT)
        unsupported: list[str] = []
        for name, raw in parsed.fields.items():
            box = None
            if state_of(raw.value) == "read":
                found = locate(raw.value, FIELD_KINDS[name], text.lines, raw.locator)
                box = None if found is None else text.box_to_original(found)
                if found is None:
                    unsupported.append(name)
            fields[name] = reading(raw, box)
        documents = []
        for doc in parsed.documents:
            found = locate(doc.text, "text", text.lines, doc.locator)
            documents.append(
                DocumentReading(
                    text=doc.text,
                    due=doc.due or None,
                    box=None if found is None else text.box_to_original(found),
                    confidence=doc.confidence,
                    due_confidence=doc.due_confidence,
                )
            )
        return Extraction(
            item_id=item.item_id,
            pipeline=self.settings.slug(),
            fields=fields,
            documents=tuple(documents),
            deadline_type=deadline_type_of(parsed),
            deadline_type_confidence=parsed.deadline_type_confidence,
            schema_valid=parsed.valid,
            raw_output=output.text,
            cache_key=cache_key,
            latency_s=output.latency_s,
            peak_memory_gb=output.peak_memory_gb,
            prompt_tokens=output.prompt_tokens,
            generation_tokens=output.generation_tokens,
            page_found=text.page_found,
            page_quad=text.quad,
            unsupported_by_text=tuple(unsupported),
        )
