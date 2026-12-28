"""Folder of reports to executions."""

import os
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

    def skip(path: Path, reason: str) -> None:
        skipped.append(SkippedFile(path.relative_to(folder).as_posix(), reason))

    def skip_folder(error: OSError) -> None:
        skip(Path(error.filename), _cannot_read(error))

    reports: list[Path] = []
    for parent, folders, names in os.walk(folder, onerror=skip_folder):
        # os.walk skips symbolic links but enters Windows junctions, which can loop.
        folders[:] = [name for name in folders if not os.path.isjunction(Path(parent, name))]
        reports += [Path(parent, name) for name in names if name.lower().endswith(".xml")]
    for path in sorted(reports):
        try:
            executions += parse_file(path)
        except InvalidReportError as error:
            skip(path, str(error))
        except OSError as error:
            skip(path, _cannot_read(error))
        else:
            files_read += 1
    return LoadResult(tuple(executions), files_read, tuple(sorted(skipped, key=lambda s: s.path)))


def _cannot_read(error: OSError) -> str:
    return f"cannot be read: {error.strerror or error}"
