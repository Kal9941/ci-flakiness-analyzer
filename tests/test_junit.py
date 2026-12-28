from pathlib import Path

import pytest

from flakiness.models import Execution, Status
from flakiness.parsers.junit import InvalidReportError, parse_file
from tests.paths import REAL, SYNTHETIC


def parse_text(folder: Path, content: str) -> list[Execution]:
    report = folder / "report.xml"
    report.write_text(content, encoding="utf-8")
    return parse_file(report)


def test_mixed_statuses() -> None:
    got = {e.name: e for e in parse_file(SYNTHETIC / "mixed.xml")}
    assert {name: e.status for name, e in got.items()} == {
        "passes": Status.PASSED,
        "fails": Status.FAILED,
        "breaks": Status.FAILED,
        "skipped": Status.SKIPPED,
        "long": Status.PASSED,
    }
    assert (got["fails"].suite, got["fails"].class_name) == ("checkout", "cart")
    assert got["fails"].message == "expected 2\ntrace"
    assert got["breaks"].message == "boom"
    assert got["passes"].message is None
    assert got["long"].duration == 1234.5


def test_real_pytest_report() -> None:
    got = parse_file(REAL / "pytest.xml")
    assert len(got) == 5
    assert all(e.status is Status.PASSED and e.duration is not None for e in got)


def test_case_without_time_has_no_duration() -> None:
    got = parse_file(REAL / "pgtap.xml")
    assert len(got) == 5
    assert all(e.duration is None for e in got)


@pytest.mark.parametrize("time", ["", "abc", "-1", "nan", "inf", "0,5", "0,123", "1.234,5", "1,23"])
def test_unusable_time_has_no_duration(tmp_path: Path, time: str) -> None:
    (got,) = parse_text(tmp_path, f'<testsuite><testcase name="a" time="{time}"/></testsuite>')
    assert got.duration is None


def test_cases_directly_under_testsuites_and_nested_suites(tmp_path: Path) -> None:
    got = parse_text(
        tmp_path,
        '<testsuites><testcase name="a"/><testsuite name="o"><testsuite name="i">'
        '<testcase name="b"/></testsuite></testsuite></testsuites>',
    )
    assert [(e.suite, e.name) for e in got] == [("", "a"), ("i", "b")]


def test_error_of_a_whole_suite_is_a_failure(tmp_path: Path) -> None:
    (got,) = parse_text(
        tmp_path, '<testsuite name="db" tests="0"><error message="no connection"/></testsuite>'
    )
    assert (got.suite, got.name, got.status) == ("db", "(whole suite)", Status.FAILED)
    assert got.message == "no connection"


def test_namespace_is_ignored(tmp_path: Path) -> None:
    (got,) = parse_text(
        tmp_path, '<testsuite xmlns="urn:x"><testcase name="a"><skipped/></testcase></testsuite>'
    )
    assert got.status is Status.SKIPPED


def test_long_message_is_cut(tmp_path: Path) -> None:
    (got,) = parse_text(
        tmp_path,
        f'<testsuite><testcase name="a"><failure>{"x" * 5000}</failure></testcase></testsuite>',
    )
    assert got.message == "x" * 4096


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("<testsuite><testcase", "not valid XML"),
        ("", "not valid XML"),
        ("<coverage/>", "not a JUnit report"),
        (
            '<!DOCTYPE a [<!ENTITY x "y">]><testsuite name="&x;"/>',
            "XML entities are not allowed",
        ),
    ],
)
def test_invalid_report(tmp_path: Path, content: str, reason: str) -> None:
    with pytest.raises(InvalidReportError) as error:
        parse_text(tmp_path, content)
    assert str(error.value).startswith(reason)
