"""``noticewise eval report``: the generated parts of docs/results/step3_document_vision.md.

Generated tables sit between ``<!-- BEGIN GENERATED: name -->`` and ``<!-- END GENERATED:
name -->`` markers and are rewritten on every run; everything outside them is prose and is
never touched. A report that does not exist yet is created with every block.

Rules the tables follow: every row names its source, simulated photos are labelled
"simulated photo (synthetic)" and never pooled with real photos (change C5), real photos
are split by label-quality tier (full labels, values only) and never pooled either,
real-photo rows say how few images they rest on, and latency comes only from the
dedicated runs (change C4).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final

from noticewise.data.dataset.schema import Item, Question
from noticewise.evals.campaign import SELECTION_FILE
from noticewise.evals.config import EvalConfig
from noticewise.evals.errors import Failure, analyse
from noticewise.evals.freeze import LEDGER_FILE, read_ledger
from noticewise.evals.latency import LATENCY_FILE
from noticewise.evals.metrics import ItemRow, Row
from noticewise.evals.run import (
    REPORT_SOURCE_LABELS,
    VALUE_ONLY_SOURCE,
    load_eval_set,
    read_extractions,
    read_item_rows,
    read_rows,
)
from noticewise.vision.schema import Extraction

REPORT_FILE: Final = "step3_document_vision.md"
ASSETS_DIR: Final = "step3_assets"
SPLITS: Final = (
    ("test", "Test (in-distribution layouts)"),
    ("test_unseen_layout", "Test (unseen layout E)"),
)
PIPELINES: Final = ("ocr_llm", "vlm")
PIPELINE_NAMES: Final = {"ocr_llm": "A: OCR + text model", "vlm": "B: vision-language model"}
REAL_SOURCES: Final = ("real_photo", VALUE_ONLY_SOURCE)
SOURCE_ORDER: Final = ("clean", *REAL_SOURCES, "simulated")
SIMULATED_NOTE: Final = (
    "Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set "
    "(decision 4). They are never pooled with real photos. Real photos are split by label "
    "tier: *full labels* (accepted photos, values and boxes scored) and *values only* "
    "(photos whose mapped boxes are off; answers scored, boxes not)."
)
PROVISIONAL_BELOW: Final = 20
BLOCK_RE: Final = re.compile(
    r"<!-- BEGIN GENERATED: (?P<name>[a-z_]+) -->\n.*?<!-- END GENERATED: (?P=name) -->",
    re.DOTALL,
)
CHART_W: Final = 560
CHART_H: Final = 300
PAD: Final = 44
COLORS: Final = ("#2f6fdb", "#d9822b", "#2e9e5b", "#c23b5b", "#7a5cc7", "#8a8a8a")


# ------------------------------------------------------------------------- formatting


def pct(value: float | None) -> str:
    return "-" if value is None else f"{100 * value:.1f} %"


def pct_ci(block: dict[str, Any] | None) -> str:
    if not block or block.get("value") is None:
        return "-"
    lo, hi = block.get("lo"), block.get("hi")
    if lo is None or hi is None:
        return pct(block["value"])
    return f"{pct(block['value'])} [{100 * lo:.1f}, {100 * hi:.1f}]"


def num(value: float | int | None, digits: int = 1) -> str:
    if value is None:
        return "-"
    if isinstance(value, int):
        return f"{value:,}"
    return f"{value:,.{digits}f}"


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def source_label(source: str, items: int | None = None) -> str:
    label = REPORT_SOURCE_LABELS.get(source, source)
    if source in REAL_SOURCES and items is not None and items < PROVISIONAL_BELOW:
        return f"{label} (provisional: {items} images)"
    return label


# ------------------------------------------------------------------------- charts


def line_chart(
    series: dict[str, list[tuple[float, float]]],
    *,
    x_label: str,
    y_label: str,
    x_range: tuple[float, float],
    y_range: tuple[float, float] = (0.0, 1.0),
    diagonal: bool = False,
) -> str:
    """A small dependency-free SVG line chart that reads in light and dark themes."""
    (x0, x1), (y0, y1) = x_range, y_range
    pw, ph = CHART_W - 2 * PAD, CHART_H - 2 * PAD

    def px(x: float, y: float) -> tuple[float, float]:
        fx = (x - x0) / (x1 - x0) if x1 != x0 else 0
        fy = (y - y0) / (y1 - y0) if y1 != y0 else 0
        return round(PAD + fx * pw, 1), round(PAD + (1 - fy) * ph, 1)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CHART_W}" height="{CHART_H}" '
        f'viewBox="0 0 {CHART_W} {CHART_H}" font-family="sans-serif" font-size="11">',
        f'<rect x="{PAD}" y="{PAD}" width="{pw}" height="{ph}" fill="none" stroke="#888"/>',
    ]
    for i in range(5):
        fx, fy = x0 + (x1 - x0) * i / 4, y0 + (y1 - y0) * i / 4
        ax, ay = px(fx, y0)
        bx, by = px(x0, fy)
        parts.append(f'<text x="{ax}" y="{ay + 14}" fill="#888" text-anchor="middle">{fx:g}</text>')
        parts.append(f'<text x="{bx - 6}" y="{by + 4}" fill="#888" text-anchor="end">{fy:g}</text>')
    parts.append(
        f'<text x="{PAD + pw / 2}" y="{CHART_H - 6}" fill="#888" text-anchor="middle">'
        f"{x_label}</text>"
    )
    parts.append(
        f'<text x="12" y="{PAD + ph / 2}" fill="#888" text-anchor="middle" '
        f'transform="rotate(-90 12 {PAD + ph / 2})">{y_label}</text>'
    )
    if diagonal:
        (ax, ay), (bx, by) = px(x0, y0), px(x1, y1)
        parts.append(
            f'<line x1="{ax}" y1="{ay}" x2="{bx}" y2="{by}" stroke="#888" stroke-dasharray="4 4"/>'
        )
    for i, (name, points) in enumerate(series.items()):
        color = COLORS[i % len(COLORS)]
        pts = " ".join(f"{a},{b}" for a, b in (px(x, y) for x, y in points))
        if pts:
            parts.append(
                f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"/>'
            )
            for a, b in (px(x, y) for x, y in points):
                parts.append(f'<circle cx="{a}" cy="{b}" r="2.5" fill="{color}"/>')
        parts.append(f'<text x="{PAD + 8}" y="{PAD + 14 + 14 * i}" fill="{color}">{name}</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# ------------------------------------------------------------------------- inputs


def _json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def runs_in(cfg: EvalConfig, split: str) -> dict[str, dict[str, Any]]:
    out = {}
    folder = cfg.paths.runs / split
    for path in sorted(folder.glob("*/*/metrics.json")) if folder.is_dir() else []:
        data = _json(path)
        if data is not None:
            out[data["run"]] = data
    return out


def _main(runs: dict[str, dict[str, Any]], pipeline: str) -> dict[str, Any] | None:
    return next(
        (r for r in runs.values() if r["role"] == "main" and r["settings"]["pipeline"] == pipeline),
        None,
    )


# ------------------------------------------------------------------------- blocks


def block_selection(cfg: EvalConfig) -> str:
    out = []
    for pipeline in PIPELINES:
        sel = _json(cfg.paths.runs / "val" / pipeline / SELECTION_FILE)
        out.append(f"#### {PIPELINE_NAMES[pipeline]}\n")
        if sel is None:
            out.append("Not run yet.\n")
            continue
        for stage in sel["stages"]:
            rows = []
            for name in stage["order"]:
                t = stage["table"][name]
                rows.append(
                    [
                        ("**" + name + "**") if name == stage["winner"] else name,
                        pct_ci(t["wrong_deadlines_stated"]),
                        pct_ci(t["dangerous_rate"]),
                        pct_ci(t["accuracy"]),
                        num(t["mean_input_tokens"]["value"], 0),
                    ]
                )
            out.append(f"Stage `{stage['knob']}` (winner in bold):\n")
            out.append(
                table(
                    [
                        "candidate",
                        "wrong deadlines stated",
                        "dangerous",
                        "accuracy",
                        "input tokens",
                    ],
                    rows,
                )
                + "\n"
            )
        out.append(f"Abstention policy: tau = {sel['tau']} ({sel['tau_note']}).\n")
    out.append(
        "Val pools clean pages and simulated photos (synthetic); intervals are 95 % bootstrap "
        "over notices. Overlapping intervals count as a tie (change C2).\n"
    )
    return "\n".join(out)


def _headline_rows(run: dict[str, Any], pipeline: str) -> list[list[str]]:
    rows = []
    for source in SOURCE_ORDER:
        block = run["by_source"].get(source)
        if block is None:
            continue
        no, pol = block["no_policy"], block["policy"]
        rows.append(
            [
                PIPELINE_NAMES[pipeline],
                source_label(source, block["items"]["items"]),
                pct_ci(block["intervals"]["wrong_deadlines_stated"]),
                pct_ci(block["policy_intervals"]["wrong_deadlines_stated"]),
                pct_ci(block["intervals"]["deadline_accuracy"]),
                pct_ci(block["intervals"]["accuracy"]),
                pct(no["dangerous_rate"]),
                pct(pol["abstention_rate"]),
                pct(no["confidently_wrong"]),
                f"{no['questions']} / {no['notices']}",
            ]
        )
    return rows


HEADLINE_HEADER: Final = (
    "pipeline",
    "source",
    "wrong deadlines stated",
    "… with abstention policy",
    "deadline accuracy",
    "accuracy",
    "dangerous",
    "abstained (policy)",
    "confidently wrong (≥ 0.8)",
    "questions / notices",
)


def block_headline(cfg: EvalConfig) -> str:
    out = []
    for split, title in SPLITS:
        runs = runs_in(cfg, split)
        rows = []
        for pipeline in PIPELINES:
            main = _main(runs, pipeline)
            if main is not None:
                rows += _headline_rows(main, pipeline)
        out.append(f"#### {title}\n")
        out.append(table(HEADLINE_HEADER, rows) + "\n" if rows else "Not run yet.\n")
    out.append(
        "Wrong deadlines stated: deadline questions answered with a wrong, unsupported or "
        "invalid answer, over all deadline questions (change C1). 95 % bootstrap intervals "
        f"over notices in brackets. {SIMULATED_NOTE}\n"
    )
    return "\n".join(out)


def _by(run: dict[str, Any], key: str, metric_names: Sequence[str]) -> list[list[str]]:
    rows = []
    for source in SOURCE_ORDER:
        block = run["by_source"].get(source)
        if block is None:
            continue
        for name, s in block[key].items():
            rows.append(
                [source_label(source, block["items"]["items"]), name]
                + [pct(s.get(m)) for m in metric_names]
                + [str(s["questions"])]
            )
    return rows


def block_breakdowns(cfg: EvalConfig) -> str:
    out = []
    metrics = ("accuracy", "wrong_deadlines_stated", "missed_rate", "unsupported_rate")
    for split, title in SPLITS:
        runs = runs_in(cfg, split)
        for pipeline in PIPELINES:
            main = _main(runs, pipeline)
            if main is None:
                continue
            out.append(f"#### {title}, {PIPELINE_NAMES[pipeline]}: by question type\n")
            out.append(
                table(
                    [
                        "source",
                        "type",
                        "accuracy",
                        "wrong deadlines stated",
                        "missed",
                        "unsupported",
                        "questions",
                    ],
                    _by(main, "by_type", metrics),
                )
                + "\n"
            )
            out.append(f"#### {title}, {PIPELINE_NAMES[pipeline]}: by condition\n")
            out.append(
                table(
                    [
                        "source",
                        "condition",
                        "accuracy",
                        "wrong deadlines stated",
                        "missed",
                        "unsupported",
                        "questions",
                    ],
                    _by(main, "by_condition", metrics),
                )
                + "\n"
            )
    out.append(SIMULATED_NOTE + "\n")
    return "\n".join(out)


def _condition_cells(s: dict[str, Any] | None) -> list[str]:
    if s is None:
        return ["-", "-", "-"]
    return [
        pct(s["accuracy"]),
        f"{s['wrong_deadlines_stated_count']} / {s['deadline_questions']}",
        pct(s["missed_rate"]),
    ]


def block_conditions(cfg: EvalConfig) -> str:
    """Real photos by capture condition, per split and label tier, both pipelines side by
    side, with the counts each row rests on."""
    out = []
    for split, title in SPLITS:
        runs = runs_in(cfg, split)
        mains = {p: _main(runs, p) for p in PIPELINES}
        rows = []
        for source in REAL_SOURCES:
            per_pipeline = {
                p: (m["by_source"].get(source) or {}).get("by_condition", {}) if m else {}
                for p, m in mains.items()
            }
            for condition in sorted({c for by in per_pipeline.values() for c in by}):
                first = next(by[condition] for by in per_pipeline.values() if condition in by)
                rows.append(
                    [
                        REPORT_SOURCE_LABELS[source],
                        condition,
                        str(first["items"]),
                        str(first["notices"]),
                        str(first["answerable"]),
                        *(
                            c
                            for p in PIPELINES
                            for c in _condition_cells(per_pipeline[p].get(condition))
                        ),
                    ]
                )
        out.append(f"#### {title}\n")
        out.append(
            table(
                [
                    "label tier",
                    "condition",
                    "photos",
                    "notices",
                    "answerable questions",
                    "A accuracy",
                    "A wrong deadlines stated",
                    "A missed",
                    "B accuracy",
                    "B wrong deadlines stated",
                    "B missed",
                ],
                rows,
            )
            + "\n"
            if rows
            else "No real photos.\n"
        )
    out.append(
        "Main runs, no abstention policy. Wrong deadlines stated is wrong, unsupported or "
        "invalid deadline answers over deadline questions, as counts: most rows rest on one "
        "to three photos of one or two notices, so they are examples, not estimates. A field "
        "that is in frame but unreadable (glare, dim light) still counts as answerable, so "
        "abstaining on it scores as missed (follow-up 5). Simulated photos per recipe are "
        "in the breakdowns above.\n"
    )
    return "\n".join(out)


def block_cost(cfg: EvalConfig) -> str:
    rows = []
    for split, title in SPLITS:
        runs = runs_in(cfg, split)
        for pipeline in PIPELINES:
            main = _main(runs, pipeline)
            if main is None:
                continue
            for source in SOURCE_ORDER:
                block = main["by_source"].get(source)
                if block is None:
                    continue
                i = block["items"]
                rows.append(
                    [
                        title,
                        PIPELINE_NAMES[pipeline],
                        source_label(source, i["items"]),
                        num(i["mean_input_tokens"], 0),
                        num(i["image_tokens_median"], 0),
                        num(i["median_generation_tokens"], 0),
                        num(i["peak_memory_gb_max"], 2),
                        pct(i["schema_valid_rate"]),
                        pct(i["page_found_rate"]),
                        num(i["corner_error_px_median"], 1),
                        num(block["no_policy"]["iou_median"], 2),
                        pct(block["no_policy"]["box_hit_rate"]),
                    ]
                )
    if not rows:
        return "Not run yet.\n"
    return (
        table(
            [
                "split",
                "pipeline",
                "source",
                "input tokens",
                "image tokens",
                "output tokens",
                "peak MLX memory (GB)",
                "valid JSON",
                "page found (A)",
                "corner error px (A)",
                "median IoU",
                "IoU ≥ 0.5",
            ],
            rows,
        )
        + "\n\nMemory, tokens and boxes come from the main runs; latency only from the "
        "dedicated runs below (change C4). IoU counts correct answers with a box only; "
        "values-only photos have no IoU or corner error, since their mapped geometry is off.\n"
    )


def block_latency(cfg: EvalConfig) -> str:
    data = _json(cfg.paths.results / LATENCY_FILE)
    if not data:
        return "Not measured yet.\n"
    rows = []
    for pipeline, m in sorted(data.items()):
        before = m["conditions_before"]
        rows.append(
            [
                PIPELINE_NAMES.get(pipeline, pipeline),
                m["run"],
                str(m["pages"]),
                num(m["median_s"], 1),
                num(m["p90_s"], 1),
                num(m["median_prepare_s"], 2),
                num(m["median_generate_s"], 1),
                num(m["model_load_s"], 1),
                f"{m['cooldown_s']} s",
                f"{before['time']}; {before['power_source']}; low power {before['low_power_mode']}",
            ]
        )
    return (
        table(
            [
                "pipeline",
                "setting",
                "pages",
                "median s/page",
                "p90 s/page",
                "prepare s",
                "generate s",
                "model load s",
                "cool-down",
                "conditions at start",
            ],
            rows,
        )
        + "\n\nShort runs from a cool start on a fanless MacBook Air (change C4); the thermal "
        "readings before and after are in docs/results/step3_latency.json.\n"
    )


def block_ablations(cfg: EvalConfig) -> str:
    out = []
    for split, title in SPLITS:
        runs = runs_in(cfg, split)
        rows = []
        for pipeline in PIPELINES:
            main = _main(runs, pipeline)
            if main is None:
                continue
            for run in runs.values():
                if run["settings"]["pipeline"] != pipeline:
                    continue
                for source in SOURCE_ORDER:
                    block = run["by_source"].get(source)
                    if block is None:
                        continue
                    base = main["by_source"].get(source)
                    rows.append(
                        [
                            PIPELINE_NAMES[pipeline],
                            run["role"],
                            run["run"]
                            + (" (original photo)" if run["image_variant"] == "original" else ""),
                            source_label(source, block["items"]["items"]),
                            pct_ci(block["intervals"]["wrong_deadlines_stated"]),
                            pct_ci(block["intervals"]["accuracy"]),
                            pct(base["no_policy"]["accuracy"]) if base else "-",
                        ]
                    )
        out.append(f"#### {title}\n")
        out.append(
            table(
                [
                    "pipeline",
                    "role",
                    "run",
                    "source",
                    "wrong deadlines stated",
                    "accuracy",
                    "main run accuracy",
                ],
                sorted(rows, key=lambda r: (r[0], r[1] != "main", r[1], r[2], r[3])),
            )
            + "\n"
            if rows
            else "Not run yet.\n"
        )
    out.append(
        "Ablations were declared before the test run and chose nothing. " + SIMULATED_NOTE + "\n"
    )
    return "\n".join(out)


def _chart(results: Path, name: str, svg: str) -> str:
    folder = results / ASSETS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(svg, encoding="utf-8")
    return f"![{name}]({ASSETS_DIR}/{name})"


def block_curves(cfg: EvalConfig) -> str:
    out = []
    runs = runs_in(cfg, "test")
    for kind in ("risk", "reliability"):
        series: dict[str, list[tuple[float, float]]] = {}
        ece_rows = []
        for pipeline in PIPELINES:
            main = _main(runs, pipeline)
            if main is None:
                continue
            for source in SOURCE_ORDER:
                block = main["by_source"].get(source)
                if block is None or source in REAL_SOURCES:
                    continue
                label = f"{pipeline}, {REPORT_SOURCE_LABELS[source]}"
                if kind == "risk":
                    series[label] = [
                        (p["coverage"], p["risk"])
                        for p in block["risk_coverage"]
                        if p["coverage"] is not None and p["risk"] is not None
                    ]
                else:
                    cal = block["calibration"]
                    series[label] = [
                        (b["confidence"], b["accuracy"]) for b in cal["bins"] if b["n"]
                    ]
                    ece_rows.append([label, num(cal["ece"], 3), str(cal["stated"])])
        if not series:
            continue
        if kind == "risk":
            svg = line_chart(
                series,
                x_label="coverage of deadline questions",
                y_label="wrong among stated",
                x_range=(0, 1),
                y_range=(0, 0.5),
            )
            out.append("Deadline risk-coverage on test (abstaining below each confidence):\n")
            out.append(_chart(cfg.paths.results, "risk_coverage_test.svg", svg) + "\n")
        else:
            svg = line_chart(
                series, x_label="confidence", y_label="accuracy", x_range=(0, 1), diagonal=True
            )
            out.append("Calibration on test (10 bins, every stated answer):\n")
            out.append(_chart(cfg.paths.results, "reliability_test.svg", svg) + "\n")
            out.append(table(["pipeline, source", "ECE", "stated answers"], ece_rows) + "\n")
    out.append(
        "Real photos are left out of the curves: too few to draw one. " + SIMULATED_NOTE + "\n"
    )
    return "\n".join(out) if runs else "Not run yet.\n"


def block_resolution(cfg: EvalConfig) -> str:
    runs = runs_in(cfg, "test")
    points: dict[str, list[tuple[float, float]]] = {}
    rows = []
    for run in runs.values():
        s = run["settings"]
        if s["pipeline"] != "vlm" or run["role"] not in ("main", "ablation:resolution_sweep"):
            continue
        for source in SOURCE_ORDER:
            block = run["by_source"].get(source)
            if block is None:
                continue
            label = REPORT_SOURCE_LABELS.get(source, source)
            acc = block["no_policy"]["accuracy"]
            points.setdefault(label, []).append((s["image_tokens"], acc or 0.0))
            rows.append(
                [
                    str(s["image_tokens"]),
                    source_label(source, block["items"]["items"]),
                    pct_ci(block["intervals"]["accuracy"]),
                    pct_ci(block["intervals"]["wrong_deadlines_stated"]),
                    num(block["items"]["peak_memory_gb_max"], 2),
                ]
            )
    if not rows:
        return "Not run yet.\n"
    for label in points:
        points[label].sort()
    top = max(x for p in points.values() for x, _ in p)
    svg = line_chart(points, x_label="image tokens", y_label="accuracy", x_range=(0, top))
    return (
        table(
            ["image tokens", "source", "accuracy", "wrong deadlines stated", "peak GB"],
            sorted(rows, key=lambda r: (int(r[0]), r[1])),
        )
        + "\n\n"
        + _chart(cfg.paths.results, "resolution_test.svg", svg)
        + f"\n\n{SIMULATED_NOTE}\n"
    )


def block_errors(failures: dict[str, list[Failure]] | None) -> str:
    if not failures:
        return "Not run yet.\n"
    out = []
    for pipeline, items in failures.items():
        out.append(f"#### {PIPELINE_NAMES[pipeline]}\n")
        rows = []
        for n, f in enumerate(items, start=1):
            r = f.row
            crop = f"![crop]({ASSETS_DIR}/{f.crop})" if f.crop else ""
            rows.append(
                [
                    str(n),
                    r.split,
                    REPORT_SOURCE_LABELS.get(r.source, r.source),
                    r.type,
                    r.outcome + (" (dangerous)" if r.dangerous else ""),
                    num(r.confidence, 2),
                    f"`{json.dumps(r.prediction, ensure_ascii=False)[:60]}`",
                    ", ".join(f.causes),
                    "; ".join(f.notes),
                    crop,
                ]
            )
        out.append(
            table(
                [
                    "#",
                    "split",
                    "source",
                    "type",
                    "outcome",
                    "confidence",
                    "prediction",
                    "suggested causes",
                    "notes",
                    "crop (green truth, red prediction)",
                ],
                rows,
            )
            + "\n"
        )
    return "\n".join(out)


def block_ledger(cfg: EvalConfig) -> str:
    entries = read_ledger(cfg.paths.results / LEDGER_FILE)
    if not entries:
        return "No test runs yet.\n"
    rows = [
        [
            e["time"],
            e["event"],
            e.get("pipeline") or "-",
            e["split"],
            str(e.get("settings_sha256", ""))[:12],
            str(e.get("code_sha256", ""))[:12],
            e.get("rerun_reason") or e.get("note") or "",
        ]
        for e in entries
    ]
    return (
        table(
            ["time (UTC)", "event", "pipeline", "split", "settings", "code", "reason or note"],
            rows,
        )
        + "\n"
    )


def block_setup(cfg: EvalConfig) -> str:
    rows = [
        [key, f"`{m.repo}`", f"`{m.revision[:12]}`", m.kind, m.licence]
        for key, m in cfg.models.items()
    ]
    return table(["key", "repo", "revision", "kind", "licence"], rows) + "\n"


BLOCKS: Final[tuple[str, ...]] = (
    "setup",
    "selection",
    "headline",
    "conditions",
    "breakdowns",
    "cost",
    "latency",
    "resolution",
    "ablations",
    "curves",
    "errors",
    "ledger",
)


def render_blocks(cfg: EvalConfig, failures: dict[str, list[Failure]] | None) -> dict[str, str]:
    makers: dict[str, Callable[[], str]] = {
        "setup": lambda: block_setup(cfg),
        "selection": lambda: block_selection(cfg),
        "headline": lambda: block_headline(cfg),
        "conditions": lambda: block_conditions(cfg),
        "breakdowns": lambda: block_breakdowns(cfg),
        "cost": lambda: block_cost(cfg),
        "latency": lambda: block_latency(cfg),
        "resolution": lambda: block_resolution(cfg),
        "ablations": lambda: block_ablations(cfg),
        "curves": lambda: block_curves(cfg),
        "errors": lambda: block_errors(failures),
        "ledger": lambda: block_ledger(cfg),
    }
    return {name: makers[name]() for name in BLOCKS}


def build_failures(
    cfg: EvalConfig, root: Path, *, crops: bool = True
) -> dict[str, list[Failure]] | None:
    """The worst failures of each pipeline's main runs on test and unseen-layout."""
    out: dict[str, list[Failure]] = {}
    for pipeline in PIPELINES:
        rows: list[Row] = []
        oracle_rows: list[Row] = []
        extractions: dict[str, Extraction] = {}
        item_rows: dict[str, ItemRow] = {}
        questions: dict[str, Question] = {}
        items: dict[str, Item] = {}
        for split, _ in SPLITS:
            runs = runs_in(cfg, split)
            main = _main(runs, pipeline)
            if main is None:
                continue
            folder = cfg.paths.runs / split / pipeline / main["run"]
            rows += read_rows(folder)
            extractions |= read_extractions(folder)
            item_rows |= read_item_rows(folder)
            for run in runs.values():
                if (
                    run["role"] == "reference:oracle_text"
                    and run["settings"]["pipeline"] == pipeline
                ):
                    oracle_rows += read_rows(cfg.paths.runs / split / pipeline / run["run"])
            eval_set = load_eval_set(cfg, split, root)
            items |= {i.item_id: i for i in eval_set.items}
            questions |= {q.question_id: q for qs in eval_set.questions.values() for q in qs}
        if rows:
            if crops:  # the list can change between reports: drop the previous crops first
                for old in (cfg.paths.results / ASSETS_DIR).glob(f"{pipeline}_[0-9][0-9]_q_*.jpg"):
                    old.unlink()
            out[pipeline] = analyse(
                rows,
                questions,
                extractions,
                items,
                item_rows,
                pipeline,
                oracle_rows,
                root,
                cfg.paths.results / ASSETS_DIR if crops else None,
            )
    return out or None


def wrap(name: str, body: str) -> str:
    return f"<!-- BEGIN GENERATED: {name} -->\n{body.rstrip()}\n<!-- END GENERATED: {name} -->"


def skeleton() -> str:
    parts = ["# Step 3: document vision results\n"]
    for name in BLOCKS:
        parts.append(f"## {name.replace('_', ' ').capitalize()}\n\n{wrap(name, 'Not run yet.')}\n")
    return "\n".join(parts)


def update_report(path: Path, blocks: dict[str, str]) -> str:
    text = path.read_text(encoding="utf-8") if path.is_file() else skeleton()

    def replace(match: re.Match[str]) -> str:
        name = match["name"]
        return wrap(name, blocks[name]) if name in blocks else match[0]

    updated = BLOCK_RE.sub(replace, text)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(updated, encoding="utf-8")
    return updated
