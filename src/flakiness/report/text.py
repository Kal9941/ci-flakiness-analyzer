"""The whole report to plain text."""

from collections.abc import Iterator, Sequence

from flakiness.detector import MIN_EXECUTIONS
from flakiness.overview import Overview
from flakiness.report.flaky import numbered_title, rate_text, render_flaky, source
from flakiness.speed import WINDOW, Slow, Slower, Speed
from flakiness.trend import Trend

# Tests in each list of speed.
MAX_TESTS = 10

WEEKS_NOTE = "UTC, from Monday; the last one may be incomplete"


def render_text(overview: Overview) -> str:
    text = render_flaky(overview.tests, overview.jobs, overview.history)
    if not overview.history.runs:
        return text
    speed = overview.speed
    slow = [slow_headline(speed), *_tests([(f"{s.median:.2f}s", s) for s in speed.slow])]
    slower = [
        slower_headline(speed),
        *_tests([(f"{s.before:.2f}s to {s.after:.2f}s", s) for s in speed.slower]),
    ]
    sections = (slow, slower, _weeks(overview.trend))
    return "\n\n".join([text, *("\n".join(lines) for lines in sections)])


def slow_headline(speed: Speed) -> str:
    return _headline("Slow tests", len(speed.slow), speed.ranked, MIN_EXECUTIONS)


def slower_headline(speed: Speed) -> str:
    return _headline("Slower tests", len(speed.slower), speed.compared, 2 * WINDOW)


def _headline(name: str, found: int, compared: int, executions: int) -> str:
    needed = f"with {executions} executions or more"
    if not compared:
        return f"{name}: insufficient data (no test {needed})"
    if not found:
        return f"{name}: none found ({compared} {needed})"
    return f"{name} ({found} of {compared} {needed})"


def _tests(tests: Sequence[tuple[str, Slow | Slower]]) -> Iterator[str]:
    width = max((len(time) for time, _ in tests[:MAX_TESTS]), default=0)
    for time, test in tests[:MAX_TESTS]:
        yield f"  {time:>{width}}  {source(test.subject)}"
        yield f"  {'':{width}}  {numbered_title(test.subject)} (last run {test.last:%Y-%m-%d})"
    if len(tests) > MAX_TESTS:
        yield f"  and {len(tests) - MAX_TESTS} more"


def _weeks(trend: Trend) -> list[str]:
    if not trend.weeks:
        return ["Failure rate by week: no data"]
    width = max(len(rate_text(week.tests)) for week in trend.weeks)
    return [
        f"Failure rate by week ({WEEKS_NOTE})",
        *(
            f"  {week.start}  tests: {rate_text(week.tests):<{width}}  jobs: {rate_text(week.jobs)}"
            for week in trend.weeks
        ),
    ]
