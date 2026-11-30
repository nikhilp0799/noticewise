"""``noticewise`` command-line entrypoint."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from noticewise import __version__
from noticewise.config import CONFIG_ENV_VAR, ConfigError, load_config
from noticewise.doctor import run_checks

app = typer.Typer(
    name="noticewise",
    help="Understand official letters and act on them before the deadline.",
    no_args_is_help=True,
    add_completion=False,
)
config_app = typer.Typer(help="Inspect the run configuration.", no_args_is_help=True)
app.add_typer(config_app, name="config")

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
