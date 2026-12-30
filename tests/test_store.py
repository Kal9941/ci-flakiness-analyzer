import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from flakiness.loader import LoadedReport
from flakiness.models import (
    Artifact,
    ArtifactState,
    Attempt,
    Execution,
    FailureMessage,
    Job,
    Report,
    Repository,
    Result,
    Run,
    Status,
    StoredRun,
    Subject,
)
from flakiness.parsers.junit import parse
from flakiness.store import MIGRATIONS, ImportResult, Source, Store, StoreError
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


KILLED_IMPORT = """
import os, sys
from pathlib import Path
from flakiness.store import Store
from tests.test_store import SOURCE, loaded

def reports():
    for i in range(2000):
        failure = f"<failure>{'x' * 500}</failure>"
        yield loaded(f'<testsuite><testcase name="{i}">{failure}</testcase></testsuite>')
    os._exit(9)

store = Store(Path(sys.argv[1]))
store._db.execute("PRAGMA cache_size = 1")  # writes to the disk before the end
store.add(SOURCE, reports())
"""


def test_killed_import_leaves_the_database_usable(tmp_path: Path) -> None:
    file = tmp_path / "a.db"
    with Store(file) as store:
        store.add(SOURCE, [one_test("1")])
    killed = subprocess.run([sys.executable, "-c", KILLED_IMPORT, str(file)], check=False)  # noqa: S603
    assert killed.returncode == 9
    assert (tmp_path / "a.db-journal").stat().st_size > 0
    with Store(file) as store:
        assert (store.count_tests(), store.count_executions()) == (1, 1)


def test_locked_database_is_not_called_foreign(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "a.db"
    with Store(file):
        pass
    monkeypatch.setattr("flakiness.store.LOCK_TIMEOUT", 0.0)
    other = sqlite3.connect(file, autocommit=True)
    try:
        other.execute("BEGIN EXCLUSIVE")
        with pytest.raises(StoreError, match=r"cannot be opened: database is locked"):
            Store(file)
    finally:
        other.close()


def test_special_sqlite_name_is_a_normal_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connected: list[object] = []
    connect: Callable[..., sqlite3.Connection] = sqlite3.connect

    def spy(database: object, *args: Any, **options: Any) -> sqlite3.Connection:
        connected.append(database)
        return connect(tmp_path / "a.db", *args, **options)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sqlite3, "connect", spy)
    with Store(Path(":memory:")):
        pass
    assert connected == [tmp_path / ":memory:"]


def test_file_name_with_invalid_characters_is_stored(tmp_path: Path) -> None:
    report = one_test("1").report
    with Store(tmp_path / "a.db") as store:
        assert store.add(SOURCE, [LoadedReport("bad\udce9.xml", report)]).new_reports == 1
    assert rows(tmp_path / "a.db", "SELECT path FROM reports") == [("bad?.xml",)]


def test_future_migration_can_rebuild_a_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add(SOURCE, [one_test("1")])
    rebuild = """
    CREATE TABLE new_reports (id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL) STRICT;
    INSERT INTO new_reports SELECT id, sha256 FROM reports;
    DROP TABLE reports;
    ALTER TABLE new_reports RENAME TO reports;
    """
    monkeypatch.setattr("flakiness.store.MIGRATIONS", (*MIGRATIONS, rebuild))
    with Store(tmp_path / "a.db") as store:
        assert store.count_executions() == 1
    assert rows(tmp_path / "a.db", "PRAGMA user_version") == [(len(MIGRATIONS) + 1,)]


def test_migration_that_breaks_references_is_undone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add(SOURCE, [one_test("1")])
    monkeypatch.setattr("flakiness.store.MIGRATIONS", (*MIGRATIONS, "DELETE FROM reports;"))
    with pytest.raises(StoreError, match="broken references"):
        Store(tmp_path / "a.db")
    assert rows(tmp_path / "a.db", "SELECT count(*) FROM reports") == [(1,)]


START = datetime(2026, 12, 22, 0, 48, 45, tzinfo=UTC)
FIRST = Attempt(1, "failure", START, START + timedelta(minutes=2))
SECOND = Attempt(2, "success", START + timedelta(minutes=4), START + timedelta(minutes=6))
RUN = Run(7, "owner/repo", "CI", "push", "main", "c0", "t0", START, SECOND)
JOB = Job(70, 1, "test", "failure", START, START + timedelta(minutes=2))
JOB_AGAIN = Job(71, 2, "test", "success", SECOND.started_at, None)


def artifact(number: int, name: str = "junit") -> Artifact:
    return Artifact(number, RUN.id, name, 100, START + timedelta(minutes=1), expired=False)


def source(attempt: int) -> Source:
    return Source("owner/repo", "CI", "junit", RUN.id, attempt)


def with_run(path: Path) -> Store:
    store = Store(path)
    store.add_repository(Repository(1, "owner/repo", "main"))
    store.add_run(RUN, [FIRST, SECOND], [JOB, JOB_AGAIN])
    return store


def test_database_of_version_1_is_upgraded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / "a.db"
    with monkeypatch.context() as patch:
        patch.setattr("flakiness.store.MIGRATIONS", MIGRATIONS[:1])
        with Store(file):
            pass
    # Written by hand: today's code writes the columns of version 2.
    connection = sqlite3.connect(file)
    with connection:
        connection.execute(
            "INSERT INTO reports VALUES (5, 'owner/repo', 'CI', 'junit', ?, 'a.xml', NULL, 'now')",
            (one_test("1").report.sha256,),
        )
        connection.execute(
            "INSERT INTO tests VALUES (9, 'owner/repo', 'CI', 'junit', '', '', 'c', 'n', 1)"
        )
        connection.execute("INSERT INTO executions VALUES (5, 9, 'failed', 1.5, 'boom')")
    connection.close()
    with Store(file) as store:
        assert store.add(SOURCE, [one_test("1")]) == ImportResult(0, 1, 0, 0)
    assert rows(file, "SELECT * FROM executions") == [(5, 9, "failed", 1.5, "boom", 0)]
    assert rows(file, "SELECT id, path, run_id, attempt FROM reports") == [(5, "a.xml", None, None)]
    assert rows(file, "PRAGMA user_version") == [(len(MIGRATIONS),)]


def test_database_of_version_2_is_upgraded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / "a.db"
    with monkeypatch.context() as patch:
        patch.setattr("flakiness.store.MIGRATIONS", MIGRATIONS[:2])
        with with_run(file):
            pass
    # Written by hand: today's code writes the columns of version 3.
    connection = sqlite3.connect(file)
    with connection:
        connection.execute(
            "INSERT INTO reports VALUES"
            " (5, 'owner/repo', 'CI', 'junit', 'hash', 'a.xml', NULL, 'now', 7, 1)"
        )
        connection.execute(
            "INSERT INTO tests VALUES (9, 'owner/repo', 'CI', 'junit', '', '', 'c', 'n', 1)"
        )
        connection.execute("INSERT INTO executions VALUES (5, 9, 'passed', 1.5, NULL)")
    connection.close()
    with Store(file):
        pass
    assert rows(file, "SELECT * FROM executions") == [(5, 9, "passed", 1.5, None, 0)]
    assert rows(file, "SELECT run_id, attempt FROM reports") == [(7, 1)]


def test_failed_tries_are_stored(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add(SOURCE, [one_test("1", "<flakyFailure/><flakyFailure/>")])
    assert rows(tmp_path / "a.db", "SELECT status, failed_tries FROM executions") == [("passed", 2)]


def test_same_content_in_two_attempts_is_two_reports(tmp_path: Path) -> None:
    with with_run(tmp_path / "a.db") as store:
        for number in (1, 2):
            got = store.add_artifact(
                artifact(number), source(number), ArtifactState.STORED, "", [one_test("1")]
            )
            assert (got.new_reports, got.new_executions) == (1, 1)
        assert (store.count_tests(), store.count_executions()) == (1, 2)
    assert rows(tmp_path / "a.db", "SELECT run_id, attempt FROM reports ORDER BY id") == [
        (7, 1),
        (7, 2),
    ]


def test_same_content_under_two_artifacts_of_an_attempt_is_stored_once(tmp_path: Path) -> None:
    with with_run(tmp_path / "a.db") as store:
        store.add_artifact(artifact(1), source(1), ArtifactState.STORED, "", [one_test("1")])
        got = store.add_artifact(
            artifact(2, "reports"), source(1), ArtifactState.STORED, "", [one_test("1")]
        )
        assert got == ImportResult(0, 1, 0, 0)
        assert store.known_artifacts("owner/repo") == {1, 2}
    assert rows(tmp_path / "a.db", "SELECT name FROM artifacts ORDER BY id") == [
        ("junit",),
        ("reports",),
    ]


def test_new_attempt_keeps_the_stored_ones(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add_repository(Repository(1, "owner/repo", "main"))
        assert store.add_run(replace(RUN, last_attempt=FIRST), [FIRST], [JOB]) == 1
        assert store.add_run(RUN, [FIRST, SECOND], [JOB, JOB_AGAIN]) == 1
        assert store.known_attempts("owner/repo") == {7: (FIRST, SECOND)}
    assert rows(
        tmp_path / "a.db", "SELECT id, attempt, name, conclusion FROM jobs ORDER BY id"
    ) == [(70, 1, "test", "failure"), (71, 2, "test", "success")]


def test_known_attempts_and_artifacts_are_per_repository(tmp_path: Path) -> None:
    with with_run(tmp_path / "a.db") as store:
        store.add_repository(Repository(2, "owner/other", "master"))
        store.add_run(replace(RUN, id=8, repository="owner/other"), [FIRST], [])
        store.add_artifact(
            replace(artifact(3), run_id=8),
            Source("owner/other", "CI", "junit", 8, 1),
            ArtifactState.UNUSABLE,
            "not a zip file",
            [],
        )
        assert store.known_attempts("owner/repo") == {7: (FIRST, SECOND)}
        assert store.known_attempts("owner/other") == {8: (FIRST,)}
        assert store.known_artifacts("owner/repo") == set()
        assert store.known_artifacts("owner/other") == {3}


def test_repository_keeps_the_newest_default_branch(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add_repository(Repository(1, "owner/repo", "master"))
        store.add_repository(Repository(1, "owner/repo", "main"))
    assert rows(tmp_path / "a.db", "SELECT id, name, default_branch FROM repositories") == [
        (1, "owner/repo", "main")
    ]


def test_expired_artifact_has_no_report(tmp_path: Path) -> None:
    with with_run(tmp_path / "a.db") as store:
        got = store.add_artifact(artifact(1), source(1), ArtifactState.EXPIRED, "", [])
        assert got == ImportResult(0, 0, 0, 0)
        assert store.known_artifacts("owner/repo") == {1}
    assert rows(tmp_path / "a.db", "SELECT state, attempt FROM artifacts") == [("expired", 1)]


def test_interrupted_artifact_is_not_known(tmp_path: Path) -> None:
    def interrupted() -> Iterator[LoadedReport]:
        yield one_test("1")
        raise KeyboardInterrupt

    with with_run(tmp_path / "a.db") as store:
        with pytest.raises(KeyboardInterrupt):
            store.add_artifact(artifact(1), source(1), ArtifactState.STORED, "", interrupted())
        assert store.known_artifacts("owner/repo") == set()
        assert store.count_executions() == 0


@pytest.mark.parametrize(
    ("conclusion", "status"),
    [
        ("success", Status.PASSED),
        ("failure", Status.FAILED),
        ("timed_out", Status.FAILED),
        ("cancelled", Status.SKIPPED),
        ("skipped", Status.SKIPPED),
        ("neutral", Status.SKIPPED),
    ],
)
def test_job_results(tmp_path: Path, conclusion: str, status: Status) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add_repository(Repository(1, "owner/repo", "main"))
        store.add_run(RUN, [FIRST, SECOND], [replace(JOB_AGAIN, conclusion=conclusion)])
        assert list(store.job_results()) == [
            Result(Subject("owner/repo", "CI", "test"), 7, 2, "t0", True, SECOND.started_at, status)
        ]
        assert store.count_runs() == 1


def test_test_results_know_their_run(tmp_path: Path) -> None:
    report = loaded(
        '<testsuites id=""><testsuite name="s" hostname="firefox">'
        '<testcase classname="c" name="n"/>'
        '<testcase classname="c" name="n"><flakyFailure/></testcase></testsuite></testsuites>'
    )
    with with_run(tmp_path / "a.db") as store:
        store.add_artifact(artifact(1), source(1), ArtifactState.STORED, "", [report])
        first = Subject("owner/repo", "CI", "n", "junit", "s", "c", "firefox", 1)
        assert sorted(store.test_results(), key=lambda r: r.subject.occurrence) == [
            Result(first, 7, 1, "t0", True, START, Status.PASSED),
            Result(replace(first, occurrence=2), 7, 1, "t0", True, START, Status.PASSED, 1),
        ]


def test_imported_reports_are_not_results(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add(SOURCE, [one_test("1")])
        assert (list(store.test_results()), store.count_imported_reports()) == ([], 1)


@pytest.mark.parametrize(
    ("event", "branch", "expected"),
    [
        ("push", "main", True),
        ("pull_request", "main", False),
        ("pull_request_target", "main", False),
        ("push", "x", False),
    ],
)
def test_result_on_the_default_branch(
    tmp_path: Path, event: str, branch: str, expected: bool
) -> None:
    with Store(tmp_path / "a.db") as store:
        store.add_repository(Repository(1, "owner/repo", "main"))
        store.add_run(replace(RUN, event=event, branch=branch), [FIRST], [JOB])
        store.add_artifact(artifact(1), source(1), ArtifactState.STORED, "", [one_test("1")])
        (job,), (test,) = store.job_results(), store.test_results()
    assert (job.on_default_branch, test.on_default_branch) == (expected, expected)


def test_test_results_know_their_duration(tmp_path: Path) -> None:
    report = loaded('<testsuite><testcase name="a" time="1.5"/><testcase name="b"/></testsuite>')
    with with_run(tmp_path / "a.db") as store:
        store.add_artifact(artifact(1), source(1), ArtifactState.STORED, "", [report])
        assert {r.subject.name: r.duration for r in store.test_results()} == {"a": 1.5, "b": None}


@pytest.mark.parametrize(("seconds", "duration"), [(90, 90.0), (None, None)])
def test_job_results_know_their_duration(
    tmp_path: Path, seconds: int | None, duration: float | None
) -> None:
    end = None if seconds is None else FIRST.started_at + timedelta(seconds=seconds)
    job = replace(JOB, started_at=FIRST.started_at, completed_at=end)
    with Store(tmp_path / "a.db") as store:
        store.add_repository(Repository(1, "owner/repo", "main"))
        store.add_run(RUN, [FIRST], [job])
        assert [r.duration for r in store.job_results()] == [duration]


def test_runs_have_their_attempts(tmp_path: Path) -> None:
    older = replace(RUN, id=9, event="schedule", branch="x", created_at=START - timedelta(days=1))
    with with_run(tmp_path / "a.db") as store:
        store.add_run(older, [FIRST], [])
        assert store.runs() == [
            StoredRun(9, "owner/repo", "CI", "schedule", "x", older.created_at, (FIRST,)),
            StoredRun(
                *(7, "owner/repo", "CI", RUN.event, RUN.branch, RUN.created_at, (FIRST, SECOND))
            ),
        ]


def test_failure_messages(tmp_path: Path) -> None:
    report = loaded(
        '<testsuite name="s"><testcase classname="c" name="bad"><failure>boom</failure></testcase>'
        '<testcase name="silent"><failure/></testcase><testcase name="good"/></testsuite>'
    )
    with with_run(tmp_path / "a.db") as store:
        store.add_artifact(artifact(1), source(2), ArtifactState.STORED, "", [report])
        store.add(SOURCE, [report])
        bad = Subject("owner/repo", "CI", "bad", "junit", "s", "c")
        assert store.failure_messages() == [FailureMessage(bad, 7, 2, "boom")]


def collected(path: Path) -> Path:
    with with_run(path) as store:
        store.add_artifact(artifact(1), source(1), ArtifactState.STORED, "", [one_test("1")])
    return path


def two_copies(folder: Path) -> tuple[Path, Path]:
    """As in the daily run: the new database starts as a copy of the old one."""
    old = collected(folder / "old.db")
    return old, Path(shutil.copy(old, folder / "new.db"))


def change(path: Path, statement: str) -> None:
    """By hand: the tool has no way to lose a row."""
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(statement)
    connection.close()


def test_healthy_database_has_no_problem(tmp_path: Path) -> None:
    with Store(collected(tmp_path / "a.db")) as store:
        assert store.problems() == []


def test_broken_reference_is_a_problem(tmp_path: Path) -> None:
    file = tmp_path / "a.db"
    with Store(file) as store:
        store.add(SOURCE, [one_test("1"), one_test("2")])
    change(file, "DELETE FROM tests")
    with Store(file) as store:
        # Two executions, one table.
        assert store.problems() == ["broken reference in executions"]


def test_value_that_the_database_refuses_is_a_problem(tmp_path: Path) -> None:
    file = collected(tmp_path / "a.db")
    connection = sqlite3.connect(file)
    with connection:
        connection.execute("PRAGMA ignore_check_constraints = ON")
        connection.execute("UPDATE executions SET status = 'other'")
    connection.close()
    with Store(file) as store:
        assert store.problems() == ["CHECK constraint failed in executions"]


def test_damaged_database_is_never_healthy(tmp_path: Path) -> None:
    file = collected(tmp_path / "a.db")
    content = file.read_bytes()
    file.write_bytes(content[:8192] + b"\xff" * (len(content) - 8192))
    try:
        with Store(file) as store:
            found = store.problems()
    except StoreError as error:
        found = [str(error)]
    assert found


def test_nothing_is_lost_when_history_grows(tmp_path: Path) -> None:
    old, new = two_copies(tmp_path)
    with Store(new) as store:
        store.add_artifact(artifact(2), source(2), ArtifactState.STORED, "", [one_test("2")])
        assert store.lost_since(old) == {}
        # The other file is let go: a second look works.
        assert store.lost_since(old) == {}


@pytest.mark.parametrize(
    ("statement", "lost"),
    [
        ("DELETE FROM executions", {"execution": 1}),
        ("UPDATE executions SET status = 'failed'", {"execution": 1}),
        ("UPDATE reports SET sha256 = 'other'", {"report": 1}),
        ("DELETE FROM jobs", {"job": 2}),
        ("UPDATE jobs SET conclusion = 'success' WHERE id = 70", {"job": 1}),
        ("UPDATE artifacts SET state = 'expired'", {"artifact": 1}),
        ("UPDATE attempts SET conclusion = 'success' WHERE number = 1", {"attempt": 1}),
        # What decides the evidence, the rates and the identity.
        ("UPDATE runs SET tree_sha = 'other'", {"run": 1}),
        ("UPDATE attempts SET started_at = 'other' WHERE number = 2", {"attempt": 1}),
        ("UPDATE reports SET attempt = 2", {"report": 1}),
        ("UPDATE tests SET name = 'other'", {"test": 1}),
        ("UPDATE executions SET failed_tries = 5", {"execution": 1}),
        ("UPDATE executions SET duration = NULL", {"execution": 1}),
        ("UPDATE executions SET message = 'other'", {"execution": 1}),
    ],
)
def test_lost_rows_are_counted(tmp_path: Path, statement: str, lost: dict[str, int]) -> None:
    old, new = two_copies(tmp_path)
    change(new, statement)
    with Store(new) as store:
        assert store.lost_since(old) == lost


def test_everything_is_lost_in_an_empty_database(tmp_path: Path) -> None:
    old = collected(tmp_path / "old.db")
    with Store(tmp_path / "new.db") as store:
        assert list(store.lost_since(old).items()) == [
            *(("run", 1), ("attempt", 2), ("job", 2), ("artifact", 1)),
            *(("report", 1), ("test", 1), ("execution", 1)),
        ]


def test_renamed_repository_loses_nothing(tmp_path: Path) -> None:
    old, new = two_copies(tmp_path)
    with Store(new) as store:
        store.add_repository(Repository(1, "owner/new", "main"))
        assert store.lost_since(old) == {}


def test_previous_database_of_an_older_version_is_compared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = tmp_path / "old.db", collected(tmp_path / "new.db")
    with monkeypatch.context() as patch:
        patch.setattr("flakiness.store.MIGRATIONS", MIGRATIONS[:2])
        with with_run(old):
            pass
    with Store(new) as store:
        assert store.lost_since(old) == {}
    assert rows(old, "PRAGMA user_version") == [(len(MIGRATIONS),)]


def test_previous_file_that_is_not_a_database(tmp_path: Path) -> None:
    (tmp_path / "old.db").write_text("<testsuite/>" * 200, encoding="utf-8")
    with (
        Store(collected(tmp_path / "new.db")) as store,
        pytest.raises(StoreError, match=r"old\.db is not a flakiness database"),
    ):
        store.lost_since(tmp_path / "old.db")
