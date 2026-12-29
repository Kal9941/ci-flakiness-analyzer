"""Summary to plain text."""

from collections.abc import Collection, Iterable

from flakiness.analyzer import Summary
from flakiness.loader import LoadResult, SkippedFile
from flakiness.models import Execution, Subject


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
        yield f"  {title(execution)}"
        if execution.message:
            yield f"    {execution.message.splitlines()[0]}"


def _slowest(summary: Summary) -> Iterable[str]:
    times = [f"{execution.duration:.2f}s" for execution in summary.slowest]
    width = max(map(len, times), default=0)
    for time, execution in zip(times, summary.slowest, strict=True):
        yield f"  {time:>{width}}  {title(execution)}"
    if summary.without_duration:
        verb = "has" if summary.without_duration == 1 else "have"
        yield f"  {count(summary.without_duration, 'test')} {verb} no duration in the report"


def title(test: Execution | Subject) -> str:
    # Playwright writes the file path as both the suite and the class.
    parts = [*dict.fromkeys((test.suite, test.class_name)), test.name]
    if test.suite and test.class_name and test.name == f"{test.suite} {test.class_name}":
        # Mocha writes the title of the test as the class, and both as the name.
        parts = [test.suite, test.class_name]
    text = printable(" > ".join(part for part in parts if part))
    return f"{text} [{printable(test.project)}]" if test.project else text


def printable(text: str) -> str:
    """A line break or a control character in a name cannot change the report."""
    return "".join(
        c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in text
    )


def count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
