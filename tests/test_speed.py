from dataclasses import replace
from datetime import UTC, datetime, timedelta
from random import Random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from flakiness.models import Result, Status, Subject
from flakiness.speed import Slow, Slower, Speed, measure

START = datetime(2026, 12, 1, tzinfo=UTC)


def subject(name: str, artifact: str = "junit") -> Subject:
    return Subject("me/app", "CI", name, artifact)


def history(
    name: str, *seconds: float | None, artifact: str = "junit", status: Status = Status.PASSED
) -> list[Result]:
    """One execution per hour, in the order of the durations."""
    return [
        Result(subject(name, artifact), run, 1, "t", True, at(run), status, 0, duration)
        for run, duration in enumerate(seconds)
    ]


def at(run: int) -> datetime:
    return START + timedelta(hours=run)


def suite(usual: float, longest: float, times: int = 10, artifact: str = "junit") -> list[Result]:
    """20 tests of one report: 19 are the same, and "long" is not."""
    results = history("long", *[longest] * times, artifact=artifact)
    for number in range(19):
        results += history(f"usual {number}", *[usual] * times, artifact=artifact)
    return results


def test_slow_test() -> None:
    got = measure(suite(1.0, 9.0))
    assert got.slow == (Slow(subject("long"), 9.0, 1.4, at(9)),)
    assert (got.slower, got.ranked, got.compared, got.subjects) == ((), 20, 0, 20)


@pytest.mark.parametrize(
    ("usual", "longest", "slow"),
    [(0.01, 0.4, False), (0.01, 0.49, False), (0.01, 0.5, True), (3.0, 3.0, False)],
)
def test_slow_is_above_the_others_and_half_a_second(
    usual: float, longest: float, slow: bool
) -> None:
    assert bool(measure(suite(usual, longest)).slow) == slow


def test_slow_needs_ten_executions() -> None:
    got = measure(suite(1.0, 9.0, times=9))
    assert got == Speed((), (), ranked=0, compared=0, subjects=20)


def test_a_test_alone_in_its_report_is_not_slow() -> None:
    assert measure(history("alone", *[60.0] * 10)).slow == ()


def test_each_report_has_its_own_limit() -> None:
    got = measure(suite(1.0, 9.0) + suite(20.0, 30.0, artifact="junit-ui"))
    assert [slow.subject for slow in got.slow] == [subject("long", "junit-ui"), subject("long")]


def test_only_the_last_ten_executions_count() -> None:
    results = [r for r in suite(1.0, 1.0) if r.subject.name != "long"]
    assert measure(results + history("long", *[9.0] * 10, *[1.0] * 10)).slow == ()
    assert measure(results + history("long", *[1.0] * 10, *[9.0] * 10)).slow[0].median == 9.0


@pytest.mark.parametrize(
    ("before", "after", "slower"),
    [
        (1.0, 1.5, True),
        (1.0, 1.49, False),
        (0.2, 0.6, False),
        (0.0, 0.5, True),
        # The difference is 0.5 only without the error of the floating point.
        (0.1, 0.6, True),
        (4.0, 5.0, False),
        (2.0, 1.0, False),
    ],
)
def test_slower_test(before: float, after: float, slower: bool) -> None:
    got = measure(history("a", *[before] * 10, *[after] * 10))
    assert got.slower == ((Slower(subject("a"), before, after, at(19)),) if slower else ())
    assert got.compared == 1


def test_slower_needs_twenty_executions() -> None:
    got = measure(history("a", *[1.0] * 9, *[9.0] * 10))
    assert (got.slower, got.ranked, got.compared) == ((), 1, 0)


@pytest.mark.parametrize("status", [Status.FAILED, Status.SKIPPED])
def test_only_what_passed_counts(status: Status) -> None:
    left_out = [replace(r, run_id=r.run_id + 50, at=at(50)) for r in history("a", *[9.0] * 10)]
    results = history("a", *[1.0] * 10) + [replace(r, status=status) for r in left_out]
    got = measure(results)
    assert (got.slower, got.ranked, got.compared) == ((), 1, 0)


def test_unknown_duration_is_not_zero() -> None:
    got = measure(history("a", *[None] * 20) + history("b", *[1.0] * 9, None))
    assert (got.ranked, got.subjects) == (0, 1)


def test_order() -> None:
    slower = history("a", *[1.0] * 10, *[2.0] * 10) + history("c", *[1.0] * 10, *[4.0] * 10)
    slower += history("b", *[1.0] * 10, *[2.0] * 10)
    assert [s.subject.name for s in measure(slower).slower] == ["c", "a", "b"]
    slow = [r for n in range(60) for r in history(f"n{n:02}", *[1.0] * 10)]
    slow += history("y", *[5.0] * 10) + history("x", *[5.0] * 10) + history("z", *[7.0] * 10)
    assert [s.subject.name for s in measure(slow).slow] == ["z", "x", "y"]


results_of_a_few_tests = st.lists(
    st.builds(
        lambda name, run, seconds: replace(history(name, seconds)[0], run_id=run, at=at(run)),
        name=st.sampled_from("abc"),
        run=st.integers(1, 25),
        seconds=st.sampled_from([None, 0.0, 0.4, 0.5, 1.0, 9.0]),
    ),
    max_size=150,
)


@given(results_of_a_few_tests, st.randoms())
def test_order_of_the_input_does_not_change_the_result(
    results: list[Result], random: Random
) -> None:
    shuffled = list(results)
    random.shuffle(shuffled)
    assert measure(shuffled) == measure(results)


@given(results_of_a_few_tests)
def test_slow_is_always_above_its_limits(results: list[Result]) -> None:
    for slow in measure(results).slow:
        assert slow.median > slow.limit
        assert slow.median >= 0.5


@given(st.floats(0, 1e6), st.integers(0, 40))
def test_a_constant_duration_is_never_slower(seconds: float, times: int) -> None:
    assert measure(history("a", *[seconds] * times)).slower == ()


def test_one_long_execution_does_not_make_a_test_slow() -> None:
    results = [r for r in suite(1.0, 1.0) if r.subject.name != "long"]
    assert measure(results + history("long", *[1.0] * 9, 99.0)).slow == ()


def test_one_long_execution_does_not_hide_a_slower_test() -> None:
    got = measure(history("a", *[1.0] * 9, 99.0, *[2.0] * 10))
    assert got.slower == (Slower(subject("a"), 1.0, 2.0, at(19)),)


def test_slower_is_compared_only_with_the_ten_before() -> None:
    got = measure(history("a", *[9.0] * 10, *[1.0] * 10, *[2.0] * 10))
    assert got.slower == (Slower(subject("a"), 1.0, 2.0, at(29)),)


@pytest.mark.parametrize(
    "other",
    [
        Subject("me/app", "Nightly", "long", "junit"),
        Subject("me/other", "CI", "long", "junit"),
    ],
)
def test_the_same_artifact_elsewhere_is_another_report(other: Subject) -> None:
    results = suite(1.0, 9.0) + [
        replace(r, subject=replace(other, name=r.subject.name)) for r in suite(20.0, 30.0)
    ]
    assert [slow.subject for slow in measure(results).slow] == [other, subject("long")]
