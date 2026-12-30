"""Arguments and exit codes: 0 done, 1 error, 2 invalid usage."""

import io
import sys
from enum import StrEnum
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from flakiness.analyzer import summarize
from flakiness.collector import Progress, Target, collect
from flakiness.config import ConfigError, read_config, without_ignored
from flakiness.dashboard import KeyCollision, dashboard
from flakiness.github import GitHub, GitHubError, RateLimitError, find_token
from flakiness.loader import LoadResult, load_folder
from flakiness.overview import History, overview
from flakiness.report.dashboard import render_dashboard
from flakiness.report.html import render_html
from flakiness.report.markdown import render_markdown
from flakiness.report.terminal import count, render, skipped_lines, skipped_section
from flakiness.report.text import render_text
from flakiness.store import Source, Store, StoreError

Folder = Annotated[Path, typer.Argument(exists=True, file_okay=False, readable=True)]
Database = Annotated[
    Path, typer.Option("--db", dir_okay=False, help="SQLite file, created if missing.")
]
ReportDatabase = Annotated[
    Path, typer.Option("--db", exists=True, dir_okay=False, help="SQLite file of collect.")
]
IgnoreConfig = Annotated[
    Path | None,
    typer.Option(
        "--config", exists=True, dir_okay=False, help="TOML file with the jobs to ignore."
    ),
]


class Format(StrEnum):
    TERMINAL = "terminal"
    MD = "md"
    HTML = "html"


RENDERERS = {
    Format.TERMINAL: render_text,
    Format.MD: render_markdown,
    Format.HTML: render_html,
}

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
    db: Database,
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


@app.command("collect")
def collect_runs(
    config: Annotated[
        Path, typer.Option(exists=True, dir_okay=False, help="TOML file with the repositories.")
    ],
    db: Database,
) -> None:
    """Store the new runs, jobs and test reports of GitHub Actions."""
    targets = _targets(config)
    failed = False
    try:
        with GitHub(find_token()) as github, Store(db) as store:
            for target in targets:
                progress = Progress()
                try:
                    collect(github, store, target, progress)
                except GitHubError as error:
                    failed = True
                    if progress != Progress():
                        typer.echo("\n".join(_progress_lines(target.name, progress)))
                    if isinstance(error, RateLimitError):
                        when = f"{error.resume_at.astimezone():%Y-%m-%d %H:%M:%S}"
                        typer.echo(f"{error}. Run it again after {when}", err=True)
                        break
                    typer.echo(str(error), err=True)
                else:
                    typer.echo("\n".join(_progress_lines(target.name, progress)))
                    failed = failed or bool(progress.failed)
            tests, executions = store.count_tests(), store.count_executions()
    except (GitHubError, StoreError) as error:
        _fail(str(error))
    typer.echo(f"Database {db}: {count(tests, 'test')}, {count(executions, 'execution')}")
    if failed:
        raise typer.Exit(1)


@app.command()
def report(
    db: ReportDatabase,
    config: IgnoreConfig = None,
    output_format: Annotated[
        Format, typer.Option("--format", help="Text, Markdown for a job summary, or a page.")
    ] = Format.TERMINAL,
    out: Annotated[
        Path | None, typer.Option(dir_okay=False, help="File to write, replaced if it exists.")
    ] = None,
) -> None:
    """Show flaky tests and jobs with their evidence, slow tests and the weekly failure rate."""
    if output_format is Format.HTML and out is None:
        # A console can change the characters of the page.
        raise typer.BadParameter("--format html needs --out", param_hint="--out")
    _refuse_to_replace_input(out, db, config)
    targets = _targets(config) if config else ()
    try:
        with Store(db) as store:
            tests, jobs = store.test_results(), store.job_results()
            runs, imported = store.count_runs(), store.count_imported_reports()
    except StoreError as error:
        _fail(str(error))
    jobs, ignored = without_ignored(jobs, targets)
    text = RENDERERS[output_format](overview(tests, jobs, History(runs, ignored, imported)))
    if out is None:
        typer.echo(text)
        return
    _write(out, text)
    typer.echo(f"Report written to {out}")


@app.command("dashboard")
def write_dashboard(
    db: ReportDatabase,
    out: Annotated[
        Path, typer.Option(dir_okay=False, help="Page to write, replaced if it exists.")
    ],
    config: IgnoreConfig = None,
) -> None:
    """Write one HTML page to look into flaky tests, their runs and their patterns."""
    _refuse_to_replace_input(out, db, config)
    targets = _targets(config) if config else ()
    try:
        with Store(db) as store:
            tests, jobs = store.test_results(), store.job_results()
            runs, messages = store.runs(), store.failure_messages()
            imported = store.count_imported_reports()
    except StoreError as error:
        _fail(str(error))
    jobs, ignored = without_ignored(jobs, targets)
    try:
        found = dashboard(tests, jobs, runs, messages, History(len(runs), ignored, imported))
    except KeyCollision as error:
        _fail(f"Two tests or jobs have the same address: {error}")
    _write(out, render_dashboard(found))
    typer.echo(f"Dashboard written to {out}")


@app.command()
def verify(
    db: ReportDatabase,
    previous: Annotated[
        Path, typer.Option(exists=True, dir_okay=False, help="An earlier copy of the same file.")
    ],
) -> None:
    """Check that a database is healthy and has everything that an earlier copy had."""
    if _same_file(previous, db):
        raise typer.BadParameter("it is the same file as --db", param_hint="--previous")
    try:
        with Store(db) as store, Store(previous) as earlier:
            for path, checked in ((db, store), (previous, earlier)):
                if problems := checked.problems():
                    _fail("\n".join([f"{path} is damaged:", *(f"  {p}" for p in problems)]))
            for path, checked in ((db, store), (previous, earlier)):
                if not checked.count_runs():
                    _fail(f"{path} has no run")
            runs, executions = store.count_runs(), store.count_executions()
            new_runs = runs - earlier.count_runs()
            new_executions = executions - earlier.count_executions()
            lost = store.lost_since(previous)
    except StoreError as error:
        _fail(str(error))
    if lost:
        _fail(f"History lost: {', '.join(count(number, noun) for noun, number in lost.items())}")
    typer.echo(
        f"Nothing lost: {count(runs, 'run')} ({new_runs} new),"
        f" {count(executions, 'execution')} ({new_executions} new)"
    )


def _refuse_to_replace_input(out: Path | None, db: Path, config: Path | None) -> None:
    if out and any(_same_file(out, used) for used in (db, config) if used):
        raise typer.BadParameter("it is a file that this command reads", param_hint="--out")


def _write(out: Path, text: str) -> None:
    try:
        out.write_text(f"{text}\n", encoding="utf-8", newline="\n")
    except OSError as error:
        _fail(f"Cannot write {out}: {error.strerror}")


def _same_file(one: Path, other: Path) -> bool:
    try:
        return one.samefile(other)
    except OSError:
        # It does not exist yet.
        return False


def _targets(config: Path) -> tuple[Target, ...]:
    try:
        return read_config(config)
    except ConfigError as error:
        raise typer.BadParameter(str(error), param_hint="--config") from error


def _progress_lines(name: str, got: Progress) -> list[str]:
    parts = (
        *(count(got.runs, "new run"), count(got.jobs, "job")),
        *(count(got.reports, "report"), count(got.executions, "execution")),
    )
    lines = [f"{name}: {', '.join(parts) if got.runs or got.reports else 'nothing new'}"]
    lines += [f"  {problem}" for problem in got.unusable]
    lines += [f"  not collected: {problem}" for problem in got.failed]
    if got.expired:
        lines.append(f"  {count(got.expired, 'artifact')} expired")
    if got.waiting:
        verb = "waits for its run" if got.waiting == 1 else "wait for their runs"
        lines.append(f"  {count(got.waiting, 'artifact')} {verb} to end")
    return lines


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
