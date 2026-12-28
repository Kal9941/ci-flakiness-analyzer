import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from flakiness.collector import ARCHIVE_LIMIT, Progress, Target, attempt_of, collect, own_jobs
from flakiness.github import RateLimitError
from flakiness.models import Attempt, Job
from flakiness.store import Store
from tests.fake_github import START, FakeGitHub, FakeRepository
from tests.test_archive import zipped
from tests.test_github import recorded

TARGET = Target("owner/repo")
PASSED = zipped({"r.xml": '<testsuite><testcase name="n" time="1"/></testsuite>'})
FAILED = zipped({"r.xml": '<testsuite><testcase name="n"><failure/></testcase></testsuite>'})


def run_collect(database: Path, fake: FakeGitHub, target: Target = TARGET) -> Progress:
    progress = Progress()
    with Store(database) as store, fake.client() as github:
        collect(github, store, target, progress)
    return progress


def rows(database: Path, query: str) -> list[tuple[Any, ...]]:
    connection = sqlite3.connect(database)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


@pytest.fixture
def repository() -> FakeRepository:
    """One run: it fails, and passes when it runs again."""
    fake = FakeRepository()
    fake.add_run(1, 0, "failure")
    fake.add_run(1, 20)
    fake.add_job(1, 1, "lint", 0)
    fake.add_job(1, 1, "test", 1)
    fake.add_job(1, 2, "lint", 0)
    fake.add_job(1, 2, "test", 21)
    fake.add_artifact(11, 1, 5, FAILED)
    fake.add_artifact(12, 1, 25, PASSED)
    return fake


def test_second_collection_downloads_nothing(tmp_path: Path, repository: FakeRepository) -> None:
    first = run_collect(tmp_path / "a.db", FakeGitHub(repository))
    assert first == Progress(runs=1, jobs=3, reports=2, executions=2)
    fake = FakeGitHub(repository)
    assert run_collect(tmp_path / "a.db", fake) == Progress()
    root = "/repos/owner/repo"
    assert fake.requests == [root, f"{root}/actions/runs", f"{root}/actions/artifacts"]


def test_copied_jobs_count_once() -> None:
    jobs = [
        Job(
            j["id"],
            j["run_attempt"],
            j["name"],
            j["conclusion"],
            datetime.fromisoformat(j["started_at"]),
            None,
        )
        for j in recorded("jobs")["jobs"]
    ]
    got = own_jobs(reversed(jobs))
    # 7 of attempt 1, then "Commit messages", skipped both times, and the job that had failed.
    assert [j.id for j in got if j.attempt == 2] == [157949420850, 157949420988]
    assert len(got) == 9


def test_equal_jobs_of_one_attempt_both_stay() -> None:
    jobs = [Job(number, 1, "test", "success", START, None) for number in (1, 2)]
    assert own_jobs(jobs) == jobs


def test_artifact_goes_to_the_attempt_of_its_time(
    tmp_path: Path, repository: FakeRepository
) -> None:
    run_collect(tmp_path / "a.db", FakeGitHub(repository))
    assert rows(
        tmp_path / "a.db",
        "SELECT run_id, attempt, name, status FROM executions JOIN tests ON tests.id = test_id"
        " JOIN reports ON reports.id = report_id ORDER BY attempt",
    ) == [(1, 1, "n", "failed"), (1, 2, "n", "passed")]


def test_new_attempt_of_a_known_run_is_collected(
    tmp_path: Path, repository: FakeRepository
) -> None:
    run_collect(tmp_path / "a.db", FakeGitHub(repository))
    repository.add_run(1, 40)
    repository.add_job(1, 3, "lint", 0)
    repository.add_job(1, 3, "test", 41)
    repository.add_artifact(13, 1, 45, PASSED)
    fake = FakeGitHub(repository)
    assert run_collect(tmp_path / "a.db", fake) == Progress(runs=1, jobs=1, reports=1, executions=1)
    assert fake.downloads == [13]
    assert rows(tmp_path / "a.db", "SELECT count(*) FROM jobs") == [(4,)]


def test_rerun_during_the_collection_waits(tmp_path: Path) -> None:
    repository = FakeRepository()
    repository.add_run(1, 0)
    repository.add_job(1, 1, "test", 1)
    # The list of runs still says attempt 1.
    repository.add_job(1, 2, "test", 21)
    repository.add_artifact(12, 1, 25, PASSED)
    got = run_collect(tmp_path / "a.db", FakeGitHub(repository))
    assert got == Progress(runs=1, jobs=1, waiting=1)
    repository.add_run(1, 20)
    got = run_collect(tmp_path / "a.db", FakeGitHub(repository))
    assert got == Progress(runs=1, jobs=1, reports=1, executions=1)
    assert rows(tmp_path / "a.db", "SELECT attempt FROM reports") == [(2,)]


def test_interruption_before_the_artifacts_continues(
    tmp_path: Path, repository: FakeRepository
) -> None:
    repository.zips[12] = 429
    progress = Progress()
    with Store(tmp_path / "a.db") as store, FakeGitHub(repository).client() as github:
        with pytest.raises(RateLimitError):
            collect(github, store, TARGET, progress)
    assert progress == Progress(runs=1, jobs=3, reports=1, executions=1)
    repository.zips[12] = PASSED
    fake = FakeGitHub(repository)
    assert run_collect(tmp_path / "a.db", fake) == Progress(reports=1, executions=1)
    assert fake.downloads == [12]


def test_expired_artifact_is_recorded(tmp_path: Path) -> None:
    repository = FakeRepository()
    repository.add_run(1, 0)
    repository.add_artifact(11, 1, 5, PASSED, expired=True)
    repository.add_artifact(12, 1, 6, 410)
    fake = FakeGitHub(repository)
    assert run_collect(tmp_path / "a.db", fake) == Progress(runs=1, expired=2)
    assert fake.downloads == [12]
    fake = FakeGitHub(repository)
    assert run_collect(tmp_path / "a.db", fake) == Progress()
    assert fake.downloads == []
    assert rows(tmp_path / "a.db", "SELECT state FROM artifacts") == [("expired",), ("expired",)]


def test_unusable_artifacts_do_not_stop(tmp_path: Path) -> None:
    repository = FakeRepository()
    repository.add_run(1, 0)
    repository.add_artifact(11, 1, 5, b"not a zip")
    repository.add_artifact(12, 1, 5, PASSED, "junit-big", size=ARCHIVE_LIMIT + 1)
    repository.add_artifact(13, 1, 5, zipped({"log.txt": "x"}), "junit-text")
    repository.add_artifact(14, 1, 5, zipped({"c.xml": "<coverage/>"}), "junit-other")
    repository.add_artifact(15, 1, 5, PASSED, "junit-good")
    fake = FakeGitHub(repository)
    got = run_collect(tmp_path / "a.db", fake)
    assert (got.reports, len(got.unusable)) == (1, 4)
    assert got.unusable[0].startswith("junit of run 1: not a valid zip file")
    assert got.unusable[1:] == [
        "junit-big of run 1: larger than 50 MB",
        "junit-text of run 1: no JUnit report",
        "junit-other of run 1: c.xml: not a JUnit report",
    ]
    assert fake.downloads == [11, 13, 14, 15]
    fake = FakeGitHub(repository)
    assert run_collect(tmp_path / "a.db", fake) == Progress()
    assert fake.downloads == []


def test_broken_file_next_to_a_good_one_is_reported(tmp_path: Path) -> None:
    repository = FakeRepository()
    repository.add_run(1, 0)
    content = zipped({"a.xml": "<testsuite/>", "b.xml": "<testsuite"})
    repository.add_artifact(11, 1, 5, content)
    got = run_collect(tmp_path / "a.db", FakeGitHub(repository))
    assert got.reports == 1
    [problem] = got.unusable
    assert problem.startswith("junit of run 1: b.xml: not valid XML")


def test_alias_keeps_one_history(tmp_path: Path) -> None:
    repository = FakeRepository()
    for run, name in ((1, "reports-ui-chrome"), (2, "junit-ui-chrome")):
        repository.add_run(run, 0)
        repository.add_artifact(run, run, 5, PASSED, name)
    target = Target("owner/repo", ("junit*", "reports-*"), {"reports-ui-chrome": "junit-ui-chrome"})
    run_collect(tmp_path / "a.db", FakeGitHub(repository), target)
    counts = "SELECT (SELECT count(*) FROM tests), (SELECT count(*) FROM executions)"
    assert rows(tmp_path / "a.db", counts) == [(1, 2)]
    assert rows(tmp_path / "a.db", "SELECT DISTINCT artifact FROM tests") == [("junit-ui-chrome",)]
    assert rows(tmp_path / "a.db", "SELECT name FROM artifacts ORDER BY id") == [
        ("reports-ui-chrome",),
        ("junit-ui-chrome",),
    ]


def test_only_the_configured_artifacts(tmp_path: Path, repository: FakeRepository) -> None:
    repository.add_artifact(13, 1, 25, PASSED, "allure-report")
    # Its run was deleted, or is one that GitHub starts for itself.
    repository.add_artifact(14, 99, 25, PASSED)
    fake = FakeGitHub(repository)
    run_collect(tmp_path / "a.db", fake)
    assert fake.downloads == [11, 12]


def test_name_as_the_api_writes_it(tmp_path: Path, repository: FakeRepository) -> None:
    run_collect(tmp_path / "a.db", FakeGitHub(repository), Target("OWNER/Repo"))
    for table in ("runs", "reports", "tests"):
        names = rows(tmp_path / "a.db", f"SELECT DISTINCT repository FROM {table}")  # noqa: S608
        assert names == [("owner/repo",)]


@given(st.lists(st.tuples(st.integers(1, 60), st.integers(0, 60)), min_size=1), st.data())
def test_time_inside_an_attempt_finds_it(
    lengths: list[tuple[int, int]], data: st.DataObject
) -> None:
    attempts = []
    start = START
    for number, (length, pause) in enumerate(lengths, 1):
        end = start + timedelta(seconds=length)
        attempts.append(Attempt(number, "success", start, end))
        start = end + timedelta(seconds=pause + 1)
    chosen = data.draw(st.sampled_from(attempts))
    inside = data.draw(st.integers(0, lengths[chosen.number - 1][0]))
    assert attempt_of(chosen.started_at + timedelta(seconds=inside), attempts) == chosen.number
    second = timedelta(seconds=1)
    assert attempt_of(attempts[0].started_at - second, attempts) is None
    assert attempt_of(attempts[-1].updated_at + second, attempts) is None
