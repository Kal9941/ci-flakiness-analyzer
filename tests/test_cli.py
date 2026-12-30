import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from flakiness.cli import app
from tests.fake_github import FakeGitHub, FakeRepository
from tests.paths import REAL, SYNTHETIC
from tests.test_archive import zipped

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
    assert (got.exit_code, got.stdout) == (0, "0.7.0\n")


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


CONFIG = """
[[repository]]
name = "owner/one"
[[repository]]
name = "owner/two"
"""
COLLECTED = """\
owner/one: 1 new run, 2 jobs, 1 report, 1 execution
  junit-bad of run 1: not a valid zip file: File is not a zip file
  1 artifact expired
  1 artifact waits for its run to end
owner/two: nothing new
Database {db}: 1 test, 1 execution
"""


@pytest.fixture
def one() -> FakeRepository:
    repository = FakeRepository("owner/one")
    repository.add_run(1, 0)
    repository.add_job(1, 1, "lint", 0)
    repository.add_job(1, 1, "test", 1)
    report = zipped({"r.xml": '<testsuite><testcase name="n"/></testsuite>'})
    repository.add_artifact(11, 1, 5, report)
    repository.add_artifact(12, 1, 5, b"x", "junit-bad")
    repository.add_artifact(13, 1, 5, report, "junit-old", expired=True)
    repository.add_artifact(14, 1, 15, report, "junit-new")
    return repository


def run_collect(
    folder: Path, monkeypatch: pytest.MonkeyPatch, fake: FakeGitHub, config: str = CONFIG
) -> Result:
    (folder / "flakiness.toml").write_text(config, encoding="utf-8")
    monkeypatch.setattr("flakiness.cli.GitHub", lambda _token: fake.client())
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    return run("collect", "--config", folder / "flakiness.toml", "--db", folder / "a.db")


def test_collect_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, one: FakeRepository) -> None:
    got = run_collect(tmp_path, monkeypatch, FakeGitHub(one, FakeRepository("owner/two", 2)))
    assert got.stdout == COLLECTED.format(db=tmp_path / "a.db")
    assert (got.exit_code, got.stderr) == (0, "")


def test_collect_invalid_config_is_invalid_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeGitHub()
    got = run_collect(tmp_path, monkeypatch, fake, "[[repository]]")
    assert got.exit_code == 2
    assert "repository 1: name" in got.stderr
    assert not (tmp_path / "a.db").exists()
    assert fake.requests == []


def test_collect_without_a_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "flakiness.toml").write_text(CONFIG, encoding="utf-8")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr("shutil.which", lambda _: None)
    got = run("collect", "--config", tmp_path / "flakiness.toml", "--db", tmp_path / "a.db")
    assert (got.exit_code, got.stdout) == (1, "")
    assert got.stderr == "No GitHub token: set GITHUB_TOKEN or run gh auth login\n"
    assert not (tmp_path / "a.db").exists()


def test_collect_rate_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, one: FakeRepository
) -> None:
    one.zips[12] = 429
    fake = FakeGitHub(one, FakeRepository("owner/two", 2))
    got = run_collect(tmp_path, monkeypatch, fake)
    assert got.exit_code == 1
    assert got.stdout == (
        "owner/one: 1 new run, 2 jobs, 1 report, 1 execution\n"
        f"Database {tmp_path / 'a.db'}: 1 test, 1 execution\n"
    )
    assert got.stderr.startswith("GitHub rate limit reached. Run it again after 20")
    assert "/repos/owner/two" not in fake.requests


def test_collect_goes_on_after_a_missing_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, one: FakeRepository
) -> None:
    config = CONFIG.replace("owner/two", "owner/zero").replace("owner/one", "owner/two")
    config = config.replace("owner/zero", "owner/one")
    got = run_collect(tmp_path, monkeypatch, FakeGitHub(one), config)
    assert got.exit_code == 1
    assert got.stderr == "/repos/owner/two: not found, or not visible to this token\n"
    assert got.stdout.startswith("owner/one: 1 new run,")


def test_collect_into_another_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, one: FakeRepository
) -> None:
    (tmp_path / "a.db").write_text("<testsuite/>" * 200, encoding="utf-8")
    before = (tmp_path / "a.db").read_bytes()
    fake = FakeGitHub(one)
    got = run_collect(tmp_path, monkeypatch, fake)
    assert (got.exit_code, got.stdout) == (1, "")
    assert "is not a flakiness database" in got.stderr
    assert (tmp_path / "a.db").read_bytes() == before
    assert fake.requests == []


def test_collect_with_a_download_that_fails_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, one: FakeRepository
) -> None:
    one.zips[12] = 404
    got = run_collect(tmp_path, monkeypatch, FakeGitHub(one, FakeRepository("owner/two", 2)))
    assert got.exit_code == 1
    assert (
        "  not collected: junit-bad of run 1: /repos/owner/one/actions/artifacts/12/zip:"
        " not found, or not visible to this token\n"
    ) in got.stdout
    assert "owner/two: nothing new" in got.stdout


RUNS = "https://github.com/owner/one/actions/runs"
FLAKY = f"""\
1 run: 1 test, 2 jobs

Flaky tests (1 confirmed, 0 probable)
  confirmed  owner/one · CI · junit
    n
    failed in attempt 1, passed in attempt 2: {RUNS}/1
    failure rate: insufficient data (1 of 2)
    flip rate: insufficient data (2 executions on the default branch)

Flaky jobs (1 confirmed, 0 probable)
  confirmed  owner/one · CI
    test
    failed in attempt 1, passed in attempt 2: {RUNS}/1
    failure rate: insufficient data (1 of 2)
    flip rate: insufficient data (2 executions on the default branch)

Slow tests: insufficient data (no test with 10 executions or more)

Slower tests: insufficient data (no test with 20 executions or more)

Failure rate by week (UTC, from Monday; the last one may be incomplete)
  2026-12-21  tests: insufficient data (1 of 2)  jobs: insufficient data (1 of 3)
"""


@pytest.fixture
def flaky_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    one = FakeRepository("owner/one")
    one.add_run(1, 0, "failure")
    one.add_run(1, 20)
    one.add_job(1, 1, "lint", 0)
    one.add_job(1, 1, "test", 1, conclusion="failure")
    one.add_job(1, 2, "test", 21)
    for number, minute, content in ((11, 5, "<failure/>"), (12, 25, "")):
        text = f'<testsuite><testcase name="n">{content}</testcase></testsuite>'
        one.add_artifact(number, 1, minute, zipped({"r.xml": text}))
    got = run_collect(tmp_path, monkeypatch, FakeGitHub(one, FakeRepository("owner/two", 2)))
    assert got.exit_code == 0, got.output
    return tmp_path / "a.db"


def test_flaky_report(flaky_db: Path) -> None:
    got = run("report", "--db", flaky_db)
    assert (got.exit_code, got.stdout, got.stderr) == (0, FLAKY, "")


def test_flaky_report_leaves_out_the_ignored_jobs(flaky_db: Path, tmp_path: Path) -> None:
    config = tmp_path / "other.toml"
    # GitHub does not tell upper from lower case.
    config.write_text('[[repository]]\nname = "Owner/One"\nignore_jobs = ["te*"]', encoding="utf-8")
    got = run("report", "--db", flaky_db, "--config", config)
    assert got.exit_code == 0
    assert got.stdout.startswith("1 run: 1 test, 1 job (1 ignored by the configuration)\n")
    assert "\n\nFlaky jobs: none found\n\n" in got.stdout
    # The weekly rate leaves them out too.
    assert got.stdout.endswith("jobs: insufficient data (0 of 1)\n")


def test_flaky_report_of_an_import(tmp_path: Path) -> None:
    run("import", reports_folder(tmp_path), "--db", tmp_path / "a.db", "--repository", "a/b")
    got = run("report", "--db", tmp_path / "a.db")
    assert got.exit_code == 0
    assert got.stdout.startswith("No run collected yet\n")
    assert "imported report" in got.stdout


def test_flaky_report_never_creates_a_database(tmp_path: Path) -> None:
    assert run("report", "--db", tmp_path / "missing.db").exit_code == 2
    assert list(tmp_path.iterdir()) == []


def test_flaky_report_with_an_invalid_config(flaky_db: Path, tmp_path: Path) -> None:
    (tmp_path / "bad.toml").write_text("x = 1", encoding="utf-8")
    got = run("report", "--db", flaky_db, "--config", tmp_path / "bad.toml")
    assert got.exit_code == 2
    assert "unknown key x" in got.stderr


def test_flaky_report_of_another_file(tmp_path: Path) -> None:
    (tmp_path / "a.db").write_text("<testsuite/>" * 200, encoding="utf-8")
    got = run("report", "--db", tmp_path / "a.db")
    assert (got.exit_code, got.stdout) == (1, "")
    assert "is not a flakiness database" in got.stderr


def test_special_characters_of_a_title_are_escaped(tmp_path: Path) -> None:
    (tmp_path / "a.xml").write_text(
        '<testsuite><testcase name="a&#10;b" time="1"/></testsuite>', encoding="utf-8"
    )
    assert "  1.00s  a\\nb\n" in run("analyze", tmp_path).stdout


def unstyle(text: str) -> str:
    """On GitHub Actions a usage error has colors, also inside the name of an option."""
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def test_report_as_markdown(flaky_db: Path) -> None:
    got = run("report", "--db", flaky_db, "--format", "md")
    assert got.exit_code == 0
    assert got.stdout.startswith("## CI Flakiness\n\n1 run: 1 test, 2 jobs\n")
    assert got.stdout.endswith("may be incomplete\n")


@pytest.mark.parametrize(
    ("format_name", "first"), [("md", "## CI Flakiness"), ("terminal", "1 run: 1 test, 2 jobs")]
)
def test_report_to_a_file(flaky_db: Path, tmp_path: Path, format_name: str, first: str) -> None:
    out = tmp_path / "r.txt"
    out.write_text("old " * 9999, encoding="utf-8")
    got = run("report", "--db", flaky_db, "--format", format_name, "--out", out)
    assert (got.exit_code, got.stdout) == (0, f"Report written to {out}\n")
    content = out.read_bytes()
    assert content.decode().splitlines()[0] == first
    assert "owner/one · CI · junit" in content.decode()
    assert b"\r" not in content
    assert (content.endswith(b"\n"), content.endswith(b"\n\n")) == (True, False)


@pytest.mark.parametrize("option", ["--db", "--config"])
@pytest.mark.parametrize("other_spelling", [False, True])
def test_report_never_replaces_its_own_input(
    flaky_db: Path, tmp_path: Path, option: str, other_spelling: bool
) -> None:
    config = tmp_path / "f.toml"
    config.write_text('[[repository]]\nname = "owner/one"', encoding="utf-8")
    target = {"--db": flaky_db, "--config": config}[option]
    before = target.read_bytes()
    (tmp_path / "sub").mkdir()
    out = tmp_path / "sub" / ".." / target.name if other_spelling else target
    got = run("report", "--db", flaky_db, "--config", config, "--format", "md", "--out", out)
    assert got.exit_code == 2
    assert "--out" in unstyle(got.stderr)
    assert target.read_bytes() == before


def test_report_to_a_folder_that_does_not_exist(flaky_db: Path, tmp_path: Path) -> None:
    out = tmp_path / "missing" / "r.md"
    got = run("report", "--db", flaky_db, "--format", "md", "--out", out)
    assert (got.exit_code, got.stdout) == (1, "")
    assert got.stderr.startswith(f"Cannot write {out}: ")
    assert not out.parent.exists()


def test_report_with_invalid_options(flaky_db: Path, tmp_path: Path) -> None:
    assert run("report", "--db", flaky_db, "--out", tmp_path).exit_code == 2
    assert run("report", "--db", flaky_db, "--format", "pdf").exit_code == 2


def test_report_that_fails_keeps_the_old_file(tmp_path: Path) -> None:
    (tmp_path / "a.db").write_text("<testsuite/>" * 200, encoding="utf-8")
    out = tmp_path / "r.md"
    out.write_text("old", encoding="utf-8")
    assert run("report", "--db", tmp_path / "a.db", "--out", out).exit_code == 1
    assert out.read_text(encoding="utf-8") == "old"


def test_report_as_html(flaky_db: Path, tmp_path: Path) -> None:
    out = tmp_path / "r.html"
    got = run("report", "--db", flaky_db, "--format", "html", "--out", out)
    assert (got.exit_code, got.stdout) == (0, f"Report written to {out}\n")
    content = out.read_text(encoding="utf-8")
    assert content.startswith("<!doctype html>")
    assert "owner/one · CI · junit" in content


def test_html_needs_a_file(flaky_db: Path) -> None:
    got = run("report", "--db", flaky_db, "--format", "html")
    assert (got.exit_code, got.stdout) == (2, "")
    assert "--format html needs --out" in unstyle(got.stderr)


def test_dashboard(flaky_db: Path, tmp_path: Path) -> None:
    out = tmp_path / "d.html"
    out.write_text("old " * 9999, encoding="utf-8")
    got = run("dashboard", "--db", flaky_db, "--out", out)
    assert (got.exit_code, got.stdout) == (0, f"Dashboard written to {out}\n")
    content = out.read_bytes()
    assert content.startswith(b"<!doctype html>")
    assert content.endswith(b"</html>\n")
    assert b"\r" not in content
    assert b'"name":"lint"' in content


def test_dashboard_leaves_out_the_ignored_jobs(flaky_db: Path, tmp_path: Path) -> None:
    config = tmp_path / "f.toml"
    config.write_text('[[repository]]\nname = "owner/one"\nignore_jobs = ["li*"]', encoding="utf-8")
    out = tmp_path / "d.html"
    assert run("dashboard", "--db", flaky_db, "--config", config, "--out", out).exit_code == 0
    content = out.read_text(encoding="utf-8")
    assert '"name":"lint"' not in content
    assert '"ignored":1' in content


def test_dashboard_needs_a_file(flaky_db: Path) -> None:
    got = run("dashboard", "--db", flaky_db)
    assert got.exit_code == 2
    assert "--out" in unstyle(got.stderr)


@pytest.mark.parametrize("option", ["--db", "--config"])
def test_dashboard_never_replaces_its_own_input(
    flaky_db: Path, tmp_path: Path, option: str
) -> None:
    config = tmp_path / "f.toml"
    config.write_text('[[repository]]\nname = "owner/one"', encoding="utf-8")
    target = {"--db": flaky_db, "--config": config}[option]
    before = target.read_bytes()
    got = run("dashboard", "--db", flaky_db, "--config", config, "--out", target)
    assert got.exit_code == 2
    assert "it is a file that this command reads" in unstyle(got.stderr)
    assert target.read_bytes() == before


def test_dashboard_to_a_folder_that_does_not_exist(flaky_db: Path, tmp_path: Path) -> None:
    out = tmp_path / "missing" / "d.html"
    got = run("dashboard", "--db", flaky_db, "--out", out)
    assert (got.exit_code, got.stdout) == (1, "")
    assert got.stderr.startswith(f"Cannot write {out}: ")


def test_dashboard_of_another_file(tmp_path: Path) -> None:
    (tmp_path / "a.db").write_text("<testsuite/>" * 200, encoding="utf-8")
    got = run("dashboard", "--db", tmp_path / "a.db", "--out", tmp_path / "d.html")
    assert (got.exit_code, got.stdout) == (1, "")
    assert not (tmp_path / "d.html").exists()


def change(database: Path, statement: str) -> None:
    connection = sqlite3.connect(database)
    with connection:
        connection.execute(statement)
    connection.close()


@pytest.fixture
def previous_db(flaky_db: Path) -> Path:
    return Path(shutil.copy(flaky_db, flaky_db.with_name("previous.db")))


def test_verify_a_history_that_grew(flaky_db: Path, previous_db: Path) -> None:
    for table, row in (("executions", "report_id = 2"), ("reports", "id = 2")):
        change(previous_db, f"DELETE FROM {table} WHERE {row}")  # noqa: S608
    got = run("verify", "--db", flaky_db, "--previous", previous_db)
    assert (got.exit_code, got.stdout, got.stderr) == (
        0,
        "Nothing lost: 1 run (0 new), 2 executions (1 new)\n",
        "",
    )


def test_verify_a_history_that_lost_rows(flaky_db: Path, previous_db: Path) -> None:
    change(flaky_db, "DELETE FROM executions")
    change(flaky_db, "DELETE FROM jobs WHERE attempt = 2")
    got = run("verify", "--db", flaky_db, "--previous", previous_db)
    assert (got.exit_code, got.stdout, got.stderr) == (
        1,
        "",
        "History lost: 1 job, 2 executions\n",
    )


@pytest.mark.parametrize("option", ["--db", "--previous"])
def test_verify_a_damaged_history(flaky_db: Path, previous_db: Path, option: str) -> None:
    damaged = {"--db": flaky_db, "--previous": previous_db}[option]
    change(damaged, "DELETE FROM tests")
    got = run("verify", "--db", flaky_db, "--previous", previous_db)
    assert (got.exit_code, got.stdout, got.stderr) == (
        1,
        "",
        f"{damaged} is damaged:\n  broken reference in executions\n",
    )


def test_verify_two_damaged_histories_names_the_new_one(flaky_db: Path, previous_db: Path) -> None:
    for damaged in (flaky_db, previous_db):
        change(damaged, "DELETE FROM tests")
    got = run("verify", "--db", flaky_db, "--previous", previous_db)
    assert (got.exit_code, got.stdout) == (1, "")
    assert got.stderr.startswith(f"{flaky_db} is damaged:")


def test_verify_a_history_with_no_run(tmp_path: Path) -> None:
    for name in ("a.db", "previous.db"):
        (tmp_path / name).touch()
    got = run("verify", "--db", tmp_path / "a.db", "--previous", tmp_path / "previous.db")
    assert (got.exit_code, got.stdout, got.stderr) == (1, "", f"{tmp_path / 'a.db'} has no run\n")


def test_verify_against_a_copy_with_no_run(flaky_db: Path) -> None:
    empty = flaky_db.with_name("previous.db")
    empty.touch()
    got = run("verify", "--db", flaky_db, "--previous", empty)
    assert (got.exit_code, got.stdout, got.stderr) == (1, "", f"{empty} has no run\n")


def test_verify_needs_two_files(flaky_db: Path) -> None:
    got = run("verify", "--db", flaky_db, "--previous", flaky_db)
    assert got.exit_code == 2
    assert "it is the same file as --db" in unstyle(got.stderr)


@pytest.mark.parametrize("missing", ["--db", "--previous"])
def test_verify_never_creates_a_database(flaky_db: Path, missing: str) -> None:
    absent = flaky_db.with_name("absent.db")
    files = {"--db": flaky_db, "--previous": flaky_db, missing: absent}
    got = run("verify", *(part for option in files.items() for part in option))
    assert got.exit_code == 2
    assert "does not exist" in unstyle(got.stderr)
    assert not absent.exists()


@pytest.mark.parametrize("option", ["--db", "--previous"])
def test_verify_another_file(flaky_db: Path, previous_db: Path, option: str) -> None:
    other = {"--db": flaky_db, "--previous": previous_db}[option]
    other.write_text("<testsuite/>" * 200, encoding="utf-8")
    got = run("verify", "--db", flaky_db, "--previous", previous_db)
    assert (got.exit_code, got.stdout) == (1, "")
    assert got.stderr.startswith(f"{other} is not a flakiness database")
