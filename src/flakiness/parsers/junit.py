"""JUnit XML to executions. No network and no database."""

import math
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from xml.etree.ElementTree import Element

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring

from flakiness.models import Execution, Report, Status

MESSAGE_LIMIT = 4096
# Surefire and Playwright: a try that failed before the one that passed. "rerunFailure" is not
# one of them: that test failed every time.
FAILED_TRIES = {"flakyFailure", "flakyError"}
# An older date is a placeholder, such as 1970 or year 1.
FIRST_YEAR = 2000
# Surefire: "1,234.5". Any other comma is ambiguous ("0,5") and gives no duration.
THOUSANDS = re.compile(r"[1-9]\d{0,2}(,\d{3})+(\.\d+)?")


class InvalidReportError(Exception):
    """The content is not a JUnit report that can be read."""


def parse(content: bytes) -> Report:
    try:
        root = fromstring(content)
    except DefusedXmlException as error:
        raise InvalidReportError("XML entities are not allowed") from error
    except (ParseError, ValueError, LookupError) as error:
        raise InvalidReportError(f"not valid XML: {error}") from error
    if _tag(root) not in {"testsuites", "testsuite"}:
        raise InvalidReportError("not a JUnit report")
    # Only Playwright gives the root an id. It writes the project as the host name,
    # where other tools write the machine, which changes at every run.
    playwright = _tag(root) == "testsuites" and "id" in root.attrib
    return Report(
        executions=tuple(_numbered(_executions(root, "", "", playwright))),
        reported_at=_reported_at(root),
        sha256=sha256(content).hexdigest(),
    )


def _executions(node: Element, suite: str, project: str, playwright: bool) -> Iterator[Execution]:
    if _tag(node) == "testsuite":
        suite = node.get("name", "")
        project = node.get("hostname", "") if playwright else ""
    for child in node:
        if _tag(child) == "testcase":
            yield _execution(child, suite, project)
        elif _tag(child) == "testsuite":
            yield from _executions(child, suite, project, playwright)
        elif _tag(child) in {"failure", "error"}:
            # The suite broke before or outside its tests.
            yield Execution(
                suite=suite,
                class_name="",
                name="(whole suite)",
                status=Status.FAILED,
                duration=None,
                message=_message(child),
                project=project,
            )


def _execution(case: Element, suite: str, project: str) -> Execution:
    problem = next((c for c in case if _tag(c) in {"failure", "error"}), None)
    failed_tries: list[Element] = []
    if problem is not None:
        status = Status.FAILED
    elif any(_tag(child) == "skipped" for child in case):
        status = Status.SKIPPED
    else:
        status = Status.PASSED
        failed_tries = [child for child in case if _tag(child) in FAILED_TRIES]
        problem = next(iter(failed_tries), None)
    return Execution(
        suite=suite,
        class_name=case.get("classname", ""),
        name=case.get("name", ""),
        status=status,
        duration=_duration(case.get("time")),
        message=None if problem is None else _message(problem),
        project=project,
        failed_tries=len(failed_tries),
    )


def _numbered(executions: Iterable[Execution]) -> Iterator[Execution]:
    seen: Counter[tuple[str, ...]] = Counter()
    for execution in executions:
        key = (execution.suite, execution.project, execution.class_name, execution.name)
        seen[key] += 1
        yield replace(execution, occurrence=seen[key])


def _reported_at(root: Element) -> datetime | None:
    times = [_time(node.get("timestamp", "")) for node in root.iter()]
    return min((time for time in times if time is not None), default=None)


def _time(text: str) -> datetime | None:
    try:
        time = datetime.fromisoformat(text)
        time = (time if time.tzinfo else time.replace(tzinfo=UTC)).astimezone(UTC)
    except (ValueError, OverflowError):
        return None
    return time if time.year >= FIRST_YEAR else None


def _duration(text: str | None) -> float | None:
    text = (text or "").strip()
    if THOUSANDS.fullmatch(text):
        text = text.replace(",", "")
    try:
        seconds = float(text)
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def _message(problem: Element) -> str | None:
    trace = next((child.text for child in problem if _tag(child) == "stackTrace"), None)
    parts = (
        problem.get("message", "").strip(),
        (problem.text or "").strip() or (trace or "").strip(),
    )
    return "\n".join(part for part in parts if part)[:MESSAGE_LIMIT] or None


def _tag(node: Element) -> str:
    return str(node.tag).rpartition("}")[2]
