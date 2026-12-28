"""Flaky findings to plain text."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from flakiness.detector import CodeEvidence, Detection, Finding, Kind, Rate, RunEvidence
from flakiness.report.terminal import count, printable, title

# Lines of evidence of each kind in one finding.
MAX_EVIDENCE = 5
# Runs named in one line.
MAX_RUNS = 3


@dataclass(frozen=True, slots=True)
class History:
    """What was read, and what was left out."""

    runs: int
    ignored_jobs: int = 0
    imported_reports: int = 0


def render_flaky(tests: Detection, jobs: Detection, history: History) -> str:
    sections = [list(_summary(tests, jobs, history))]
    if history.runs:
        sections += [list(_findings("tests", tests)), list(_findings("jobs", jobs))]
    if tests.failed_only or jobs.failed_only:
        failed = f"{count(tests.failed_only, 'test')}, {count(jobs.failed_only, 'job')}"
        sections.append([f"Failed, and never seen passing on the same code: {failed}"])
    return "\n\n".join("\n".join(lines) for lines in sections)


def _summary(tests: Detection, jobs: Detection, history: History) -> Iterator[str]:
    if history.runs:
        read = f"{count(tests.subjects, 'test')}, {count(jobs.subjects, 'job')}"
        ignored = history.ignored_jobs
        note = f" ({ignored} ignored by the configuration)" if ignored else ""
        yield f"{count(history.runs, 'run')}: {read}{note}"
    else:
        yield "No run collected yet"
    if imported := history.imported_reports:
        verb = "it has no run" if imported == 1 else "they have no run"
        yield f"{count(imported, 'imported report')} left out: {verb}"


def _findings(what: str, detection: Detection) -> Iterator[str]:
    if not detection.findings:
        yield f"Flaky {what}: none found"
        return
    confirmed = sum(f.kind is Kind.CONFIRMED for f in detection.findings)
    probable = len(detection.findings) - confirmed
    yield f"Flaky {what} ({confirmed} confirmed, {probable} probable)"
    for finding in detection.findings:
        yield from _finding(finding)


def _finding(finding: Finding) -> Iterator[str]:
    subject = finding.subject
    source = (subject.repository, subject.workflow, subject.artifact)
    yield f"  {finding.kind}  {printable(' · '.join(part for part in source if part))}"
    number = f" (number {subject.occurrence} with this name)" if subject.occurrence > 1 else ""
    yield f"    {title(subject)}{number}"
    runs_url = f"https://github.com/{printable(subject.repository)}/actions/runs"
    yield from _newest([f"{_run_text(run)}: {runs_url}/{run.run_id}" for run in finding.runs])
    yield from _newest(
        [f"{_code_text(code)}: {runs_url}/{code.failed[-1]}" for code in finding.codes]
    )
    yield f"    failure rate{_rate(finding.failures)}"
    executions = f"{count(finding.flips.executions, 'execution')} on the default branch"
    if finding.flips.value is None:
        yield f"    flip rate: insufficient data ({executions})"
    else:
        changes = count(finding.flips.count, "change")
        yield f"    flip rate {finding.flips.value:.1%} ({changes} in {executions})"


def _newest(evidence: Sequence[str]) -> Iterator[str]:
    for text in evidence[: -MAX_EVIDENCE - 1 : -1]:
        yield f"    {text}"
    if len(evidence) > MAX_EVIDENCE:
        yield f"    and {len(evidence) - MAX_EVIDENCE} more"


def _run_text(run: RunEvidence) -> str:
    passed = f"passed in {_attempts(run.passed)}"
    if not run.failed:
        return f"failed {count(run.failed_tries, 'time')} before it {passed}"
    noun = "failed try" if run.failed_tries == 1 else "failed tries"
    tries = f" after {run.failed_tries} {noun}" if run.failed_tries else ""
    return f"failed in {_attempts(run.failed)}, {passed}{tries}"


def _code_text(code: CodeEvidence) -> str:
    return f"same code: failed in {_runs(code.failed)}, passed in {_runs(code.passed)}"


def _attempts(numbers: Sequence[int]) -> str:
    return f"{'attempt' if len(numbers) == 1 else 'attempts'} {', '.join(map(str, numbers))}"


def _runs(ids: Sequence[int]) -> str:
    """The newest ones, and how many more there are."""
    shown = ", ".join(map(str, ids[-MAX_RUNS:]))
    more = f" and {len(ids) - MAX_RUNS} more" if len(ids) > MAX_RUNS else ""
    return f"{'run' if len(ids) == 1 else 'runs'} {shown}{more}"


def _rate(rate: Rate) -> str:
    counted = f"({rate.count} of {rate.executions})"
    if rate.value is None:
        return f": insufficient data {counted}"
    return f" {rate.value:.1%} {counted}"
