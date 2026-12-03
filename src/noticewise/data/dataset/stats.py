"""``noticewise data stats``: counts per split, source, layout, condition and question type."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Final

from noticewise.data.dataset.build import (
    AUGMENT_MANIFEST,
    AUGMENTED_DIR,
    ITEMS_FILE,
    QUESTIONS_DIR,
    QUESTIONS_FILE,
    SPLITS_DIR,
    BuildError,
    read_questions,
)
from noticewise.data.dataset.schema import Item, Question

SPLIT_ORDER: Final = ("train", "val", "test", "test_unseen_layout", "calibration")
SOURCE_ORDER: Final = ("clean", "augmented", "real_photo")


def _items(path: Path) -> list[Item]:
    if not path.is_file():
        return []
    return [Item.model_validate_json(x) for x in path.read_text(encoding="utf-8").splitlines()]


def _table(rows: Iterable[tuple[str, str]], row_order: Sequence[str]) -> dict[str, dict[str, int]]:
    counts = Counter(rows)
    keys = sorted(
        {r for r, _ in counts}, key=lambda r: (row_order.index(r) if r in row_order else 99, r)
    )
    cols = sorted({c for _, c in counts})
    return {r: {c: counts[(r, c)] for c in cols} for r in keys}


def dataset_stats(out: Path) -> dict[str, Any]:
    items = _items(out / SPLITS_DIR / ITEMS_FILE)
    if not items:
        raise BuildError(f"{out}: no dataset; run noticewise data build-dataset first")
    if (out / AUGMENTED_DIR / AUGMENT_MANIFEST).is_file():
        items += _items(out / AUGMENTED_DIR / ITEMS_FILE)
    questions: list[Question] = (
        read_questions(out) if (out / QUESTIONS_DIR / QUESTIONS_FILE).is_file() else []
    )

    def answer(q: Question) -> str:
        return "answerable" if q.answerable else str(q.unanswerable_reason)

    notices = {(i.split, i.notice_id) for i in items if i.split != "calibration"}
    return {
        "notices_by_split": dict(Counter(s for s, _ in sorted(notices))),
        "items_by_split_source": _table(((i.split, i.source) for i in items), SPLIT_ORDER),
        "items_by_layout_split": _table(((i.layout, i.split) for i in items), ()),
        "real_photos_by_condition_split": _table(
            ((i.condition, i.split) for i in items if i.source == "real_photo"), ()
        ),
        "augmented_by_recipe": dict(
            sorted(Counter(i.condition for i in items if i.source == "augmented").items())
        ),
        "questions_by_type_answer": _table(((q.type, answer(q)) for q in questions), ()),
        "questions_by_split_source": _table(((q.split, q.source) for q in questions), SPLIT_ORDER),
        "questions": len(questions),
        "items": len(items),
    }


def stats_text(stats: dict[str, Any]) -> str:
    """Plain-text tables (Markdown) of ``dataset_stats``."""
    lines = [f"{stats['items']} items, {stats['questions']} questions", ""]
    lines += [
        "notices by split: " + ", ".join(f"{k} {v}" for k, v in stats["notices_by_split"].items()),
        "",
    ]
    titles = {
        "items_by_split_source": "Items: split x source",
        "items_by_layout_split": "Items: layout x split",
        "real_photos_by_condition_split": "Real photos: condition x split",
        "questions_by_type_answer": "Questions: type x answerability",
        "questions_by_split_source": "Questions: split x source",
    }
    for key, title in titles.items():
        table = stats[key]
        lines += [f"## {title}", ""]
        if not table:
            lines += ["(none)", ""]
            continue
        cols = sorted({c for row in table.values() for c in row})
        lines.append("| | " + " | ".join(cols) + " | total |")
        lines.append("|---|" + "---:|" * (len(cols) + 1))
        for name, row in table.items():
            values = [row.get(c, 0) for c in cols]
            lines.append(f"| {name} | " + " | ".join(map(str, values)) + f" | {sum(values)} |")
        lines.append("")
    if stats["augmented_by_recipe"]:
        recipes = ", ".join(f"{k} {v}" for k, v in stats["augmented_by_recipe"].items())
        lines += [f"augmented by recipe: {recipes}", ""]
    return "\n".join(lines)
