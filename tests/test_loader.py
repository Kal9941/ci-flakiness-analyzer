import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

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


def test_unreadable_subfolder_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copy(SYNTHETIC / "mixed.xml", tmp_path)
    (tmp_path / "a" / "locked").mkdir(parents=True)
    scandir: Callable[..., Any] = os.scandir

    def deny_locked(path: Any) -> Any:
        if Path(path).name == "locked":
            raise PermissionError(13, "Permission denied", str(path))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", deny_locked)

    got = load_folder(tmp_path)

    assert got.files_read == 1
    assert [(s.path, s.reason) for s in got.skipped] == [
        ("a/locked", "cannot be read: Permission denied")
    ]


def test_windows_junction_is_not_followed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A junction to a parent folder would count the same reports many times.
    shutil.copy(REAL / "pytest.xml", tmp_path)
    (tmp_path / "loop").mkdir()
    shutil.copy(REAL / "pytest.xml", tmp_path / "loop")
    monkeypatch.setattr(os.path, "isjunction", lambda path: Path(path).name == "loop")
    assert load_folder(tmp_path).files_read == 1
