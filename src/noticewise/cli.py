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
