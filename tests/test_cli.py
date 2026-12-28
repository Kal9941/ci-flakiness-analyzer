import os
import shutil
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner, Result

from flakiness.cli import app
from tests.paths import REAL, SYNTHETIC

REPORT = """\
5 tests in 1 file: 2 passed, 2 failed, 1 skipped

Failed (2)
  checkout > cart > breaks
    boom
  checkout > cart > fails
    expected 2

Slowest (4)
  1234.50s  checkout > cart > long
     1.50s  checkout > cart > fails
     0.50s  checkout > cart > passes
     0.10s  checkout > cart > breaks

Skipped files (1)
  broken.xml: not valid XML"""


def run(*args: str | Path) -> Result:
    return CliRunner().invoke(app, [str(arg) for arg in args])


def test_report_text(tmp_path: Path) -> None:
    shutil.copy(SYNTHETIC / "mixed.xml", tmp_path)
    (tmp_path / "broken.xml").write_text("<testsuite", encoding="utf-8")
    got = run("analyze", tmp_path)
    assert got.exit_code == 0
    assert got.stdout.startswith(REPORT)


def test_slowest_limits_the_list() -> None:
    got = run("analyze", SYNTHETIC, "--slowest", "1")
    assert "Slowest (1)\n  1234.50s  checkout > cart > long\n" in got.stdout
    assert "Skipped files" not in got.stdout


def test_missing_folder_is_invalid_usage(tmp_path: Path) -> None:
    assert run("analyze", tmp_path / "missing").exit_code == 2


def test_slowest_below_one_is_invalid_usage() -> None:
    assert run("analyze", SYNTHETIC, "--slowest", "0").exit_code == 2


def test_no_xml_is_an_error(tmp_path: Path) -> None:
    got = run("analyze", tmp_path)
    assert (got.exit_code, got.stdout) == (1, "")
    assert got.stderr == f"No XML file found in {tmp_path}\n"


def test_all_files_invalid_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "coverage.xml").write_text("<coverage/>", encoding="utf-8")
    got = run("analyze", tmp_path)
    assert (got.exit_code, got.stdout) == (1, "")
    assert "coverage.xml: not a JUnit report" in got.stderr


def test_reports_without_tests_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "empty.xml").write_text("<testsuite/>", encoding="utf-8")
    got = run("analyze", tmp_path)
    assert (got.exit_code, got.stdout) == (1, "")
    assert got.stderr == "The reports have no test\n"


def test_missing_durations_are_reported(tmp_path: Path) -> None:
    shutil.copy(REAL / "pgtap.xml", tmp_path)
    got = run("analyze", tmp_path)
    assert got.exit_code == 0
    assert "Slowest (0)\n  5 tests have no duration in the report\n" in got.stdout


def test_version() -> None:
    got = run("--version")
    assert (got.exit_code, got.stdout) == (0, "0.1.0\n")


def test_special_names_survive_a_legacy_console(tmp_path: Path) -> None:
    (tmp_path / "report.xml").write_text(
        '<testsuite><testcase name="login ✓ test_x[body0]" time="1"/></testsuite>',
        encoding="utf-8",
    )
    got = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "flakiness", "analyze", str(tmp_path)],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "cp1252:strict"},
    )
    assert got.returncode == 0, got.stderr
    assert b"login ? test_x[body0]" in got.stdout


def test_suite_equal_to_the_class_is_shown_once(tmp_path: Path) -> None:
    (tmp_path / "report.xml").write_text(
        '<testsuite name="a.spec.ts"><testcase classname="a.spec.ts" name="b" time="1"/>'
        "</testsuite>",
        encoding="utf-8",
    )
    assert "  1.00s  a.spec.ts > b\n" in run("analyze", tmp_path).stdout


def test_title_shows_the_project(tmp_path: Path) -> None:
    shutil.copy(REAL / "playwright.xml", tmp_path)
    got = run("analyze", tmp_path, "--slowest", "1")
    name = "Shopping cart › Should add an item and show it in the cart"
    assert f"  1.86s  tests/ui/cart.spec.ts > {name} [firefox]\n" in got.stdout
