"""Everything that the dashboard shows. Pure functions: the page decides nothing."""

import json
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from hashlib import sha256
from statistics import median

from flakiness.detector import Detection, Finding, Kind, Rate, joined, rate
from flakiness.models import FailureMessage, Result, Status, StoredRun, Subject
from flakiness.overview import History, Overview, overview
from flakiness.report.flaky import numbered_title
from flakiness.report.terminal import count
from flakiness.speed import Slow, Slower, Speed
from flakiness.trend import Week, monday

# Digits of the address of a test or a job.
KEY_LENGTH = 12
# Characters of a failure message.
MAX_MESSAGE = 2000
# Columns of the map of failures.
PATTERN_TRIES = 40
# Failures in one try that make the environment a suspect.
TOGETHER = 3
# Conclusions of a run on GitHub that are a failure.
FAILED = frozenset({"failure", "timed_out", "startup_failure"})
# What changes between two failures with the same cause: addresses, times, ports, ids.
CHANGES = re.compile(r"0x[0-9a-fA-F]+|\d+")


class State(StrEnum):
    """The first one that is true, in the order of attention."""

    FLAKY = "flaky"
    MAYBE = "maybe"
    FAILED = "failed"
    SLOWER = "slower"
    SLOW = "slow"
    HEALTHY = "healthy"


ATTENTION = {state: place for place, state in enumerate(State)}


class KeyCollision(Exception):
    """Two tests or jobs would have the same address."""


@dataclass(frozen=True, slots=True)
class MessageGroup:
    """Failures that said the same, and the newest one of them."""

    count: int
    run_id: int
    attempt: int
    text: str


@dataclass(frozen=True, slots=True)
class Item:
    """A test or a job, with what is known about it."""

    key: str
    subject: Subject
    state: State
    reason: str
    failures: Rate
    # One per attempt, the oldest first.
    results: tuple[Result, ...]
    finding: Finding | None
    slow: Slow | None
    slower: Slower | None
    messages: tuple[MessageGroup, ...]
    # Keys of the same test in other reports and browsers.
    siblings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Pattern:
    """How the failures of one workflow are spread: by test, or by try."""

    repository: str
    workflow: str
    # The newest ones, in order: a run and its attempt.
    tries: tuple[tuple[int, int], ...]
    # In each one of them.
    failures: tuple[int, ...]
    headline: str
    advice: str


@dataclass(frozen=True, slots=True)
class Pipeline:
    """How long a workflow takes when it passes."""

    repository: str
    workflow: str
    # The median of each week, or None.
    minutes: tuple[float | None, ...]


@dataclass(frozen=True, slots=True)
class Dashboard:
    tests: tuple[Item, ...]
    jobs: tuple[Item, ...]
    test_patterns: tuple[Pattern, ...]
    job_patterns: tuple[Pattern, ...]
    pipelines: tuple[Pipeline, ...]
    runs: tuple[StoredRun, ...]
    # How each one of them ended, in words.
    endings: tuple[str, ...]
    overview: Overview


def dashboard(
    tests: Sequence[Result],
    jobs: Sequence[Result],
    runs: Sequence[StoredRun],
    messages: Iterable[FailureMessage],
    history: History,
) -> Dashboard:
    seen = overview(tests, jobs, history)
    all_tests = items(tests, seen.tests, seen.speed, messages)
    all_jobs = items(jobs, seen.jobs, None, ())
    return Dashboard(
        tests=all_tests,
        jobs=all_jobs,
        test_patterns=patterns(all_tests, "test"),
        job_patterns=patterns(all_jobs, "job"),
        pipelines=pipelines(runs, seen.trend.weeks),
        runs=tuple(runs),
        endings=endings(runs, all_tests, all_jobs),
        overview=seen,
    )


def items(
    results: Iterable[Result],
    detection: Detection,
    speed: Speed | None,
    messages: Iterable[FailureMessage],
) -> tuple[Item, ...]:
    """Every test or job, the ones that need attention first."""
    by_subject: defaultdict[Subject, list[Result]] = defaultdict(list)
    for result in joined(results):
        by_subject[result.subject].append(result)
    keys = _keys(by_subject)
    siblings = _siblings(by_subject)
    said: defaultdict[Subject, list[FailureMessage]] = defaultdict(list)
    for message in messages:
        said[message.subject].append(message)
    findings = {finding.subject: finding for finding in detection.findings}
    slow = {test.subject: test for test in speed.slow} if speed else {}
    slower = {test.subject: test for test in speed.slower} if speed else {}

    def item(subject: Subject, history: Sequence[Result]) -> Item:
        ran = [r.status for r in history if r.status is not Status.SKIPPED]
        failures = rate(ran.count(Status.FAILED), len(ran), len(ran))
        facts = (findings.get(subject), slow.get(subject), slower.get(subject))
        state = _state(failures, *facts)
        return Item(
            key=keys[subject],
            subject=subject,
            state=state,
            reason=_reason(state, failures, *facts),
            failures=failures,
            results=tuple(history),
            finding=facts[0],
            slow=facts[1],
            slower=facts[2],
            messages=_groups(said[subject]),
            siblings=tuple(keys[other] for other in siblings[subject]),
        )

    return tuple(
        sorted(
            (item(subject, history) for subject, history in by_subject.items()),
            key=lambda i: (ATTENTION[i.state], -i.failures.count, i.subject),
        )
    )


def key(subject: Subject) -> str:
    """The same in every build, so that a saved link still works."""
    parts = [
        *(subject.repository, subject.workflow, subject.artifact, subject.suite),
        *(subject.class_name, subject.name, subject.project, subject.occurrence),
    ]
    return sha256(json.dumps(parts).encode()).hexdigest()[:KEY_LENGTH]


def _keys(subjects: Iterable[Subject]) -> dict[Subject, str]:
    keys: dict[Subject, str] = {}
    owners: dict[str, Subject] = {}
    for subject in subjects:
        keys[subject] = key(subject)
        if owners.setdefault(keys[subject], subject) != subject:
            raise KeyCollision(f"{subject} and {owners[keys[subject]]}")
    return keys


def _siblings(subjects: Iterable[Subject]) -> dict[Subject, tuple[Subject, ...]]:
    """The same test in other reports and browsers. A job has none."""

    def identity(subject: Subject) -> tuple[str, str, str, int]:
        group = subject.class_name or subject.suite
        return (subject.repository, group, subject.name, subject.occurrence)

    same: defaultdict[tuple[str, str, str, int], list[Subject]] = defaultdict(list)
    everyone = sorted(subjects)
    for subject in everyone:
        if subject.artifact:
            same[identity(subject)].append(subject)
    return {
        subject: tuple(other for other in same.get(identity(subject), []) if other != subject)
        for subject in everyone
    }


def _state(
    failures: Rate, finding: Finding | None, slow: Slow | None, slower: Slower | None
) -> State:
    if finding:
        return State.FLAKY if finding.kind is Kind.CONFIRMED else State.MAYBE
    if failures.count:
        return State.FAILED
    if slower:
        return State.SLOWER
    return State.SLOW if slow else State.HEALTHY


def _reason(
    state: State,
    failures: Rate,
    finding: Finding | None,
    slow: Slow | None,
    slower: Slower | None,
) -> str:
    total = failures.executions
    once = total == 1
    failed = f"Failed {'the only time it ran' if once else f'{failures.count} of {total} times'}"
    if finding and state is State.FLAKY:
        if any(run.failed for run in finding.runs):
            return f"{failed}, and passed in the same run, with the same code."
        tries = count(sum(run.failed_tries for run in finding.runs), "time")
        return f"Failed {tries} inside runs where it then passed."
    if state is State.MAYBE:
        return f"{failed}. The same code also passed in another run."
    if state is State.FAILED:
        return f"{failed}, and was never seen passing on the same code. It may be a real bug."
    if slower and state is State.SLOWER:
        return f"It took {slower.before:.2f} s and now takes {slower.after:.2f} s."
    if slow and state is State.SLOW:
        return (
            f"It takes {slow.median:.2f} s. Nearly all the tests of its report take less than"
            f" {slow.limit:.2f} s."
        )
    if not total:
        return "It was always skipped."
    return f"Passed {'the only time it ran' if once else f'all {total} times'}."


def _groups(messages: Iterable[FailureMessage]) -> tuple[MessageGroup, ...]:
    """The largest group first, then the newest."""
    groups: defaultdict[str, dict[tuple[int, int], str]] = defaultdict(dict)
    for message in messages:
        # Two files of one attempt are one failure.
        groups[CHANGES.sub("#", message.text)][message.run_id, message.attempt] = message.text
    found = []
    for texts in groups.values():
        run_id, attempt = newest = max(texts)
        text = texts[newest]
        if len(text) > MAX_MESSAGE:
            text = f"{text[:MAX_MESSAGE]}… (cut)"
        found.append(MessageGroup(len(texts), run_id, attempt, text))
    return tuple(sorted(found, key=lambda g: (-g.count, -g.run_id, -g.attempt, g.text)))


def patterns(items: Iterable[Item], noun: str) -> tuple[Pattern, ...]:
    """One per workflow, the one with the most failures first."""
    workflows: defaultdict[tuple[str, str], list[Item]] = defaultdict(list)
    for item in items:
        workflows[item.subject.repository, item.subject.workflow].append(item)
    found = [_pattern(*names, group, noun) for names, group in workflows.items()]
    return tuple(sorted(found, key=lambda p: (-sum(p.failures), p.repository, p.workflow)))


def _pattern(repository: str, workflow: str, items: Sequence[Item], noun: str) -> Pattern:
    everything = {(r.at, r.run_id, r.attempt) for item in items for r in item.results}
    tries = tuple((run, attempt) for _, run, attempt in sorted(everything)[-PATTERN_TRIES:])
    by_try = dict.fromkeys(tries, 0)
    by_item: list[tuple[int, Subject]] = []
    for item in items:
        failed = [
            (r.run_id, r.attempt)
            for r in item.results
            if r.status is Status.FAILED and (r.run_id, r.attempt) in by_try
        ]
        by_item.append((len(failed), item.subject))
        for one in failed:
            by_try[one] += 1
    failures = tuple(by_try.values())
    most, suspect = max(by_item, key=lambda pair: pair[0])
    headline, advice = _reading(failures, most, numbered_title(suspect), noun)
    if not any(failures):
        advice = _calm(
            [r for i in items for r in i.results if (r.run_id, r.attempt) in by_try], noun
        )
    return Pattern(repository, workflow, tries, failures, headline, advice)


def _calm(results: Sequence[Result], noun: str) -> str:
    """What the last tries were, when none of them ended in failure."""
    tries = len({(r.run_id, r.attempt) for r in results})
    last = "last try" if tries == 1 else f"last {tries} tries"
    if all(r.status is Status.SKIPPED for r in results):
        return f"Nothing ran in the {last}: everything was skipped."
    if retried := len({r.subject for r in results if r.failed_tries}):
        return f"But {count(retried, noun)} passed only after a failed try."
    return f"The {last} {'is' if tries == 1 else 'are'} clean."


def _reading(failures: Sequence[int], most: int, suspect: str, noun: str) -> tuple[str, str]:
    total = sum(failures)
    together = sum(number >= TOGETHER for number in failures)
    if not total:
        return "No failure lately", ""
    if together:
        tries = "1 try" if together == 1 else f"{together} tries"
        return (
            f"{tries} broke many {noun}s at once",
            "When many fail together, look at the environment before each one.",
        )
    if most > 1 and 2 * most >= total:
        advice = f"{suspect} has {most} of the last {total}. Start with it."
        return f"One {noun} causes most failures", advice
    return "Failures come one at a time", "Look at each one alone."


def endings(
    runs: Iterable[StoredRun], tests: Iterable[Item], jobs: Iterable[Item]
) -> tuple[str, ...]:
    """The headline of each run. Only GitHub knows that all of it passed."""
    found: defaultdict[int, tuple[list[list[Result]], list[list[Result]]]]
    found = defaultdict(lambda: ([], []))
    for place, group in enumerate((jobs, tests)):
        for item in group:
            by_run: defaultdict[int, list[Result]] = defaultdict(list)
            for result in item.results:
                by_run[result.run_id].append(result)
            for run_id, results in by_run.items():
                found[run_id][place].append(results)
    return tuple(_ending(run, *found[run.id]) for run in runs)


def _ending(
    run: StoredRun, jobs: Sequence[Sequence[Result]], tests: Sequence[Sequence[Result]]
) -> str:
    everything = [result for results in (*jobs, *tests) for result in results]
    if not everything:
        return "Nothing to compare in this run"
    last = run.attempts[-1].number if run.attempts else max(r.attempt for r in everything)
    conclusion = run.attempts[-1].conclusion if run.attempts else ""
    passed = conclusion == "success"
    # A job that was not repeated keeps its result, but not in a run that passed after it.
    # A test can be missing because its report is: then nobody knows how it ended.
    bad_jobs = sum(
        results[-1].status is Status.FAILED and (not passed or results[-1].attempt == last)
        for results in jobs
    )
    bad_tests = sum(
        results[-1].status is Status.FAILED and results[-1].attempt == last for results in tests
    )
    if bad_jobs or bad_tests:
        bad = count(bad_jobs, "job") if bad_jobs else count(bad_tests, "test")
        return f"{bad} ended in failure"
    failed = any(result.status is Status.FAILED for result in everything)
    if passed:
        if failed or any(a.conclusion in FAILED for a in run.attempts[:-1]):
            return f"Passed on try {last}, with the same code"
        if all(result.status is Status.SKIPPED for result in everything):
            return "Everything was skipped"
        return "Everything passed"
    if conclusion == "cancelled":
        return "Cancelled on GitHub"
    if conclusion in FAILED:
        where = "" if failed else ", but not in a job or test compared here"
        return f"Failed on GitHub{where}"
    return f"Ended as {conclusion.replace('_', ' ') or 'unknown'} on GitHub"


def pipelines(runs: Iterable[StoredRun], weeks: Sequence[Week]) -> tuple[Pipeline, ...]:
    """The workflows that passed at least once in these weeks."""
    minutes: defaultdict[tuple[str, str], defaultdict[date, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    starts = {week.start for week in weeks}
    for run in runs:
        for attempt in run.attempts:
            start = monday(attempt.started_at)
            if attempt.conclusion == "success" and start in starts:
                seconds = (attempt.updated_at - attempt.started_at).total_seconds()
                minutes[run.repository, run.workflow][start].append(seconds / 60)
    return tuple(
        Pipeline(*names, tuple(median(by[w.start]) if w.start in by else None for w in weeks))
        for names, by in sorted(minutes.items())
    )
