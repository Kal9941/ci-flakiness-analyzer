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
    assert (got.exit_code, got.stdout) == (0, "0.2.0\n")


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


IMPORTED = """\
2 new reports, 1 already known: 10 executions, 10 new tests
Database {database}: 10 tests, 10 executions

Skipped files (1)
  broken.xml: not valid XML"""


def reports_folder(folder: Path) -> Path:
    reports = folder / "reports"
    reports.mkdir()
    shutil.copy(SYNTHETIC / "mixed.xml", reports)
    shutil.copy(SYNTHETIC / "mixed.xml", reports / "copy.xml")
    shutil.copy(REAL / "pytest.xml", reports)
    (reports / "broken.xml").write_text("<testsuite", encoding="utf-8")
    return reports


def test_import_text(tmp_path: Path) -> None:
    database = tmp_path / "a.db"
    got = run("import", reports_folder(tmp_path), "--db", database, "--repository", "me/app")
    assert got.exit_code == 0
    assert got.stdout.startswith(IMPORTED.format(database=database))


def test_import_again_adds_nothing(tmp_path: Path) -> None:
    command = ("import", reports_folder(tmp_path), "--db", tmp_path / "a.db")
    run(*command, "--repository", "me/app")
    got = run(*command, "--repository", "me/app")
    assert got.stdout.startswith("0 new reports, 3 already known: 0 executions, 0 new tests\n")
    assert "10 tests, 10 executions\n" in got.stdout


def test_import_keeps_the_sources_apart(tmp_path: Path) -> None:
    command = ("import", reports_folder(tmp_path), "--db", tmp_path / "a.db", "--repository", "r")
    run(*command, "--workflow", "CI", "--artifact", "junit")
    run(*command, "--workflow", "Nightly", "--artifact", "junit")
    got = run(*command, "--workflow", "CI", "--artifact", "junit-edge")
    assert ": 30 tests, 30 executions\n" in got.stdout


def test_import_needs_a_repository(tmp_path: Path) -> None:
    reports = reports_folder(tmp_path)
    assert run("import", reports, "--db", tmp_path / "a.db").exit_code == 2
    assert run("import", reports, "--db", tmp_path / "a.db", "--repository", " ").exit_code == 2
    assert not (tmp_path / "a.db").exists()


def test_import_with_nothing_readable(tmp_path: Path) -> None:
    got = run("import", tmp_path, "--db", tmp_path / "a.db", "--repository", "me/app")
    assert (got.exit_code, got.stdout) == (1, "")
    assert got.stderr == f"No XML file found in {tmp_path}\n"
    assert not (tmp_path / "a.db").exists()


def test_import_into_another_file(tmp_path: Path) -> None:
    reports = reports_folder(tmp_path)
    target = reports / "pytest.xml"
    before = target.read_bytes()
    got = run("import", reports, "--db", target, "--repository", "me/app")
    assert (got.exit_code, got.stdout) == (1, "")
    assert "is not a flakiness database" in got.stderr
    assert target.read_bytes() == before


def test_import_warns_when_two_files_have_the_same_test(tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    reports.mkdir()
    for name, result in (("a", ""), ("b", "<failure/>")):
        (reports / f"{name}.xml").write_text(
            f'<testsuite name="s"><testcase name="works">{result}</testcase></testsuite>',
            encoding="utf-8",
        )
    got = run("import", reports, "--db", tmp_path / "a.db", "--repository", "me/app")
    assert got.exit_code == 0
    assert got.stderr == (
        "Warning: 1 test appears in more than one file and is stored as several runs of it.\n"
        "If the files are parts of one run, import each part with its own --artifact.\n"
    )


def test_import_does_not_warn_about_a_copy_of_the_same_file(tmp_path: Path) -> None:
    got = run(
        "import", reports_folder(tmp_path), "--db", tmp_path / "a.db", "--repository", "me/app"
    )
    assert got.stderr == ""


def test_import_refuses_a_name_that_is_not_text(tmp_path: Path) -> None:
    command = ("import", reports_folder(tmp_path), "--db", tmp_path / "a.db")
    assert run(*command, "--repository", "caf\udce9").exit_code == 2
    assert run(*command, "--repository", "r", "--artifact", "caf\udce9").exit_code == 2
