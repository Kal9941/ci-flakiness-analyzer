import re
from dataclasses import replace
from datetime import UTC, date, datetime
from html.parser import HTMLParser

import pytest
from defusedxml.ElementTree import fromstring

from flakiness.detector import CodeEvidence, Detection, Finding, Kind, Rate, RunEvidence
from flakiness.models import Subject
from flakiness.overview import History, Overview
from flakiness.report.html import bars, render_html
from flakiness.speed import Slow, Slower, Speed
from flakiness.trend import Trend, Week

FIRST = datetime(2026, 7, 31, tzinfo=UTC)
LAST = datetime(2026, 12, 28, tzinfo=UTC)
NONE = Rate(0, 0, None)
SLOW = Slow(Subject("me/app", "CI", "matches", "junit"), 67.954, 0.77, LAST)
SLOWER = Slower(Subject("me/app", "CI", "blocks", "junit"), 4.87, 7.45, LAST)
FINDING = Finding(
    Subject("me/app", "CI", "pays ✓", "junit-ui", "checkout", "", "firefox"),
    Kind.CONFIRMED,
    (RunEvidence(5, (1,), (2,), 0),),
    (CodeEvidence("t", (6,), (4,)),),
    Rate(1, 70, 1 / 70),
    Rate(1, 9, None),
)
JOB = replace(FINDING, subject=Subject("me/app", "CI", "UI tests"), kind=Kind.PROBABLE, runs=())
TESTS = Rate(4, 69618, 4 / 69618)
WEEKS = (
    Week(date(2026, 12, 14), NONE, Rate(1, 9, None)),
    Week(date(2026, 12, 21), TESTS, Rate(37, 2548, 37 / 2548)),
)
OVERVIEW = Overview(
    tests=Detection((FINDING,), 30, 3),
    jobs=Detection((JOB,), 4, 0),
    speed=Speed((SLOW,), (SLOWER,), ranked=20, compared=9, subjects=30),
    trend=Trend(WEEKS, TESTS, WEEKS[1].jobs, FIRST, LAST),
    history=History(runs=12, ignored_jobs=2, imported_reports=1),
)
EMPTY = Overview(
    tests=Detection((), 0, 0),
    jobs=Detection((), 0, 0),
    speed=Speed((), (), 0, 0, 0),
    trend=Trend((), NONE, NONE, None, None),
    history=History(runs=0, imported_reports=2),
)


class Page(HTMLParser):
    """The tags, their attributes and the text of a page."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.attributes: list[tuple[str, str | None]] = []
        self.words = ""
        self.style = ""
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        self.attributes += attrs

    def handle_data(self, data: str) -> None:
        if self.tags and self.tags[-1] == "style" and not self.style:
            self.style = data
        else:
            self.words += data

    @property
    def text(self) -> str:
        return " ".join(self.words.split())


def page(overview: Overview = OVERVIEW) -> Page:
    return Page(render_html(overview))


def test_page_loads_nothing() -> None:
    got = page()
    policy = "default-src 'none'; style-src 'unsafe-inline'"
    assert ("content", policy) in got.attributes
    assert ("http-equiv", "Content-Security-Policy") in got.attributes
    assert not {"script", "link", "img", "iframe", "object", "base", "form"} & set(got.tags)
    names = {name for name, _ in got.attributes}
    assert not {name for name in names if name in ("src", "srcset") or name.startswith("on")}
    assert "url(" not in got.style and "@import" not in got.style
    links = [value or "" for name, value in got.attributes if name == "href"]
    assert set(links) == {
        "https://github.com/me/app/actions/runs/5",
        "https://github.com/me/app/actions/runs/6",
    }


def test_page_has_the_basics_of_a_document() -> None:
    html = render_html(OVERVIEW)
    got = Page(html)
    assert html.startswith("<!doctype html>\n")
    assert ("lang", "en") in got.attributes
    assert ("name", "viewport") in got.attributes
    assert got.tags.count("h1") == 1
    assert "prefers-color-scheme: dark" in got.style


def test_page_has_the_whole_report() -> None:
    text = page().text
    for part in (
        "12 runs: 30 tests, 4 jobs (2 ignored by the configuration)",
        "1 imported report left out: it has no run",
        "2026-07-31 to 2026-12-28, UTC",
        "Confirmed 1 test, 0 jobs",
        "Probable 0 tests, 1 job",
        "Failure rate of the tests <0.1% (4 of 69618)",
        "Slower 1 test",
        "2026-12-14 no data insufficient data (1 of 9)",
        "2026-12-21 <0.1% (4 of 69618) 1.5% (37 of 2548)",
        "Flaky tests (1 confirmed, 0 probable)",
        "checkout > pays ✓ [firefox] me/app · CI · junit-ui",
        "failed in attempt 1, passed in attempt 2",
        "1.4% (1 of 70)",
        "insufficient data (9 executions on the default branch)",
        "Flaky jobs (0 confirmed, 1 probable)",
        "Failed, and never seen passing on the same code: 3 tests, 0 jobs",
        "Slow tests (1 of 20 with 10 executions or more)",
        "67.95s 0.77s matches me/app · CI · junit 2026-12-28",
        "Slower tests (1 of 9 with 20 executions or more)",
        "4.87s 7.45s blocks me/app · CI · junit 2026-12-28",
        "What the terms mean",
    ):
        assert part in text, part


def test_charts_have_a_name_and_their_largest_rate() -> None:
    got = page()
    assert got.tags.count("svg") == 2
    assert got.attributes.count(("role", "img")) == 2
    assert "Failure rate of the tests by week, up to <0.1%" in got.text
    assert "Failure rate of the jobs by week, up to 1.5%" in got.text


def test_a_hostile_name_is_only_text() -> None:
    names = ("</title><script>alert(1)</script>", '" onmouseover="x', "a\nb\x1b", "{{ 7 * 7 }}")
    subjects = [Subject(f"me/{name}", name, name, name, name, name, name) for name in names]
    got = page(
        replace(
            OVERVIEW,
            tests=Detection(tuple(replace(FINDING, subject=s) for s in subjects), 4, 0),
            speed=Speed(
                tuple(replace(SLOW, subject=s) for s in subjects),
                tuple(replace(SLOWER, subject=s) for s in subjects),
                *(4, 4, 4),
            ),
        )
    )
    assert "script" not in got.tags
    assert "onmouseover" not in {name for name, _ in got.attributes}
    for name in (*names[:2], "a\\nb\\x1b", names[3]):
        # In the title and in the source, in three tables.
        assert got.text.count(f"me/{name} · {name} · {name}") == 3
    links = [value or "" for name, value in got.attributes if name == "href"]
    assert all(link.startswith("https://github.com/me/") for link in links)


def test_every_row_is_listed() -> None:
    speed = Speed((SLOW,) * 60, (SLOWER,) * 60, 60, 60, 60)
    text = page(replace(OVERVIEW, tests=Detection((FINDING,) * 60, 60, 0), speed=speed)).text
    assert text.count("67.95s") == 60
    assert text.count("4.87s") == 60
    assert text.count("checkout > pays") == 60


def test_no_run() -> None:
    got = page(EMPTY)
    assert "No run collected yet" in got.text
    assert "2 imported reports left out: they have no run" in got.text
    assert not {"svg", "table"} & set(got.tags)
    assert "Confirmed" not in got.text.partition("What the terms mean")[0]


def test_nothing_found_is_said() -> None:
    nothing = replace(
        OVERVIEW,
        tests=Detection((), 30, 0),
        jobs=Detection((), 4, 0),
        speed=Speed((), (), 20, 0, 30),
        trend=Trend((), NONE, NONE, None, None),
    )
    text = page(nothing).text
    for part in (
        "Flaky tests: none found",
        "Flaky jobs: none found",
        "Slow tests: none found (20 with 10 executions or more)",
        "Slower tests: insufficient data (no test with 20 executions or more)",
        "Failure rate by week: no data",
    ):
        assert part in text, part


def test_same_history_same_page() -> None:
    assert render_html(OVERVIEW) == render_html(OVERVIEW)


@pytest.mark.parametrize(
    ("values", "heights"),
    [
        ((0.5, 1.0), [50, 100]),
        ((0.0, 1.0), [0, 100]),
        # What is not zero is always seen.
        ((0.00006, 1.0), [2, 100]),
        ((0.0, 0.0), [0, 0]),
        ((None, 0.2), [None, 100]),
        ((), []),
    ],
)
def test_bars(values: tuple[float | None, ...], heights: list[float | None]) -> None:
    got = bars([Rate(1, 10, value) for value in values], 200, 100)
    assert [bar and bar.height for bar in got] == heights
    for bar in got:
        assert bar is None or bar.y + bar.height == 100


def test_bars_share_the_width_and_do_not_touch() -> None:
    one, two = bars([Rate(1, 10, 0.1), Rate(2, 10, 0.2)], 200, 100)
    assert one and two
    assert 0 <= one.x < one.x + one.width < two.x < two.x + two.width <= 200
    assert one.width == two.width
    assert (one.label, two.label) == ("10.0% (1 of 10)", "20.0% (2 of 10)")


def drawn(weeks: tuple[Week, ...]) -> list[tuple[str, str, list[tuple[object, ...]]]]:
    """Of each chart: its name, its axis, and the title, the bar and the texts of each week."""
    html = render_html(replace(OVERVIEW, trend=Trend(weeks, TESTS, TESTS, FIRST, LAST)))
    charts = []
    for svg in re.findall(r"<svg.*?</svg>", html, re.DOTALL):
        root = fromstring(svg)
        groups: list[tuple[object, ...]] = []
        for group in root.findall("g"):
            bar = group.find("rect[@class='bar']")
            place = bar is not None and tuple(float(bar.get(k, "")) for k in ("x", "y", "height"))
            texts = [text.text for text in group.findall("text")]
            groups.append((group.findtext("title"), place, texts))
        assert root.get("aria-label") == root.findtext("title")
        charts.append((root.get("aria-label", ""), root.findtext("text") or "", groups))
    return charts


def test_each_week_is_drawn_with_its_own_rate() -> None:
    tests = (Rate(1, 10, 0.1), Rate(0, 10, 0.0), NONE)
    jobs = (Rate(1, 9, None), Rate(2, 10, 0.2), Rate(1, 10, 0.1))
    days = (date(2026, 12, 14), date(2026, 12, 21), date(2026, 12, 28))
    weeks = tuple(Week(*week) for week in zip(days, tests, jobs, strict=True))
    of_tests, of_jobs = drawn(weeks)
    assert of_tests[2] == [
        ("Week of 2026-12-14: 10.0% (1 of 10)", (41.33, 18, 100), ["12-14"]),
        ("Week of 2026-12-21: 0.0% (0 of 10)", False, ["0"]),
        ("Week of 2026-12-28: no data", False, ["–", "12-28"]),
    ]
    assert of_jobs[2] == [
        ("Week of 2026-12-14: insufficient data (1 of 9)", False, ["–", "12-14"]),
        ("Week of 2026-12-21: 20.0% (2 of 10)", (148, 18, 100), []),
        ("Week of 2026-12-28: 10.0% (1 of 10)", (254.67, 68, 50), ["12-28"]),
    ]


def test_a_chart_with_no_rate_does_not_say_zero() -> None:
    of_tests, of_jobs = drawn((Week(date(2026, 12, 28), Rate(9, 9, None), NONE),))
    name = "Failure rate of the {} by week"
    assert of_tests[:2] == (f"{name.format('tests')}: insufficient data", "insufficient data")
    assert of_jobs[:2] == (f"{name.format('jobs')}: no data", "no data")
