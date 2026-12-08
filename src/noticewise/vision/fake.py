"""A fake model for CI: it writes the output JSON from ground truth, with seeded corruption.

CI never downloads or runs a model. ``FakeGenerator`` stands in for any model behind the
real pipeline adapters, so preprocessing, OCR, parsing, answering, scoring, metrics, error
analysis and the report all run for real. It reads the item's visible fields (an oracle by
construction) and corrupts a seeded share of them the ways real models fail:

- ``wrong_date``: a date moved by 7 days (a dangerous error);
- ``distractor``: another visible field's text (choosing the wrong field);
- ``illegible`` and ``not_on_page``: abstaining on a field that is there.

Correct values get token probability 0.98 and corrupted ones a seeded lower value, so the
confidence, abstention and calibration code has something to measure.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any, Final

from noticewise.data.dataset.schema import Item, ItemField
from noticewise.data.schema import DateField, Notice
from noticewise.evals.answers import InvalidAnswerError, normalize_date
from noticewise.vision.runtime import GenOutput, GenRequest, ModelSpec
from noticewise.vision.schema import BOX_SCALE, FIELD_NAMES, ILLEGIBLE, NOT_ON_PAGE

ROLE_FIELDS: Final = {
    "response_deadline": "response_deadline",
    "hearing_request_deadline": "hearing_request_deadline",
    "notice_date": "notice_date",
    "case_number": "case_number",
    "office_phone": "office_phone",
    "monthly_income_on_file": "income_on_file",
    "monthly_income_limit": "income_limit",
    "monthly_premium": "premium",
    "household_size": "household_size",
    "ssn": "ssn",
}
MODES: Final = ("wrong_date", "distractor", "illegible", "not_on_page")
CORRECT_PROB: Final = 0.98
STRUCTURE_PROB: Final = 0.999
CHUNK: Final = 4

FAKE_SPEC: Final = ModelSpec(key="fake", repo="fake/oracle", revision="0", kind="vision")


def _rng(*parts: object) -> random.Random:
    seed = int(hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest()[:12], 16)
    return random.Random(seed)  # noqa: S311 - test data, not security


def _shift_date(text: str) -> str | None:
    try:
        iso = normalize_date(text)
    except InvalidAnswerError:
        return None
    return (date.fromisoformat(iso) + timedelta(days=7)).strftime("%B %-d, %Y")


class _Writer:
    """Serialises JSON as (text, probability) chunks, like a tokenizer would emit."""

    def __init__(self) -> None:
        self.chunks: list[tuple[str, float]] = []

    def raw(self, text: str, prob: float = STRUCTURE_PROB) -> None:
        for i in range(0, len(text), CHUNK):
            self.chunks.append((text[i : i + CHUNK], prob))

    def string(self, value: str, prob: float) -> None:
        encoded = json.dumps(value, ensure_ascii=False)
        self.raw('"')
        self.raw(encoded[1:-1], prob)
        self.raw('"')


class FakeGenerator:
    """Writes the output JSON for ``request.item_id`` from ground truth."""

    def __init__(
        self,
        items: Mapping[str, Item],
        notices: Mapping[str, Notice],
        *,
        seed: int = 0,
        corrupt: float = 0.2,
        spec: ModelSpec = FAKE_SPEC,
    ) -> None:
        self.items = items
        self.notices = notices
        self.seed = seed
        self.corrupt = corrupt
        self.spec = spec
        self.calls = 0

    def _visible(self, item: Item) -> dict[str, ItemField]:
        out: dict[str, ItemField] = {}
        for f in item.fields:
            name = ROLE_FIELDS.get(f.role)
            if name and f.in_frame == "full" and name not in out:
                out[name] = f
        return out

    def _value(self, item: Item, name: str, f: ItemField | None) -> tuple[str, float]:
        if f is None:
            return NOT_ON_PAGE, CORRECT_PROB
        rng = _rng(self.seed, item.item_id, name)
        if rng.random() >= self.corrupt:
            return f.text, CORRECT_PROB
        mode = rng.choice(MODES)
        prob = round(rng.uniform(0.4, 0.95), 3)
        if mode == "wrong_date" and (shifted := _shift_date(f.text)) is not None:
            return shifted, prob
        others = [x.text for x in item.fields if x.in_frame == "full" and x.text != f.text]
        if mode == "distractor" and others:
            return rng.choice(sorted(others)), prob
        if mode == "illegible":
            return ILLEGIBLE, prob
        return NOT_ON_PAGE, prob

    def _locator(self, item: Item, f: ItemField | None, box_key: str) -> list[int]:
        if f is None or box_key == "lines":
            return []
        x0, y0, x1, y1 = f.bbox_px
        w, h = item.image.width, item.image.height
        return [
            round(x0 / w * BOX_SCALE),
            round(y0 / h * BOX_SCALE),
            round(x1 / w * BOX_SCALE),
            round(y1 / h * BOX_SCALE),
        ]

    def _documents(self, item: Item, notice: Notice) -> list[tuple[str, str, ItemField]]:
        shown = {f.path for f in item.fields if f.role == "item_deadline" and f.in_frame == "full"}
        due = {
            d.item: d.text
            for k, d in enumerate(notice.fields.dates)
            if isinstance(d, DateField)
            and d.role == "item_deadline"
            and d.item is not None
            and f"fields.dates[{k}]" in shown
        }
        out = []
        seen = set()
        for f in item.fields:
            if f.role != "requested_document" or f.in_frame != "full" or f.path in seen:
                continue
            seen.add(f.path)
            index = int(f.path.rsplit("[", 1)[1].rstrip("]"))
            out.append((f.text, due.get(index, ""), f))
        return out

    def generate(self, request: GenRequest) -> GenOutput:
        self.calls += 1
        item = self.items[request.item_id]
        notice = self.notices[item.notice_id]
        props: dict[str, Any] = request.schema["properties"]
        box_key = "lines" if "lines" in props["case_number"]["properties"] else "bbox_2d"
        visible = self._visible(item)
        out = _Writer()
        out.raw("{")
        for i, key in enumerate(props):
            out.raw(("" if i == 0 else ", ") + json.dumps(key) + ": ")
            if key == "deadline_type":
                out.string(notice.fields.deadline_type, CORRECT_PROB)
            elif key == "documents":
                out.raw("[")
                for j, (text, due, f) in enumerate(self._documents(item, notice)):
                    out.raw(("" if j == 0 else ", ") + '{"text": ')
                    out.string(text, CORRECT_PROB)
                    out.raw(', "due": ')
                    out.string(due, CORRECT_PROB)
                    out.raw(f', "{box_key}": {json.dumps(self._locator(item, f, box_key))}}}')
                out.raw("]")
            elif key in FIELD_NAMES:
                seen = visible.get(key)
                value, prob = self._value(item, key, seen)
                out.raw('{"value": ')
                out.string(value, prob)
                out.raw(f', "{box_key}": {json.dumps(self._locator(item, seen, box_key))}}}')
        out.raw("}")
        texts = tuple(t for t, _ in out.chunks)
        return GenOutput(
            text="".join(texts),
            token_texts=texts,
            token_probs=tuple(p for _, p in out.chunks),
            prompt_tokens=len(request.system + request.user) // 4,
            generation_tokens=len(texts),
            latency_s=0.01,
            peak_memory_gb=0.1,
            finish_reason="stop",
        )
