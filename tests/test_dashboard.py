from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from random import Random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from flakiness.dashboard import Item, KeyCollision, MessageGroup, State, items, key
from flakiness.detector import Rate, detect
from flakiness.models import FailureMessage, Result, Status, Subject
from flakiness.speed import measure

START = datetime(2026, 12, 1, tzinfo=UTC)
STATUS = {"P": Status.PASSED, "F": Status.FAILED, "S": Status.SKIPPED}
TEST = Subject("me/app", "CI", "pays", "junit", "s", "Checkout")


def history(
    subject: Subject,
    statuses: str,
    *,
    seconds: Sequence[float] = (),
    tree: str = "",
    retried: bool = False,
    tries: int = 0,
) -> list[Result]:
    """One result per hour, each in a run of its own unless they are attempts of run 1."""
    return [
        Result(
            subject,
            1 if retried else number,
            number if retried else 1,
            tree or f"t{1 if retried else number}",
            True,
            START + timedelta(hours=number),
            STATUS[status],
            tries,
            seconds[number - 1] if seconds else 0.1,
        )
        for number, status in enumerate(statuses, 1)
    ]


def built(results: Sequence[Result], messages: Sequence[FailureMessage] = ()) -> tuple[Item, ...]:
    return items(results, detect(results), measure(results), messages)


def named(name: str) -> Subject:
    return replace(TEST, name=name)


SUITE = [r for n in range(19) for r in history(named(f"usual {n}"), "P" * 20)]


@pytest.mark.parametrize(
    ("results", "state", "reason"),
    [
        (
            history(TEST, "FPP", retried=True),
            State.FLAKY,
            "Failed 1 of 3 times, and passed in the same run, with the same code.",
        ),
        (
            history(TEST, "P", tries=2),
            State.FLAKY,
            "Failed 2 times inside runs where it then passed.",
        ),
        (
            history(TEST, "P", tries=1),
            State.FLAKY,
            "Failed 1 time inside runs where it then passed.",
        ),
        (
            history(TEST, "PF", tree="t"),
            State.MAYBE,
            "Failed 1 of 2 times. The same code also passed in another run.",
        ),
        (
            history(TEST, "PFS"),
            State.FAILED,
            "Failed 1 of 2 times, and was never seen passing on the same code. "
            "It may be a real bug.",
        ),
        (
            history(TEST, "F"),
            State.FAILED,
            "Failed the only time it ran, and was never seen passing on the same code. "
            "It may be a real bug.",
        ),
        (
            history(TEST, "P" * 20, seconds=[1.0] * 10 + [2.0] * 10),
            State.SLOWER,
            "It took 1.00 s and now takes 2.00 s.",
        ),
        (
            history(TEST, "P" * 20, seconds=[9.0] * 20) + SUITE,
            State.SLOW,
            "It takes 9.00 s. Nearly all the tests of its report take less than 0.55 s.",
        ),
        (history(TEST, "PPS"), State.HEALTHY, "Passed all 2 times."),
        (history(TEST, "P"), State.HEALTHY, "Passed the only time it ran."),
        (history(TEST, "SS"), State.HEALTHY, "It was always skipped."),
    ],
)
def test_state_and_reason(results: list[Result], state: State, reason: str) -> None:
    first = built(results)[0]
    assert (first.subject, first.state, first.reason) == (TEST, state, reason)


def test_failures_elsewhere_are_not_told_as_failures_of_the_same_run() -> None:
    failed = [replace(r, run_id=50 + r.run_id, tree="x") for r in history(TEST, "FF")]
    (item,) = built([*history(TEST, "P", tries=1), *failed])
    assert item.reason == "Failed 1 time inside runs where it then passed."
    assert item.failures == Rate(2, 3, None)


def test_flaky_comes_before_slow() -> None:
    slow = history(TEST, "FP" + "P" * 18, seconds=[9.0] * 20, retried=True)
    first = built([*slow, *SUITE])[0]
    assert (first.state, first.slow is not None) == (State.FLAKY, True)


def test_what_needs_attention_comes_first() -> None:
    results = [
        *history(named("healthy"), "PP"),
        *history(named("b failed"), "F"),
        *history(named("a failed"), "F"),
        *history(named("failed twice"), "FF"),
        *history(named("maybe"), "PF", tree="t"),
        *history(named("flaky"), "FP", retried=True),
    ]
    assert [item.subject.name for item in built(results)] == [
        *("flaky", "maybe", "failed twice", "a failed", "b failed", "healthy")
    ]


def test_results_are_in_order_and_one_per_attempt() -> None:
    results = history(TEST, "PF")
    (item,) = built([*reversed(results), replace(results[0], status=Status.SKIPPED)])
    assert item.results == tuple(results)


def test_key_is_the_same_in_the_next_build() -> None:
    assert key(TEST) == "afd7a655ee61"
    others = [
        *(replace(TEST, project="firefox"), replace(TEST, occurrence=2)),
        *(replace(TEST, suite="", class_name="s"), replace(TEST, suite="s", class_name="")),
    ]
    assert len({key(subject) for subject in (TEST, *others)}) == 5


def test_two_subjects_with_one_key_stop_the_build(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("flakiness.dashboard.key", lambda subject: "same")
    with pytest.raises(KeyCollision):
        built([*history(TEST, "P"), *history(named("other"), "P")])


def test_messages_are_grouped_by_what_does_not_change() -> None:
    def message(run: int, text: str) -> FailureMessage:
        return FailureMessage(TEST, run, 1, text)

    messages = [
        message(1, "timeout 30s at 0x7f"),
        message(2, "refused"),
        message(3, "timeout 45s at 0x9a"),
        # Two files of one attempt say it twice.
        message(3, "timeout 45s at 0x9a"),
        message(4, "x" * 2500),
        FailureMessage(named("other"), 1, 1, "timeout 1s at 0x1"),
    ]
    first = built([*history(TEST, "FFFF")], messages)[0]
    assert first.messages == (
        MessageGroup(2, 3, 1, "timeout 45s at 0x9a"),
        MessageGroup(1, 4, 1, "x" * 2000 + "… (cut)"),
        MessageGroup(1, 2, 1, "refused"),
    )


def test_the_same_test_elsewhere() -> None:
    chrome, firefox = replace(TEST, project="chrome"), replace(TEST, project="firefox")
    other = replace(TEST, class_name="Login")
    # With no class, the suite tells two tests with one name apart.
    one, two = (replace(TEST, class_name="", suite=suite) for suite in ("a", "b"))
    results = [r for s in (chrome, firefox, other, one, two) for r in history(s, "P")]
    siblings = {item.subject: item.siblings for item in built(results)}
    assert siblings == {
        **{chrome: (key(firefox),), firefox: (key(chrome),)},
        **{other: (), one: (), two: ()},
    }


def test_jobs_have_no_sibling() -> None:
    jobs = [r for w in ("CI", "Nightly") for r in history(Subject("me/app", w, "test"), "P")]
    assert [item.siblings for item in items(jobs, detect(jobs), None, [])] == [(), ()]


results_of_tests = st.lists(
    st.builds(
        lambda name, run, attempt, status, tree, tries: Result(
            *(named(name), run, attempt, tree, True, START + timedelta(hours=run)),
            *(STATUS[status], tries if status == "P" else 0, 1.0),
        ),
        st.sampled_from("abc"),
        st.integers(1, 6),
        st.integers(1, 3),
        st.sampled_from("PPFS"),
        st.sampled_from(["t", "u"]),
        st.integers(0, 1),
    ),
    max_size=40,
)


@given(results_of_tests, st.randoms(use_true_random=False))
def test_the_order_of_the_input_does_not_matter(results: list[Result], random: Random) -> None:
    unique = list({(r.subject, r.run_id, r.attempt): r for r in results}.values())
    shuffled = random.sample(unique, len(unique))
    assert built(shuffled) == built(unique)


@given(results_of_tests)
def test_states_agree_with_the_detector(results: list[Result]) -> None:
    detection, got = detect(results), built(results)
    states = [item.state for item in got]
    assert states.count(State.FLAKY) + states.count(State.MAYBE) == len(detection.findings)
    assert states.count(State.FAILED) == detection.failed_only
    calm = (State.HEALTHY, State.SLOW, State.SLOWER)
    assert not [item for item in got if item.failures.count and item.state in calm]
