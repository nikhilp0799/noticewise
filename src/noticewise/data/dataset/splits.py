"""Leakage-proof, stable split assignment.

A notice's split depends only on its id, the salt, the fractions and its layout:

1. a held-out layout goes to ``test_unseen_layout``;
2. otherwise ``u = sha256("<salt>:<notice_id>")`` read as a number in [0, 1) picks
   ``train`` / ``val`` / ``test`` by the configured fractions.

Every item follows its notice, except a real photo listed as a calibration photo, which
goes to ``calibration``. Adding notices, photos or printsets therefore never moves an
existing item; changing the rules is a new split version, and ``check_stability`` refuses
a rebuild that would move an item without one.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from noticewise.data.dataset.config import MODEL_SPLITS, SplitSettings
from noticewise.data.dataset.schema import Item, Rule, SplitName

HASH_HEX: Final = 16
EXAMPLES: Final = 10


class SplitError(Exception):
    """The split is unsafe: a leak, or a rebuild that would move existing items."""


def hash_u(salt: str, notice_id: str) -> float:
    """A stable number in [0, 1) for the notice."""
    digest = hashlib.sha256(f"{salt}:{notice_id}".encode()).hexdigest()
    return int(digest[:HASH_HEX], 16) / 16**HASH_HEX


@dataclass(frozen=True)
class Assignment:
    split: SplitName
    rule: Rule
    hash_u: float | None


def assign_notice(notice_id: str, layout: str, settings: SplitSettings) -> Assignment:
    if layout in settings.held_out_layouts:
        return Assignment("test_unseen_layout", "held_out_layout", None)
    u = hash_u(settings.salt, notice_id)
    f = settings.fractions
    split: SplitName = "train" if u < f.train else "val" if u < f.train + f.val else "test"
    return Assignment(split, "hash", u)


def assign_item(
    notice_id: str,
    layout: str,
    settings: SplitSettings,
    *,
    photo_id: str | None = None,
    calibration_ids: Iterable[str] = (),
) -> Assignment:
    if photo_id is not None and photo_id in set(calibration_ids):
        return Assignment("calibration", "calibration_photo", None)
    return assign_notice(notice_id, layout, settings)


def leakage_check(
    items: Iterable[Item], settings: SplitSettings, calibration_ids: Iterable[str]
) -> dict[str, Any]:
    """Counts of every kind of leak (all must be 0), with examples."""
    items = list(items)
    calibration = set(calibration_ids)
    splits_of: dict[str, set[str]] = defaultdict(set)
    for it in items:
        if it.split in MODEL_SPLITS:
            splits_of[it.notice_id].add(it.split)
    shared = sorted(n for n, s in splits_of.items() if len(s) > 1)
    held_out = sorted(
        it.item_id
        for it in items
        if it.layout in settings.held_out_layouts and it.split in ("train", "val")
    )
    augmented = sorted(
        it.item_id for it in items if it.source == "augmented" and it.split != "train"
    )
    calibration_leaks = sorted(
        it.item_id
        for it in items
        if (it.photo_id in calibration and it.split != "calibration")
        or (it.split == "calibration" and it.photo_id not in calibration)
    )
    checks = {
        "notices_in_more_than_one_split": shared,
        "held_out_layout_in_train_or_val": held_out,
        "augmented_outside_train": augmented,
        "calibration_mismatch": calibration_leaks,
    }
    shared_with_calibration = sorted(
        {it.notice_id for it in items if it.split == "calibration"} & set(splits_of)
    )
    return {
        "passed": not any(checks.values()),
        **{k: {"count": len(v), "examples": v[:EXAMPLES]} for k, v in checks.items()},
        # Not a leak (calibration photos tune ingest gates, no model sees them); reported.
        "calibration_notices_also_in_model_splits": shared_with_calibration,
    }


def require_no_leaks(report: Mapping[str, Any]) -> None:
    if report["passed"]:
        return
    problems = [
        f"{name}: {value['count']} ({', '.join(value['examples'])})"
        for name, value in report.items()
        if isinstance(value, dict) and value.get("count")
    ]
    raise SplitError("split leakage check failed: " + "; ".join(problems))


def check_stability(
    previous: Mapping[str, str],
    current: Mapping[str, str],
    *,
    previous_version: int | None,
    version: int,
) -> dict[str, Any]:
    """Compare item -> split maps of two builds. Moving an item needs a new split version."""
    if previous_version is not None and previous_version != version:
        return {"compared": 0, "moved": 0, "removed": [], "resplit_from_version": previous_version}
    moved = sorted(i for i in previous.keys() & current.keys() if previous[i] != current[i])
    if moved:
        examples = ", ".join(f"{i} ({previous[i]} -> {current[i]})" for i in moved[:EXAMPLES])
        raise SplitError(
            f"{len(moved)} existing item(s) would move to another split: {examples}. Adding "
            "data never moves items, so the split rules changed; bump split.version in "
            "configs/dataset.yaml to make this a deliberate new split."
        )
    removed = sorted(previous.keys() - current.keys())
    return {"compared": len(previous.keys() & current.keys()), "moved": 0, "removed": removed}
