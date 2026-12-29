from dataclasses import replace
from datetime import UTC, datetime, timedelta
from random import Random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from flakiness.detector import (
    CodeEvidence,
    Detection,
    Finding,
    Kind,
    Rate,
    RunEvidence,
    detect,
    joined,
)
from flakiness.models import Result, Status, Subject

TEST = Subject("me/app", "CI", "pays")
START = datetime(2026, 12, 1, tzinfo=UTC)
STATUS = {"P": Status.PASSED, "F": Status.FAILED, "S": Status.SKIPPED}


def result(
    run: int, status: str, attempt: int = 1, tree: str = "", *, main: bool = True, tries: int = 0
) -> Result:
    """The tree is the one of the run alone, unless it is given."""
    at = START + timedelta(hours=run, minutes=attempt)
    return Result(TEST, run, attempt, tree or f"t{run}", main, at, STATUS[status], tries)


def only(*results: Result) -> Finding:
    (finding,) = detect(results).findings
    return finding


@pytest.mark.parametrize(
    ("statuses", "failed", "passed"),
    [("FP", (1,), (2,)), ("PFP", (2,), (1, 3)), ("FSP", (1,), (3,))],
)
def test_attempts_of_a_run_confirm(
    statuses: str, failed: tuple[int, ...], passed: tuple[int, ...]
) -> None:
    got = only(*(result(1, status, number) for number, status in enumerate(statuses, 1)))
    assert (got.subject, got.kind, got.codes) == (TEST, Kind.CONFIRMED, ())
    assert got.runs == (RunEvidence(1, failed, passed, 0),)


def test_failed_tries_inside_an_attempt_confirm() -> None:
    got = only(result(1, "P", tries=2))
    assert (got.kind, got.runs) == (Kind.CONFIRMED, (RunEvidence(1, (), (1,), 2),))
    assert got.failures == Rate(0, 1, None)


def test_two_runs_of_the_same_code_are_probable() -> None:
    got = only(result(1, "P", tree="t"), result(2, "F", tree="t"), result(3, "P", tree="u"))
    assert (got.kind, got.runs) == (Kind.PROBABLE, ())
    assert got.codes == (CodeEvidence("t", (2,), (1,)),)


def test_both_kinds_of_evidence_are_kept() -> None:
    got = only(result(1, "P", tree="t"), result(2, "F", 1, "t"), result(2, "P", 2, "t"))
    assert got.kind is Kind.CONFIRMED
    assert got.runs == (RunEvidence(2, (1,), (2,), 0),)
    assert got.codes == (CodeEvidence("t", (2,), (1,)),)


def test_two_runs_that_both_failed_and_passed_are_evidence_of_the_code_too() -> None:
    results = [result(run, s, n, "t") for run in (1, 2) for n, s in ((1, "F"), (2, "P"))]
    assert only(*results).codes == (CodeEvidence("t", (1, 2), (1, 2)),)


@pytest.mark.parametrize(
    "results",
    [
        [result(1, "F", tree="t"), result(2, "P", tree="u")],
        [result(1, "F", 1), result(1, "F", 2)],
        [result(1, "F", 1), result(1, "S", 2)],
        # Two files of one attempt are one result.
        [result(1, "F"), result(1, "P")],
        [
            result(1, "F", tree="t"),
            replace(result(2, "P", tree="t"), subject=replace(TEST, workflow="Nightly")),
        ],
        # A run with no known tree.
        [replace(result(1, "F"), tree=""), replace(result(2, "P"), tree="")],
    ],
)
def test_no_evidence(results: list[Result]) -> None:
    got = detect(results)
    assert (got.findings, got.failed_only) == ((), 1)


def test_rates_need_ten_executions() -> None:
    first = [result(1, "F", 1), result(1, "P", 2)]
    nine = only(*first, *(result(n, "P") for n in range(2, 9)), result(20, "S"))
    assert (nine.failures, nine.flips) == (Rate(1, 9, None), Rate(1, 9, None))
    ten = only(*first, *(result(n, "P") for n in range(2, 10)), result(20, "S"))
    assert ten.failures == Rate(1, 10, 0.1)
    assert ten.flips == Rate(1, 10, 1 / 9)


def test_flips_are_ordered_by_time_and_only_on_the_default_branch() -> None:
    results = [result(1, "P"), result(2, "F", 1), result(2, "P", 2)]
    results += [result(n, "P") for n in range(3, 10)]
    got = only(*reversed(results), result(5, "F", 9, main=False), result(30, "F", main=False))
    assert got.flips == Rate(2, 10, 2 / 9)
    assert got.failures == Rate(3, 12, 0.25)


def test_flips_follow_the_time_and_not_the_number_of_the_run() -> None:
    # Run 1 was created first and ran in the middle of the others.
    late = [replace(result(1, s, n), at=result(5, s, n).at) for n, s in ((3, "F"), (4, "P"))]
    got = only(*late, *(result(n, "P") for n in range(2, 10)))
    assert got.flips == Rate(2, 10, 2 / 9)


@pytest.mark.parametrize("statuses", ["PS", "SP"])
def test_a_skip_in_another_file_does_not_hide_the_pass(statuses: str) -> None:
    got = only(result(1, "F", 1), *(result(1, s, 2) for s in statuses))
    assert got.runs == (RunEvidence(1, (1,), (2,), 0),)


def test_evidence_is_ordered_by_the_last_failure() -> None:
    codes = [result(1, "F", tree="a"), result(2, "P", tree="a")]
    codes += [result(3, "F", tree="b"), result(4, "P", tree="b"), result(9, "F", tree="a")]
    assert [code.tree for code in only(*codes).codes] == ["b", "a"]
    runs = [result(1, "F", 1), result(1, "P", 2), result(2, "F", 1), result(2, "P", 2)]
    again = replace(result(1, "F", 3), at=result(9, "F").at)
    assert [run.run_id for run in only(*runs, again).runs] == [2, 1]


def test_order_of_the_findings() -> None:
    def named(name: str, *results: Result) -> list[Result]:
        return [replace(r, subject=replace(TEST, name=name)) for r in results]

    flaky = (result(1, "F", 1), result(1, "P", 2))
    got = detect(
        [
            *named("a-probable", result(1, "F", tree="t"), result(2, "P", tree="t")),
            *named("b-once", *flaky),
            *named("c-once-and-broken", *flaky, result(9, "F")),
            *named("d-twice", *flaky, result(3, "F", 1), result(3, "P", 2)),
            *named("a-once", *flaky),
            *named("stable", result(1, "P")),
            *named("broken", result(1, "F")),
        ]
    )
    names = [f.subject.name for f in got.findings]
    assert names == ["d-twice", "c-once-and-broken", "a-once", "b-once", "a-probable"]
    assert (got.subjects, got.failed_only) == (7, 1)


def test_nothing() -> None:
    assert detect([]) == Detection((), 0, 0)


results_of_a_few_runs = st.lists(
    st.builds(
        lambda name, run, attempt, status, tries: replace(
            result(run, status, attempt, f"t{run % 3}", main=run % 2 == 0, tries=tries),
            subject=replace(TEST, name=name),
        ),
        name=st.sampled_from("ab"),
        run=st.integers(1, 8),
        attempt=st.integers(1, 3),
        status=st.sampled_from("PFS"),
        tries=st.integers(0, 1),
    ),
    max_size=60,
)


@given(results_of_a_few_runs, st.randoms())
def test_order_and_repetition_do_not_change_the_findings(
    results: list[Result], random: Random
) -> None:
    shuffled = results + results
    random.shuffle(shuffled)
    assert detect(shuffled) == detect(results)


@given(results_of_a_few_runs)
def test_what_never_failed_is_never_flaky(results: list[Result]) -> None:
    failed = {r.subject for r in results if r.status is Status.FAILED or r.failed_tries}
    assert {f.subject for f in detect(results).findings} <= failed


@given(results_of_a_few_runs)
def test_rates_stay_between_zero_and_one(results: list[Result]) -> None:
    for finding in detect(results).findings:
        for rate in (finding.failures, finding.flips):
            assert (rate.value is None) == (rate.executions < 10)
            assert rate.value is None or 0 <= rate.value <= 1


@pytest.mark.parametrize(
    ("durations", "longest"),
    [((1.0, None, 2.0), 2.0), ((2.0, 1.0, None), 2.0), ((None, None), None), ((0.0, None), 0.0)],
)
def test_joined_results_keep_the_longest_duration(
    durations: tuple[float | None, ...], longest: float | None
) -> None:
    (got,) = joined(replace(result(1, "P"), duration=duration) for duration in durations)
    assert got.duration == longest
