"""Summary to plain text."""

from collections.abc import Collection, Iterable

from flakiness.analyzer import Summary
from flakiness.loader import LoadResult, SkippedFile
from flakiness.models import Execution


def render(summary: Summary, loaded: LoadResult) -> str:
    sections = [
        [
            f"{count(summary.total, 'test')} in {count(loaded.files_read, 'file')}: "
            f"{summary.passed} passed, {summary.failed} failed, {summary.skipped} skipped"
        ]
    ]
    if summary.failures:
        sections.append([f"Failed ({len(summary.failures)})", *_failures(summary.failures)])
    if summary.slowest or summary.without_duration:
        sections.append([f"Slowest ({len(summary.slowest)})", *_slowest(summary)])
    if loaded.skipped:
        sections.append(skipped_section(loaded.skipped))
    return "\n\n".join("\n".join(lines) for lines in sections)


def skipped_section(files: Collection[SkippedFile]) -> list[str]:
    return [f"Skipped files ({len(files)})", *skipped_lines(files)]


def skipped_lines(files: Iterable[SkippedFile]) -> list[str]:
    return [f"  {file.path}: {file.reason}" for file in files]


def _failures(failures: Iterable[Execution]) -> Iterable[str]:
    for execution in failures:
        yield f"  {_title(execution)}"
        if execution.message:
            yield f"    {execution.message.splitlines()[0]}"


def _slowest(summary: Summary) -> Iterable[str]:
    times = [f"{execution.duration:.2f}s" for execution in summary.slowest]
    width = max(map(len, times), default=0)
    for time, execution in zip(times, summary.slowest, strict=True):
        yield f"  {time:>{width}}  {_title(execution)}"
    if summary.without_duration:
        verb = "has" if summary.without_duration == 1 else "have"
        yield f"  {count(summary.without_duration, 'test')} {verb} no duration in the report"


def _title(execution: Execution) -> str:
    # Playwright writes the file path as both the suite and the class.
    parts = dict.fromkeys((execution.suite, execution.class_name))
    title = " > ".join(part for part in (*parts, execution.name) if part)
    return f"{title} [{execution.project}]" if execution.project else title


def count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
