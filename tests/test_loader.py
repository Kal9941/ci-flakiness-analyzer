import shutil
from pathlib import Path

import pytest

from flakiness import loader
from flakiness.loader import LoadResult, load_folder
from flakiness.models import Execution
from tests.paths import REAL, SYNTHETIC


def test_reads_subfolders_and_reports_what_it_skips(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    shutil.copy(SYNTHETIC / "mixed.xml", tmp_path / "mixed.XML")
    shutil.copy(REAL / "pytest.xml", tmp_path / "sub" / "pytest.xml")
    (tmp_path / "broken.xml").write_text("<testsuite", encoding="utf-8")
    (tmp_path / "sub" / "coverage.xml").write_text("<coverage/>", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("not a report", encoding="utf-8")

    got = load_folder(tmp_path)

    assert (len(got.executions), got.files_read) == (10, 2)
    assert [s.path for s in got.skipped] == ["broken.xml", "sub/coverage.xml"]
    assert got.skipped[1].reason == "not a JUnit report"


def test_folder_without_xml(tmp_path: Path) -> None:
    assert load_folder(tmp_path) == LoadResult(executions=(), files_read=0, skipped=())


def test_unreadable_file_is_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def deny(path: Path) -> list[Execution]:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(loader, "parse_file", deny)
    (tmp_path / "locked.xml").touch()

    got = load_folder(tmp_path)

    assert got.files_read == 0
    assert got.skipped[0].reason == "cannot be read: Permission denied"
