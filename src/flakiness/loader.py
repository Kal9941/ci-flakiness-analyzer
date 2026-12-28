"""Folder of reports to executions."""

import os
from dataclasses import dataclass
from pathlib import Path

from flakiness.models import Execution, Report
from flakiness.parsers.junit import InvalidReportError, parse


@dataclass(frozen=True, slots=True)
class SkippedFile:
    path: str
    reason: str


@dataclass(frozen=True, slots=True)
class LoadedReport:
    path: str
    report: Report


@dataclass(frozen=True, slots=True)
class LoadResult:
    reports: tuple[LoadedReport, ...]
    skipped: tuple[SkippedFile, ...]

    @property
    def executions(self) -> tuple[Execution, ...]:
        return tuple(e for loaded in self.reports for e in loaded.report.executions)

    @property
    def files_read(self) -> int:
        return len(self.reports)


def load_folder(folder: Path) -> LoadResult:
    reports: list[LoadedReport] = []
    skipped: list[SkippedFile] = []

    def relative(path: Path) -> str:
        return path.relative_to(folder).as_posix()

    def skip(path: Path, reason: str) -> None:
        skipped.append(SkippedFile(relative(path), reason))

    def skip_folder(error: OSError) -> None:
        skip(Path(error.filename), _cannot_read(error))

    paths: list[Path] = []
    for parent, folders, names in os.walk(folder, onerror=skip_folder):
        # os.walk skips symbolic links but enters Windows junctions, which can loop.
        folders[:] = [name for name in folders if not os.path.isjunction(Path(parent, name))]
        paths += [Path(parent, name) for name in names if name.lower().endswith(".xml")]
    for path in sorted(paths):
        try:
            reports.append(LoadedReport(relative(path), parse(path.read_bytes())))
        except InvalidReportError as error:
            skip(path, str(error))
        except OSError as error:
            skip(path, _cannot_read(error))
    return LoadResult(tuple(reports), tuple(sorted(skipped, key=lambda s: s.path)))


def _cannot_read(error: OSError) -> str:
    return f"cannot be read: {error.strerror or error}"
