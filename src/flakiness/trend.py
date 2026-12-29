"""Results of tests and jobs to the failure rate of each week. Pure functions."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from flakiness.detector import Rate, joined, rate
from flakiness.models import Result, Status

WEEKS = 12


@dataclass(frozen=True, slots=True)
class Week:
    # A Monday, in UTC.
    start: date
    tests: Rate
    jobs: Rate


@dataclass(frozen=True, slots=True)
class Trend:
    # The last ones, without a gap: a week with no result has no execution.
    weeks: tuple[Week, ...]
    # The whole history, also what is older than the weeks above.
    tests: Rate
    jobs: Rate
    first: datetime | None
    last: datetime | None


def weekly(tests: Iterable[Result], jobs: Iterable[Result]) -> Trend:
    """Up to the week of the newest result, not of today: same history, same trend."""
    ran_tests, ran_jobs = _ran(tests), _ran(jobs)
    times = [result.at for result in (*ran_tests, *ran_jobs)]
    return Trend(
        weeks=_weeks(_by_week(ran_tests), _by_week(ran_jobs)),
        tests=_failures(ran_tests),
        jobs=_failures(ran_jobs),
        first=min(times, default=None),
        last=max(times, default=None),
    )


def _ran(results: Iterable[Result]) -> list[Result]:
    return [result for result in joined(results) if result.status is not Status.SKIPPED]


def _by_week(results: Iterable[Result]) -> defaultdict[date, list[Result]]:
    weeks: defaultdict[date, list[Result]] = defaultdict(list)
    for result in results:
        weeks[monday(result.at)].append(result)
    return weeks


def monday(time: datetime) -> date:
    """The first day of its week, in UTC."""
    day = time.astimezone(UTC).date()
    return day - timedelta(days=day.weekday())


def _weeks(
    tests: Mapping[date, list[Result]], jobs: Mapping[date, list[Result]]
) -> tuple[Week, ...]:
    starts = tests.keys() | jobs.keys()
    if not starts:
        return ()
    newest = max(starts)
    listed = min(WEEKS, (newest - min(starts)).days // 7 + 1)
    return tuple(
        Week(start, _failures(tests.get(start, [])), _failures(jobs.get(start, [])))
        for start in (newest - timedelta(weeks=n) for n in reversed(range(listed)))
    )


def _failures(ran: list[Result]) -> Rate:
    return rate(sum(r.status is Status.FAILED for r in ran), len(ran), len(ran))
