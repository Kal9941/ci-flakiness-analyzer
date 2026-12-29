"""Results of tests or jobs to flaky findings. Pure functions."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from itertools import pairwise

from flakiness.models import Result, Status, Subject

# With fewer executions a rate says nothing.
MIN_EXECUTIONS = 10

# Two files of one attempt are one result: the worst of them.
SEVERITY = {Status.SKIPPED: 0, Status.PASSED: 1, Status.FAILED: 2}


class Kind(StrEnum):
    # Failed and passed in the same run.
    CONFIRMED = "confirmed"
    # Failed and passed on the same code, in different runs.
    PROBABLE = "probable"


@dataclass(frozen=True, slots=True)
class Rate:
    count: int
    executions: int
    # None when there are too few executions.
    value: float | None


@dataclass(frozen=True, slots=True)
class RunEvidence:
    """The attempts of one run that failed and that passed."""

    run_id: int
    failed: tuple[int, ...]
    passed: tuple[int, ...]
    # Inside the attempts that passed, as the report tells.
    failed_tries: int


@dataclass(frozen=True, slots=True)
class CodeEvidence:
    """The runs of one git tree that failed and that passed."""

    tree: str
    failed: tuple[int, ...]
    passed: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Finding:
    subject: Subject
    kind: Kind
    runs: tuple[RunEvidence, ...]
    codes: tuple[CodeEvidence, ...]
    failures: Rate
    # Changes of result between consecutive executions, on the default branch.
    flips: Rate


@dataclass(frozen=True, slots=True)
class Detection:
    findings: tuple[Finding, ...]
    # How many tests or jobs were compared.
    subjects: int
    # The ones that failed and cannot be compared with a pass of the same code.
    failed_only: int


def detect(results: Iterable[Result]) -> Detection:
    by_subject: defaultdict[Subject, list[Result]] = defaultdict(list)
    for result in joined(results):
        by_subject[result.subject].append(result)
    findings: list[Finding] = []
    failed_only = 0
    for subject, history in by_subject.items():
        finding = _finding(subject, history)
        if finding is not None:
            findings.append(finding)
        elif any(r.status is Status.FAILED for r in history):
            failed_only += 1
    return Detection(tuple(sorted(findings, key=_order)), len(by_subject), failed_only)


def joined(results: Iterable[Result]) -> list[Result]:
    """One result per subject and attempt, by time."""
    joined: dict[tuple[Subject, int, int], Result] = {}
    for result in results:
        key = (result.subject, result.run_id, result.attempt)
        other = joined.setdefault(key, result)
        joined[key] = replace(
            result,
            status=max(result.status, other.status, key=SEVERITY.__getitem__),
            failed_tries=max(result.failed_tries, other.failed_tries),
            duration=max(
                (d for d in (result.duration, other.duration) if d is not None), default=None
            ),
        )
    return sorted(joined.values(), key=lambda r: (r.at, r.run_id, r.attempt))


def _finding(subject: Subject, history: Sequence[Result]) -> Finding | None:
    ran = [r for r in history if r.status is not Status.SKIPPED]
    runs = _run_evidence(ran)
    codes = _code_evidence(ran)
    if not runs and not codes:
        return None
    failed = sum(r.status is Status.FAILED for r in ran)
    default = [r.status for r in ran if r.on_default_branch]
    flips = sum(before is not after for before, after in pairwise(default))
    return Finding(
        subject=subject,
        kind=Kind.CONFIRMED if runs else Kind.PROBABLE,
        runs=runs,
        codes=codes,
        failures=_rate(failed, len(ran), len(ran)),
        flips=_rate(flips, len(default), len(default) - 1),
    )


def _run_evidence(ran: Iterable[Result]) -> tuple[RunEvidence, ...]:
    by_run: defaultdict[int, list[Result]] = defaultdict(list)
    for result in ran:
        by_run[result.run_id].append(result)
    evidence = []
    for run_id, results in sorted(by_run.items(), key=_last_failure):
        failed = tuple(r.attempt for r in results if r.status is Status.FAILED)
        passed = tuple(r.attempt for r in results if r.status is Status.PASSED)
        tries = sum(r.failed_tries for r in results if r.status is Status.PASSED)
        if passed and (failed or tries):
            evidence.append(RunEvidence(run_id, failed, passed, tries))
    return tuple(evidence)


def _code_evidence(ran: Iterable[Result]) -> tuple[CodeEvidence, ...]:
    by_tree: defaultdict[str, list[Result]] = defaultdict(list)
    for result in ran:
        if result.tree:
            by_tree[result.tree].append(result)
    evidence = []
    for tree, results in sorted(by_tree.items(), key=_last_failure):
        # A dictionary keeps the order by time, without repetition.
        failed = dict.fromkeys(r.run_id for r in results if r.status is Status.FAILED)
        passed = dict.fromkeys(r.run_id for r in results if r.status is Status.PASSED)
        if failed and passed and len(failed | passed) > 1:
            # A run that did both says more as a failure, unless every run did both.
            others = tuple(run for run in passed if run not in failed)
            evidence.append(CodeEvidence(tree, tuple(failed), others or tuple(passed)))
    return tuple(evidence)


def _last_failure(group: tuple[object, Sequence[Result]]) -> tuple[datetime, int]:
    """When it failed for the last time. A group with no failure is no evidence."""
    times = [(r.at, r.run_id) for r in group[1] if r.status is Status.FAILED or r.failed_tries]
    return max(times, default=(datetime.min.replace(tzinfo=UTC), 0))


def _rate(count: int, executions: int, possible: int) -> Rate:
    value = count / possible if executions >= MIN_EXECUTIONS else None
    return Rate(count, executions, value)


def _order(finding: Finding) -> tuple[bool, int, int, Subject]:
    evidence = len(finding.runs) + len(finding.codes)
    return (finding.kind is Kind.PROBABLE, -evidence, -finding.failures.count, finding.subject)
