"""OCR lines and value matching, the oracle text, and both pipeline adapters with a fake
model (no model is ever loaded)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from noticewise.data.dataset.schema import Item
from noticewise.evals.cache import JsonCache
from noticewise.evals.metrics import iou
from noticewise.vision.fake import FAKE_SPEC, FakeGenerator
from noticewise.vision.ocr import Line, Word, locate, tesseract_lines
from noticewise.vision.ocr_llm import OcrLlmExtractor
from noticewise.vision.oracle import pdf_lines
from noticewise.vision.pipeline import OcrLlmSettings, VlmSettings, load_rgb
from noticewise.vision.preprocess import to_grey
from noticewise.vision.prompts import sha256, text_lines, vlm_prompt
from noticewise.vision.runtime import GenOutput, ModelSpec, runtime_versions
from noticewise.vision.vlm import VlmExtractor, resized_size, to_pixels
from tests.conftest import REPO_ROOT
from tests.fixtures.evals import EvalWorkspace

TEXT_SPEC = ModelSpec(key="text", repo="fake/text", revision="0", kind="text")
VISION_SPEC = ModelSpec(key="vision", repo="fake/vision", revision="0", kind="vision")


def _clean(ws: EvalWorkspace, split: str = "val") -> Item:
    return next(
        i for i in ws.items.values() if i.source == "clean" and i.split == split and i.page == 0
    )


def _line(n: int, *words: str) -> Line:
    return Line(
        n, tuple(Word(w, (10.0 * i, 0.0, 10.0 * i + 8, 10.0), 90.0) for i, w in enumerate(words))
    )


def test_locate_matches_normalised_values() -> None:
    lines = [
        _line(0, "Notice", "date:", "June", "3,", "2026"),
        _line(1, "Amount", "$1,234.50", "each", "month"),
        _line(2, "Call", "(207)", "555-0142"),
    ]
    assert locate("06/03/2026", "date", lines) == (20.0, 0.0, 48.0, 10.0)
    assert locate("1234.5", "money", lines, cited=[1]) == (10.0, 0.0, 18.0, 10.0)
    assert locate("207-555-0142", "phone", lines) is not None
    assert locate("each month", "text", lines) == (20.0, 0.0, 38.0, 10.0)
    assert locate("July 4, 2026", "date", lines) is None
    assert locate("", "text", lines) is None
    assert locate("not a date", "date", lines) is None  # falls back to text matching


def test_tesseract_finds_the_fields_of_a_clean_page(eval_ws: EvalWorkspace) -> None:
    item = _clean(eval_ws)
    lines = tesseract_lines(to_grey(load_rgb(REPO_ROOT / item.image.path)), 3)
    text = "\n".join(line.text for line in lines)
    case = next(f for f in item.fields if f.role == "case_number")
    assert case.text in text
    roles = {"case_number": "id", "office_phone": "phone", "notice_date": "date"}
    roles["response_deadline"] = "date"
    hits = 0
    for role, kind in roles.items():
        printed = [f for f in item.fields if f.role == role]
        box = locate(printed[0].text, kind, lines)
        hits += box is not None and max(iou(box, f.bbox_px) for f in printed) >= 0.5
    assert hits >= len(roles) - 1


def test_oracle_lines_come_from_the_pdf(eval_ws: EvalWorkspace) -> None:
    item = _clean(eval_ws)
    src = eval_ws.built_source(item.notice_id)
    lines = pdf_lines(src.run_dir / src.notice.pdf_path, item.page, src.dpi)
    case = next(f for f in item.fields if f.role == "case_number")
    box = locate(case.text, "id", lines)
    assert box is not None
    assert iou(box, case.bbox_px) > 0.8


def test_prompts_are_stable_and_hashed() -> None:
    system, user = vlm_prompt("schema")
    assert sha256(system, user) == sha256(*vlm_prompt("schema"))
    assert sha256(*vlm_prompt("schema")) != sha256(*vlm_prompt("guarded"))
    text = text_lines([(0, "Case WM-RN-1", (127.5, 165.0, 300.0, 180.0))], (1275, 1650), "layout")
    assert text == "[0] (x=100, y=100) Case WM-RN-1"
    assert text_lines([(4, "x", (0, 0, 1, 1))], (10, 10), "plain") == "[4] x"


@pytest.mark.parametrize(
    ("w", "h", "tokens"), [(1275, 1650, 1280), (3024, 4032, 400), (1400, 1800, 2000)]
)
def test_resized_size_fits_the_token_budget(w: int, h: int, tokens: int) -> None:
    rw, rh = resized_size(w, h, tokens, 32)
    assert rw % 32 == 0
    assert rh % 32 == 0
    assert (rw // 32) * (rh // 32) <= tokens
    assert (rw // 32) * (rh // 32) >= 0.85 * tokens
    assert abs(rw / rh - w / h) < 0.1


def test_box_conversion() -> None:
    assert to_pixels((100, 200, 300, 400), (1000, 2000)) == (100.0, 400.0, 300.0, 800.0)
    assert to_pixels((100, 200, 300), (1000, 2000)) is None
    assert to_pixels((300, 200, 100, 400), (1000, 2000)) is None
    assert to_pixels((100, 200, 300, 400), None) is None


def _vlm(tmp_path: Path, spec: ModelSpec = VISION_SPEC) -> VlmExtractor:
    return VlmExtractor(
        VlmSettings(model="vision", image_tokens=400),
        spec,
        root=REPO_ROOT,
        resized_dir=tmp_path / "resized",
        max_tokens=900,
    )


def test_vlm_adapter_with_a_perfect_fake(eval_ws: EvalWorkspace, tmp_path: Path) -> None:
    item = _clean(eval_ws)
    extractor = _vlm(tmp_path)
    prepared = extractor.prepare(item, item.image)
    assert prepared.request.image is not None
    assert prepared.request.image.is_file()
    assert prepared.key_parts["runtime"] == runtime_versions()
    again = extractor.prepare(item, item.image)
    assert JsonCache.key(again.key_parts) == JsonCache.key(prepared.key_parts)
    fake = FakeGenerator(eval_ws.items, eval_ws.notices, corrupt=0.0, spec=VISION_SPEC)
    output = fake.generate(prepared.request)
    json.loads(output.text)
    extraction = extractor.parse(item, prepared, output, "k")
    assert extraction.schema_valid
    assert extraction.image_tokens is not None
    assert extraction.image_tokens <= 400
    case = next(f for f in item.fields if f.role == "case_number")
    reading = extraction.fields["case_number"]
    assert reading.state == "read"
    assert reading.value == case.text
    assert reading.box is not None
    assert iou(reading.box, case.bbox_px) > 0.7
    assert reading.confidence == pytest.approx(0.98)
    ungrounded = _vlm(
        tmp_path,
        ModelSpec(key="v", repo="r", revision="0", kind="vision", grounding=False),
    )
    assert ungrounded.parse(item, prepared, output, "k").fields["case_number"].box is None


def test_invalid_output_is_marked(eval_ws: EvalWorkspace, tmp_path: Path) -> None:
    item = _clean(eval_ws)
    extractor = _vlm(tmp_path)
    prepared = extractor.prepare(item, item.image)
    cut = GenOutput('{"response_deadline": {"val', ("x",), (0.5,), 10, 5, 1.0, None, "length")
    extraction = extractor.parse(item, prepared, cut, "k")
    assert not extraction.schema_valid
    assert all(f.state == "absent" for f in extraction.fields.values())


def test_ocr_llm_adapter_boxes_come_from_ocr_words(eval_ws: EvalWorkspace, tmp_path: Path) -> None:
    item = _clean(eval_ws)
    cache = JsonCache(tmp_path / "ocr")
    extractor = OcrLlmExtractor(
        OcrLlmSettings(model="text"), TEXT_SPEC, root=REPO_ROOT, ocr_cache=cache, max_tokens=900
    )
    prepared = extractor.prepare(item, item.image)
    assert cache.misses == 1
    extractor.prepare(item, item.image)
    assert cache.hits == 1  # OCR is cached on its own
    assert prepared.request.user.startswith("OCR text of the page:\n[0] ")
    fake = FakeGenerator(eval_ws.items, eval_ws.notices, corrupt=0.0, spec=TEXT_SPEC)
    extraction = extractor.parse(item, prepared, fake.generate(prepared.request), "k")
    case = next(f for f in item.fields if f.role == "case_number")
    box = extraction.fields["case_number"].box
    assert box is not None
    assert iou(box, case.bbox_px) >= 0.5
    assert extraction.page_found is False


def test_oracle_text_runs_on_clean_pages_only(eval_ws: EvalWorkspace, tmp_path: Path) -> None:
    extractor = OcrLlmExtractor(
        OcrLlmSettings(model="text", text_source="oracle"),
        TEXT_SPEC,
        root=REPO_ROOT,
        ocr_cache=JsonCache(tmp_path / "ocr"),
        max_tokens=900,
        notices=eval_ws.sources,
    )
    item = _clean(eval_ws)
    prepared = extractor.prepare(item, item.image)
    case = next(f for f in item.fields if f.role == "case_number")
    assert case.text in prepared.request.user
    photo = next(i for i in eval_ws.items.values() if i.source != "clean")
    with pytest.raises(ValueError, match="clean pages only"):
        extractor.prepare(photo, photo.image)
    assert OcrLlmSettings(model="m", text_source="oracle").slug() == "oracle_text-m-plain"


def test_fake_corrupts_a_seeded_share(eval_ws: EvalWorkspace, tmp_path: Path) -> None:
    extractor = _vlm(tmp_path)
    fake = FakeGenerator(eval_ws.items, eval_ws.notices, corrupt=1.0, spec=FAKE_SPEC)
    item = _clean(eval_ws)
    out = fake.generate(extractor.prepare(item, item.image).request)
    again = FakeGenerator(eval_ws.items, eval_ws.notices, corrupt=1.0).generate(
        extractor.prepare(item, item.image).request
    )
    assert out.text == again.text
    assert min(out.token_probs) < 0.98
