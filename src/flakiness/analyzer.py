"""Executions to numbers. Pure functions."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from flakiness.models import Execution, Status


@dataclass(frozen=True, slots=True)
class Summary:
    total: int
    passed: int
    failed: int
    skipped: int
    without_duration: int
    failures: tuple[Execution, ...]
    slowest: tuple[Execution, ...]


def summarize(executions: Iterable[Execution], slowest: int = 10) -> Summary:
    ordered = sorted(executions, key=_order)
    count = Counter(e.status for e in ordered)
    ran = [e for e in ordered if e.status is not Status.SKIPPED]
    timed = [e for e in ran if e.duration is not None]
    # The sort is stable, so ties keep the order by name.
    ranking = sorted(timed, key=_duration, reverse=True)
    return Summary(
        total=len(ordered),
        passed=count[Status.PASSED],
        failed=count[Status.FAILED],
        skipped=count[Status.SKIPPED],
        without_duration=len(ran) - len(timed),
        failures=tuple(e for e in ordered if e.status is Status.FAILED),
        slowest=tuple(ranking[:slowest]),
    )


def _duration(execution: Execution) -> float:
    return execution.duration or 0.0


def _order(execution: Execution) -> tuple[str | float, ...]:
    """Every field takes part, so the input order never shows in the result."""
    e = execution
    duration = -1.0 if e.duration is None else e.duration
    message = (e.message is not None, e.message or "")
    return (
        e.suite,
        e.class_name,
        e.name,
        e.project,
        e.occurrence,
        e.status,
        duration,
        *message,
        e.failed_tries,
    )
