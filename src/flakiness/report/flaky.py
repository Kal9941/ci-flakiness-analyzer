"""Flaky findings to plain text."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from urllib.parse import quote

from flakiness.detector import CodeEvidence, Detection, Finding, Kind, Rate, RunEvidence
from flakiness.models import Subject
from flakiness.overview import History
from flakiness.report.terminal import count, printable, title

# Lines of evidence of each kind in one finding.
MAX_EVIDENCE = 5
# Runs named in one line.
MAX_RUNS = 3


@dataclass(frozen=True, slots=True)
class Link:
    text: str
    url: str | None


def render_flaky(tests: Detection, jobs: Detection, history: History) -> str:
    sections = [list(summary(tests, jobs, history))]
    if history.runs:
        sections += [list(_findings("tests", tests)), list(_findings("jobs", jobs))]
    if failed := failed_only(tests, jobs):
        sections.append([failed])
    return "\n\n".join("\n".join(lines) for lines in sections)


def summary(tests: Detection, jobs: Detection, history: History) -> Iterator[str]:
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


def failed_only(tests: Detection, jobs: Detection) -> str:
    if not tests.failed_only and not jobs.failed_only:
        return ""
    failed = f"{count(tests.failed_only, 'test')}, {count(jobs.failed_only, 'job')}"
    return f"Failed, and never seen passing on the same code: {failed}"


def kinds(detection: Detection) -> tuple[int, int]:
    """How many are confirmed and how many are probable."""
    confirmed = sum(f.kind is Kind.CONFIRMED for f in detection.findings)
    return confirmed, len(detection.findings) - confirmed


def _findings(what: str, detection: Detection) -> Iterator[str]:
    if not detection.findings:
        yield f"Flaky {what}: none found"
        return
    confirmed, probable = kinds(detection)
    yield f"Flaky {what} ({confirmed} confirmed, {probable} probable)"
    for finding in detection.findings:
        yield from _finding(finding)


def _finding(finding: Finding) -> Iterator[str]:
    yield f"  {finding.kind}  {source(finding.subject)}"
    yield f"    {numbered_title(finding.subject)}"
    for link in evidence(finding):
        yield f"    {link.text}: {link.url}" if link.url else f"    {link.text}"
    colon = ":" if finding.failures.value is None else ""
    yield f"    failure rate{colon} {rate_text(finding.failures)}"
    colon = ":" if finding.flips.value is None else ""
    yield f"    flip rate{colon} {flip_text(finding.flips)}"


def source(subject: Subject) -> str:
    """Where a test or a job comes from."""
    parts = (subject.repository, subject.workflow, subject.artifact)
    return printable(" · ".join(part for part in parts if part))


def numbered_title(subject: Subject) -> str:
    number = f" (number {subject.occurrence} with this name)" if subject.occurrence > 1 else ""
    return f"{title(subject)}{number}"


def evidence(finding: Finding) -> Iterator[Link]:
    """In words, the newest first, with the address of the run that failed."""
    runs = f"https://github.com/{quote(finding.subject.repository)}/actions/runs"
    yield from _newest([Link(_run_text(run), f"{runs}/{run.run_id}") for run in finding.runs])
    yield from _newest(
        [Link(_code_text(code), f"{runs}/{code.failed[-1]}") for code in finding.codes]
    )


def _newest(links: Sequence[Link]) -> Iterator[Link]:
    yield from links[: -MAX_EVIDENCE - 1 : -1]
    if len(links) > MAX_EVIDENCE:
        yield Link(f"and {len(links) - MAX_EVIDENCE} more", None)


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


def rate_text(rate: Rate) -> str:
    if not rate.executions:
        return "no data"
    value = "insufficient data" if rate.value is None else percent(rate.value)
    return f"{value} ({rate.count} of {rate.executions})"


def flip_text(flips: Rate) -> str:
    executions = f"{count(flips.executions, 'execution')} on the default branch"
    if flips.value is None:
        return f"insufficient data ({executions})"
    return f"{percent(flips.value)} ({count(flips.count, 'change')} in {executions})"


def percent(value: float) -> str:
    """Something is never shown as nothing, nor nearly everything as everything."""
    text = f"{value:.1%}"
    if text == "0.0%" and value > 0:
        return "<0.1%"
    return ">99.9%" if text == "100.0%" and value < 1 else text
