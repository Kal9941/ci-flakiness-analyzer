import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from flakiness.loader import LoadedReport
from flakiness.models import Execution, Report, Status
from flakiness.parsers.junit import parse
from flakiness.store import ImportResult, Source, Store, StoreError
from tests.paths import SYNTHETIC

SOURCE = Source("owner/repo", "CI", "junit")


def loaded(text: str, path: str = "report.xml") -> LoadedReport:
    return LoadedReport(path, parse(text.encode()))


def one_test(time: str, content: str = "") -> LoadedReport:
    return loaded(
        f'<testsuite timestamp="2026-12-28T10:00:00-03:00">'
        f'<testcase classname="c" name="n" time="{time}">{content}</testcase></testsuite>'
    )


def rows(database: Path, query: str) -> list[tuple[object, ...]]:
    connection = sqlite3.connect(database)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def test_import_twice_changes_nothing(tmp_path: Path) -> None:
    report = LoadedReport("mixed.xml", parse((SYNTHETIC / "mixed.xml").read_bytes()))
    with Store(tmp_path / "a.db") as store:
        assert store.add(SOURCE, [report]) == ImportResult(1, 0, 5, 5)
    with Store(tmp_path / "a.db") as store:
        assert store.add(SOURCE, [report]) == ImportResult(0, 1, 0, 0)
        assert (store.count_tests(), store.count_executions()) == (5, 5)


def test_same_test_in_two_runs_is_one_test(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as store:
        got = store.add(SOURCE, [one_test("1"), one_test("2", "<failure/>")])
    assert got == ImportResult(2, 0, 2, 1)
    assert rows(tmp_path / "a.db", "SELECT status FROM executions ORDER BY report_id") == [
        ("passed",),
        ("failed",),
    ]


@pytest.mark.parametrize(
    "other",
    [
        Source("owner/other", "CI", "junit"),
        Source("owner/repo", "Nightly", "junit"),
        Source("owner/repo", "CI", "junit-firefox"),
    ],
)
def test_same_report_of_another_source_is_another_test(tmp_path: Path, other: Source) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add(SOURCE, [one_test("1")])
        assert store.add(other, [one_test("1")]) == ImportResult(1, 0, 1, 1)


def test_same_content_under_two_names_is_stored_once(tmp_path: Path) -> None:
    report = one_test("1")
    with Store(tmp_path / "a.db") as store:
        got = store.add(SOURCE, [report, LoadedReport("copy.xml", report.report)])
    assert got == ImportResult(1, 1, 1, 1)


def test_values_survive_the_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add(SOURCE, [one_test("1.5", '<failure message="boom"/>'), one_test("")])
    assert rows(
        tmp_path / "a.db",
        "SELECT status, duration, message, reported_at, path FROM executions"
        " JOIN reports ON reports.id = report_id ORDER BY report_id",
    ) == [
        ("failed", 1.5, "boom", "2026-12-28T13:00:00+00:00", "report.xml"),
        ("passed", None, None, "2026-12-28T13:00:00+00:00", "report.xml"),
    ]


def test_failure_in_the_middle_leaves_nothing(tmp_path: Path) -> None:
    def interrupted() -> Iterator[LoadedReport]:
        yield one_test("1")
        raise KeyboardInterrupt

    with Store(tmp_path / "a.db") as store:
        with pytest.raises(KeyboardInterrupt):
            store.add(SOURCE, interrupted())
        assert (store.count_tests(), store.count_executions()) == (0, 0)
        assert store.add(SOURCE, [one_test("1")]).new_reports == 1


def test_file_that_is_not_a_database(tmp_path: Path) -> None:
    file = tmp_path / "report.xml"
    file.write_text("<testsuite/>" * 200, encoding="utf-8")
    before = file.read_bytes()
    with pytest.raises(StoreError, match=r"report\.xml is not a flakiness database"):
        Store(file)
    assert file.read_bytes() == before


def test_database_of_another_application(tmp_path: Path) -> None:
    file = tmp_path / "other.db"
    rows(file, "CREATE TABLE people (name TEXT)")
    before = file.read_bytes()
    with pytest.raises(StoreError, match="is not a flakiness database"):
        Store(file)
    assert file.read_bytes() == before


def test_database_of_a_newer_version(tmp_path: Path) -> None:
    file = tmp_path / "a.db"
    with Store(file):
        pass
    rows(file, "PRAGMA user_version = 99")
    before = file.read_bytes()
    with pytest.raises(StoreError, match="was created by a newer version"):
        Store(file)
    assert file.read_bytes() == before


def test_empty_file_becomes_a_database(tmp_path: Path) -> None:
    (tmp_path / "a.db").touch()
    with Store(tmp_path / "a.db") as store:
        assert store.count_tests() == 0


def test_folder_of_the_database_does_not_exist(tmp_path: Path) -> None:
    with pytest.raises(StoreError, match="cannot be opened"):
        Store(tmp_path / "missing" / "a.db")
    assert not (tmp_path / "missing").exists()


def test_connection_is_closed(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add(SOURCE, [one_test("1")])
    (tmp_path / "a.db").unlink()
    assert list(tmp_path.iterdir()) == []


executions = st.lists(
    st.builds(
        Execution,
        suite=st.just("s"),
        class_name=st.just("c"),
        name=st.sampled_from("abc"),
        status=st.sampled_from(Status),
        duration=st.none() | st.floats(0, 10),
        message=st.none(),
    ),
    max_size=3,
    unique_by=lambda e: e.name,
)
reports = st.lists(executions, min_size=1, max_size=4).map(
    lambda contents: [
        LoadedReport("r.xml", Report(tuple(c), datetime(2026, 1, 1, tzinfo=UTC), f"hash{i}"))
        for i, c in enumerate(contents)
    ]
)


def stored(items: list[LoadedReport]) -> list[tuple[object, ...]]:
    with TemporaryDirectory() as folder:
        file = Path(folder, "a.db")
        with Store(file) as store:
            store.add(SOURCE, items)
        return rows(
            file,
            "SELECT sha256, name, status, duration FROM executions"
            " JOIN tests ON tests.id = test_id JOIN reports ON reports.id = report_id"
            " ORDER BY sha256, name",
        )


@settings(max_examples=30, deadline=None)
@given(reports, st.data())
def test_order_and_repetition_do_not_change_the_result(
    items: list[LoadedReport], data: st.DataObject
) -> None:
    assert stored(data.draw(st.permutations(items + items))) == stored(items)
