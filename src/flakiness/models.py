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
    # Tries that failed before it passed, when the report tells them.
    failed_tries: int = 0


@dataclass(frozen=True, slots=True)
class Report:
    """One file of results."""

    executions: tuple[Execution, ...]
    reported_at: datetime | None
    sha256: str


@dataclass(frozen=True, slots=True)
class Repository:
    # It stays when the repository is renamed or moved to another owner.
    id: int
    name: str
    default_branch: str


@dataclass(frozen=True, slots=True)
class Attempt:
    """One try of a run. Its times are aware and in UTC, as in every record below."""

    number: int
    conclusion: str
    started_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class Run:
    """One run of a workflow. "Same code" is the tree: a squash merge changes the commit."""

    id: int
    repository: str
    workflow: str
    event: str
    branch: str
    commit: str
    tree: str
    created_at: datetime
    last_attempt: Attempt


@dataclass(frozen=True, slots=True)
class StoredRun:
    """What the history knows about a run, with all its attempts in order."""

    id: int
    repository: str
    workflow: str
    event: str
    branch: str
    created_at: datetime
    attempts: tuple[Attempt, ...]


@dataclass(frozen=True, slots=True)
class Job:
    id: int
    attempt: int
    name: str
    conclusion: str
    started_at: datetime
    completed_at: datetime | None


@dataclass(frozen=True, slots=True)
class Artifact:
    id: int
    run_id: int
    name: str
    size: int
    created_at: datetime
    expired: bool


class ArtifactState(StrEnum):
    STORED = "stored"
    EXPIRED = "expired"
    UNUSABLE = "unusable"


@dataclass(frozen=True, slots=True, order=True)
class Subject:
    """What can be flaky: a test, or a job, which has only the first three."""

    repository: str
    workflow: str
    name: str
    artifact: str = ""
    suite: str = ""
    class_name: str = ""
    project: str = ""
    occurrence: int = 1


@dataclass(frozen=True, slots=True)
class Result:
    """How a test or a job ended in one attempt of one run."""

    subject: Subject
    run_id: int
    attempt: int
    tree: str
    # False in a pull request, whatever the name of its branch.
    on_default_branch: bool
    # The start of the attempt.
    at: datetime
    status: Status
    failed_tries: int = 0
    # In seconds.
    duration: float | None = None


@dataclass(frozen=True, slots=True)
class FailureMessage:
    """What a test said when it failed."""

    subject: Subject
    run_id: int
    attempt: int
    text: str
