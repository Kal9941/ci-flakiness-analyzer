"""The dashboard to one HTML page, which loads nothing from outside."""

import json
from base64 import b64encode
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from hashlib import sha256
from importlib.resources import files
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined
from markupsafe import Markup

from flakiness.dashboard import TOGETHER, Dashboard, Item, Pattern
from flakiness.detector import Rate
from flakiness.models import Result, Status, StoredRun
from flakiness.report.flaky import numbered_title, percent
from flakiness.report.terminal import count, printable

# Runs or pairs of runs shown as evidence of one test.
MAX_EVIDENCE = 5
LETTERS = {Status.PASSED: "p", Status.FAILED: "f", Status.SKIPPED: "s"}
# It passed after tries that failed.
RETRIED = "r"
# Any of these can end the block of the data, or a line of a script.
UNSAFE = str.maketrans({c: f"\\u{ord(c):04x}" for c in "<>&\u2028\u2029"})

ENVIRONMENT = Environment(
    loader=PackageLoader("flakiness", "report/assets"),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


def render_dashboard(dashboard: Dashboard) -> str:
    assets = files("flakiness.report") / "assets"
    script = (assets / "dashboard.js").read_text(encoding="utf-8")
    font = b64encode((assets / "figtree.woff2").read_bytes()).decode()
    data = json.dumps(payload(dashboard), ensure_ascii=False, separators=(",", ":"))
    return ENVIRONMENT.get_template("dashboard.html.j2").render(
        digest=b64encode(sha256(script.encode()).digest()).decode(),
        font=font,
        # Only files of this package, and data with no character of a tag.
        style=Markup((assets / "dashboard.css").read_text(encoding="utf-8")),  # noqa: S704
        script=Markup(script),  # noqa: S704
        data=Markup(data.translate(UNSAFE)),  # noqa: S704
        footer=list(_footer(dashboard)),
    )


def _footer(dashboard: Dashboard) -> Iterator[str]:
    history, trend = dashboard.overview.history, dashboard.overview.trend
    if trend.first and trend.last:
        yield f"{count(history.runs, 'run')}, {_day(trend.first)} to {_day(trend.last)} (UTC)."
    else:
        yield f"{count(history.runs, 'run')}."
    if history.ignored_jobs:
        yield f"{count(history.ignored_jobs, 'job')} ignored by the configuration."
    if imported := history.imported_reports:
        verb = "it has no run" if imported == 1 else "they have no run"
        yield f"{count(imported, 'imported report')} left out: {verb}."


def _day(time: datetime) -> str:
    time = time.astimezone(UTC)
    return f"{time.day} {time:%b %Y}"


def payload(dashboard: Dashboard) -> dict[str, Any]:
    """What the script draws. A run is told by its place in the list of runs."""
    places = {run.id: place for place, run in enumerate(dashboard.runs)}
    history, trend = dashboard.overview.history, dashboard.overview.trend
    return {
        "history": {
            "runs": history.runs,
            "ignored": history.ignored_jobs,
            "imported": history.imported_reports,
            "first": trend.first and _minute(trend.first),
            "last": trend.last and _minute(trend.last),
        },
        "runs": [_run(run) for run in dashboard.runs],
        "weeks": [week.start.isoformat() for week in trend.weeks],
        "pipelines": [
            {
                "repository": pipeline.repository,
                "workflow": pipeline.workflow,
                "minutes": [None if m is None else round(m, 2) for m in pipeline.minutes],
            }
            for pipeline in dashboard.pipelines
        ],
        "tests": {
            "items": [_item(item, places) for item in dashboard.tests],
            "patterns": [_pattern(pattern, places) for pattern in dashboard.test_patterns],
            "weeks": [_rate(week.tests) for week in trend.weeks],
        },
        "jobs": {
            "items": [_item(item, places) for item in dashboard.jobs],
            "patterns": [_pattern(pattern, places) for pattern in dashboard.job_patterns],
            "weeks": [_rate(week.jobs) for week in trend.weeks],
        },
    }


def _run(run: StoredRun) -> list[object]:
    names = (run.repository, run.workflow, run.event, run.branch)
    return [run.id, *names, _minute(run.created_at)]


def _minute(time: datetime) -> str:
    return f"{time.astimezone(UTC):%Y-%m-%dT%H:%MZ}"


def _item(item: Item, places: Mapping[int, int]) -> dict[str, Any]:
    subject, finding = item.subject, item.finding
    runs = [places[run.run_id] for run in finding.runs] if finding else []
    pairs = (
        [[places[code.failed[-1]], places[code.passed[-1]]] for code in finding.codes]
        if finding
        else []
    )
    found: dict[str, Any] = {
        "key": item.key,
        "name": numbered_title(subject),
        "repository": subject.repository,
        "workflow": subject.workflow,
        "report": printable(" · ".join(p for p in (subject.artifact, subject.project) if p)),
        "state": item.state.value,
        "reason": item.reason,
        "failed": item.failures.count,
        "ran": item.failures.executions,
        "rate": _rate_words(item.failures),
        "results": [_result(result, places) for result in item.results],
        "retried": {"runs": _newest(runs), "more": max(0, len(runs) - MAX_EVIDENCE)},
        "same": {"pairs": _newest(pairs), "more": max(0, len(pairs) - MAX_EVIDENCE)},
        "messages": [
            {"count": g.count, "run": places[g.run_id], "attempt": g.attempt, "text": g.text}
            for g in item.messages
        ],
        "siblings": list(item.siblings),
    }
    if item.slow:
        found["median"] = round(item.slow.median, 2)
    return found


def _newest[T](evidence: Sequence[T]) -> list[T]:
    return list(evidence[: -MAX_EVIDENCE - 1 : -1])


def _result(result: Result, places: Mapping[int, int]) -> list[object]:
    seconds = None if result.duration is None else round(result.duration, 2)
    letter, tries = LETTERS[result.status], []
    if result.status is Status.PASSED and result.failed_tries:
        letter, tries = RETRIED, [result.failed_tries]
    return [places[result.run_id], result.attempt, letter, seconds, *tries]


def _pattern(pattern: Pattern, places: Mapping[int, int]) -> dict[str, Any]:
    return {
        "repository": pattern.repository,
        "workflow": pattern.workflow,
        "tries": [[places[run], attempt] for run, attempt in pattern.tries],
        "failures": list(pattern.failures),
        "many": [number >= TOGETHER for number in pattern.failures],
        "headline": pattern.headline,
        "advice": pattern.advice,
    }


def _rate(rate: Rate) -> list[object]:
    return [rate.count, rate.executions, rate.value, _rate_words(rate)]


def _rate_words(rate: Rate) -> str:
    if not rate.executions:
        return "No data"
    return "Not enough data" if rate.value is None else percent(rate.value)
