"""Results of tests to slow tests and tests that got slower. Pure functions."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from math import isclose
from statistics import median, quantiles

from flakiness.detector import MIN_EXECUTIONS, joined
from flakiness.models import Result, Status, Subject

# The newest executions, compared with as many before them.
WINDOW = 10
SLOW_PERCENTILE = 95
# A percentile always finds a test, even when all of them are fast.
MIN_SECONDS = 0.5
SLOWER_RATIO = 1.5


@dataclass(frozen=True, slots=True)
class Slow:
    subject: Subject
    median: float
    # The percentile of its report.
    limit: float
    # Its last execution: a test that was renamed or deleted stays here.
    last: datetime


@dataclass(frozen=True, slots=True)
class Slower:
    subject: Subject
    before: float
    after: float
    last: datetime


@dataclass(frozen=True, slots=True)
class Speed:
    slow: tuple[Slow, ...]
    slower: tuple[Slower, ...]
    # Tests with enough executions for each list, and tests with any duration.
    ranked: int
    compared: int
    subjects: int


def measure(results: Iterable[Result]) -> Speed:
    """Only what passed counts: a failure can stop early or wait for a timeout."""
    seconds: defaultdict[Subject, list[float]] = defaultdict(list)
    last: dict[Subject, datetime] = {}
    for result in joined(results):
        if result.status is Status.PASSED and result.duration is not None:
            seconds[result.subject].append(result.duration)
            last[result.subject] = result.at
    now = {s: median(d[-WINDOW:]) for s, d in seconds.items() if len(d) >= MIN_EXECUTIONS}
    compared = {s: d for s, d in seconds.items() if len(d) >= 2 * WINDOW}
    slower = [
        Slower(subject, before, now[subject], last[subject])
        for subject, durations in compared.items()
        if _is_slower(before := median(durations[-2 * WINDOW : -WINDOW]), now[subject])
    ]
    return Speed(
        slow=tuple(sorted(_slow(now, last), key=lambda s: (-s.median, s.subject))),
        slower=tuple(sorted(slower, key=lambda s: (s.before - s.after, s.subject))),
        ranked=len(now),
        compared=len(compared),
        subjects=len(seconds),
    )


def _slow(medians: dict[Subject, float], last: dict[Subject, datetime]) -> Iterable[Slow]:
    reports: defaultdict[tuple[str, str, str], list[Subject]] = defaultdict(list)
    for subject in medians:
        reports[subject.repository, subject.workflow, subject.artifact].append(subject)
    for subjects in reports.values():
        if len(subjects) < 2:
            continue
        percentiles = quantiles((medians[s] for s in subjects), n=100, method="inclusive")
        limit = percentiles[SLOW_PERCENTILE - 1]
        for subject in subjects:
            seconds = medians[subject]
            if seconds >= MIN_SECONDS and seconds > limit and not isclose(seconds, limit):
                yield Slow(subject, seconds, limit, last[subject])


def _is_slower(before: float, after: float) -> bool:
    return _at_least(after, SLOWER_RATIO * before) and _at_least(after - before, MIN_SECONDS)


def _at_least(value: float, minimum: float) -> bool:
    return value >= minimum or isclose(value, minimum)
