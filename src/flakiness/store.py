"""SQLite history. The only unit that knows SQL."""

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Self

from flakiness.loader import LoadedReport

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
)


class StoreError(Exception):
    """The database cannot be used."""


@dataclass(frozen=True, slots=True)
class Source:
    """Where a report comes from."""

    repository: str
    workflow: str = ""
    artifact: str = ""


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
        new_reports = known_reports = new_executions = 0
        with self._transaction():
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

    def count_tests(self) -> int:
        with self._errors("cannot be read"):
            return self._number("SELECT count(*) FROM tests")

    def count_executions(self) -> int:
        with self._errors("cannot be read"):
            return self._number("SELECT count(*) FROM executions")

    def _add_report(self, source: Source, loaded: LoadedReport) -> int | None:
        report = loaded.report
        time = report.reported_at
        row = self._db.execute(
            "INSERT INTO reports"
            " (repository, workflow, artifact, sha256, path, reported_at, imported_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING RETURNING id",
            (
                *(source.repository, source.workflow, source.artifact, report.sha256),
                *(_storable(loaded.path), time and time.isoformat(), datetime.now(UTC).isoformat()),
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
                "INSERT INTO executions (report_id, test_id, status, duration, message)"
                " SELECT ?, id, ?, ?, ? FROM tests WHERE repository = ? AND workflow = ?"
                " AND artifact = ? AND suite = ? AND project = ? AND class_name = ?"
                " AND name = ? AND occurrence = ?",
                (report_id, e.status.value, e.duration, e.message, *test),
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


def _storable(text: str) -> str:
    """A file name can hold bytes that are not text, which SQLite refuses."""
    return text.encode("utf-8", "replace").decode()
