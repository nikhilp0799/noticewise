"""The simulated-condition evaluation set (decision 4, change C5).

Every clean val, test and unseen-layout page gets one simulated photo, made by the same
2B simulator and recipes as train augmentation, with its boxes mapped exactly. Within each
split the pages are taken in item-id order and the recipes in name order, cycled, so every
recipe is used equally. Each photo's seed is a hash of the salt and the item id.

The set lives in ``data/eval/simulated``, outside the 2C dataset: the 2C rule "augmented
items only in train" protects training and stays untouched; these items are labelled
``simulated``, are never trained on and are never pooled with real photos in any result.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any, Final

from noticewise.data.dataset.augment import photographed_item
from noticewise.data.dataset.build import read_splits
from noticewise.data.dataset.config import DatasetConfig
from noticewise.data.dataset.questions import questions_for
from noticewise.data.dataset.schema import Item, Question
from noticewise.evals.config import EvalConfig
from noticewise.evals.run import SIMULATED_ITEMS, SIMULATED_MANIFEST, SIMULATED_QUESTIONS

IMAGES_DIR: Final = "images"


def seed_for(salt: str, item_id: str) -> int:
    return int(hashlib.sha256(f"{salt}:{item_id}".encode()).hexdigest()[:12], 16)


def plan(items: list[Item], recipes: list[str], cfg: EvalConfig) -> list[tuple[Item, str, int]]:
    """(clean item, recipe, seed) for every clean page of the configured splits."""
    out = []
    names = sorted(recipes)
    for split in cfg.simulated.splits:
        pages = sorted(
            (i for i in items if i.split == split and i.source == "clean"),
            key=lambda i: i.item_id,
        )
        for n, item in enumerate(pages):
            out.append((item, names[n % len(names)], seed_for(cfg.simulated.salt, item.item_id)))
    return out


def build_simulated(cfg: EvalConfig, dataset_cfg: DatasetConfig, root: Path) -> dict[str, Any]:
    items, sources = read_splits(cfg.paths.dataset, root)
    final = cfg.paths.simulated
    partial = final.with_name(final.name + ".partial")
    if partial.exists():
        shutil.rmtree(partial)
    (partial / IMAGES_DIR).mkdir(parents=True)
    made: list[Item] = []
    questions: list[Question] = []
    for clean, recipe, seed in plan(items, list(dataset_cfg.augment.recipes), cfg):
        source = sources[clean.notice_id]
        item = photographed_item(
            clean,
            source,
            recipe,
            seed,
            dataset_cfg.augment,
            partial / IMAGES_DIR,
            root,
            item_id=f"sim-{clean.notice_id}-p{clean.page}",
            item_source="simulated",
            final_images_dir=final / IMAGES_DIR,
        )
        made.append(item)
        questions += questions_for(item, source.notice, dataset_cfg.questions).questions
    (partial / SIMULATED_ITEMS).write_text(
        "".join(i.model_dump_json() + "\n" for i in made), encoding="utf-8"
    )
    (partial / SIMULATED_QUESTIONS).write_text(
        "".join(q.model_dump_json() + "\n" for q in questions), encoding="utf-8"
    )
    manifest = {
        "simulated": cfg.simulated.model_dump(mode="json"),
        "augment_version": dataset_cfg.augment.version,
        "items": len(made),
        "items_by_split_recipe": {
            f"{s}/{r}": n
            for (s, r), n in sorted(Counter((i.split, i.condition) for i in made).items())
        },
        "questions": len(questions),
        "answerable": sum(q.answerable for q in questions),
        "label": "simulated photo (synthetic); evaluation only, never pooled with real photos",
    }
    (partial / SIMULATED_MANIFEST).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    if final.exists():
        shutil.rmtree(final)
    partial.rename(final)
    return manifest
