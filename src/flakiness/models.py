from dataclasses import dataclass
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
