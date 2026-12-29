import re
from dataclasses import replace
from datetime import UTC, date, datetime

from flakiness.detector import CodeEvidence, Detection, Finding, Kind, Rate, RunEvidence
from flakiness.models import Subject
from flakiness.overview import History, Overview
from flakiness.report.markdown import escape, render_markdown
from flakiness.speed import Slow, Slower, Speed
from flakiness.trend import Trend, Week

LAST = datetime(2026, 12, 24, tzinfo=UTC)
NONE = Rate(0, 0, None)
SLOW = Slow(Subject("me/app", "CI", "matches", "junit"), 67.954, 0.77, LAST)
SLOWER = Slower(Subject("me/app", "CI", "blocks", "junit"), 4.87, 7.45, LAST)
FINDING = Finding(
    Subject("me/app", "CI", "pays", "junit-ui", "checkout", "", "firefox"),
    Kind.CONFIRMED,
    (RunEvidence(5, (1,), (2,), 0),),
    (CodeEvidence("t", (5,), (4,)),),
    Rate(1, 70, 1 / 70),
    Rate(1, 9, None),
)
WEEK = Week(date(2026, 12, 21), Rate(4, 63568, 4 / 63568), NONE)
OVERVIEW = Overview(
    tests=Detection((FINDING,), 30, 3),
    jobs=Detection((), 4, 0),
    speed=Speed((SLOW,), (), ranked=20, compared=0, subjects=30),
    trend=Trend((WEEK,), NONE, NONE, LAST, LAST),
    history=History(runs=12, ignored_jobs=2, imported_reports=1),
)
RUN = "https://github.com/me/app/actions/runs/5"

REPORT = f"""\
## CI Flakiness

12 runs: 30 tests, 4 jobs (2 ignored by the configuration)
1 imported report left out: it has no run

### Flaky tests (1 confirmed, 0 probable)

| Evidence | Test | Failure rate | Flip rate |
| :--- | :--- | :--- | :--- |
| **confirmed**<br>[failed in attempt 1, passed in attempt 2]({RUN})<br>\
[same code: failed in run 5, passed in run 4]({RUN}) \
| checkout > pays \\[firefox\\]<br>me/app · CI · junit-ui \
| 1.4% (1 of 70) | insufficient data (9 executions on the default branch) |

### Flaky jobs: none found

Failed, and never seen passing on the same code: 3 tests, 0 jobs

### Slow tests (1 of 20 with 10 executions or more)

| Median | Test | Last run |
| ---: | :--- | :--- |
| 67.95s | matches<br>me/app · CI · junit | 2026-12-24 |

### Slower tests: insufficient data (no test with 20 executions or more)

### Failure rate by week

| Week | Tests | Jobs |
| :--- | :--- | :--- |
| 2026-12-21 | &lt;0.1% (4 of 63568) | no data |

UTC, from Monday; the last one may be incomplete""".replace("checkout > pays", "checkout &gt; pays")


def cells(line: str) -> int:
    return len(re.findall(r"(?<!\\)\|", line))


def test_whole_text() -> None:
    assert render_markdown(OVERVIEW) == REPORT


def test_escape() -> None:
    assert escape("a|b`c`<img>\n*x*_[y]") == r"a\|b\`c\`&lt;img&gt;\\n\*x\*\_\[y\]"
    assert escape("a&lt;\\|~#") == r"a&amp;lt;\\\|\~\#"


def test_a_hostile_name_does_not_break_the_tables() -> None:
    subject = Subject("me/app|x", "C|I", "a\\|b\n| c <img src=x onerror=alert(1)> `", "j|")
    finding = replace(FINDING, subject=subject)
    text = render_markdown(
        replace(
            OVERVIEW,
            tests=Detection((finding,), 1, 0),
            jobs=Detection((finding,), 1, 0),
            speed=Speed(
                (replace(SLOW, subject=subject),), (replace(SLOWER, subject=subject),), 1, 1, 1
            ),
        )
    )
    assert "<img" not in text
    for table in re.findall(r"(?:^\|.*\n)+", text, re.MULTILINE):
        assert len({cells(line) for line in table.splitlines()}) == 1
    assert len(re.findall(r"^\| :?-", text, re.MULTILINE)) == 5


def test_slower_tests_show_both_medians() -> None:
    text = render_markdown(replace(OVERVIEW, speed=Speed((), (SLOWER,), 20, 20, 30)))
    assert "| Before | After | Test | Last run |\n| ---: | ---: | :--- | :--- |\n" in text
    assert "| 4.87s | 7.45s | blocks<br>me/app · CI · junit | 2026-12-24 |\n" in text


def test_long_lists_are_cut() -> None:
    text = render_markdown(
        replace(
            OVERVIEW,
            tests=Detection((FINDING,) * 51, 60, 0),
            speed=Speed((SLOW,) * 12, (), 20, 0, 30),
        )
    )
    assert (text.count("**confirmed**"), text.count("67.95s")) == (50, 10)
    assert ("\n\nand 1 more\n\n" in text, "\n\nand 2 more\n\n" in text) == (True, True)


def test_no_run() -> None:
    empty = replace(OVERVIEW, history=History(runs=0, imported_reports=2))
    assert render_markdown(empty) == (
        "## CI Flakiness\n\nNo run collected yet\n2 imported reports left out: they have no run"
    )


def test_runs_that_did_not_test_anything() -> None:
    text = render_markdown(replace(OVERVIEW, trend=Trend((), NONE, NONE, None, None)))
    assert text.endswith("\n\n### Failure rate by week: no data")
