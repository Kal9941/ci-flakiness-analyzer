"""Arguments and exit codes: 0 done, 1 error, 2 invalid usage."""

import io
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from flakiness.analyzer import summarize
from flakiness.loader import LoadResult, load_folder
from flakiness.report.terminal import count, render, skipped_lines, skipped_section
from flakiness.store import Source, Store, StoreError

Folder = Annotated[Path, typer.Argument(exists=True, file_okay=False, readable=True)]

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


def _name(text: str) -> str:
    if not text.isprintable():
        raise typer.BadParameter("it has characters that cannot be stored")
    return text.strip()


def _required_name(text: str) -> str:
    if not text.strip():
        raise typer.BadParameter("it cannot be empty")
    return _name(text)


@app.command()
def analyze(
    folder: Folder,
    slowest: Annotated[int, typer.Option(min=1, help="How many slow tests to list.")] = 10,
) -> None:
    """Show totals, failures and the slowest tests of a folder of JUnit XML files."""
    loaded = _load(folder)
    typer.echo(render(summarize(loaded.executions, slowest), loaded))


@app.command("import")
def import_reports(
    folder: Folder,
    db: Annotated[Path, typer.Option(dir_okay=False, help="SQLite file, created if missing.")],
    repository: Annotated[
        str, typer.Option(callback=_required_name, help="Whose tests they are: owner/name.")
    ],
    workflow: Annotated[str, typer.Option(callback=_name, help="CI workflow of the reports.")] = "",
    artifact: Annotated[
        str, typer.Option(callback=_name, help="Report set, such as junit-firefox.")
    ] = "",
) -> None:
    """Store the reports of a folder in a database. Known reports are not stored again."""
    loaded = _load(folder)
    try:
        with Store(db) as store:
            got = store.add(Source(repository, workflow, artifact), loaded.reports)
            tests, executions = store.count_tests(), store.count_executions()
    except StoreError as error:
        _fail(str(error))
    typer.echo(
        f"{count(got.new_reports, 'new report')}, {got.known_reports} already known: "
        f"{count(got.new_executions, 'execution')}, {count(got.new_tests, 'new test')}\n"
        f"Database {db}: {count(tests, 'test')}, {count(executions, 'execution')}"
    )
    if loaded.skipped:
        typer.echo("\n" + "\n".join(skipped_section(loaded.skipped)))
    if repeated := loaded.tests_in_many_files:
        verb = (
            "appears in more than one file and is"
            if repeated == 1
            else ("appear in more than one file and are")
        )
        pronoun = "it" if repeated == 1 else "them"
        typer.echo(
            f"Warning: {count(repeated, 'test')} {verb} stored as several runs of {pronoun}.\n"
            "If the files are parts of one run, import each part with its own --artifact.",
            err=True,
        )


def _load(folder: Path) -> LoadResult:
    """The reports of the folder, or the end of the command when there is nothing to use."""
    loaded = load_folder(folder)
    if not loaded.reports:
        if not loaded.skipped:
            _fail(f"No XML file found in {folder}")
        _fail("\n".join(["No report could be read", *skipped_lines(loaded.skipped)]))
    if not loaded.executions:
        _fail("\n".join(["The reports have no test", *skipped_lines(loaded.skipped)]))
    return loaded


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(1)
