"""Val selection and frozen test runs, as ``noticewise eval run`` performs them.

- **val:** the selection stages of the pipeline's plan, each candidate run on every val
  source and chosen on the pooled selection sources (``select.py``); then tau on the
  winner; for pipeline A also the oracle-text reference on val clean pages (change C3).
  Written to ``<runs>/val/<pipeline>/selection.json``.
- **test, unseen:** refused unless the config is frozen and unchanged (``freeze.py``); the
  frozen setting on every source, then the ablations declared in the config, each once.
- **dry run** (``plan_test``): the same checks and the same planned runs, but only the cache
  is read, so a rerun can show beforehand which images would call a model. Nothing is
  written to the ledger or the runs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

from noticewise.evals.cache import JsonCache
from noticewise.evals.config import EvalConfig, FrozenPipeline, OcrLlmPlan, VlmPlan
from noticewise.evals.freeze import (
    LEDGER_FILE,
    finish_test_run,
    read_ledger,
    require_frozen,
    start_test_run,
)
from noticewise.evals.run import (
    ALL_SOURCES,
    EvalError,
    EvalSet,
    ModelPool,
    Progress,
    RunResult,
    RunSpec,
    execute,
    load_eval_set,
    make_extractor,
    missing_from_cache,
    planned_images,
    write_run,
)
from noticewise.evals.select import Candidate, choose, tau_for
from noticewise.evals.tracking import Tracker, flat_metrics, flat_params
from noticewise.vision.pipeline import OcrLlmSettings, PipelineName, Settings, VlmSettings

SELECTION_FILE: Final = "selection.json"
PHOTO_SOURCES: Final = ("real_photo", "simulated")
SWEEP_SPLITS: Final = ("test",)  # the resolution sweep runs on in-distribution test only


def _dump(obj: Any) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _settings(pipeline: PipelineName, data: dict[str, Any]) -> Settings:
    if pipeline == "ocr_llm":
        return OcrLlmSettings.model_validate(data)
    return VlmSettings.model_validate(data)


def _run(
    spec: RunSpec,
    eval_set: EvalSet,
    cfg: EvalConfig,
    root: Path,
    pool: ModelPool,
    tracker: Tracker,
    progress: Progress | None,
) -> RunResult:
    result = execute(spec, eval_set, cfg, root, pool, progress=progress)
    folder = write_run(cfg, result)
    header = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
    params = flat_params(
        {k: header[k] for k in ("run", "split", "role", "settings", "image_variant", "tau")}
    )
    params["model_revision"] = header["model"]["revision"]
    tracker.log_run(f"{spec.split}/{spec.name}", params, flat_metrics(result.metrics), folder)
    if progress is not None:
        progress(
            f"{spec.split}/{spec.name}: {result.model_calls} model calls, "
            f"{result.cache_hits} cached"
        )
    return result


def _selection_rows(result: RunResult, cfg: EvalConfig) -> Candidate:
    keep = set(cfg.selection.sources)
    return Candidate(
        result.spec.name,
        result.spec.settings.model_dump(mode="json"),
        [r for r in result.rows if r.source in keep],
        [i for i in result.items if i.source in keep],
    )


def run_val(
    cfg: EvalConfig,
    pipeline: PipelineName,
    root: Path,
    pool: ModelPool,
    tracker: Tracker,
    *,
    progress: Progress | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    eval_set = load_eval_set(cfg, "val", root)
    if limit is not None:
        eval_set.items = eval_set.items[:limit]
    plan: OcrLlmPlan | VlmPlan = cfg.plan(pipeline)
    current: Settings = plan.base
    stages = []
    results: dict[str, RunResult] = {}
    for stage in plan.stages:
        candidates = []
        for value in stage.values:
            settings = current.model_copy(update={stage.knob: value})
            spec = RunSpec("val", settings, ALL_SOURCES, role="candidate")
            if spec.name not in results:
                results[spec.name] = _run(spec, eval_set, cfg, root, pool, tracker, progress)
            candidates.append(_selection_rows(results[spec.name], cfg))
        decision = choose(candidates, cfg.selection)
        stages.append({"knob": stage.knob, **decision})
        current = _settings(
            pipeline, next(c.settings for c in candidates if c.name == decision["winner"])
        )
    winner = results[current.slug()]
    tau, note = tau_for(_selection_rows(winner, cfg).rows, cfg.selection)
    references = {}
    if pipeline == "ocr_llm" and isinstance(current, OcrLlmSettings):
        oracle = current.model_copy(update={"text_source": "oracle"})
        spec = RunSpec("val", oracle, ("clean",), role="reference:oracle_text", tau=tau)
        _run(spec, eval_set, cfg, root, pool, tracker, progress)
        references["oracle_text"] = spec.name
    out = {
        "pipeline": pipeline,
        "selection_sources": list(cfg.selection.sources),
        "stages": stages,
        "winner": current.model_dump(mode="json"),
        "winner_run": current.slug(),
        "tau": tau,
        "tau_note": note,
        "references": references,
        "limit": limit,
    }
    folder = cfg.paths.runs / "val" / pipeline
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SELECTION_FILE).write_text(_dump(out), encoding="utf-8")
    return out


def read_selection(cfg: EvalConfig, pipeline: PipelineName) -> dict[str, Any]:
    path = cfg.paths.runs / "val" / pipeline / SELECTION_FILE
    if not path.is_file():
        raise EvalError(f"no val selection for {pipeline}; run noticewise eval run --split val")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if data.get("limit") is not None:
        raise EvalError(f"the {pipeline} val selection ran with --limit; it cannot be frozen")
    return data


def frozen_winners(
    cfg: EvalConfig, pipelines: tuple[PipelineName, ...]
) -> dict[str, FrozenPipeline]:
    out: dict[str, FrozenPipeline] = {}
    for p in pipelines:
        sel = read_selection(cfg, p)
        out[p] = FrozenPipeline(settings=sel["winner"], tau=sel["tau"], tau_note=sel["tau_note"])
    return out


def planned_test_runs(
    cfg: EvalConfig, pipeline: PipelineName, split: str, frozen: FrozenPipeline
) -> list[RunSpec]:
    """The main run and every declared ablation, in a fixed order."""
    main = _settings(pipeline, frozen.settings)
    tau = frozen.tau
    specs = [RunSpec(split, main, ALL_SOURCES, role="main", tau=tau)]
    if isinstance(main, OcrLlmSettings):
        for name in cfg.ablations.ocr_llm:
            if name == "no_preprocessing":
                s = main.model_copy(update={"preprocess": False})
                specs.append(RunSpec(split, s, PHOTO_SOURCES, role=f"ablation:{name}", tau=tau))
            elif name == "photo_original":
                specs.append(
                    RunSpec(split, main, ("real_photo",), "original", f"ablation:{name}", tau)
                )
            else:
                s = main.model_copy(update={"text_source": "oracle"})
                specs.append(RunSpec(split, s, ("clean",), role=f"reference:{name}", tau=tau))
        return specs
    if not isinstance(main, VlmSettings):  # pragma: no cover - narrowed by the pipeline
        raise TypeError(f"not VLM settings: {main!r}")
    sweep = next((s.values for s in cfg.vlm.stages if s.knob == "image_tokens"), ())
    for ablation in cfg.ablations.vlm:
        if ablation == "resolution_sweep" and split in SWEEP_SPLITS:
            for tokens in sweep:
                if tokens != main.image_tokens:
                    vs = main.model_copy(update={"image_tokens": tokens})
                    specs.append(
                        RunSpec(split, vs, ALL_SOURCES, role=f"ablation:{ablation}", tau=tau)
                    )
        elif ablation == "photo_original":
            specs.append(
                RunSpec(split, main, ("real_photo",), "original", f"ablation:{ablation}", tau)
            )
        elif ablation == "size_point":
            vs = main.model_copy(update={"model": cfg.vlm.size_point})
            specs.append(RunSpec(split, vs, ALL_SOURCES, role=f"reference:{ablation}", tau=tau))
    return specs


def headline(result: RunResult) -> dict[str, Any]:
    return {
        source: {
            "label": block["label"],
            **{
                k: block[v].get(name)
                for k, v, name in (
                    ("wrong_deadlines_stated", "no_policy", "wrong_deadlines_stated"),
                    ("wrong_deadlines_stated_policy", "policy", "wrong_deadlines_stated"),
                    ("deadline_accuracy", "no_policy", "deadline_accuracy"),
                    ("accuracy", "no_policy", "accuracy"),
                )
            },
        }
        for source, block in result.metrics["by_source"].items()
    }


def run_test(
    cfg: EvalConfig,
    pipeline: PipelineName,
    split: str,
    root: Path,
    pool: ModelPool,
    tracker: Tracker,
    *,
    rerun_reason: str | None = None,
    progress: Progress | None = None,
    only_main: bool = False,
) -> dict[str, Any]:
    frozen_block = require_frozen(cfg, root)
    frozen = getattr(frozen_block, pipeline)
    if frozen is None:
        raise EvalError(f"no frozen settings for {pipeline}")
    specs = planned_test_runs(cfg, pipeline, split, frozen)
    if only_main:
        specs = specs[:1]
    ledger = cfg.paths.results / LEDGER_FILE
    models = {
        cfg.models[s.settings.model].repo: cfg.models[s.settings.model].revision for s in specs
    }
    started = start_test_run(
        ledger,
        pipeline=pipeline,
        split=split,
        settings={"frozen": frozen.model_dump(mode="json"), "runs": [s.name for s in specs]},
        cfg=cfg,
        root=root,
        models=models,
        rerun_reason=rerun_reason,
    )
    eval_set = load_eval_set(cfg, split, root)
    results = [_run(s, eval_set, cfg, root, pool, tracker, progress) for s in specs]
    summary = {
        "runs": {r.spec.name: r.spec.role for r in results},
        "main": headline(results[0]),
    }
    finish_test_run(ledger, started, summary)
    metrics_dir = cfg.paths.results / "step3_metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    (metrics_dir / f"{split}_{pipeline}.json").write_text(
        _dump({r.spec.name: {"role": r.spec.role, **headline(r)} for r in results}),
        encoding="utf-8",
    )
    return summary


def plan_test(cfg: EvalConfig, pipeline: PipelineName, split: str, root: Path) -> dict[str, Any]:
    """What ``run_test`` would do, from the cache alone: for every planned run, the images
    it reads and those that are not cached (each would be one model call)."""
    frozen_block = require_frozen(cfg, root)
    frozen = getattr(frozen_block, pipeline)
    if frozen is None:
        raise EvalError(f"no frozen settings for {pipeline}")
    eval_set = load_eval_set(cfg, split, root)
    cache = JsonCache(cfg.paths.cache / "generations")
    runs: list[dict[str, Any]] = []
    for spec in planned_test_runs(cfg, pipeline, split, frozen):
        extractor = make_extractor(cfg, spec.settings, root, eval_set.notices)
        missing = missing_from_cache(spec, eval_set, extractor, cache)
        images = len(planned_images(spec, eval_set.subset(spec.sources)))
        runs.append({"run": spec.name, "role": spec.role, "images": images, "missing": missing})
    finished = [
        e
        for e in read_ledger(cfg.paths.results / LEDGER_FILE)
        if e["event"] == "finished" and (e["pipeline"], e["split"]) == (pipeline, split)
    ]
    return {
        "pipeline": pipeline,
        "split": split,
        "needs_rerun_reason": bool(finished),
        "runs": runs,
        "model_calls": sum(len(r["missing"]) for r in runs),
    }


def val_metrics_file(cfg: EvalConfig, pipeline: PipelineName, selection: dict[str, Any]) -> Path:
    """The val winner's headline numbers as a small DVC metrics file (kept in git)."""
    folder = cfg.paths.results / "step3_metrics"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"val_{pipeline}.json"
    metrics = json.loads(
        (cfg.paths.runs / "val" / pipeline / selection["winner_run"] / "metrics.json").read_text(
            encoding="utf-8"
        )
    )
    path.write_text(
        _dump(
            {
                "winner": selection["winner_run"],
                "tau": selection["tau"],
                **{
                    source: {
                        "label": block["label"],
                        "wrong_deadlines_stated": block["no_policy"]["wrong_deadlines_stated"],
                        "deadline_accuracy": block["no_policy"]["deadline_accuracy"],
                        "accuracy": block["no_policy"]["accuracy"],
                    }
                    for source, block in metrics["by_source"].items()
                },
            }
        ),
        encoding="utf-8",
    )
    return path
