from datetime import UTC, date, datetime, timedelta
from random import Random

from hypothesis import given
from hypothesis import strategies as st

from flakiness.detector import Rate
from flakiness.models import Result, Status, Subject
from flakiness.trend import Trend, Week, weekly

TEST = Subject("me/app", "CI", "pays", "junit")
JOB = Subject("me/app", "CI", "UI tests")
MONDAY = datetime(2026, 12, 28, tzinfo=UTC)
NONE = Rate(0, 0, None)


def result(
    at: datetime, status: Status = Status.PASSED, subject: Subject = TEST, attempt: int = 1
) -> Result:
    return Result(subject, int(at.timestamp()), attempt, "t", True, at, status)


def test_a_week_starts_on_monday_in_utc() -> None:
    got = weekly([result(MONDAY - timedelta(seconds=1)), result(MONDAY)], [])
    assert got.weeks == (
        Week(date(2026, 12, 21), Rate(0, 1, None), NONE),
        Week(date(2026, 12, 28), Rate(0, 1, None), NONE),
    )
    assert (got.first, got.last) == (MONDAY - timedelta(seconds=1), MONDAY)


def test_a_week_with_no_result_stays_in_the_list() -> None:
    got = weekly([result(MONDAY - timedelta(weeks=3))], [result(MONDAY, subject=JOB)])
    assert got.weeks == (
        Week(date(2026, 12, 7), Rate(0, 1, None), NONE),
        Week(date(2026, 12, 14), NONE, NONE),
        Week(date(2026, 12, 21), NONE, NONE),
        Week(date(2026, 12, 28), NONE, Rate(0, 1, None)),
    )


def test_only_the_last_twelve_weeks_are_listed() -> None:
    got = weekly([result(MONDAY - timedelta(weeks=n)) for n in range(13)], [])
    assert len(got.weeks) == 12
    assert (got.weeks[0].start, got.weeks[-1].start) == (date(2026, 10, 12), date(2026, 12, 28))
    assert (got.tests, got.first) == (Rate(0, 13, 0.0), MONDAY - timedelta(weeks=12))


def test_the_rate_of_a_week_needs_ten_executions() -> None:
    results = [result(MONDAY, Status.FAILED)]
    results += [result(MONDAY + timedelta(hours=n)) for n in range(1, 9)]
    assert weekly(results, []).weeks[0].tests == Rate(1, 9, None)
    results.append(result(MONDAY + timedelta(hours=9)))
    got = weekly(results, results)
    assert got.weeks[0] == Week(date(2026, 12, 28), Rate(1, 10, 0.1), Rate(1, 10, 0.1))
    assert (got.tests, got.jobs) == (Rate(1, 10, 0.1), Rate(1, 10, 0.1))


def test_two_files_of_an_attempt_count_once() -> None:
    got = weekly([result(MONDAY), result(MONDAY, Status.FAILED)], [])
    assert got.tests == Rate(1, 1, None)


def test_what_was_skipped_is_left_out() -> None:
    late = result(MONDAY + timedelta(weeks=2), Status.SKIPPED)
    got = weekly([result(MONDAY), late], [])
    assert (len(got.weeks), got.tests, got.last) == (1, Rate(0, 1, None), MONDAY)


def test_nothing() -> None:
    assert weekly([], []) == Trend((), NONE, NONE, None, None)


results_of_a_few_weeks = st.lists(
    st.builds(
        lambda hours, status, attempt: result(
            MONDAY + timedelta(hours=hours), status, TEST, attempt
        ),
        hours=st.integers(0, 12 * 7 * 24 - 1),
        status=st.sampled_from(Status),
        attempt=st.integers(1, 2),
    ),
    max_size=60,
)


@given(results_of_a_few_weeks, results_of_a_few_weeks, st.randoms())
def test_order_does_not_change_the_trend_and_the_weeks_add_up(
    tests: list[Result], jobs: list[Result], random: Random
) -> None:
    got = weekly(tests, jobs)
    shuffled = list(tests)
    random.shuffle(shuffled)
    assert weekly(shuffled, jobs) == got
    for total, weeks in (
        (got.tests, [week.tests for week in got.weeks]),
        (got.jobs, [week.jobs for week in got.weeks]),
    ):
        assert total.count == sum(week.count for week in weeks)
        assert total.executions == sum(week.executions for week in weeks)
