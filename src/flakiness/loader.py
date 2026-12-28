"""Folder of reports to executions."""

from dataclasses import dataclass
from pathlib import Path

from flakiness.models import Execution
from flakiness.parsers.junit import InvalidReportError, parse_file


@dataclass(frozen=True, slots=True)
class SkippedFile:
    path: str
    reason: str


@dataclass(frozen=True, slots=True)
class LoadResult:
    executions: tuple[Execution, ...]
    files_read: int
    skipped: tuple[SkippedFile, ...]


def load_folder(folder: Path) -> LoadResult:
    executions: list[Execution] = []
    skipped: list[SkippedFile] = []
    files_read = 0
    reports = {
        path.relative_to(folder).as_posix(): path
        for path in folder.rglob("*")
        if path.suffix.lower() == ".xml" and path.is_file()
    }
    for name, path in sorted(reports.items()):
        try:
            executions += parse_file(path)
        except InvalidReportError as error:
            skipped.append(SkippedFile(name, str(error)))
        except OSError as error:
            skipped.append(SkippedFile(name, f"cannot be read: {error.strerror or error}"))
        else:
            files_read += 1
    return LoadResult(tuple(executions), files_read, tuple(skipped))
