"""Zip in memory to reports. Nothing is written to the disk."""

import io
import lzma
import zipfile
import zlib

from flakiness.loader import LoadedReport, LoadResult, SkippedFile
from flakiness.parsers.junit import InvalidReportError, parse

# Bytes after decompression: a small archive can hide a very large file.
FILE_LIMIT = 20 * 1024 * 1024
TOTAL_LIMIT = 100 * 1024 * 1024


class ArchiveError(Exception):
    """The archive cannot be used."""


def read_archive(content: bytes) -> LoadResult:
    reports: list[LoadedReport] = []
    skipped: list[SkippedFile] = []
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for name in sorted(n for n in archive.namelist() if n.lower().endswith(".xml")):
                with archive.open(name) as file:
                    # Not the size in the header, which can lie.
                    data = file.read(FILE_LIMIT + 1)
                total += len(data)
                if total > TOTAL_LIMIT:
                    raise ArchiveError("its reports are larger than the limit")
                if len(data) > FILE_LIMIT:
                    skipped.append(SkippedFile(name, "larger than the limit"))
                    continue
                try:
                    reports.append(LoadedReport(name, parse(data)))
                except InvalidReportError as error:
                    skipped.append(SkippedFile(name, str(error)))
    except zipfile.BadZipFile as error:
        raise ArchiveError(f"not a valid zip file: {error}") from error
    # RuntimeError: encrypted. NotImplementedError: unknown compression, a kind of RuntimeError.
    except (RuntimeError, zlib.error, lzma.LZMAError, EOFError, OSError, ValueError) as error:
        raise ArchiveError(f"cannot be read: {error}") from error
    return LoadResult(tuple(reports), tuple(skipped))
