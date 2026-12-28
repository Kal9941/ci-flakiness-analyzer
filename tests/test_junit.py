import hashlib

import pytest

from flakiness.models import Execution, Status
from flakiness.parsers.junit import InvalidReportError, parse
from tests.paths import REAL, SYNTHETIC, executions_of


def parse_text(content: str) -> list[Execution]:
    return list(parse(content.encode()).executions)


def test_mixed_statuses() -> None:
    got = {e.name: e for e in executions_of(SYNTHETIC / "mixed.xml")}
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
    got = executions_of(REAL / "pytest.xml")
    assert len(got) == 5
    assert all(e.status is Status.PASSED and e.duration is not None for e in got)


def test_case_without_time_has_no_duration() -> None:
    got = executions_of(REAL / "pgtap.xml")
    assert len(got) == 5
    assert all(e.duration is None for e in got)


@pytest.mark.parametrize("time", ["", "abc", "-1", "nan", "inf", "0,5", "0,123", "1.234,5", "1,23"])
def test_unusable_time_has_no_duration(time: str) -> None:
    (got,) = parse_text(f'<testsuite><testcase name="a" time="{time}"/></testsuite>')
    assert got.duration is None


def test_cases_directly_under_testsuites_and_nested_suites() -> None:
    got = parse_text(
        '<testsuites><testcase name="a"/><testsuite name="o"><testsuite name="i">'
        '<testcase name="b"/></testsuite></testsuite></testsuites>',
    )
    assert [(e.suite, e.name) for e in got] == [("", "a"), ("i", "b")]


def test_error_of_a_whole_suite_is_a_failure() -> None:
    (got,) = parse_text(
        '<testsuite name="db" tests="0"><error message="no connection"/></testsuite>'
    )
    assert (got.suite, got.name, got.status) == ("db", "(whole suite)", Status.FAILED)
    assert got.message == "no connection"


def test_namespace_is_ignored() -> None:
    (got,) = parse_text(
        '<testsuite xmlns="urn:x"><testcase name="a"><skipped/></testcase></testsuite>'
    )
    assert got.status is Status.SKIPPED


def test_long_message_is_cut() -> None:
    (got,) = parse_text(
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
def test_invalid_report(content: str, reason: str) -> None:
    with pytest.raises(InvalidReportError) as error:
        parse_text(content)
    assert str(error.value).startswith(reason)


def test_playwright_project_is_part_of_the_identity() -> None:
    got = executions_of(REAL / "playwright.xml")
    ids = [(e.suite, e.project, e.class_name, e.name, e.occurrence) for e in got]
    assert len(ids) == len(set(ids)) == 6
    assert {e.project for e in got} == {"chromium", "firefox", "webkit", "setup"}
    assert [e.occurrence for e in got if e.project == "setup"] == [1, 2, 3]


def test_machine_name_is_not_a_project() -> None:
    (got,) = parse_text(
        '<testsuites name="pytest tests"><testsuite hostname="runner1">'
        '<testcase name="a"/></testsuite></testsuites>'
    )
    assert got.project == ""


@pytest.mark.parametrize(
    ("timestamps", "expected"),
    [
        (["2026-12-28T10:54:07"], "2026-12-28T10:54:07+00:00"),
        (["2026-12-24T21:19:54.266319859Z"], "2026-12-24T21:19:54.266319+00:00"),
        (["2026-12-24T18:00:00-03:00"], "2026-12-24T21:00:00+00:00"),
        (["2026-12-24T11:00:00Z", "2026-12-24T10:00:00Z"], "2026-12-24T10:00:00+00:00"),
        (["", "yesterday"], None),
        (["0001-01-01T00:00:00+14:00"], None),
        (["1970-01-01T00:00:00Z", "2026-12-24T10:00:00Z"], "2026-12-24T10:00:00+00:00"),
        ([], None),
    ],
)
def test_time_of_the_report(timestamps: list[str], expected: str | None) -> None:
    suites = "".join(f'<testsuite timestamp="{t}"/>' for t in timestamps)
    got = parse(f"<testsuites>{suites}</testsuites>".encode()).reported_at
    assert (got and got.isoformat()) == expected


def test_hash_is_of_the_content() -> None:
    content = (REAL / "pytest.xml").read_bytes()
    assert parse(content).sha256 == hashlib.sha256(content).hexdigest()


def test_retries_stated_by_the_report() -> None:
    got = parse_text(
        '<testsuite><testcase name="flaky"><flakyFailure message="late" type="t">'
        "<stackTrace>line 3</stackTrace></flakyFailure><flakyError/></testcase>"
        '<testcase name="broken"><failure message="boom"/><rerunFailure/></testcase>'
        '<testcase name="clean"/></testsuite>'
    )
    assert [(e.name, e.status, e.failed_tries, e.message) for e in got] == [
        ("flaky", Status.PASSED, 2, "late\nline 3"),
        ("broken", Status.FAILED, 0, "boom"),
        ("clean", Status.PASSED, 0, None),
    ]
