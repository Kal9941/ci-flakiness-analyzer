"""The whole report to one HTML page, which loads nothing from outside."""

from collections.abc import Sequence
from dataclasses import dataclass

from jinja2 import Environment, PackageLoader, StrictUndefined

from flakiness.detector import Rate
from flakiness.overview import Overview
from flakiness.report.flaky import (
    evidence,
    failed_only,
    flip_text,
    kinds,
    numbered_title,
    percent,
    rate_text,
    source,
    summary,
)
from flakiness.report.terminal import count
from flakiness.report.text import WEEKS_NOTE, slow_headline, slower_headline

CHART_WIDTH = 320
CHART_HEIGHT = 100
MAX_BAR_WIDTH = 24
# What is not zero is always seen.
MIN_BAR_HEIGHT = 2

# Everything is escaped: a name in a report can be anything.
ENVIRONMENT = Environment(
    loader=PackageLoader("flakiness", "report"),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


@dataclass(frozen=True, slots=True)
class Bar:
    x: float
    y: float
    width: float
    height: float
    label: str


@dataclass(frozen=True, slots=True)
class Chart:
    what: str
    name: str
    # Above the line of the largest rate.
    axis: str
    bars: tuple[Bar | None, ...]


def render_html(overview: Overview) -> str:
    weeks = overview.trend.weeks
    charts = [
        _chart("tests", [week.tests for week in weeks]),
        _chart("jobs", [week.jobs for week in weeks]),
    ]
    template = ENVIRONMENT.get_template("page.html.j2")
    return template.render(
        overview=overview,
        summary=list(summary(overview.tests, overview.jobs, overview.history)),
        failed_only=failed_only(overview.tests, overview.jobs),
        flaky=[("tests", "Test", overview.tests), ("jobs", "Job", overview.jobs)],
        charts=charts,
        width=CHART_WIDTH,
        height=CHART_HEIGHT,
        weeks_note=WEEKS_NOTE,
        slow_headline=slow_headline(overview.speed),
        slower_headline=slower_headline(overview.speed),
        count=count,
        evidence=evidence,
        flip_text=flip_text,
        kinds=kinds,
        rate_text=rate_text,
        source=source,
        title=numbered_title,
    )


def _chart(what: str, rates: Sequence[Rate]) -> Chart:
    name = f"Failure rate of the {what} by week"
    values = [rate.value for rate in rates if rate.value is not None]
    if values:
        axis = percent(max(values))
        name = f"{name}, up to {axis}"
    else:
        axis = "insufficient data" if any(rate.executions for rate in rates) else "no data"
        name = f"{name}: {axis}"
    return Chart(what, name, axis, bars(rates, CHART_WIDTH, CHART_HEIGHT))


def bars(rates: Sequence[Rate], width: float, height: float) -> tuple[Bar | None, ...]:
    """One place per rate, as high as its part of the largest one. No rate, no bar."""
    largest = max((rate.value for rate in rates if rate.value is not None), default=0)
    place = width / max(len(rates), 1)
    bar_width = min(MAX_BAR_WIDTH, place * 0.7)

    def bar(position: int, rate: Rate) -> Bar | None:
        if rate.value is None:
            return None
        high = max(height * rate.value / largest, MIN_BAR_HEIGHT) if rate.value else 0
        x = place * position + (place - bar_width) / 2
        return Bar(round(x, 2), round(height - high, 2), bar_width, round(high, 2), rate_text(rate))

    return tuple(bar(position, rate) for position, rate in enumerate(rates))
