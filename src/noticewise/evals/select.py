"""Val selection by a rule fixed in advance (decision 6, change C2), then tau (change C1).

Each stage tries the values of one knob with the earlier winners fixed. The candidates are
compared on four criteria in order:

1. lowest wrong deadlines stated;
2. lowest dangerous-error rate;
3. highest answerable accuracy;
4. lowest mean input tokens per page (the cost; latency from long runs is not trusted).

On each criterion, the candidates whose 95 % bootstrap interval overlaps the interval of
the best point estimate are tied and go on to the next criterion; the others drop out.
A tie that survives all four goes to the earliest candidate in the declared order.
Selection pools the configured sources (clean pages and simulated photos) and uses no
abstention policy; tau is chosen afterwards on the winner's val rows.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

from noticewise.evals.config import Selection
from noticewise.evals.metrics import (
    ItemRow,
    RatioParts,
    Row,
    bootstrap_interval,
    choose_tau,
    per_notice,
    ratio_metrics,
)

CRITERIA: Final[tuple[tuple[str, Literal["min", "max"]], ...]] = (
    ("wrong_deadlines_stated", "min"),
    ("dangerous_rate", "min"),
    ("accuracy", "max"),
    ("mean_input_tokens", "min"),
)


@dataclass(frozen=True)
class Candidate:
    name: str
    settings: dict[str, Any]
    rows: list[Row]
    items: list[ItemRow]


def _token_parts(items: Sequence[ItemRow]) -> dict[str, RatioParts]:
    grouped: dict[str, list[ItemRow]] = defaultdict(list)
    for i in items:
        grouped[i.notice_id].append(i)
    return {
        n: (float(sum(i.prompt_tokens for i in rs)), float(len(rs))) for n, rs in grouped.items()
    }


def criterion(
    candidate: Candidate, name: str, sel: Selection
) -> tuple[float | None, float | None, float | None]:
    """(point, lo, hi) of one criterion for one candidate."""
    if name == "mean_input_tokens":
        parts = _token_parts(candidate.items)
        point = (
            statistics.fmean(i.prompt_tokens for i in candidate.items) if candidate.items else None
        )
    else:
        metric = ratio_metrics(sel.confident_threshold)[name]
        parts = per_notice(candidate.rows, metric)
        num, den = metric(candidate.rows)
        point = num / den if den else None
    lo, hi = bootstrap_interval(
        parts, resamples=sel.bootstrap_resamples, seed=sel.bootstrap_seed, level=sel.interval
    )
    return (None if point is None else round(point, 4)), lo, hi


def _overlaps(a: tuple[float | None, float | None], b: tuple[float | None, float | None]) -> bool:
    if None in a or None in b:
        return True
    return not (a[1] < b[0] or b[1] < a[0])  # type: ignore[operator]


def choose(candidates: Sequence[Candidate], sel: Selection) -> dict[str, Any]:
    """The winner and the table of every criterion for every candidate."""
    if not candidates:
        raise ValueError("no candidates to choose from")
    table = {c.name: {n: criterion(c, n, sel) for n, _ in CRITERIA} for c in candidates}
    alive = [c.name for c in candidates]
    log = []
    for name, direction in CRITERIA:
        if len(alive) == 1:
            break
        known = [c for c in alive if table[c][name][0] is not None]
        if not known:
            log.append({"criterion": name, "kept": alive, "note": "no values"})
            continue
        pick = min if direction == "min" else max
        best = pick(known, key=lambda c: table[c][name][0])  # type: ignore[arg-type,return-value]
        best_ci = table[best][name][1:]
        kept = [c for c in alive if c == best or _overlaps(table[c][name][1:], best_ci)]
        log.append({"criterion": name, "best": best, "kept": kept})
        alive = kept
    winner = alive[0]
    return {
        "winner": winner,
        "order": [c.name for c in candidates],
        "criteria": [n for n, _ in CRITERIA],
        "table": {
            c: {n: {"value": v[0], "lo": v[1], "hi": v[2]} for n, v in t.items()}
            for c, t in table.items()
        },
        "steps": log,
    }


def tau_for(rows: Sequence[Row], sel: Selection) -> tuple[float, str]:
    return choose_tau(rows, sel.tau_grid, sel.target_selective_risk)
