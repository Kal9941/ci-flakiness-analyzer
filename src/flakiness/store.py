"""SQLite history. The only unit that knows SQL."""

import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Self

from flakiness.loader import LoadedReport
from flakiness.models import (
    Artifact,
    ArtifactState,
    Attempt,
    FailureMessage,
    Job,
    Repository,
    Result,
    Run,
    Status,
    StoredRun,
    Subject,
)

# Seconds to wait for another import to finish.
LOCK_TIMEOUT = 5.0

# "FLKY": tells this database from the one of another application.
APPLICATION_ID = 0x464C4B59

# One script per version. A released script is never edited: a change is a new one.
MIGRATIONS = (
    """
    CREATE TABLE reports (
      id INTEGER PRIMARY KEY,
      repository TEXT NOT NULL,
      workflow TEXT NOT NULL,
      artifact TEXT NOT NULL,
      sha256 TEXT NOT NULL,
      path TEXT NOT NULL,
      reported_at TEXT,
      imported_at TEXT NOT NULL,
      UNIQUE (repository, workflow, artifact, sha256)
    ) STRICT;
    CREATE TABLE tests (
      id INTEGER PRIMARY KEY,
      repository TEXT NOT NULL,
      workflow TEXT NOT NULL,
      artifact TEXT NOT NULL,
      suite TEXT NOT NULL,
      project TEXT NOT NULL,
      class_name TEXT NOT NULL,
      name TEXT NOT NULL,
      occurrence INTEGER NOT NULL,
      UNIQUE (repository, workflow, artifact, suite, project, class_name, name, occurrence)
    ) STRICT;
    CREATE TABLE executions (
      report_id INTEGER NOT NULL REFERENCES reports (id),
      test_id INTEGER NOT NULL REFERENCES tests (id),
      status TEXT NOT NULL CHECK (status IN ('passed', 'failed', 'skipped')),
      duration REAL,
      message TEXT,
      PRIMARY KEY (report_id, test_id)
    ) STRICT, WITHOUT ROWID;
    CREATE INDEX executions_by_test ON executions (test_id);
    """,
    """
    CREATE TABLE repositories (
      name TEXT PRIMARY KEY,
      id INTEGER NOT NULL,
      default_branch TEXT NOT NULL
    ) STRICT;
    CREATE TABLE runs (
      id INTEGER PRIMARY KEY,
      repository TEXT NOT NULL REFERENCES repositories (name),
      workflow TEXT NOT NULL,
      event TEXT NOT NULL,
      branch TEXT NOT NULL,
      commit_sha TEXT NOT NULL,
      tree_sha TEXT NOT NULL,
      created_at TEXT NOT NULL
    ) STRICT;
    CREATE INDEX runs_by_code ON runs (repository, workflow, tree_sha);
    CREATE TABLE attempts (
      run_id INTEGER NOT NULL REFERENCES runs (id),
      number INTEGER NOT NULL,
      conclusion TEXT NOT NULL,
      started_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      PRIMARY KEY (run_id, number)
    ) STRICT, WITHOUT ROWID;
    CREATE TABLE jobs (
      id INTEGER PRIMARY KEY,
      run_id INTEGER NOT NULL,
      attempt INTEGER NOT NULL,
      name TEXT NOT NULL,
      conclusion TEXT NOT NULL,
      started_at TEXT NOT NULL,
      completed_at TEXT,
      FOREIGN KEY (run_id, attempt) REFERENCES attempts (run_id, number)
    ) STRICT;
    CREATE INDEX jobs_by_attempt ON jobs (run_id, attempt);
    CREATE TABLE artifacts (
      id INTEGER PRIMARY KEY,
      run_id INTEGER NOT NULL,
      attempt INTEGER NOT NULL,
      name TEXT NOT NULL,
      created_at TEXT NOT NULL,
      state TEXT NOT NULL CHECK (state IN ('stored', 'expired', 'unusable')),
      detail TEXT NOT NULL,
      FOREIGN KEY (run_id, attempt) REFERENCES attempts (run_id, number)
    ) STRICT;
    CREATE INDEX artifacts_by_attempt ON artifacts (run_id, attempt);
    CREATE TABLE new_reports (
      id INTEGER PRIMARY KEY,
      repository TEXT NOT NULL,
      workflow TEXT NOT NULL,
      artifact TEXT NOT NULL,
      sha256 TEXT NOT NULL,
      path TEXT NOT NULL,
      reported_at TEXT,
      imported_at TEXT NOT NULL,
      run_id INTEGER,
      attempt INTEGER,
      CHECK ((run_id IS NULL) = (attempt IS NULL)),
      FOREIGN KEY (run_id, attempt) REFERENCES attempts (run_id, number)
    ) STRICT;
    INSERT INTO new_reports
      SELECT id, repository, workflow, artifact, sha256, path, reported_at, imported_at, NULL, NULL
      FROM reports;
    DROP TABLE reports;
    ALTER TABLE new_reports RENAME TO reports;
    CREATE UNIQUE INDEX imported_reports ON reports (repository, workflow, artifact, sha256)
      WHERE run_id IS NULL;
    CREATE UNIQUE INDEX collected_reports ON reports (run_id, attempt, artifact, sha256)
      WHERE run_id IS NOT NULL;
    """,
    """
    ALTER TABLE executions
      ADD COLUMN failed_tries INTEGER NOT NULL DEFAULT 0 CHECK (failed_tries >= 0);
    """,
)

# Any other conclusion, such as "cancelled", says nothing about the job.
JOB_STATUS = {
    "success": Status.PASSED,
    "failure": Status.FAILED,
    "timed_out": Status.FAILED,
}

# How many rows of the attached database "previous" are not here as they were, by what they are.
# The name of a repository is left out: it can change, and its history moves with it.
LOST = {
    "run": "SELECT count(*) FROM ("
    "SELECT id, workflow, event, branch, commit_sha, tree_sha, created_at"
    " FROM previous.runs EXCEPT "
    "SELECT id, workflow, event, branch, commit_sha, tree_sha, created_at"
    " FROM main.runs)",
    "attempt": "SELECT count(*) FROM ("
    "SELECT run_id, number, conclusion, started_at, updated_at"
    " FROM previous.attempts EXCEPT "
    "SELECT run_id, number, conclusion, started_at, updated_at"
    " FROM main.attempts)",
    "job": "SELECT count(*) FROM ("
    "SELECT id, run_id, attempt, name, conclusion, started_at, completed_at"
    " FROM previous.jobs EXCEPT "
    "SELECT id, run_id, attempt, name, conclusion, started_at, completed_at"
    " FROM main.jobs)",
    "artifact": "SELECT count(*) FROM ("
    "SELECT id, run_id, attempt, name, created_at, state, detail"
    " FROM previous.artifacts EXCEPT "
    "SELECT id, run_id, attempt, name, created_at, state, detail"
    " FROM main.artifacts)",
    "report": "SELECT count(*) FROM ("
    "SELECT id, workflow, artifact, sha256, path, reported_at, imported_at, run_id, attempt"
    " FROM previous.reports EXCEPT "
    "SELECT id, workflow, artifact, sha256, path, reported_at, imported_at, run_id, attempt"
    " FROM main.reports)",
    "test": "SELECT count(*) FROM ("
    "SELECT id, workflow, artifact, suite, project, class_name, name, occurrence"
    " FROM previous.tests EXCEPT "
    "SELECT id, workflow, artifact, suite, project, class_name, name, occurrence"
    " FROM main.tests)",
    "execution": "SELECT count(*) FROM ("
    "SELECT report_id, test_id, status, duration, message, failed_tries"
    " FROM previous.executions EXCEPT "
    "SELECT report_id, test_id, status, duration, message, failed_tries"
    " FROM main.executions)",
}


class StoreError(Exception):
    """The database cannot be used."""


@dataclass(frozen=True, slots=True)
class Source:
    """Where a report comes from."""

    repository: str
    workflow: str = ""
    artifact: str = ""
    # Only for a collected report: the same content in two attempts is two results.
    run_id: int | None = None
    attempt: int | None = None


@dataclass(frozen=True, slots=True)
class ImportResult:
    new_reports: int
    known_reports: int
    new_executions: int
    new_tests: int


class Store:
    def __init__(self, path: Path) -> None:
        self._path = path
        with self._errors("cannot be opened"):
            # The full path: SQLite gives names such as ":memory:" another meaning.
            self._db = sqlite3.connect(path.absolute(), timeout=LOCK_TIMEOUT, autocommit=True)
        try:
            self._check()
            self._migrate()
            # After the migrations: a table that others refer to can only be rebuilt without it.
            self._db.execute("PRAGMA foreign_keys = ON")
        except BaseException:
            self._db.close()
            raise

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._db.close()

    def add(self, source: Source, reports: Iterable[LoadedReport]) -> ImportResult:
        """Store the reports that are not known yet: all of them or none."""
        with self._transaction():
            return self._add_reports(source, reports)

    def add_repository(self, repository: Repository) -> None:
        """Store a repository. When it has a new name, its history moves to that name."""
        with self._transaction():
            self._db.execute(
                "INSERT INTO repositories (name, id, default_branch) VALUES (?, ?, ?)"
                " ON CONFLICT DO UPDATE SET id = excluded.id,"
                " default_branch = excluded.default_branch",
                (repository.name, repository.id, repository.default_branch),
            )
            old_names = self._db.execute(
                "SELECT name FROM repositories WHERE id = ? AND name <> ?",
                (repository.id, repository.name),
            ).fetchall()
            for (old_name,) in old_names:
                names = (repository.name, old_name)
                self._db.execute("UPDATE runs SET repository = ? WHERE repository = ?", names)
                # "OR IGNORE": what was imported by hand under the new name stays as it is.
                self._db.execute(
                    "UPDATE OR IGNORE reports SET repository = ? WHERE repository = ?", names
                )
                self._db.execute(
                    "UPDATE OR IGNORE tests SET repository = ? WHERE repository = ?", names
                )
                self._db.execute("DELETE FROM repositories WHERE name = ?", (old_name,))

    def add_run(self, run: Run, attempts: Sequence[Attempt], jobs: Sequence[Job]) -> int:
        """Store a run and return how many jobs are new. What is stored already is kept."""
        with self._transaction():
            self._db.execute(
                "INSERT INTO runs"
                " (id, repository, workflow, event, branch, commit_sha, tree_sha, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                (
                    *(run.id, run.repository, run.workflow, run.event, run.branch),
                    *(run.commit, run.tree, run.created_at.isoformat()),
                ),
            )
            self._db.executemany(
                "INSERT INTO attempts (run_id, number, conclusion, started_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                [
                    (run.id, a.number, a.conclusion, *_texts(a.started_at, a.updated_at))
                    for a in attempts
                ],
            )
            new_jobs = self._db.executemany(
                "INSERT INTO jobs"
                " (id, run_id, attempt, name, conclusion, started_at, completed_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                [
                    (
                        *(j.id, run.id, j.attempt, j.name, j.conclusion),
                        *_texts(j.started_at, j.completed_at),
                    )
                    for j in jobs
                ],
            )
            return new_jobs.rowcount

    def add_artifact(
        self,
        artifact: Artifact,
        source: Source,
        state: ArtifactState,
        detail: str,
        reports: Iterable[LoadedReport],
    ) -> ImportResult:
        """Store an artifact and its reports together: a known artifact is complete."""
        with self._transaction():
            self._db.execute(
                "INSERT INTO artifacts (id, run_id, attempt, name, created_at, state, detail)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    *(artifact.id, artifact.run_id, source.attempt, artifact.name),
                    *(artifact.created_at.isoformat(), state.value, detail),
                ),
            )
            return self._add_reports(source, reports)

    def known_attempts(self, repository: str) -> dict[int, tuple[Attempt, ...]]:
        """The stored attempts of each run, in order."""
        with self._errors("cannot be read"):
            found = self._db.execute(
                "SELECT run_id, number, conclusion, started_at, updated_at FROM attempts"
                " JOIN runs ON runs.id = run_id WHERE repository = ? ORDER BY run_id, number",
                (repository,),
            ).fetchall()
        return _attempts(found)

    def runs(self) -> list[StoredRun]:
        """Every collected run, the oldest first."""
        with self._errors("cannot be read"):
            attempts = _attempts(
                self._db.execute(
                    "SELECT run_id, number, conclusion, started_at, updated_at FROM attempts"
                    " ORDER BY run_id, number"
                ).fetchall()
            )
            found = self._db.execute(
                "SELECT id, repository, workflow, event, branch, created_at FROM runs"
            ).fetchall()
        runs = [
            StoredRun(
                *(number, repository, workflow, event, branch),
                *(datetime.fromisoformat(at), attempts.get(number, ())),
            )
            for number, repository, workflow, event, branch, at in found
        ]
        return sorted(runs, key=lambda run: (run.created_at, run.id))

    def failure_messages(self) -> list[FailureMessage]:
        """What the failed tests of the collected reports said."""
        with self._errors("cannot be read"):
            found = self._db.execute(
                "SELECT tests.repository, tests.workflow, tests.name, tests.artifact, suite,"
                " class_name, project, occurrence, run_id, attempt, message"
                " FROM executions JOIN tests ON tests.id = test_id"
                " JOIN reports ON reports.id = report_id"
                " WHERE status = 'failed' AND message <> '' AND run_id IS NOT NULL"
                " ORDER BY run_id, attempt, report_id, test_id"
            ).fetchall()
        return [FailureMessage(Subject(*row[:8]), *row[8:]) for row in found]

    def known_artifacts(self, repository: str) -> set[int]:
        with self._errors("cannot be read"):
            found = self._db.execute(
                "SELECT artifacts.id FROM artifacts JOIN runs ON runs.id = run_id"
                " WHERE repository = ?",
                (repository,),
            ).fetchall()
        return {int(row[0]) for row in found}

    def test_results(self) -> list[Result]:
        """Every collected result of a test. An imported report has no run, so it is not here."""
        with self._errors("cannot be read"):
            found = self._db.execute(
                "SELECT tests.repository, tests.workflow, tests.name, tests.artifact, suite,"
                " class_name, project, occurrence, runs.id, number, tree_sha,"
                " event NOT LIKE 'pull_request%' AND branch = default_branch,"
                " attempts.started_at, status, failed_tries, duration"
                " FROM executions JOIN tests ON tests.id = test_id"
                " JOIN reports ON reports.id = report_id"
                " JOIN attempts ON attempts.run_id = reports.run_id AND number = reports.attempt"
                " JOIN runs ON runs.id = attempts.run_id"
                " JOIN repositories ON repositories.name = runs.repository"
            ).fetchall()
        return [_result(Subject(*row[:8]), row[8:13], Status(row[13]), *row[14:]) for row in found]

    def job_results(self) -> list[Result]:
        with self._errors("cannot be read"):
            found = self._db.execute(
                "SELECT runs.repository, workflow, jobs.name, runs.id, number, tree_sha,"
                " event NOT LIKE 'pull_request%' AND branch = default_branch,"
                " attempts.started_at, jobs.conclusion, jobs.started_at, completed_at"
                " FROM jobs"
                " JOIN attempts ON attempts.run_id = jobs.run_id AND number = jobs.attempt"
                " JOIN runs ON runs.id = attempts.run_id"
                " JOIN repositories ON repositories.name = runs.repository"
            ).fetchall()
        return [
            _result(
                Subject(*row[:3]),
                row[3:8],
                JOB_STATUS.get(row[8], Status.SKIPPED),
                duration=_seconds(*row[9:]),
            )
            for row in found
        ]

    def count_runs(self) -> int:
        with self._errors("cannot be read"):
            return self._number("SELECT count(*) FROM runs")

    def count_imported_reports(self) -> int:
        with self._errors("cannot be read"):
            return self._number("SELECT count(*) FROM reports WHERE run_id IS NULL")

    def count_tests(self) -> int:
        with self._errors("cannot be read"):
            return self._number("SELECT count(*) FROM tests")

    def count_executions(self) -> int:
        with self._errors("cannot be read"):
            return self._number("SELECT count(*) FROM executions")

    def problems(self) -> list[str]:
        """What is damaged in the file. Empty when it is healthy."""
        with self._errors("cannot be read"):
            checked = self._db.execute("PRAGMA integrity_check").fetchall()
            broken = self._db.execute("PRAGMA foreign_key_check").fetchall()
        tables = dict.fromkeys(row[0] for row in broken)
        return [
            *(str(row[0]) for row in checked if row[0] != "ok"),
            *(f"broken reference in {table}" for table in tables),
        ]

    def lost_since(self, previous: Path) -> dict[str, int]:
        """How many rows of an earlier copy are not here, or changed. It upgrades that copy."""
        with Store(previous):
            pass
        with self._errors("cannot be compared"):
            self._db.execute("ATTACH DATABASE ? AS previous", (str(previous.absolute()),))
            try:
                lost = {noun: self._number(query) for noun, query in LOST.items()}
            finally:
                self._db.execute("DETACH DATABASE previous")
        return {noun: number for noun, number in lost.items() if number}

    def _add_reports(self, source: Source, reports: Iterable[LoadedReport]) -> ImportResult:
        new_reports = known_reports = new_executions = 0
        tests_before = self.count_tests()
        for loaded in reports:
            report_id = self._add_report(source, loaded)
            if report_id is None:
                known_reports += 1
                continue
            new_reports += 1
            new_executions += self._add_executions(source, report_id, loaded)
        new_tests = self.count_tests() - tests_before
        return ImportResult(new_reports, known_reports, new_executions, new_tests)

    def _add_report(self, source: Source, loaded: LoadedReport) -> int | None:
        report = loaded.report
        time = report.reported_at
        row = self._db.execute(
            "INSERT INTO reports"
            " (repository, workflow, artifact, sha256, path, reported_at, imported_at,"
            " run_id, attempt)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING RETURNING id",
            (
                *(source.repository, source.workflow, source.artifact, report.sha256),
                *(_storable(loaded.path), time and time.isoformat(), datetime.now(UTC).isoformat()),
                *(source.run_id, source.attempt),
            ),
        ).fetchone()
        return None if row is None else int(row[0])

    def _add_executions(self, source: Source, report_id: int, loaded: LoadedReport) -> int:
        executions = loaded.report.executions
        for e in executions:
            test = (
                *(source.repository, source.workflow, source.artifact),
                *(e.suite, e.project, e.class_name, e.name, e.occurrence),
            )
            self._db.execute(
                "INSERT INTO tests"
                " (repository, workflow, artifact, suite, project, class_name, name, occurrence)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                test,
            )
            self._db.execute(
                "INSERT INTO executions"
                " (report_id, test_id, status, duration, message, failed_tries)"
                " SELECT ?, id, ?, ?, ?, ? FROM tests WHERE repository = ? AND workflow = ?"
                " AND artifact = ? AND suite = ? AND project = ? AND class_name = ?"
                " AND name = ? AND occurrence = ?",
                (report_id, e.status.value, e.duration, e.message, e.failed_tries, *test),
            )
        return len(executions)

    def _check(self) -> None:
        """Refuse a file that is not ours. It only reads, but lets SQLite undo a killed import."""
        with self._errors("cannot be opened"):
            objects = self._number("SELECT count(*) FROM sqlite_schema")
            application = self._number("PRAGMA application_id")
            version = self._number("PRAGMA user_version")
        if objects and application != APPLICATION_ID:
            raise StoreError(f"{self._path} is not a flakiness database")
        if version > len(MIGRATIONS):
            raise StoreError(f"{self._path} was created by a newer version of this tool")

    def _migrate(self) -> None:
        if self._number("PRAGMA user_version") == len(MIGRATIONS):
            return
        with self._transaction():
            version = self._number("PRAGMA user_version")
            for number, script in enumerate(MIGRATIONS[version:], version + 1):
                self._db.executescript(script)
                self._db.execute(f"PRAGMA user_version = {number}")
                self._db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            if self._db.execute("PRAGMA foreign_key_check").fetchone():
                raise StoreError(f"{self._path} cannot be upgraded: broken references")

    def _number(self, query: str) -> int:
        return int(self._db.execute(query).fetchone()[0])

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        with self._errors("cannot be written"):
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    @contextmanager
    def _errors(self, problem: str) -> Iterator[None]:
        try:
            yield
        except sqlite3.Error as error:
            if error.sqlite_errorname == "SQLITE_NOTADB":
                problem = "is not a flakiness database"
            raise StoreError(f"{self._path} {problem}: {error}") from error


def _result(
    subject: Subject,
    run: tuple[int, int, str, int, str],
    status: Status,
    failed_tries: int = 0,
    duration: float | None = None,
) -> Result:
    run_id, attempt, tree, on_default_branch, at = run
    time = datetime.fromisoformat(at)
    main = bool(on_default_branch)
    return Result(subject, run_id, attempt, tree, main, time, status, failed_tries, duration)


def _attempts(rows: Iterable[tuple[int, int, str, str, str]]) -> dict[int, tuple[Attempt, ...]]:
    """The attempts of each run, in the order of the rows."""
    attempts: dict[int, tuple[Attempt, ...]] = {}
    for run_id, number, conclusion, started_at, updated_at in rows:
        attempt = Attempt(
            number,
            conclusion,
            datetime.fromisoformat(started_at),
            datetime.fromisoformat(updated_at),
        )
        attempts[run_id] = (*attempts.get(run_id, ()), attempt)
    return attempts


def _seconds(start: str, end: str | None) -> float | None:
    if end is None:
        return None
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()


def _texts(*times: datetime | None) -> tuple[str | None, ...]:
    return tuple(None if time is None else time.isoformat() for time in times)


def _storable(text: str) -> str:
    """A file name can hold bytes that are not text, which SQLite refuses."""
    return text.encode("utf-8", "replace").decode()
