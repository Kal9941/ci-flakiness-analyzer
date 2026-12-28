"""Arguments and exit codes: 0 done, 1 error, 2 invalid usage."""

import io
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer

from flakiness.analyzer import summarize
from flakiness.loader import load_folder
from flakiness.report.terminal import render, skipped_lines

app = typer.Typer(add_completion=False, no_args_is_help=True)


def _show_version(wanted: bool) -> None:
    if wanted:
        typer.echo(version("ci-flakiness-analyzer"))
        raise typer.Exit


@app.callback()
def main(
    _version: Annotated[
        bool, typer.Option("--version", callback=_show_version, is_eager=True, help="Show it.")
    ] = False,
) -> None:
    """Find flaky and slow tests in the reports of CI runs."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            # A legacy Windows console cannot print every test name.
            stream.reconfigure(errors="replace")


@app.command()
def analyze(
    folder: Annotated[Path, typer.Argument(exists=True, file_okay=False, readable=True)],
    slowest: Annotated[int, typer.Option(min=1, help="How many slow tests to list.")] = 10,
) -> None:
    """Show totals, failures and the slowest tests of a folder of JUnit XML files."""
    loaded = load_folder(folder)
    if not loaded.files_read:
        if not loaded.skipped:
            _fail(f"No XML file found in {folder}")
        _fail("\n".join(["No report could be read", *skipped_lines(loaded.skipped)]))
    if not loaded.executions:
        _fail("\n".join(["The reports have no test", *skipped_lines(loaded.skipped)]))
    typer.echo(render(summarize(loaded.executions, slowest), loaded))


def _fail(message: str) -> None:
    typer.echo(message, err=True)
    raise typer.Exit(1)
