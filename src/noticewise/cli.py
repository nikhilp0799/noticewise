"""``noticewise`` command-line entrypoint."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from noticewise import __version__
from noticewise.config import CONFIG_ENV_VAR, ConfigError, find_project_root, load_config
from noticewise.data.config import load_data_config
from noticewise.doctor import run_checks
from noticewise.eval_cli import eval_app
from noticewise.speech_cli import speech_app

app = typer.Typer(
    name="noticewise",
    help="Understand official letters and act on them before the deadline.",
    no_args_is_help=True,
    add_completion=False,
)
config_app = typer.Typer(help="Inspect the run configuration.", no_args_is_help=True)
app.add_typer(config_app, name="config")
data_app = typer.Typer(help="Build datasets (Step 2).", no_args_is_help=True)
app.add_typer(data_app, name="data")
app.add_typer(eval_app, name="eval")
app.add_typer(speech_app, name="speech")

DATA_EXTRA_HINT = "install the data extra with: uv sync --extra data"

_STATUS = {True: "[green]ok[/green]", False: "[red]FAIL[/red]", None: ""}


@app.command()
def version() -> None:
    """Print the installed noticewise version."""
    typer.echo(f"noticewise {__version__}")


@config_app.command("show")
def config_show(
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            "-c",
            help=f"Config file. Defaults to ${CONFIG_ENV_VAR}, then configs/base.yaml.",
            dir_okay=False,
        ),
    ] = None,
) -> None:
    """Validate the configuration and print it as JSON."""
    try:
        cfg = load_config(config)
    except ConfigError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(cfg.model_dump(mode="json"), indent=2))


@app.command()
def doctor() -> None:
    """Report Python, OS/arch and which accelerators and tools are available."""
    table = Table(title="noticewise doctor")
    table.add_column("check")
    table.add_column("value")
    table.add_column("status")
    for check in run_checks():
        table.add_row(escape(check.name), escape(check.value), _STATUS[check.ok])
    Console().print(table)


@data_app.command("generate")
def data_generate(
    n: Annotated[int, typer.Option("--n", min=1, help="Number of notices.")] = 200,
    seed: Annotated[int, typer.Option("--seed", min=0, help="Run seed.")] = 0,
    out: Annotated[
        Path | None,
        typer.Option(
            "--out",
            file_okay=False,
            help="Output directory. Default: data/synthetic/<types>-s<seed>-n<n>-<config hash>.",
        ),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", dir_okay=False, help="Defaults to configs/data.yaml."),
    ] = None,
    notice_type: Annotated[
        list[str] | None,
        typer.Option("--type", help="Notice type(s) to generate. Default: all configured."),
    ] = None,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace a previous run in --out.")
    ] = False,
) -> None:
    """Generate synthetic notices: PDFs, PNGs, ground_truth.jsonl and manifest.json."""
    # Imported here, not at module level: these need the optional "data" extra (WeasyPrint,
    # PyMuPDF, Faker, Jinja2), and the rest of the CLI must work without it.
    try:
        from noticewise.data.generate import GenerationError, default_run_id, generate_run
        from noticewise.data.locate import GroundTruthError
    except ImportError as exc:
        typer.echo(f"error: {exc.name or exc} is not installed; {DATA_EXTRA_HINT}", err=True)
        raise typer.Exit(code=1) from exc

    try:
        cfg = load_data_config(config)
        types = notice_type or sorted(cfg.notice_types)
        target = out or (
            find_project_root()
            / "data"
            / "synthetic"
            / default_run_id(types, seed, n, cfg.sha256())
        )
        started = time.perf_counter()
        result = generate_run(
            cfg, n=n, seed=seed, out=target, notice_types=types, overwrite=overwrite
        )
    except (ConfigError, GenerationError, GroundTruthError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    elapsed = time.perf_counter() - started
    typer.echo(
        f"wrote {result.notices} notices ({result.pages} pages) to {result.out} "
        f"in {elapsed:.1f}s; ground_truth sha256 {result.manifest['ground_truth_sha256'][:16]}"
    )


@data_app.command("subset-cjk-font")
def data_subset_cjk_font(
    source: Annotated[
        Path,
        typer.Argument(
            exists=True, dir_okay=False, help="Upstream NotoSansSC[wght].ttf (see FONTS.md)."
        ),
    ],
    out_dir: Annotated[
        Path | None,
        typer.Option("--fonts-dir", file_okay=False, help="Default: <templates>/_fonts."),
    ] = None,
) -> None:
    """Rebuild the committed CJK font subset from the characters the templates use."""
    try:
        from noticewise.data.fonts import (
            CJK_CHARS_RELPATH,
            CJK_SUBSET_RELPATH,
            cjk_chars_in,
            subset_cjk_font,
            template_files,
        )
    except ImportError as exc:
        typer.echo(f"error: {exc.name or exc} is not installed; {DATA_EXTRA_HINT}", err=True)
        raise typer.Exit(code=1) from exc
    cfg = load_data_config()
    fonts_dir = out_dir or cfg.templates_dir / "_fonts"
    chars = cjk_chars_in(template_files(cfg.templates_dir))
    subset_cjk_font(source, fonts_dir / CJK_SUBSET_RELPATH, chars)
    (fonts_dir / CJK_CHARS_RELPATH).write_text(chars + "\n", encoding="utf-8")
    typer.echo(f"wrote {fonts_dir / CJK_SUBSET_RELPATH} with {len(chars)} CJK characters")


VISION_EXTRA_HINT = "install the extras with: uv sync --extra data --extra vision"


@data_app.command("printset")
def data_printset(
    n: Annotated[
        int | None, typer.Option("--n", min=1, help="Notices (default from config).")
    ] = None,
    seed: Annotated[int, typer.Option("--seed", min=0)] = 0,
    out: Annotated[
        Path | None,
        typer.Option(
            "--out", file_okay=False, help="Default: data/printsets/printset-s<seed>-n<n>-<id>."
        ),
    ] = None,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace an existing printset.")
    ] = False,
) -> None:
    """Build a print-ready PDF of notices with fiducials, plus its ground truth and checklist."""
    try:
        from noticewise.data.photos.config import load_photos_config
        from noticewise.data.photos.printset import PrintsetError, build_printset
    except ImportError as exc:
        typer.echo(f"error: {exc.name or exc} is not installed; {VISION_EXTRA_HINT}", err=True)
        raise typer.Exit(code=1) from exc
    try:
        photos_cfg = load_photos_config()
        count = n or photos_cfg.printset.default_n
        final = out or photos_cfg.printsets_dir / f"printset-s{seed}-n{count}"
        result = build_printset(
            load_data_config(), photos_cfg, n=count, seed=seed, out=final, overwrite=overwrite
        )
    except (ConfigError, PrintsetError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"printset {result.printset_id}: {result.notices} notices on {result.sheets} sheets")
    typer.echo(f"print this file at Actual size / 100 %: {final / 'printset.pdf'}")
    typer.echo(f"capture checklist: {final / 'checklist.md'}")


@data_app.command("simulate-photos")
def data_simulate_photos(
    printset: Annotated[Path, typer.Option("--printset", exists=True, file_okay=False)],
    out: Annotated[
        Path | None, typer.Option("--out", file_okay=False, help="Default: data/photos/simulated.")
    ] = None,
    sheets: Annotated[str, typer.Option("--sheets", help="Comma-separated sheet numbers.")] = "1",
    variants: Annotated[
        str, typer.Option("--variants", help="Comma-separated variants.")
    ] = "mild_tilt,strong_perspective,trifold",
    seed: Annotated[int, typer.Option("--seed", min=0)] = 0,
) -> None:
    """Write synthetic photos of printset sheets (known geometry) for demos and checks."""
    try:
        from noticewise.data.photos.config import load_photos_config
        from noticewise.data.photos.load import save_clean_jpeg
        from noticewise.data.photos.simulate import VARIANTS, photograph, render_sheet
    except ImportError as exc:
        typer.echo(f"error: {exc.name or exc} is not installed; {VISION_EXTRA_HINT}", err=True)
        raise typer.Exit(code=1) from exc
    names = [v.strip() for v in variants.split(",") if v.strip()]
    unknown = [v for v in names if v not in VARIANTS]
    if unknown:
        typer.echo(f"error: unknown variants {unknown}; choose from {sorted(VARIANTS)}", err=True)
        raise typer.Exit(code=1)
    target = out or load_photos_config().simulated_dir
    written = 0
    for sheet in (int(s) for s in sheets.split(",") if s.strip()):
        image = render_sheet(printset / "printset.pdf", sheet, 300)
        for k, name in enumerate(names):
            condition, distortion = VARIANTS[name]
            photo = photograph(image, 300, distortion, seed=seed * 1000 + sheet * 10 + k)
            folder = target / condition
            folder.mkdir(parents=True, exist_ok=True)
            save_clean_jpeg(photo.image, folder / f"sim_sheet{sheet:03d}_{name}.jpg", 92)
            written += 1
    typer.echo(f"wrote {written} simulated photos under {target}")


@data_app.command("ingest-photos")
def data_ingest_photos(
    raw: Annotated[
        Path | None, typer.Option("--raw", file_okay=False, help="Default: data/photos/raw.")
    ] = None,
    out: Annotated[
        Path | None, typer.Option("--out", file_okay=False, help="Default: data/photos/curated.")
    ] = None,
    printset: Annotated[
        list[Path] | None,
        typer.Option(
            "--printset",
            file_okay=False,
            help="Printset folder(s). Default: all under data/printsets.",
        ),
    ] = None,
    ocr: Annotated[
        bool, typer.Option("--ocr/--no-ocr", help="Run the Tesseract alignment check.")
    ] = True,
) -> None:
    """Label photos of printed sheets: identity, field boxes, quality, overlays, review."""
    try:
        from noticewise.data.photos.config import load_photos_config
        from noticewise.data.photos.ingest import IngestError, ingest_photos
        from noticewise.data.photos.quality import tesseract_version
    except ImportError as exc:
        typer.echo(f"error: {exc.name or exc} is not installed; {VISION_EXTRA_HINT}", err=True)
        raise typer.Exit(code=1) from exc
    try:
        cfg = load_photos_config()
        if ocr and cfg.ocr.enabled and tesseract_version() is None:
            typer.echo(
                "warning: tesseract is not installed; skipping the OCR alignment check", err=True
            )
        started = time.perf_counter()
        result = ingest_photos(cfg, raw=raw, out=out, printsets=printset, ocr=ocr)
    except (ConfigError, IngestError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    counts = ", ".join(f"{k} {v}" for k, v in sorted(result.counts.items())) or "no photos"
    elapsed = time.perf_counter() - started
    typer.echo(
        f"ingested {len(result.records)} photos ({counts}; "
        f"skipped {len(result.skipped)}) in {elapsed:.1f}s"
    )
    typer.echo(f"review: {result.out / 'review.md'}")


@data_app.command("audit-photos")
def data_audit_photos(
    curated: Annotated[
        Path | None,
        typer.Option("--curated", file_okay=False, help="Default: data/photos/curated."),
    ] = None,
    printset: Annotated[
        list[Path] | None,
        typer.Option(
            "--printset",
            file_okay=False,
            help="Printset folder(s). Default: all under data/printsets.",
        ),
    ] = None,
    out: Annotated[
        Path | None, typer.Option("--out", file_okay=False, help="Default: data/photos/audit.")
    ] = None,
    noise_check: Annotated[
        bool,
        typer.Option(
            "--noise-check/--no-noise-check",
            help="Also audit simulated photos to measure the audit's own noise.",
        ),
    ] = True,
) -> None:
    """Measure the true error and IoU of every field box against the printed page."""
    try:
        from noticewise.data.photos.audit import AuditError, audit_photos
        from noticewise.data.photos.config import load_photos_config
        from noticewise.data.photos.ingest import IngestError
    except ImportError as exc:
        typer.echo(f"error: {exc.name or exc} is not installed; {VISION_EXTRA_HINT}", err=True)
        raise typer.Exit(code=1) from exc
    try:
        result = audit_photos(
            load_photos_config(),
            curated=curated,
            printsets=printset,
            out=out,
            with_noise_check=noise_check,
        )
    except (ConfigError, AuditError, IngestError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    overall = result.summary["all"]
    typer.echo(f"audited {len(result.photos)} photos, {overall['fields']} field boxes")
    if overall["fields"]:
        err, iou = overall["error_pt"], overall["iou"]
        typer.echo(
            f"box error: median {err['median']} pt, max {err['max']} pt; "
            f"IoU median {iou['median']}, min {iou['min']}, "
            f">= 0.5: {iou['at_least']['0.5']:.0%}"
        )
    noise = result.summary["noise_check"]
    if noise is not None and noise["fields"]:
        typer.echo(
            f"audit noise (simulated flat photos): median {noise['error_px']['median']} px, "
            f"max {noise['error_px']['max']} px"
        )
    typer.echo(f"report: {result.out / 'audit.md'}")


def _dataset_imports() -> None:
    """Fail early, with the install hint, when the data or vision extra is missing."""
    try:
        import cv2  # noqa: F401
        import weasyprint  # noqa: F401
    except ImportError as exc:
        typer.echo(f"error: {exc.name or exc} is not installed; {VISION_EXTRA_HINT}", err=True)
        raise typer.Exit(code=1) from exc


@data_app.command("build-dataset")
def data_build_dataset(
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", dir_okay=False, help="Defaults to configs/dataset.yaml."),
    ] = None,
    out: Annotated[
        Path | None, typer.Option("--out", file_okay=False, help="Default: data/dataset.")
    ] = None,
    step: Annotated[
        list[str] | None,
        typer.Option("--step", help="splits, augment or questions (repeatable). Default: all."),
    ] = None,
) -> None:
    """Build splits, train-only augmentation and the evaluation questions."""
    _dataset_imports()
    from noticewise.data.dataset.build import STEPS, BuildError, build_dataset
    from noticewise.data.dataset.config import load_dataset_config
    from noticewise.data.photos.config import load_photos_config

    try:
        root = find_project_root()
        cfg = load_dataset_config(config, root=root)
        started = time.perf_counter()
        result = build_dataset(
            cfg, load_photos_config(root=root), root=root, out=out, steps=step or STEPS
        )
    except (ConfigError, BuildError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    m = result.manifests
    if "splits" in m:
        s = m["splits"]
        counts = {k: sum(v.values()) for k, v in s["items_by_split_source"].items()}
        typer.echo(f"splits: {s['notices']} notices; items {counts}")
        typer.echo(
            f"excluded photos: {len(s['excluded_photos'])}; leakage check "
            f"{'passed' if s['leakage']['passed'] else 'FAILED'}; "
            f"moved items: {s['stability']['moved']}"
        )
    if "augment" in m:
        typer.echo(
            f"augment: {m['augment']['items']} items from {m['augment']['source_pages']} pages"
        )
    if "questions" in m:
        q = m["questions"]
        typer.echo(
            f"questions: {q['count']} ({q['by_reason']}); dropped {q['dropped_partial_lists']}"
        )
    typer.echo(f"done in {time.perf_counter() - started:.1f}s: {result.out}")


@data_app.command("stats")
def data_stats(
    dataset: Annotated[
        Path | None, typer.Option("--dataset", file_okay=False, help="Default: data/dataset.")
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
) -> None:
    """Counts per split, source, layout, condition and question type."""
    _dataset_imports()
    from noticewise.data.dataset.build import BuildError
    from noticewise.data.dataset.config import load_dataset_config
    from noticewise.data.dataset.stats import dataset_stats, stats_text

    try:
        target = dataset or load_dataset_config().out_dir
        stats = dataset_stats(target)
    except (ConfigError, BuildError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(stats, indent=2) if as_json else stats_text(stats))


@data_app.command("shoot-list")
def data_shoot_list(
    printset: Annotated[
        Path | None,
        typer.Option("--printset", file_okay=False, help="Default: the first configured one."),
    ] = None,
    curated: Annotated[
        Path | None,
        typer.Option("--curated", file_okay=False, help="Default: data/photos/curated."),
    ] = None,
    out: Annotated[
        Path | None, typer.Option("--out", dir_okay=False, help="Also write the list here.")
    ] = None,
) -> None:
    """Printset pages to photograph for the test splits, with a condition spread."""
    _dataset_imports()
    from noticewise.data.dataset.config import load_dataset_config
    from noticewise.data.dataset.shootlist import (
        ShootListError,
        shoot_list,
        shoot_list_markdown,
    )
    from noticewise.data.photos.config import load_photos_config

    try:
        cfg = load_dataset_config()
        photos_cfg = load_photos_config()
        if printset is None and not cfg.sources.printsets:
            raise ShootListError("no printset configured; pass --printset")
        target = printset or cfg.sources.printsets[0]
        sl = shoot_list(cfg, photos_cfg, target, curated or cfg.sources.curated_photos)
    except (ConfigError, ShootListError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    text = shoot_list_markdown(sl, photos_cfg, cfg.shoot_list.photos_per_condition)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    typer.echo(text)
