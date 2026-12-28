from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Status(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class Execution:
    """One result of one test."""

    suite: str
    class_name: str
    name: str
    status: Status
    duration: float | None
    message: str | None
    # Playwright only: the browser or device.
    project: str = ""
    # Which one, when the same test appears more than once in a report.
    occurrence: int = 1


@dataclass(frozen=True, slots=True)
class Report:
    """One file of results."""

    executions: tuple[Execution, ...]
    reported_at: datetime | None
    sha256: str
