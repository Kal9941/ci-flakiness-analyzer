"""JUnit XML to executions. No network and no database."""

import math
from collections.abc import Iterator
from pathlib import Path
from xml.etree.ElementTree import Element  # noqa: S405 - type only, parsing uses defusedxml

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, parse

from flakiness.models import Execution, Status

MESSAGE_LIMIT = 4096


class InvalidReportError(Exception):
    """The file is not a JUnit report that can be read."""


def parse_file(path: Path) -> list[Execution]:
    try:
        root = parse(path).getroot()
    except DefusedXmlException as error:
        raise InvalidReportError("XML entities are not allowed") from error
    except (ParseError, ValueError, LookupError) as error:
        raise InvalidReportError(f"not valid XML: {error}") from error
    if root is None or _tag(root) not in {"testsuites", "testsuite"}:
        raise InvalidReportError("not a JUnit report")
    return list(_executions(root, ""))


def _executions(node: Element, suite: str) -> Iterator[Execution]:
    if _tag(node) == "testsuite":
        suite = node.get("name", "")
    for child in node:
        if _tag(child) == "testcase":
            yield _execution(child, suite)
        elif _tag(child) == "testsuite":
            yield from _executions(child, suite)


def _execution(case: Element, suite: str) -> Execution:
    problem = next((c for c in case if _tag(c) in {"failure", "error"}), None)
    if problem is not None:
        status = Status.FAILED
    elif any(_tag(child) == "skipped" for child in case):
        status = Status.SKIPPED
    else:
        status = Status.PASSED
    return Execution(
        suite=suite,
        class_name=case.get("classname", ""),
        name=case.get("name", ""),
        status=status,
        duration=_duration(case.get("time")),
        message=None if problem is None else _message(problem),
    )


def _duration(text: str | None) -> float | None:
    try:
        # Surefire writes a thousands separator: "1,234.5".
        seconds = float((text or "").replace(",", ""))
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def _message(problem: Element) -> str | None:
    parts = (problem.get("message", "").strip(), (problem.text or "").strip())
    return "\n".join(part for part in parts if part)[:MESSAGE_LIMIT] or None


def _tag(node: Element) -> str:
    return str(node.tag).rpartition("}")[2]
