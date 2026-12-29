"""The whole report to Markdown, for the job summary of GitHub Actions."""

from collections.abc import Iterator, Sequence

from flakiness.detector import Detection, Finding
from flakiness.models import Subject
from flakiness.overview import Overview
from flakiness.report.flaky import (
    evidence,
    failed_only,
    flip_text,
    kinds,
    numbered_title,
    rate_text,
    source,
    summary,
)
from flakiness.report.terminal import printable
from flakiness.report.text import MAX_TESTS, WEEKS_NOTE, slow_headline, slower_headline
from flakiness.speed import Speed
from flakiness.trend import Trend

# A job summary can have 1 MiB.
MAX_FINDINGS = 50

HTML = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})
MARKDOWN = str.maketrans({c: f"\\{c}" for c in "\\`*_[]|~#"})


def render_markdown(overview: Overview) -> str:
    blocks = [
        "## CI Flakiness",
        "\n".join(summary(overview.tests, overview.jobs, overview.history)),
    ]
    if overview.history.runs:
        blocks += _findings("tests", "Test", overview.tests)
        blocks += _findings("jobs", "Job", overview.jobs)
        if failed := failed_only(overview.tests, overview.jobs):
            blocks.append(failed)
        blocks += _speed(overview.speed)
        blocks += _weeks(overview.trend)
    return "\n\n".join(blocks)


def escape(text: str) -> str:
    """The text as it is, in one line and with no formatting."""
    return printable(text).translate(HTML).translate(MARKDOWN)


def _findings(what: str, column: str, detection: Detection) -> Iterator[str]:
    if not detection.findings:
        yield f"### Flaky {what}: none found"
        return
    confirmed, probable = kinds(detection)
    yield f"### Flaky {what} ({confirmed} confirmed, {probable} probable)"
    rows = [
        (
            _evidence(finding),
            _name(finding.subject),
            escape(rate_text(finding.failures)),
            escape(flip_text(finding.flips)),
        )
        for finding in detection.findings[:MAX_FINDINGS]
    ]
    yield _table(("Evidence", column, "Failure rate", "Flip rate"), rows)
    yield from _more(len(detection.findings), MAX_FINDINGS)


def _evidence(finding: Finding) -> str:
    links = (
        f"[{escape(link.text)}]({link.url})" if link.url else escape(link.text)
        for link in evidence(finding)
    )
    return "<br>".join((f"**{finding.kind}**", *links))


def _name(subject: Subject) -> str:
    return f"{escape(numbered_title(subject))}<br>{escape(source(subject))}"


def _speed(speed: Speed) -> Iterator[str]:
    yield f"### {slow_headline(speed)}"
    if speed.slow:
        yield _table(
            ("Median", "Test", "Last run"),
            [
                (f"{s.median:.2f}s", _name(s.subject), f"{s.last:%Y-%m-%d}")
                for s in speed.slow[:MAX_TESTS]
            ],
            numbers=1,
        )
        yield from _more(len(speed.slow), MAX_TESTS)
    yield f"### {slower_headline(speed)}"
    if speed.slower:
        yield _table(
            ("Before", "After", "Test", "Last run"),
            [
                (f"{s.before:.2f}s", f"{s.after:.2f}s", _name(s.subject), f"{s.last:%Y-%m-%d}")
                for s in speed.slower[:MAX_TESTS]
            ],
            numbers=2,
        )
        yield from _more(len(speed.slower), MAX_TESTS)


def _weeks(trend: Trend) -> Iterator[str]:
    if not trend.weeks:
        yield "### Failure rate by week: no data"
        return
    yield "### Failure rate by week"
    yield _table(
        ("Week", "Tests", "Jobs"),
        [
            (f"{week.start}", escape(rate_text(week.tests)), escape(rate_text(week.jobs)))
            for week in trend.weeks
        ],
    )
    yield WEEKS_NOTE


def _table(columns: Sequence[str], rows: Sequence[Sequence[str]], numbers: int = 0) -> str:
    """The first columns can be numbers, on the right."""
    sides = ["---:"] * numbers + [":---"] * (len(columns) - numbers)
    return "\n".join(f"| {' | '.join(cells)} |" for cells in (columns, sides, *rows))


def _more(found: int, shown: int) -> Iterator[str]:
    if found > shown:
        yield f"and {found - shown} more"
