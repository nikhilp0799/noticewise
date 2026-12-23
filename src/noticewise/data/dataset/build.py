"""``noticewise data build-dataset``: splits -> augment -> questions.

Each step writes one folder under the dataset directory (one DVC stage each):

- ``splits/``: the notices, the clean and real-photo items (with inpainted photo copies),
  their split assignments and ``split_manifest.json`` with counts and the leakage check;
- ``augmented/``: photo-like variants of clean *train* pages, with exactly mapped boxes;
- ``questions/``: the evaluation questions for every item, and ``dataset_manifest.json``.

Every step builds into a temporary sibling folder and swaps it in, writes no timestamps and
sorts its output, so rebuilding from the same inputs gives the same bytes. The splits step
reads the previous ``assignments.jsonl`` first and refuses to move any existing item to
another split unless ``split.version`` was bumped.
"""

from __future__ import annotations

import json
import shutil
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from noticewise.data.dataset.augment import augment_item
from noticewise.data.dataset.config import MODEL_SPLITS, DatasetConfig
from noticewise.data.dataset.items import (
    NoticeSource,
    SourceError,
    clean_items,
    file_sha256,
    load_notices,
    photo_items,
    rel,
    source_runs,
)
from noticewise.data.dataset.questions import questions_for
from noticewise.data.dataset.schema import Item, Question
from noticewise.data.dataset.splits import (
    SplitError,
    check_stability,
    leakage_check,
    require_no_leaks,
)
from noticewise.data.generate import GROUND_TRUTH_FILE
from noticewise.data.generate import MANIFEST_FILE as RUN_MANIFEST
from noticewise.data.photos.audit import FIELDS_FILE as AUDIT_FIELDS_FILE
from noticewise.data.photos.config import PhotosConfig
from noticewise.data.photos.ingest import GROUND_TRUTH_FILE as PHOTO_GT_FILE
from noticewise.data.photos.printset import MANIFEST_FILE as PRINTSET_MANIFEST
from noticewise.data.schema import Notice
from noticewise.evals.answers import InvalidAnswerError, normalize

STEPS: Final = ("splits", "augment", "questions")
SPLITS_DIR: Final = "splits"
AUGMENTED_DIR: Final = "augmented"
QUESTIONS_DIR: Final = "questions"
ITEMS_FILE: Final = "items.jsonl"
ASSIGNMENTS_FILE: Final = "assignments.jsonl"
NOTICES_FILE: Final = "notices.jsonl"
QUESTIONS_FILE: Final = "questions.jsonl"
SPLIT_MANIFEST: Final = "split_manifest.json"
AUGMENT_MANIFEST: Final = "augment_manifest.json"
QUESTIONS_MANIFEST: Final = "questions_manifest.json"
DATASET_MANIFEST: Final = "dataset_manifest.json"
PHOTOS_SUBDIR: Final = "photos"
IMAGES_SUBDIR: Final = "images"
PARTIAL_SUFFIX: Final = ".partial"
OVERLAP_SPLITS: Final = ("val", "test", "test_unseen_layout")
FLAG_SPLITS: Final = ("test", "test_unseen_layout")
LEGACY_RULES_VERSION: Final = 1  # notices that record no household rules


class BuildError(Exception):
    """The dataset cannot be built (missing step output, unsafe folder, ...)."""


@dataclass
class BuildResult:
    out: Path
    manifests: dict[str, dict[str, Any]] = field(default_factory=dict)


# ------------------------------------------------------------------------- files


def _dump(obj: Any) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _write_jsonl(path: Path, lines: Iterable[str]) -> None:
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def _stage(final: Path, manifest: str) -> Path:
    """An empty temporary sibling of ``final``; refuses to touch a folder it did not make."""
    if final.exists() and any(final.iterdir()) and not (final / manifest).is_file():
        raise BuildError(f"{final} exists and was not written by build-dataset; not replacing it")
    partial = final.with_name(final.name + PARTIAL_SUFFIX)
    if partial.exists():
        shutil.rmtree(partial)
    partial.mkdir(parents=True)
    return partial


def _swap(partial: Path, final: Path) -> None:
    if final.exists():
        shutil.rmtree(final)
    partial.rename(final)


def _sha(path: Path) -> str | None:
    return file_sha256(path) if path.is_file() else None


def _nested(rows: Iterable[tuple[str, ...]]) -> dict[str, Any]:
    """Counts as nested dicts: (a, b, c) rows -> {a: {b: {c: n}}}, keys sorted."""
    counter = Counter(rows)
    tree: dict[str, Any] = {}
    for key in sorted(counter):
        node = tree
        for part in key[:-1]:
            node = node.setdefault(part, {})
        node[key[-1]] = counter[key]
    return tree


def _item_counts(items: Sequence[Item]) -> dict[str, Any]:
    notices = sorted({(i.split, i.layout, i.notice_id) for i in items if i.split != "calibration"})
    return {
        "notices_by_split_layout": _nested((split, layout) for split, layout, _ in notices),
        "items_by_split_source": _nested((i.split, i.source) for i in items),
        "items_by_split_layout": _nested((i.split, i.layout) for i in items),
        "items_by_split_condition": _nested((i.split, i.source, i.condition) for i in items),
        "real_photos_by_split_tier": _nested(
            (i.split, str(i.label_tier)) for i in items if i.source == "real_photo"
        ),
    }


# ------------------------------------------------------------------------- reading steps


def _read_items(path: Path) -> list[Item]:
    return [Item.model_validate_json(x) for x in path.read_text(encoding="utf-8").splitlines()]


def read_splits(out: Path, root: Path) -> tuple[list[Item], dict[str, NoticeSource]]:
    folder = out / SPLITS_DIR
    if not (folder / SPLIT_MANIFEST).is_file():
        raise BuildError(f"{folder}: no splits yet; run build-dataset --step splits first")
    sources = {}
    for line in (folder / NOTICES_FILE).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        run_dir = Path(row["run_dir"])
        sources[row["notice_id"]] = NoticeSource(
            Notice.model_validate(row["notice"]),
            run_dir if run_dir.is_absolute() else root / run_dir,
            int(row["dpi"]),
        )
    return _read_items(folder / ITEMS_FILE), sources


def read_augmented(out: Path) -> list[Item]:
    folder = out / AUGMENTED_DIR
    if not (folder / AUGMENT_MANIFEST).is_file():
        raise BuildError(f"{folder}: no augmented items yet; run build-dataset --step augment")
    return _read_items(folder / ITEMS_FILE)


def read_questions(out: Path) -> list[Question]:
    path = out / QUESTIONS_DIR / QUESTIONS_FILE
    if not path.is_file():
        raise BuildError(f"{path.parent}: no questions yet; run build-dataset --step questions")
    return [Question.model_validate_json(x) for x in path.read_text(encoding="utf-8").splitlines()]


def _previous(folder: Path) -> tuple[dict[str, str], int | None]:
    manifest, assignments = folder / SPLIT_MANIFEST, folder / ASSIGNMENTS_FILE
    if not (manifest.is_file() and assignments.is_file()):
        return {}, None
    version = int(json.loads(manifest.read_text(encoding="utf-8"))["split"]["version"])
    rows = [json.loads(x) for x in assignments.read_text(encoding="utf-8").splitlines()]
    return {r["item_id"]: r["split"] for r in rows}, version


# ------------------------------------------------------------------------- steps


def _inputs(cfg: DatasetConfig, root: Path) -> dict[str, Any]:
    runs = {}
    for run in source_runs(cfg):
        manifest = run / RUN_MANIFEST
        data = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
        runs[rel(run, root)] = data.get("ground_truth_sha256", _sha(run / GROUND_TRUTH_FILE))
    printsets = {}
    for p in cfg.sources.printsets:
        manifest = p / PRINTSET_MANIFEST
        data = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
        printsets[rel(p, root)] = data.get("printset_id")
    curated, audit = cfg.sources.curated_photos, cfg.sources.audit
    return {
        "runs": runs,
        "printsets": printsets,
        "photo_ground_truth_sha256": None if curated is None else _sha(curated / PHOTO_GT_FILE),
        "audit_fields_sha256": None if audit is None else _sha(audit / AUDIT_FIELDS_FILE),
    }


def run_splits(
    cfg: DatasetConfig, photos_cfg: PhotosConfig, out: Path, root: Path
) -> dict[str, Any]:
    final = out / SPLITS_DIR
    previous, previous_version = _previous(final)
    try:
        notices = load_notices(source_runs(cfg))
    except SourceError as exc:
        raise BuildError(str(exc)) from exc
    if not notices:
        raise BuildError("the dataset sources contain no notices")
    partial = _stage(final, SPLIT_MANIFEST)
    try:
        photos = photo_items(
            cfg,
            photos_cfg,
            notices,
            partial / PHOTOS_SUBDIR,
            root,
            final_photos_dir=final / PHOTOS_SUBDIR,
        )
    except SourceError as exc:
        raise BuildError(str(exc)) from exc
    items = clean_items(notices, cfg.split, root) + photos.items
    items.sort(key=lambda i: i.item_id)
    stability = check_stability(
        previous,
        {i.item_id: i.split for i in items},
        previous_version=previous_version,
        version=cfg.split.version,
    )
    leakage = leakage_check(items, cfg.split, photos_cfg.calibration.photo_ids)
    require_no_leaks(leakage)
    _write_jsonl(
        partial / NOTICES_FILE,
        (
            json.dumps(
                {
                    "notice_id": nid,
                    "run_dir": rel(src.run_dir, root),
                    "dpi": src.dpi,
                    "notice": src.notice.model_dump(mode="json"),
                },
                sort_keys=True,
                ensure_ascii=False,
            )
            for nid, src in sorted(notices.items())
        ),
    )
    _write_jsonl(partial / ITEMS_FILE, (i.model_dump_json() for i in items))
    _write_jsonl(
        partial / ASSIGNMENTS_FILE,
        (
            json.dumps(
                {
                    "item_id": i.item_id,
                    "notice_id": i.notice_id,
                    "page": i.page,
                    "layout": i.layout,
                    "source": i.source,
                    "condition": i.condition,
                    "split": i.split,
                    "rule": i.rule,
                    "hash_u": i.hash_u,
                },
                sort_keys=True,
            )
            for i in items
        ),
    )
    manifest = {
        "split": cfg.split.model_dump(mode="json"),
        "calibration_photo_ids": list(photos_cfg.calibration.photo_ids),
        "inputs": _inputs(cfg, root),
        "notices": len(notices),
        **_item_counts(items),
        "photo_tiers": dict(sorted(Counter(photos.tiers.values()).items())),
        "excluded_photos": photos.excluded,
        "leakage": leakage,
    }
    (partial / SPLIT_MANIFEST).write_text(_dump(manifest), encoding="utf-8")
    _swap(partial, final)
    # The comparison with the previous build depends on history, not on the inputs, so it is
    # returned and printed but not written: the same inputs always give the same bytes.
    return {**manifest, "stability": stability}


def run_augment(cfg: DatasetConfig, out: Path, root: Path) -> dict[str, Any]:
    items, sources = read_splits(out, root)
    final = out / AUGMENTED_DIR
    partial = _stage(final, AUGMENT_MANIFEST)
    (partial / IMAGES_SUBDIR).mkdir()
    train = [i for i in items if i.source == "clean" and i.split == "train"]
    augmented = [
        augment_item(
            item,
            sources[item.notice_id],
            v,
            cfg.augment,
            partial / IMAGES_SUBDIR,
            root,
            final_images_dir=final / IMAGES_SUBDIR,
        )
        for item in train
        for v in range(cfg.augment.variants_per_page)
    ]
    _write_jsonl(partial / ITEMS_FILE, (i.model_dump_json() for i in augmented))
    in_frame = Counter(f.in_frame for i in augmented for f in i.fields)
    manifest = {
        "augment": cfg.augment.model_dump(mode="json"),
        "source_pages": len(train),
        "items": len(augmented),
        "items_by_recipe": dict(sorted(Counter(i.condition for i in augmented).items())),
        "field_lines_in_frame": dict(sorted(in_frame.items())),
        "splits": sorted({i.split for i in augmented}),
    }
    (partial / AUGMENT_MANIFEST).write_text(_dump(manifest), encoding="utf-8")
    _swap(partial, final)
    return manifest


def _canonical(q: Question) -> str | None:
    try:
        return json.dumps(normalize(q.kind, q.answer), sort_keys=True, default=list)
    except InvalidAnswerError:  # pragma: no cover - ground truth always normalises
        return None


def rules_version(notice: Notice) -> int:
    rules = notice.household_rules
    return LEGACY_RULES_VERSION if rules is None else rules.version


def answer_overlap(
    questions: Sequence[Question], *, notices: Iterable[str] | None = None
) -> dict[str, dict[str, float | None]]:
    """Per type: share of answerable questions in each split whose answer also answers a
    train question. Not a leak (values repeat across notices by design); it makes
    memorisation measurable. ``notices`` limits the evaluated side, never the train side."""
    keep = None if notices is None else set(notices)
    train: dict[str, set[str | None]] = defaultdict(set)
    for q in questions:
        if q.answerable and q.split == "train":
            train[q.type].add(_canonical(q))
    out: dict[str, dict[str, float | None]] = {}
    for qtype in sorted({q.type for q in questions}):
        out[qtype] = {}
        for split in OVERLAP_SPLITS:
            values = [
                _canonical(q)
                for q in questions
                if q.type == qtype
                and q.split == split
                and q.answerable
                and (keep is None or q.notice_id in keep)
            ]
            hits = sum(v in train[qtype] for v in values)
            out[qtype][split] = round(hits / len(values), 4) if values else None
    return out


def overlap_flags(
    overlap: dict[str, dict[str, float | None]], threshold: float
) -> dict[str, dict[str, float]]:
    """Question types whose test or unseen-layout overlap with train exceeds ``threshold``."""
    flagged: dict[str, dict[str, float]] = {}
    for qtype, by_split in overlap.items():
        high = {s: v for s in FLAG_SPLITS if (v := by_split.get(s)) is not None and v > threshold}
        if high:
            flagged[qtype] = high
    return flagged


def run_questions(
    cfg: DatasetConfig, photos_cfg: PhotosConfig, out: Path, root: Path
) -> dict[str, Any]:
    items, sources = read_splits(out, root)
    items = sorted([*items, *read_augmented(out)], key=lambda i: i.item_id)
    leakage = leakage_check(items, cfg.split, photos_cfg.calibration.photo_ids)
    require_no_leaks(leakage)
    final = out / QUESTIONS_DIR
    partial = _stage(final, DATASET_MANIFEST)
    questions: list[Question] = []
    dropped: list[dict[str, str]] = []
    for item in items:
        generated = questions_for(item, sources[item.notice_id].notice, cfg.questions)
        questions += generated.questions
        dropped += generated.dropped
    _write_jsonl(partial / QUESTIONS_FILE, (q.model_dump_json() for q in questions))

    def reason(q: Question) -> str:
        return "answerable" if q.answerable else f"unanswerable:{q.unanswerable_reason}"

    overlap = answer_overlap(questions)
    used = {q.notice_id for q in questions}
    versions = {nid: rules_version(src.notice) for nid, src in sources.items()}
    current = [nid for nid, v in versions.items() if v == max(versions.values())]

    q_manifest = {
        "questions": cfg.questions.model_dump(mode="json")["version"],
        "count": len(questions),
        "by_type": _nested((q.type, reason(q)) for q in questions),
        "by_split_source": _nested((q.split, q.source, reason(q).split(":")[0]) for q in questions),
        "by_reason": dict(sorted(Counter(reason(q) for q in questions).items())),
        "by_image_variant": dict(sorted(Counter(q.image_variant for q in questions).items())),
        "dropped_partial_lists": len(dropped),
        "answer_overlap_with_train": overlap,
        "answer_overlap_flag_above": cfg.questions.overlap_flag_above,
        "answer_overlap_flagged": overlap_flags(overlap, cfg.questions.overlap_flag_above),
        # The same, counting only test notices generated with the current household rules
        # (the printset's version 1 notices keep the single old table).
        "answer_overlap_with_train_current_rules": answer_overlap(
            questions, notices=(n for n in current if n in used)
        ),
    }
    d_manifest = {
        "split_version": cfg.split.version,
        "augment_version": cfg.augment.version,
        "questions_version": cfg.questions.version,
        "items": len(items),
        **_item_counts(items),
        "model_splits": list(MODEL_SPLITS),
        "leakage": leakage,
        "questions": len(questions),
        "notices_by_household_rules_version": dict(
            sorted(Counter(versions[nid] for nid in used).items())
        ),
    }
    (partial / QUESTIONS_MANIFEST).write_text(_dump(q_manifest), encoding="utf-8")
    (partial / DATASET_MANIFEST).write_text(_dump(d_manifest), encoding="utf-8")
    _swap(partial, final)
    return {"questions": q_manifest, "dataset": d_manifest}


def build_dataset(
    cfg: DatasetConfig,
    photos_cfg: PhotosConfig,
    *,
    root: Path,
    out: Path | None = None,
    steps: Sequence[str] = STEPS,
) -> BuildResult:
    unknown = sorted(set(steps) - set(STEPS))
    if unknown:
        raise BuildError(f"unknown steps {unknown}; choose from {list(STEPS)}")
    target = out or cfg.out_dir
    target.mkdir(parents=True, exist_ok=True)
    result = BuildResult(target)
    try:
        if "splits" in steps:
            result.manifests["splits"] = run_splits(cfg, photos_cfg, target, root)
        if "augment" in steps:
            result.manifests["augment"] = run_augment(cfg, target, root)
        if "questions" in steps:
            result.manifests.update(run_questions(cfg, photos_cfg, target, root))
    except SplitError as exc:
        raise BuildError(str(exc)) from exc
    return result
