"""``noticewise data shoot-list``: which printed pages to photograph for the test splits.

The split stays hash-based: a notice's split never depends on whether it was photographed.
What *you* choose is which printed pages to photograph. This lists the printset pages
(page numbers in ``printset.pdf``) whose notices are in the test splits, in priority order,
with a suggested spread of capture conditions, so each test split ends up with
``photos_per_condition`` real photos per condition, partial crops and folds included.

Priority within a split: layouts in turn (so every layout is covered early), sheets with
fewer accepted photos first. Accepted photos already taken are subtracted from the targets.
Folding and crumpling damage a sheet, so those conditions use a *second printed copy* of the
listed pages and the first copy stays flat for the other conditions.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from noticewise.data.dataset.config import DatasetConfig
from noticewise.data.dataset.items import layout_of, load_photo_records
from noticewise.data.dataset.splits import assign_notice
from noticewise.data.photos.config import Condition, PhotosConfig
from noticewise.data.photos.printset import PRINT_GT_FILE
from noticewise.data.photos.schema import PrintNotice

PARTIAL_CROP: Final = "partial_crop"


class ShootListError(Exception):
    """The printset cannot be read."""


@dataclass
class SheetPlan:
    sheet: int
    notice_id: str
    page: int
    page_count: int
    layout: str
    split: str
    existing: int
    conditions: list[str] = field(default_factory=list)
    second_copy: list[str] = field(default_factory=list)


@dataclass
class ShootList:
    printset_id: str
    plans: dict[str, list[SheetPlan]]  # split -> sheets in priority order
    existing: dict[str, Counter[str]]  # split -> condition -> accepted photos already taken
    planned: dict[str, Counter[str]]  # split -> condition -> photos suggested


def _load(printset: Path) -> list[PrintNotice]:
    gt = printset / PRINT_GT_FILE
    if not gt.is_file():
        raise ShootListError(f"{printset}: no {PRINT_GT_FILE}; is this a printset folder?")
    return [PrintNotice.model_validate_json(x) for x in gt.read_text(encoding="utf-8").splitlines()]


def _priority(sheets: list[SheetPlan]) -> list[SheetPlan]:
    """Layouts in turn; within a layout, fewer existing photos first, then sheet order."""
    by_layout: dict[str, list[SheetPlan]] = defaultdict(list)
    for s in sorted(sheets, key=lambda s: (s.existing, s.sheet)):
        by_layout[s.layout].append(s)
    queues = [by_layout[k] for k in sorted(by_layout)]
    out: list[SheetPlan] = []
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out


def _spread(
    sheets: list[SheetPlan], conditions: tuple[Condition, ...], need: Counter[str]
) -> Counter[str]:
    planned: Counter[str] = Counter()
    if not sheets:
        return planned
    flat = [c for c in conditions if not c.destructive]
    pointer = 0
    for cond in flat:
        for _ in range(need[cond.name]):
            sheets[pointer % len(sheets)].conditions.append(cond.name)
            pointer += 1
            planned[cond.name] += 1
    pointer = 0
    for cond in (c for c in conditions if c.destructive):
        remaining = need[cond.name]
        for _ in range(math.ceil(remaining / cond.photos_per_sheet)):
            photos = min(cond.photos_per_sheet, remaining)
            label = f"{cond.name} x{photos}" if photos > 1 else cond.name
            sheets[pointer % len(sheets)].second_copy.append(label)
            remaining -= photos
            pointer += 1
        planned[cond.name] += need[cond.name]
    return planned


def shoot_list(
    cfg: DatasetConfig, photos_cfg: PhotosConfig, printset: Path, curated: Path | None
) -> ShootList:
    records = _load(printset)
    if not records:
        raise ShootListError(f"{printset}: the printset is empty")
    printset_id = records[0].printset_id
    sheet_of: dict[tuple[str, int], int] = {}
    plans: list[SheetPlan] = []
    for r in records:
        split = assign_notice(r.notice.notice_id, layout_of(r.notice), cfg.split).split
        for s in r.sheets:
            sheet_of[(r.notice.notice_id, s.page)] = s.sheet
            if split in cfg.shoot_list.splits:
                plans.append(
                    SheetPlan(
                        s.sheet,
                        r.notice.notice_id,
                        s.page,
                        r.notice.page_count,
                        layout_of(r.notice),
                        split,
                        0,
                    )
                )
    existing: dict[str, Counter[str]] = defaultdict(Counter)
    per_sheet: Counter[int] = Counter()
    calibration = set(photos_cfg.calibration.photo_ids)
    if curated is not None and curated.is_dir():
        for rec in load_photo_records(curated):
            if (
                rec.status != "accepted"
                or rec.photo_id in calibration
                or rec.printset_id != printset_id
                or rec.notice_id is None
                or rec.page is None
            ):
                continue
            sheet = sheet_of.get((rec.notice_id, rec.page))
            plan = next((p for p in plans if p.sheet == sheet), None)
            if plan is not None:
                per_sheet[plan.sheet] += 1
                existing[plan.split][rec.condition] += 1
    for p in plans:
        p.existing = per_sheet[p.sheet]
    target = cfg.shoot_list.photos_per_condition
    ordered: dict[str, list[SheetPlan]] = {}
    planned: dict[str, Counter[str]] = {}
    for split in cfg.shoot_list.splits:
        sheets = _priority([p for p in plans if p.split == split])
        need = Counter(
            {
                c.name: max(0, target - existing[split][c.name])
                for c in photos_cfg.capture.conditions
            }
        )
        planned[split] = _spread(sheets, photos_cfg.capture.conditions, need)
        ordered[split] = sheets
    return ShootList(printset_id, ordered, dict(existing), planned)


def shoot_list_markdown(sl: ShootList, photos_cfg: PhotosConfig, target: int) -> str:
    conditions = photos_cfg.capture.conditions
    lines = [
        f"# Shoot list: printset {sl.printset_id}",
        "",
        "Pages are page numbers in `printset.pdf` (the sheet number in each sheet's footer).",
        f"Target: {target} accepted real photos per condition in each split below. Accepted",
        "photos already taken are counted (calibration photos are not). The split of every",
        "notice comes from its hash and never changes; only the choice of pages is yours.",
        "",
        f"- `{PARTIAL_CROP}`: leave 10-30 % of the page outside the frame, but keep at least 3",
        "  markers and 1 QR code in view. These make the real cut-off test cases.",
        "- Folding and crumpling: use a **second printed copy** of the listed page, so the first",
        "  copy stays flat for the other conditions.",
        "",
    ]
    for split, sheets in sl.plans.items():
        existing, planned = sl.existing.get(split, Counter()), sl.planned[split]
        lines += [
            f"## {split}: {len(sheets)} pages",
            "",
            "| Condition | already accepted | to take |",
            "|---|---:|---:|",
        ]
        lines += [f"| {c.name} | {existing[c.name]} | {planned[c.name]} |" for c in conditions]
        lines += [
            f"| **all** | {sum(existing.values())} | {sum(planned.values())} |",
            "",
            "| # | Page | Notice | Notice page | Layout | Photos so far "
            "| Conditions (flat copy) | Second copy |",
            "|---:|---:|---|---|---|---:|---|---|",
        ]
        for k, s in enumerate(sheets, start=1):
            counts = Counter(s.conditions)
            flat = ", ".join(f"{c} x{n}" if n > 1 else c for c, n in counts.items()) or "-"
            second = ", ".join(s.second_copy) or "-"
            lines.append(
                f"| {k} | {s.sheet} | {s.notice_id} | {s.page + 1} of {s.page_count} | "
                f"{s.layout} | {s.existing} | {flat} | {second} |"
            )
        lines.append("")
    return "\n".join(lines)
