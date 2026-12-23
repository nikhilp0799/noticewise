"""Run one pipeline setting over one split: cache, extract, answer, score, write.

A run is a ``RunSpec`` (split, settings, sources, image variant, role). Its outputs go to
``<runs>/<split>/<pipeline>/<run name>/`` (one folder per pipeline, so each is one DVC
output):

- ``predictions.jsonl``: one scored row per question, without the abstention policy;
- ``items.jsonl``: one row per image (tokens, memory, page detection);
- ``extractions.jsonl``: the parsed extraction of every image;
- ``metrics.json``: summaries per source, type, condition and layout, intervals, curves.

Real photos are reported per label-quality tier (data/dataset/tiers.py), never pooled: a
``value_only`` photo's rows and image row carry the reporting source
``real_photo_value_only`` and no box IoU or corner error, because its mapped geometry is
not trusted. The scoring code itself (``metrics.py``, hashed at freezing) is unchanged.

Model calls go through a ``JsonCache``; a run whose outputs are all cached never loads the
model. ``ModelPool`` keeps at most one model in memory (decision: one model at a time).
"""

from __future__ import annotations

import gc
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final, Literal

import cv2
import numpy as np

from noticewise.config import ConfigError
from noticewise.data.dataset.build import read_questions, read_splits
from noticewise.data.dataset.config import load_dataset_config
from noticewise.data.dataset.items import NoticeSource, load_photo_records, page_boxes
from noticewise.data.dataset.schema import ImageRef, Item, Question
from noticewise.data.photos.ingest import GROUND_TRUTH_FILE as PHOTO_GT_FILE
from noticewise.evals.cache import JsonCache
from noticewise.evals.config import EvalConfig
from noticewise.evals.metrics import (
    SOURCE_LABELS,
    ItemRow,
    Row,
    apply_policy,
    calibration,
    group,
    risk_coverage,
    score_one,
    summarize,
    summarize_items,
    with_interval,
)
from noticewise.vision.ocr_llm import OcrLlmExtractor
from noticewise.vision.pipeline import Extractor, OcrLlmSettings, Settings, VlmSettings
from noticewise.vision.preprocess import corner_error
from noticewise.vision.runtime import Generator, GenOutput, ModelSpec, load_generator
from noticewise.vision.schema import Extraction
from noticewise.vision.vlm import VlmExtractor

SIMULATED_ITEMS: Final = "items.jsonl"
SIMULATED_QUESTIONS: Final = "questions.jsonl"
SIMULATED_MANIFEST: Final = "simulated_manifest.json"
PAGE_W_PT: Final = 612.0
PAGE_H_PT: Final = 792.0
MIN_FIT_POINTS: Final = 8  # two field boxes at least
INTERVAL_METRICS: Final = (
    "wrong_deadlines_stated",
    "deadline_accuracy",
    "accuracy",
    "dangerous_rate",
)
Source = Literal["clean", "real_photo", "simulated"]
ALL_SOURCES: Final[tuple[Source, ...]] = ("clean", "real_photo", "simulated")
VALUE_ONLY_SOURCE: Final = "real_photo_value_only"
REPORT_SOURCE_LABELS: Final = {
    **SOURCE_LABELS,
    "real_photo": "real photo, full labels",
    VALUE_ONLY_SOURCE: "real photo, values only",
}
Progress = Callable[[str], None]


def report_source(source: str, label_tier: str | None) -> str:
    """The group a row is reported in: value-only real photos are their own group."""
    return VALUE_ONLY_SOURCE if label_tier == "value_only" else source


class EvalError(Exception):
    """An evaluation cannot run (missing inputs, refused test run, ...)."""


# ------------------------------------------------------------------------- inputs


@dataclass
class EvalSet:
    split: str
    items: list[Item]
    questions: dict[str, list[Question]]  # by item id
    notices: dict[str, NoticeSource]
    # Real photos: the fiducial homography, printed-sheet points -> photo pixels (2B).
    sheet_homographies: dict[str, np.ndarray] = field(default_factory=dict)

    def subset(self, sources: Iterable[str]) -> EvalSet:
        keep = set(sources)
        items = [i for i in self.items if i.source in keep]
        ids = {i.item_id for i in items}
        return EvalSet(
            self.split,
            items,
            {k: v for k, v in self.questions.items() if k in ids},
            self.notices,
            self.sheet_homographies,
        )


def _read_jsonl(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def load_eval_set(
    cfg: EvalConfig, split: str, root: Path, *, sources: Sequence[str] = ALL_SOURCES
) -> EvalSet:
    """Items and questions of one split from the 2C dataset and the simulated set."""
    try:
        items, notices = read_splits(cfg.paths.dataset, root)
        questions = read_questions(cfg.paths.dataset)
    except Exception as exc:  # BuildError, missing files
        raise EvalError(f"cannot read the dataset: {exc}") from exc
    if "simulated" in sources:
        folder = cfg.paths.simulated
        if not (folder / SIMULATED_MANIFEST).is_file():
            raise EvalError(f"{folder}: no simulated set; run noticewise eval build-simulated")
        items += [Item.model_validate_json(x) for x in _read_jsonl(folder / SIMULATED_ITEMS)]
        questions += [
            Question.model_validate_json(x) for x in _read_jsonl(folder / SIMULATED_QUESTIONS)
        ]
    chosen = sorted(
        (i for i in items if i.split == split and i.source in sources), key=lambda i: i.item_id
    )
    ids = {i.item_id for i in chosen}
    by_item: dict[str, list[Question]] = {i: [] for i in ids}
    for q in questions:
        if q.item_id in ids:
            by_item[q.item_id].append(q)
    curated = cfg.paths.curated_photos
    return EvalSet(split, chosen, by_item, notices, sheet_homographies(chosen, root, curated))


def sheet_homographies(
    items: Sequence[Item], root: Path, curated: Path | None = None
) -> dict[str, np.ndarray]:
    """The 2B fiducial homography of every real photo among ``items``."""
    if not any(i.source == "real_photo" for i in items):
        return {}
    if curated is None:
        try:
            curated = load_dataset_config(root=root).sources.curated_photos
        except ConfigError:  # pragma: no cover - the repo config is valid
            return {}
    if curated is None or not (curated / PHOTO_GT_FILE).is_file():
        return {}
    return {
        r.photo_id: np.array(r.homography, dtype=np.float64)
        for r in load_photo_records(curated)
        if r.homography is not None
    }


# ------------------------------------------------------------------------- models

GeneratorFactory = Callable[[ModelSpec], Generator]


class ModelPool:
    """At most one loaded model; asking for another unloads the current one."""

    def __init__(self, factory: GeneratorFactory = load_generator) -> None:
        self.factory = factory
        self.current: Generator | None = None
        self.loads = 0

    def get(self, spec: ModelSpec) -> Generator:
        if self.current is not None and self.current.spec == spec:
            return self.current
        self.release()
        self.current = self.factory(spec)
        self.loads += 1
        return self.current

    def release(self) -> None:
        self.current = None
        gc.collect()


# ------------------------------------------------------------------------- one run


@dataclass(frozen=True)
class RunSpec:
    split: str
    settings: Settings
    sources: tuple[str, ...] = ALL_SOURCES
    image_variant: Literal["default", "original"] = "default"
    role: str = "main"  # main, candidate, ablation:<name>, reference:<name>
    tau: float = 0.0

    @property
    def name(self) -> str:
        suffix = "-original" if self.image_variant == "original" else ""
        return self.settings.slug() + suffix


@dataclass
class RunResult:
    spec: RunSpec
    extractions: dict[str, Extraction]
    rows: list[Row]
    items: list[ItemRow]
    cache_hits: int = 0
    model_calls: int = 0
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def policy_rows(self) -> list[Row]:
        return apply_policy(self.rows, self.spec.tau)


def image_of(item: Item, variant: str) -> ImageRef:
    if variant == "original":
        return item.images["original"]
    return item.image


def make_extractor(
    cfg: EvalConfig, settings: Settings, root: Path, notices: dict[str, NoticeSource]
) -> Extractor:
    spec = cfg.spec(settings.model)
    if isinstance(settings, OcrLlmSettings):
        return OcrLlmExtractor(
            settings,
            spec,
            root=root,
            ocr_cache=JsonCache(cfg.paths.cache / "ocr"),
            max_tokens=cfg.max_tokens,
            notices=notices,
        )
    if isinstance(settings, VlmSettings):
        return VlmExtractor(
            settings,
            spec,
            root=root,
            resized_dir=cfg.paths.cache / "resized",
            max_tokens=cfg.max_tokens,
        )
    raise TypeError(f"unknown settings {settings!r}")  # pragma: no cover


def true_page_corners(
    item: Item, notice: NoticeSource, sheet_matrix: np.ndarray | None = None
) -> np.ndarray | None:
    """Where the paper's corners really are in the image (simulated: the simulator's
    matrices; real photos: the 2B fiducial homography of the printed sheet, or failing that
    a homography fitted to the field boxes); None for clean pages."""
    page = np.array([[0, 0], [PAGE_W_PT, 0], [PAGE_W_PT, PAGE_H_PT], [0, PAGE_H_PT]])
    if item.source == "real_photo" and sheet_matrix is not None:
        return cv2.perspectiveTransform(page.reshape(-1, 1, 2), sheet_matrix).reshape(-1, 2)
    if item.source in ("simulated", "augmented") and item.augmentation is not None:
        mats = [np.array(m, dtype=np.float64) for m in item.augmentation.homographies]
        top = cv2.perspectiveTransform(page[:2].reshape(-1, 1, 2), mats[0]).reshape(-1, 2)
        bottom = cv2.perspectiveTransform(page[2:].reshape(-1, 1, 2), mats[-1]).reshape(-1, 2)
        return np.vstack([top, bottom])
    if item.source != "real_photo":
        return None
    boxes = {(b.path, b.occurrence, b.line): b.box for b in page_boxes(notice.notice, item.page)}
    src, dst = [], []
    for f in item.fields:
        b = boxes.get((f.path, f.occurrence, f.line))
        if b is None or f.in_frame == "none":
            continue
        src += [[b.x0, b.y0], [b.x1, b.y0], [b.x1, b.y1], [b.x0, b.y1]]
        dst += list(f.polygon_px[:4])
    if len(src) < MIN_FIT_POINTS:
        return None
    matrix, _ = cv2.findHomography(np.array(src), np.array(dst), cv2.RANSAC, 5.0)
    try:  # findHomography returns None when the points are degenerate
        return cv2.perspectiveTransform(page.reshape(-1, 1, 2), matrix).reshape(-1, 2)
    except cv2.error:
        return None


def _item_row(
    item: Item, extraction: Extraction, notice: NoticeSource, sheet: np.ndarray | None
) -> ItemRow:
    err = None
    if extraction.page_quad is not None:
        truth = true_page_corners(item, notice, sheet)
        if truth is not None:
            err = corner_error(np.array(extraction.page_quad), truth)
    if item.label_tier == "value_only":
        err = None  # the true corners come from the unaligned mapping
    return ItemRow(
        item_id=item.item_id,
        notice_id=item.notice_id,
        split=item.split,
        source=report_source(item.source, item.label_tier),
        condition=item.condition,
        layout=item.layout,
        schema_valid=extraction.schema_valid,
        prompt_tokens=extraction.prompt_tokens,
        generation_tokens=extraction.generation_tokens,
        image_tokens=extraction.image_tokens,
        peak_memory_gb=extraction.peak_memory_gb,
        latency_s=extraction.latency_s,
        page_found=extraction.page_found,
        corner_error_px=err,
        unsupported_by_text=len(extraction.unsupported_by_text),
    )


def planned_images(spec: RunSpec, eval_set: EvalSet) -> list[Item]:
    """The images a run reads: every item, or only real photos for the original variant."""
    if spec.image_variant == "original":
        return [i for i in eval_set.items if i.source == "real_photo"]
    return list(eval_set.items)


def missing_from_cache(
    spec: RunSpec, eval_set: EvalSet, extractor: Extractor, cache: JsonCache
) -> list[str]:
    """Item ids whose model output is not cached, so a run would call the model for them.
    Prepares every image (OCR and resizing are cached too) but never loads a model."""
    missing = []
    for item in planned_images(spec, eval_set.subset(spec.sources)):
        prepared = extractor.prepare(item, image_of(item, spec.image_variant))
        if cache.get(cache.key(prepared.key_parts)) is None:
            missing.append(item.item_id)
    return missing


def extract_all(
    spec: RunSpec,
    eval_set: EvalSet,
    extractor: Extractor,
    pool: ModelPool,
    cache: JsonCache,
    progress: Progress | None = None,
) -> tuple[dict[str, Extraction], int]:
    """Extractions for every item; returns them and the number of model calls."""
    out: dict[str, Extraction] = {}
    calls = 0
    for n, item in enumerate(eval_set.items, start=1):
        if spec.image_variant == "original" and item.source != "real_photo":
            continue
        prepared = extractor.prepare(item, image_of(item, spec.image_variant))

        def generate(prepared: Any = prepared) -> dict[str, Any]:
            return pool.get(extractor.spec).generate(prepared.request).to_json()

        key, record, hit = cache.get_or_compute(prepared.key_parts, generate)
        calls += not hit
        out[item.item_id] = extractor.parse(item, prepared, GenOutput.from_json(record), key)
        if progress is not None and not hit:
            progress(
                f"{spec.name} {n}/{len(eval_set.items)} {item.item_id} "
                f"{record['latency_s']:.1f}s {record['generation_tokens']} tokens"
            )
    return out, calls


def score_all(eval_set: EvalSet, extractions: dict[str, Extraction]) -> list[Row]:
    rows = []
    for item_id in sorted(extractions):
        for q in sorted(eval_set.questions.get(item_id, []), key=lambda q: q.question_id):
            row = score_one(q, extractions[item_id])
            if q.label_tier == "value_only":  # answers only: the boxes are not aligned
                row = replace(row, source=VALUE_ONLY_SOURCE, iou=None)
            rows.append(row)
    return rows


def run_metrics(
    rows: Sequence[Row], items: Sequence[ItemRow], cfg: EvalConfig, tau: float
) -> dict[str, Any]:
    """Everything the report needs for one run, with and without the abstention policy.

    Sources are never pooled (change C5): every table is per source, labelled.
    """
    sel = cfg.selection
    confident = sel.confident_threshold
    out: dict[str, Any] = {"tau": tau, "by_source": {}}
    for (source,), source_rows in group(rows, "source").items():
        policy = apply_policy(source_rows, tau)
        source_items = [i for i in items if i.source == source]
        out["by_source"][source] = {
            "label": REPORT_SOURCE_LABELS.get(source, source),
            "no_policy": summarize(source_rows, confident),
            "policy": summarize(policy, confident),
            "intervals": {
                name: with_interval(
                    source_rows,
                    name,
                    confident=confident,
                    resamples=sel.bootstrap_resamples,
                    seed=sel.bootstrap_seed,
                    level=sel.interval,
                )
                for name in INTERVAL_METRICS
            },
            "policy_intervals": {
                name: with_interval(
                    policy,
                    name,
                    confident=confident,
                    resamples=sel.bootstrap_resamples,
                    seed=sel.bootstrap_seed,
                    level=sel.interval,
                )
                for name in INTERVAL_METRICS
            },
            "items": summarize_items(source_items),
            "by_type": {
                k[0]: summarize(v, confident) for k, v in group(source_rows, "type").items()
            },
            "by_condition": {
                k[0]: summarize(v, confident) for k, v in group(source_rows, "condition").items()
            },
            "by_layout": {
                k[0]: summarize(v, confident) for k, v in group(source_rows, "layout").items()
            },
            "risk_coverage": risk_coverage(source_rows),
            "calibration": calibration(source_rows),
        }
    return out


def execute(
    spec: RunSpec,
    eval_set: EvalSet,
    cfg: EvalConfig,
    root: Path,
    pool: ModelPool,
    *,
    cache: JsonCache | None = None,
    progress: Progress | None = None,
) -> RunResult:
    subset = eval_set.subset(spec.sources)
    extractor = make_extractor(cfg, spec.settings, root, eval_set.notices)
    cache = cache or JsonCache(cfg.paths.cache / "generations")
    hits_before = cache.hits
    extractions, calls = extract_all(spec, subset, extractor, pool, cache, progress)
    by_id = {i.item_id: i for i in subset.items}
    items = [
        _item_row(
            by_id[k],
            e,
            eval_set.notices[by_id[k].notice_id],
            eval_set.sheet_homographies.get(by_id[k].photo_id or ""),
        )
        for k, e in sorted(extractions.items())
    ]
    rows = score_all(subset, extractions)
    result = RunResult(spec, extractions, rows, items, cache.hits - hits_before, calls)
    result.metrics = run_metrics(rows, items, cfg, spec.tau)
    return result


def _dump(obj: Any) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def run_dir(cfg: EvalConfig, spec: RunSpec) -> Path:
    return cfg.paths.runs / spec.split / spec.settings.pipeline / spec.name


def write_run(cfg: EvalConfig, result: RunResult) -> Path:
    out = run_dir(cfg, result.spec)
    out.mkdir(parents=True, exist_ok=True)
    spec = result.spec
    (out / "predictions.jsonl").write_text(
        "".join(json.dumps(r.to_json(), sort_keys=True) + "\n" for r in result.rows),
        encoding="utf-8",
    )
    (out / "items.jsonl").write_text(
        "".join(json.dumps(i.to_json(), sort_keys=True) + "\n" for i in result.items),
        encoding="utf-8",
    )
    (out / "extractions.jsonl").write_text(
        "".join(e.model_dump_json() + "\n" for _, e in sorted(result.extractions.items())),
        encoding="utf-8",
    )
    header = {
        "run": spec.name,
        "split": spec.split,
        "role": spec.role,
        "settings": spec.settings.model_dump(mode="json"),
        "model": cfg.models[spec.settings.model].model_dump(mode="json"),
        "sources": list(spec.sources),
        "image_variant": spec.image_variant,
        "tau": spec.tau,
    }
    (out / "metrics.json").write_text(_dump({**header, **result.metrics}), encoding="utf-8")
    return out


def read_rows(path: Path) -> list[Row]:
    return [Row.from_json(json.loads(x)) for x in _read_jsonl(path / "predictions.jsonl")]


def read_item_rows(path: Path) -> dict[str, ItemRow]:
    rows = [ItemRow(**json.loads(x)) for x in _read_jsonl(path / "items.jsonl")]
    return {r.item_id: r for r in rows}


def read_extractions(path: Path) -> dict[str, Extraction]:
    out = [Extraction.model_validate_json(x) for x in _read_jsonl(path / "extractions.jsonl")]
    return {e.item_id: e for e in out}
