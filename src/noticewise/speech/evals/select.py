"""Val selection for the cascade, by the rule fixed in the plan (decision 10).

Each stage tries one knob's values with the earlier winners fixed. Candidates are compared
on these criteria in order; on each, the candidates whose 95 % speaker-bootstrap interval
overlaps the best point estimate's interval are tied and go on, the rest drop out. A tie
that survives every criterion goes to the earliest value (the base setting first).

1. lowest wrong entities passed on;
2. highest entity accuracy;
3. lowest WER;
4. lowest median time to first audio, from the short cool-start latency runs (skipped
   when no latency record exists for every candidate still tied).

Selection pools the configured sources (``selection.sources``); FLEURS is test only.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final, Literal

from noticewise.speech.config import Selection
from noticewise.speech.evals.metrics import value
from noticewise.speech.evals.run import Row

CRITERIA: Final[tuple[tuple[str, Literal["min", "max"]], ...]] = (
    ("wrong_entities_passed", "min"),
    ("entity_accuracy", "max"),
    ("wer", "min"),
    ("first_audio_median_s", "min"),
)


def pooled(rows: Sequence[Row], sel: Selection) -> list[Row]:
    return [r for r in rows if r.source in sel.sources]


def _overlaps(a: tuple[float | None, float | None], b: tuple[float | None, float | None]) -> bool:
    if None in a or None in b:
        return True
    return not (a[1] < b[0] or b[1] < a[0])  # type: ignore[operator]


def choose(
    candidates: Mapping[str, Sequence[Row]],
    sel: Selection,
    latency: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    if not candidates:
        raise ValueError("no candidates to choose from")
    latency = latency or {}
    table: dict[str, dict[str, dict[str, Any]]] = {}
    for name, rows in candidates.items():
        rows = pooled(rows, sel)
        table[name] = {c: value(rows, c, sel) for c, _ in CRITERIA if c != "first_audio_median_s"}
        lat = latency.get(name)
        table[name]["first_audio_median_s"] = {"value": lat, "lo": lat, "hi": lat}
    alive = list(candidates)
    steps = []
    for crit, direction in CRITERIA:
        if len(alive) == 1:
            break
        known = [c for c in alive if table[c][crit]["value"] is not None]
        if len(known) < len(alive):
            steps.append({"criterion": crit, "kept": alive, "note": "not measured for all"})
            continue
        pick = min if direction == "min" else max
        best = pick(known, key=lambda c: table[c][crit]["value"])
        best_ci = (table[best][crit]["lo"], table[best][crit]["hi"])
        kept = [
            c
            for c in alive
            if c == best or _overlaps((table[c][crit]["lo"], table[c][crit]["hi"]), best_ci)
        ]
        steps.append({"criterion": crit, "best": best, "kept": kept})
        alive = kept
    return {"winner": alive[0], "order": list(candidates), "table": table, "steps": steps}
