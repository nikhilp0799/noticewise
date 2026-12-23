"""``noticewise eval``: Step 3 document-vision evaluation commands.

Heavy imports (OpenCV, Tesseract, MLX, MLflow) happen inside the commands, so the rest of
the CLI stays fast. ``generator_factory`` is the one place real models are loaded; tests
replace it with a fake.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

import typer

from noticewise.config import ConfigError, find_project_root

if TYPE_CHECKING:
    from noticewise.evals.config import EvalConfig
    from noticewise.evals.run import GeneratorFactory
    from noticewise.evals.tracking import Tracker
    from noticewise.vision.runtime import Generator, ModelSpec

eval_app = typer.Typer(help="Evaluate document reading (Step 3).", no_args_is_help=True)

PipelineOpt = Literal["ocr_llm", "vlm"]
SplitOpt = Literal["val", "test", "unseen"]
MODELS_HINT = "real models need Apple silicon and: uv sync --extra models"


def generator_factory() -> GeneratorFactory:  # pragma: no cover - replaced in tests
    from noticewise.vision.runtime import load_generator

    return load_generator


def cache_only_factory(spec: ModelSpec) -> Generator:
    """Stands in for every model in a --cache-only run: any cache miss stops the run."""
    from noticewise.evals.run import EvalError

    raise EvalError(f"--cache-only: an output of {spec.repo} is not cached; no model is loaded")


def make_tracker(cfg: EvalConfig, enabled: bool) -> Tracker:
    from noticewise.evals.tracking import MlflowTracker, NullTracker

    if not enabled:
        return NullTracker()
    try:
        return MlflowTracker(cfg.paths.tracking_uri, cfg.paths.cache.parent / "mlartifacts")
    except ImportError:
        typer.echo("note: mlflow is not installed (tracking extra); not tracking", err=True)
        return NullTracker()


def _fail(exc: Exception) -> typer.Exit:
    typer.echo(f"error: {exc}", err=True)
    return typer.Exit(code=1)


def _load(config: Path | None) -> tuple[EvalConfig, Path]:
    from noticewise.evals.config import load_eval_config

    root = find_project_root()
    return load_eval_config(config, root=root), root


ConfigOpt = Annotated[
    Path | None,
    typer.Option("--config", "-c", dir_okay=False, help="Defaults to configs/eval.yaml."),
]


@eval_app.command("build-simulated")
def build_simulated_cmd(config: ConfigOpt = None) -> None:
    """Simulated photos of every val and test clean page (evaluation only)."""
    from noticewise.data.dataset.config import load_dataset_config
    from noticewise.evals.run import EvalError
    from noticewise.evals.simulated import build_simulated

    try:
        cfg, root = _load(config)
        manifest = build_simulated(cfg, load_dataset_config(root=root), root)
    except (ConfigError, EvalError) as exc:
        raise _fail(exc) from exc
    typer.echo(
        f"simulated: {manifest['items']} images, {manifest['questions']} questions "
        f"({manifest['answerable']} answerable) -> {cfg.paths.simulated}"
    )


@eval_app.command("run")
def run_cmd(
    pipeline: Annotated[PipelineOpt, typer.Option("--pipeline", help="ocr_llm or vlm.")],
    split: Annotated[SplitOpt, typer.Option("--split", help="val, test or unseen.")],
    config: ConfigOpt = None,
    limit: Annotated[
        int | None, typer.Option("--limit", min=1, help="Val only: first N images (smoke test).")
    ] = None,
    rerun_reason: Annotated[
        str | None, typer.Option("--rerun-reason", help="Required for a second test run.")
    ] = None,
    main_only: Annotated[
        bool, typer.Option("--main-only", help="Test only: skip the declared ablations.")
    ] = False,
    track: Annotated[bool, typer.Option("--track/--no-track", help="Log to MLflow.")] = True,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Test only: list the images each planned run would send to a model (cache "
            "misses). Loads no model and writes nothing.",
        ),
    ] = False,
    cache_only: Annotated[
        bool,
        typer.Option(
            "--cache-only", help="Val only: fail instead of loading a model on a cache miss."
        ),
    ] = False,
) -> None:
    """Val: selection stages and tau. Test and unseen: the frozen setting and ablations."""
    from noticewise.evals.campaign import plan_test, run_test, run_val, val_metrics_file
    from noticewise.evals.config import SPLIT_NAMES
    from noticewise.evals.freeze import FreezeError
    from noticewise.evals.run import EvalError, ModelPool
    from noticewise.vision.runtime import ModelsUnavailableError

    try:
        cfg, root = _load(config)
        if dry_run:
            if split == "val":
                raise EvalError("--dry-run is for test runs; use --cache-only on val")
            plan = plan_test(cfg, pipeline, SPLIT_NAMES[split], root)
            for run in plan["runs"]:
                typer.echo(
                    f"{run['run']} ({run['role']}): {run['images']} images, "
                    f"{len(run['missing'])} not cached"
                    + (": " + ", ".join(run["missing"]) if run["missing"] else "")
                )
            typer.echo(
                f"{plan['model_calls']} model calls; "
                + ("needs --rerun-reason" if plan["needs_rerun_reason"] else "first run")
            )
            return
        if cache_only and split != "val":
            raise EvalError("--cache-only is for val; check a test run with --dry-run")
        pool = ModelPool(cache_only_factory if cache_only else generator_factory())
        tracker = make_tracker(cfg, track)
        if split == "val":
            selection = run_val(
                cfg, pipeline, root, pool, tracker, progress=typer.echo, limit=limit
            )
            if limit is None:
                val_metrics_file(cfg, pipeline, selection)
            typer.echo(
                f"val winner: {selection['winner_run']}; tau {selection['tau']} "
                f"({selection['tau_note']})"
            )
        else:
            if limit is not None:
                raise EvalError("--limit is for val smoke tests; test runs use every image")
            summary = run_test(
                cfg,
                pipeline,
                SPLIT_NAMES[split],
                root,
                pool,
                tracker,
                rerun_reason=rerun_reason,
                progress=typer.echo,
                only_main=main_only,
            )
            typer.echo(json.dumps(summary["main"], indent=2))
    except (ConfigError, EvalError, FreezeError) as exc:
        raise _fail(exc) from exc
    except ModelsUnavailableError as exc:  # pragma: no cover - Linux without MLX
        raise _fail(ValueError(f"{exc}; {MODELS_HINT}")) from exc


@eval_app.command("freeze")
def freeze_cmd(config: ConfigOpt = None) -> None:
    """Write both pipelines' val winners and tau into configs/eval.yaml."""
    from noticewise.evals.campaign import frozen_winners
    from noticewise.evals.config import config_path
    from noticewise.evals.freeze import FreezeError, freeze
    from noticewise.evals.run import EvalError

    try:
        cfg, root = _load(config)
        block = freeze(
            config_path(root, config), frozen_winners(cfg, ("ocr_llm", "vlm")), root=root
        )
    except (ConfigError, EvalError, FreezeError) as exc:
        raise _fail(exc) from exc
    typer.echo(f"frozen at {block.frozen_at}; config {block.config_sha256[:12]}")


@eval_app.command("report")
def report_cmd(
    config: ConfigOpt = None,
    crops: Annotated[bool, typer.Option("--crops/--no-crops", help="Write error crops.")] = True,
) -> None:
    """Rewrite the generated tables of docs/results/step3_document_vision.md."""
    from noticewise.evals.report import REPORT_FILE, build_failures, render_blocks, update_report
    from noticewise.evals.run import EvalError

    try:
        cfg, root = _load(config)
        failures = build_failures(cfg, root, crops=crops)
        path = cfg.paths.results / REPORT_FILE
        update_report(path, render_blocks(cfg, failures))
    except (ConfigError, EvalError) as exc:
        raise _fail(exc) from exc
    typer.echo(f"report: {path}")


@eval_app.command("latency")
def latency_cmd(
    pipeline: Annotated[PipelineOpt, typer.Option("--pipeline", help="ocr_llm or vlm.")],
    config: ConfigOpt = None,
    cooldown_s: Annotated[
        int | None, typer.Option("--cooldown-s", min=0, help="Default: from the config.")
    ] = None,
    pages: Annotated[int | None, typer.Option("--pages", min=1)] = None,
) -> None:
    """Time the frozen setting on fixed val pages from a cool start (change C4)."""
    from noticewise.evals.campaign import read_selection
    from noticewise.evals.latency import LATENCY_FILE, measure
    from noticewise.evals.run import EvalError, ModelPool, load_eval_set
    from noticewise.vision.pipeline import OcrLlmSettings, VlmSettings

    try:
        cfg, root = _load(config)
        frozen = getattr(cfg.frozen, pipeline, None) if cfg.frozen else None
        data = frozen.settings if frozen else read_selection(cfg, pipeline)["winner"]
        settings = (
            OcrLlmSettings.model_validate(data)
            if pipeline == "ocr_llm"
            else VlmSettings.model_validate(data)
        )
        eval_set = load_eval_set(cfg, cfg.latency.split, root, sources=("clean",))
        result = measure(
            cfg,
            settings,
            eval_set,
            root,
            ModelPool(generator_factory()),
            pages=pages or cfg.latency.pages,
            cooldown_s=cfg.latency.cooldown_s if cooldown_s is None else cooldown_s,
            progress=typer.echo,
        )
    except (ConfigError, EvalError, ValueError) as exc:
        raise _fail(exc) from exc
    path = cfg.paths.results / LATENCY_FILE
    existing = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    existing[pipeline] = result
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    typer.echo(f"{pipeline}: median {result['median_s']} s/page, p90 {result['p90_s']} s")
