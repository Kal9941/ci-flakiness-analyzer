from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from random import Random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from flakiness.dashboard import (
    Dashboard,
    Item,
    KeyCollision,
    MessageGroup,
    Pipeline,
    State,
    dashboard,
    items,
    key,
    patterns,
    pipelines,
)
from flakiness.detector import Rate, detect
from flakiness.models import Attempt, FailureMessage, Result, Status, StoredRun, Subject
from flakiness.overview import History, overview
from flakiness.speed import measure
from flakiness.trend import Week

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


def grid(*rows: str) -> list[Result]:
    """One row per job and one column per run. A dot did not run."""
    return [
        Result(
            *(Subject("me/app", "CI", f"job {row}"), run, 1, f"t{run}", True),
            *(START + timedelta(hours=run), STATUS[status]),
        )
        for row, statuses in enumerate(rows)
        for run, status in enumerate(statuses)
        if status != "."
    ]


def of_jobs(results: Sequence[Result]) -> tuple[Item, ...]:
    return items(results, detect(results), None, [])


@pytest.mark.parametrize(
    ("rows", "headline", "advice"),
    [
        (("PPP", "PSP"), "No failure lately", "The last 3 tries are clean."),
        (("P", "P"), "No failure lately", "The last try is clean."),
        (
            ("FP", "FP", "FP", "PP"),
            "1 try broke many jobs at once",
            "When many fail together, look at the environment before each one.",
        ),
        (
            ("FF", "FF", "FF"),
            "2 tries broke many jobs at once",
            "When many fail together, look at the environment before each one.",
        ),
        (
            ("FFPP", "PPFF", "PPPP"),
            "One job causes most failures",
            "job 0 has 2 of the last 4. Start with it.",
        ),
        (("FFPPP", "PPFFF"), "One job causes most failures", None),
        (("FFPPP", "PPFPP", "PPPFP", "PPPPF"), "Failures come one at a time", None),
        (("FP", "FP"), "Failures come one at a time", "Look at each one alone."),
        (("FP", "PP"), "Failures come one at a time", "Look at each one alone."),
    ],
)
def test_pattern(rows: tuple[str, ...], headline: str, advice: str | None) -> None:
    (pattern,) = patterns(of_jobs(grid(*rows)), "job")
    assert pattern.headline == headline
    assert advice in (None, pattern.advice)


def test_pattern_of_tests_names_the_test() -> None:
    results = history(TEST, "FF")
    (pattern,) = patterns(built(results), "test")
    assert (pattern.headline, pattern.advice) == (
        "One test causes most failures",
        "s > Checkout > pays has 2 of the last 2. Start with it.",
    )


def test_pattern_counts_only_the_newest_tries() -> None:
    (pattern,) = patterns(of_jobs(grid("FFFFFF" + "P" * 39, "." * 44 + "F")), "job")
    assert pattern.tries == tuple((run, 1) for run in range(5, 45))
    assert pattern.failures == (1, *[0] * 38, 1)


def test_pattern_with_the_most_failures_comes_first() -> None:
    other = [replace(r, subject=replace(r.subject, workflow="Nightly")) for r in grid("FF")]
    calm = [replace(r, subject=replace(r.subject, workflow="A")) for r in grid("PP")]
    found = patterns(of_jobs([*grid("FP"), *other, *calm]), "job")
    assert [p.workflow for p in found] == ["Nightly", "CI", "A"]


def run(number: int, workflow: str, *attempts: tuple[str, float]) -> StoredRun:
    """Each attempt has a conclusion and how many minutes it took."""
    at = START + timedelta(days=number)
    return StoredRun(
        *(number, "me/app", workflow, "push", "main", at),
        tuple(
            Attempt(n, conclusion, at, at + timedelta(minutes=minutes))
            for n, (conclusion, minutes) in enumerate(attempts, 1)
        ),
    )


def test_pipelines_have_the_median_of_the_attempts_that_passed() -> None:
    none = Rate(0, 0, None)
    # START is a Tuesday.
    weeks = [Week(date(2026, 11, 30) + timedelta(weeks=n), none, none) for n in range(3)]
    runs = [
        run(0, "CI", ("failure", 99), ("success", 4)),
        run(1, "CI", ("success", 6)),
        run(13, "CI", ("success", 1.5)),
        run(0, "Nightly", ("success", 30)),
        run(1, "Broken", ("failure", 1)),
        # Before the first week.
        run(-9, "CI", ("success", 99)),
    ]
    assert pipelines(runs, weeks) == (
        Pipeline("me/app", "CI", (5.0, None, 1.5)),
        Pipeline("me/app", "Nightly", (30.0, None, None)),
    )


def test_dashboard_has_the_same_findings_as_the_report() -> None:
    tests, jobs = history(TEST, "FP", retried=True), grid("FP", "PP")
    past = History(2)
    got = dashboard(tests, jobs, [run(1, "CI", ("success", 1))], [], past)
    assert got.overview == overview(tests, jobs, past)
    assert [i.state for i in got.tests] == [State.FLAKY]
    assert [i.state for i in got.jobs] == [State.FAILED, State.HEALTHY]
    assert got.test_patterns == patterns(got.tests, "test")
    assert got.job_patterns == patterns(got.jobs, "job")
    assert (len(got.runs), len(got.pipelines)) == (1, 1)


def test_dashboard_of_an_empty_history() -> None:
    got = dashboard([], [], [], [], History(0))
    empty = (got.tests, got.jobs, got.test_patterns, got.job_patterns, got.pipelines, got.runs)
    assert empty == ((),) * 6


JOB = Subject("me/app", "CI", "build")
OTHER = replace(JOB, name="e2e")


def ended(results: Sequence[Result], *conclusions: str) -> str:
    """The headline of run 1, whose attempts ended like this on GitHub."""
    attempts = [Attempt(n, c, START, START) for n, c in enumerate(conclusions, 1)]
    run = StoredRun(1, "me/app", "CI", "push", "main", START, tuple(attempts))
    tests = [r for r in results if r.subject.artifact]
    jobs = [r for r in results if not r.subject.artifact]
    built: Dashboard = dashboard(tests, jobs, [run], [], History(1))
    return built.endings[0]


def tried(subject: Subject, statuses: str) -> list[Result]:
    return history(subject, statuses, retried=True)


@pytest.mark.parametrize(
    ("results", "conclusions", "headline"),
    [
        (tried(JOB, "P"), ["success"], "Everything passed"),
        (tried(JOB, "S"), ["success"], "Everything was skipped"),
        (tried(JOB, "FP"), ["failure", "success"], "Passed on try 2, with the same code"),
        # The failure was in a job that is not compared.
        (tried(JOB, "PP"), ["failure", "success"], "Passed on try 2, with the same code"),
        (tried(JOB, "F") + tried(OTHER, "F"), ["failure"], "2 jobs ended in failure"),
        # Only the first job was tried again.
        (tried(JOB, "FP") + tried(OTHER, "F"), ["failure"] * 2, "1 job ended in failure"),
        (tried(JOB, "P") + tried(TEST, "F"), ["failure"], "1 test ended in failure"),
        # The run does not depend on it.
        (tried(JOB, "F"), ["success"], "1 job ended in failure"),
        # The second try left no report.
        (
            tried(JOB, "FP") + tried(TEST, "F"),
            ["failure", "success"],
            "Passed on try 2, with the same code",
        ),
        (tried(JOB, "P") + tried(OTHER, "S"), ["cancelled"], "Cancelled on GitHub"),
        (tried(JOB, "FS"), ["failure", "cancelled"], "Cancelled on GitHub"),
        (tried(JOB, "P"), ["failure"], "Failed on GitHub, but not in a job or test compared here"),
        (
            tried(JOB, "P"),
            ["startup_failure"],
            "Failed on GitHub, but not in a job or test compared here",
        ),
        (tried(JOB, "FP") + tried(TEST, "F"), ["failure"] * 2, "Failed on GitHub"),
        (tried(JOB, "P"), ["action_required"], "Ended as action required on GitHub"),
        ([], ["failure"], "Nothing to compare in this run"),
    ],
)
def test_headline_of_a_run(results: list[Result], conclusions: list[str], headline: str) -> None:
    assert ended(results, *conclusions) == headline


@pytest.mark.parametrize(
    ("results", "advice"),
    [
        (history(TEST, "PP"), "The last 2 tries are clean."),
        (history(TEST, "PP", tries=2), "But 1 test passed only after a failed try."),
        (history(TEST, "SS"), "Nothing ran in the last 2 tries: everything was skipped."),
        (history(TEST, "S"), "Nothing ran in the last try: everything was skipped."),
    ],
)
def test_pattern_without_failures_says_what_happened(results: list[Result], advice: str) -> None:
    (pattern,) = patterns(built(results), "test")
    assert (pattern.headline, pattern.advice) == ("No failure lately", advice)
