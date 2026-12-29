"""Everything that the dashboard shows. Pure functions: the page decides nothing."""

import json
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256

from flakiness.detector import Detection, Finding, Kind, Rate, joined, rate
from flakiness.models import FailureMessage, Result, Status, Subject
from flakiness.speed import Slow, Slower, Speed

# Digits of the address of a test or a job.
KEY_LENGTH = 12
# Characters of a failure message.
MAX_MESSAGE = 2000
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
        tries = sum(run.failed_tries for run in finding.runs)
        return (
            f"Failed {tries} {'time' if tries == 1 else 'times'} inside runs where it then passed."
        )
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
