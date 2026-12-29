from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from flakiness.detector import Detection, Rate
from flakiness.models import Subject
from flakiness.overview import History, Overview
from flakiness.report.flaky import percent, render_flaky
from flakiness.report.terminal import title
from flakiness.report.text import render_text
from flakiness.speed import Slow, Slower, Speed
from flakiness.trend import Trend, Week

LAST = datetime(2026, 12, 24, 23, 0, tzinfo=UTC)
NONE = Rate(0, 0, None)
SLOW = Slow(
    Subject("me/app", "CI", "matches", "junit-wallet", "", "tests.fuzz"), 67.954, 0.77, LAST
)
SLOWER = Slower(Subject("me/app", "CI", "blocks", "junit-ui", "", "Login"), 4.87, 7.45, LAST)
WEEKS = (
    Week(date(2026, 12, 14), NONE, Rate(1, 9, None)),
    Week(date(2026, 12, 21), Rate(4, 63568, 4 / 63568), Rate(37, 2548, 37 / 2548)),
)
OVERVIEW = Overview(
    tests=Detection((), 4661, 0),
    jobs=Detection((), 131, 0),
    speed=Speed((SLOW,), (SLOWER,), ranked=1976, compared=1197, subjects=4046),
    trend=Trend(WEEKS, WEEKS[1].tests, WEEKS[1].jobs, LAST, LAST),
    history=History(runs=628),
)

SECTIONS = """

Slow tests (1 of 1976 with 10 executions or more)
  67.95s  me/app · CI · junit-wallet
          tests.fuzz > matches (last run 2026-12-24)

Slower tests (1 of 1197 with 20 executions or more)
  4.87s to 7.45s  me/app · CI · junit-ui
                  Login > blocks (last run 2026-12-24)

Failure rate by week (UTC, from Monday; the last one may be incomplete)
  2026-12-14  tests: no data             jobs: insufficient data (1 of 9)
  2026-12-21  tests: <0.1% (4 of 63568)  jobs: 1.5% (37 of 2548)"""


def test_whole_text() -> None:
    flaky = render_flaky(OVERVIEW.tests, OVERVIEW.jobs, OVERVIEW.history)
    assert render_text(OVERVIEW) == flaky + SECTIONS


def test_no_slow_test() -> None:
    lines = render_text(replace(OVERVIEW, speed=Speed((), (), 1976, 1, 4046))).splitlines()
    assert "Slow tests: none found (1976 with 10 executions or more)" in lines
    assert "Slower tests: none found (1 with 20 executions or more)" in lines


def test_too_few_executions_is_not_none_found() -> None:
    lines = render_text(replace(OVERVIEW, speed=Speed((), (), 0, 0, 5))).splitlines()
    assert "Slow tests: insufficient data (no test with 10 executions or more)" in lines
    assert "Slower tests: insufficient data (no test with 20 executions or more)" in lines


def test_long_lists_are_cut() -> None:
    lines = render_text(
        replace(OVERVIEW, speed=Speed((SLOW,) * 11, (SLOWER,) * 12, 1976, 1197, 4046))
    ).splitlines()
    assert sum("67.95s" in line for line in lines) == 10
    assert sum("to 7.45s" in line for line in lines) == 10
    assert ("  and 1 more" in lines, "  and 2 more" in lines) == (True, True)


def test_runs_that_did_not_test_anything() -> None:
    text = render_text(replace(OVERVIEW, trend=Trend((), NONE, NONE, None, None)))
    assert text.endswith("\n\nFailure rate by week: no data")


def test_with_no_run_only_the_reason_is_shown() -> None:
    empty = replace(OVERVIEW, history=History(runs=0, imported_reports=2))
    assert render_text(empty) == render_flaky(empty.tests, empty.jobs, empty.history)


@pytest.mark.parametrize(
    ("value", "text"),
    [(0, "0.0%"), (0.00006, "<0.1%"), (0.036, "3.6%"), (0.9999, ">99.9%"), (1, "100.0%")],
)
def test_percent_never_rounds_to_nothing_or_to_everything(value: float, text: str) -> None:
    assert percent(value) == text


@pytest.mark.parametrize(
    ("suite", "class_name", "expected"),
    [
        # Mocha: the name is the suite and the class together.
        ("Cart", "Should add", "Cart > Should add"),
        ("Cart", "add", "Cart > add > Cart Should add"),
        ("", "Should add", "Should add > Cart Should add"),
        ("Cart", "", "Cart > Cart Should add"),
    ],
)
def test_title_does_not_repeat_the_suite(suite: str, class_name: str, expected: str) -> None:
    subject = Subject("me/app", "CI", "Cart Should add", "", suite, class_name)
    assert title(subject) == expected
