import io
import zipfile
from pathlib import Path

import pytest

from flakiness.archive import ArchiveError, read_archive
from flakiness.loader import SkippedFile

REPORT = '<testsuite><testcase classname="c" name="n" time="1"/></testsuite>'


def zipped(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def encrypted() -> bytes:
    """The standard library cannot encrypt: only the flag is set, in both headers."""
    content = bytearray(zipped({"a.xml": REPORT}))
    content[content.index(b"PK\x03\x04") + 6] |= 1
    content[content.index(b"PK\x01\x02") + 8] |= 1
    return bytes(content)


def damaged_lzma() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_LZMA) as archive:
        archive.writestr("a.xml", REPORT)
    content = bytearray(buffer.getvalue())
    # The options of LZMA, after the header, the name and 4 bytes of version and size.
    content[30 + len("a.xml") + 4] = 0xFF
    return bytes(content)


def wrong_checksum() -> bytes:
    content = bytearray(zipped({"a.xml": REPORT}))
    content[content.index(b"PK\x01\x02") + 16] ^= 0xFF
    return bytes(content)


def test_reads_every_report_in_name_order() -> None:
    got = read_archive(zipped({"b/two.XML": REPORT, "a/one.xml": REPORT, "log.txt": "x"}))
    assert [loaded.path for loaded in got.reports] == ["a/one.xml", "b/two.XML"]
    assert [e.name for e in got.executions] == ["n", "n"]
    assert got.skipped == ()


def test_file_that_is_not_junit_is_skipped() -> None:
    got = read_archive(zipped({"coverage.xml": "<coverage/>", "junit.xml": REPORT}))
    assert got.files_read == 1
    assert got.skipped == (SkippedFile("coverage.xml", "not a JUnit report"),)


def test_file_over_the_limit_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("flakiness.archive.FILE_LIMIT", 100)
    got = read_archive(zipped({"big.xml": REPORT + " " * 100, "junit.xml": REPORT}))
    assert got.files_read == 1
    assert got.skipped == (SkippedFile("big.xml", "larger than the limit"),)


def test_total_over_the_limit_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("flakiness.archive.TOTAL_LIMIT", 100)
    with pytest.raises(ArchiveError, match="larger than the limit"):
        read_archive(zipped({"a.xml": REPORT, "b.xml": REPORT}))


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"not a zip", id="not a zip"),
        pytest.param(zipped({"a.xml": REPORT})[:-30], id="truncated"),
        pytest.param(encrypted(), id="encrypted"),
        pytest.param(wrong_checksum(), id="wrong checksum"),
        pytest.param(damaged_lzma(), id="damaged lzma"),
    ],
)
def test_damaged_archive_is_an_error(content: bytes) -> None:
    with pytest.raises(ArchiveError):
        read_archive(content)


def test_name_outside_the_folder_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    monkeypatch.chdir(folder)
    assert read_archive(zipped({"../x.xml": REPORT})).files_read == 1
    assert list(tmp_path.rglob("*")) == [folder]
