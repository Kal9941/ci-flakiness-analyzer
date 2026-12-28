import json
import subprocess
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from flakiness.github import (
    ExpiredError,
    GitHub,
    GitHubError,
    RateLimitError,
    TooLargeError,
    find_token,
)
from flakiness.models import Artifact, Attempt, Job, Repository, Run
from tests.paths import FIXTURES

REPO = "Kal9941/selenium-java-cucumber-suite"
RUN = 51143418549
API = "api.github.com"

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def no_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("flakiness.github.RETRY_PAUSES", (0.0, 0.0))


def recorded(name: str) -> Any:
    return json.loads((FIXTURES / "github" / f"{name}.json").read_text(encoding="utf-8"))


def client(handler: Handler) -> GitHub:
    return GitHub("secret-token", httpx.MockTransport(handler))


def answer(value: object, status: int = 200) -> Handler:
    return lambda _: httpx.Response(status, json=value)


def at(text: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-22T{text}+00:00")


def test_records_of_a_real_run() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        name = {
            f"/repos/{REPO}/actions/runs": "runs",
            f"/repos/{REPO}/actions/runs/{RUN}/attempts/1": "attempt",
            f"/repos/{REPO}/actions/runs/{RUN}/jobs": "jobs",
            f"/repos/{REPO}/actions/artifacts": "artifacts",
        }[request.url.path]
        assert name != "jobs" or request.url.params["filter"] == "all"
        return httpx.Response(200, json=recorded(name))

    with client(handler) as github:
        assert list(github.runs(REPO)) == [
            Run(
                id=RUN,
                repository=REPO,
                workflow="Selenium Tests Pipeline",
                event="push",
                branch="main",
                commit="f1a2f685d33b7492989bfc4c6c8634a82d712952",
                tree="bc2df41833aed399e87f88a9a0b8ee217616ec75",
                created_at=at("19:01:38"),
                last_attempt=Attempt(2, "success", at("19:07:39"), at("19:09:00")),
            )
        ]
        assert github.attempt(REPO, RUN, 1) == Attempt(1, "failure", at("19:01:38"), at("19:05:15"))
        jobs = github.jobs(REPO, RUN)
        assert len(jobs) == 14
        assert jobs[0] == Job(
            157944800390,
            1,
            "Unit tests & docs lint",
            "success",
            at("19:01:46"),
            at("19:02:02"),
        )
        artifacts = list(github.artifacts(REPO))
        assert len(artifacts) == 5
        assert artifacts[0] == Artifact(
            17584207672, RUN, "reports-ui-chrome", 473060, at("19:08:56"), expired=False
        )


def test_name_as_the_api_writes_it() -> None:
    handler = answer({"id": 5, "full_name": "Owner/Repo", "default_branch": "main"})
    assert client(handler).repository("owner/repo") == Repository(5, "Owner/Repo", "main")


def test_follows_every_page() -> None:
    one = recorded("artifacts")["artifacts"][0]
    pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["per_page"] == "100"
        pages.append(request.url.params["page"])
        size = 100 if pages[-1] == "1" else 1
        return httpx.Response(200, json={"total_count": 101, "artifacts": [one] * size})

    assert len(list(client(handler).artifacts(REPO))) == 101
    assert pages == ["1", "2"]


def test_runs_in_progress_and_dynamic_are_left_out() -> None:
    run = recorded("runs")["workflow_runs"][0]
    runs = [
        {**run, "id": 1, "status": "in_progress", "conclusion": None},
        {**run, "id": 2, "event": "dynamic"},
        {**run, "id": 3},
    ]
    assert [r.id for r in client(answer({"workflow_runs": runs})).runs(REPO)] == [3]


def test_run_without_a_commit_is_no_other_code() -> None:
    run = {**recorded("runs")["workflow_runs"][0], "head_commit": None, "head_branch": None}
    [got] = client(answer({"workflow_runs": [run]})).runs(REPO)
    assert (got.tree, got.branch) == (got.commit, "")


def test_job_that_never_started_uses_its_creation_time() -> None:
    job = {**recorded("jobs")["jobs"][0], "started_at": None, "completed_at": None}
    job["created_at"] = "2026-12-22T19:01:40Z"
    [got] = client(answer({"jobs": [job]})).jobs(REPO, RUN)
    assert (got.started_at, got.completed_at) == (at("19:01:40"), None)


@pytest.mark.parametrize("status", [403, 429])
def test_rate_limit_says_when_to_resume(status: int) -> None:
    headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798485165"}
    github = client(lambda _: httpx.Response(status, headers=headers))
    with pytest.raises(RateLimitError) as caught:
        github.jobs(REPO, RUN)
    assert caught.value.resume_at == datetime(2026, 12, 28, 19, 12, 45, tzinfo=UTC)


@pytest.mark.parametrize("headers", [{"retry-after": "60"}, {}])
def test_too_many_requests_waits_a_minute(headers: dict[str, str]) -> None:
    before = datetime.now(UTC)
    with pytest.raises(RateLimitError) as caught:
        client(lambda _: httpx.Response(429, headers=headers)).jobs(REPO, RUN)
    minute = timedelta(seconds=60)
    assert before + minute <= caught.value.resume_at <= datetime.now(UTC) + minute


def test_secondary_rate_limit_without_headers() -> None:
    message = {"message": "You have exceeded a secondary rate limit. Please wait."}
    handler = lambda _: httpx.Response(403, json=message, headers={"x-ratelimit-remaining": "9"})  # noqa: E731
    with pytest.raises(RateLimitError):
        client(handler).jobs(REPO, RUN)


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, "refused the token"), (403, "not allowed"), (404, "not found"), (418, "answered 418")],
)
def test_other_refusals_are_not_a_rate_limit(status: int, message: str) -> None:
    github = client(lambda _: httpx.Response(status, headers={"x-ratelimit-remaining": "10"}))
    with pytest.raises(GitHubError, match=message) as caught:
        github.repository(REPO)
    assert not isinstance(caught.value, RateLimitError)


@pytest.mark.parametrize("problem", [502, httpx.ConnectError, httpx.ReadTimeout])
@pytest.mark.parametrize("failures", [2, 3])
def test_temporary_problem_is_tried_three_times(
    problem: int | type[httpx.TransportError], failures: int
) -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls > failures:
            return httpx.Response(200, content=b"zip")
        if isinstance(problem, int):
            return httpx.Response(problem)
        raise problem("no connection")

    github = client(handler)
    if failures == 2:
        assert github.download(REPO, 1, 100) == b"zip"
    else:
        with pytest.raises(GitHubError):
            github.download(REPO, 1, 100)
    assert calls == 3


def test_expired_download() -> None:
    with pytest.raises(ExpiredError):
        client(lambda _: httpx.Response(410)).download(REPO, 1, 100)


def test_download_over_the_limit_stops() -> None:
    sent = 0

    def body() -> Iterator[bytes]:
        nonlocal sent
        for _ in range(100):
            sent += 10
            yield b"x" * 10

    with pytest.raises(TooLargeError, match="larger than"):
        client(lambda _: httpx.Response(200, content=body())).download(REPO, 1, 50)
    assert sent < 100


def test_token_stays_on_the_api_host() -> None:
    seen: dict[str, str | None] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen[request.url.host] = request.headers.get("authorization")
        if request.url.host == API:
            return httpx.Response(302, headers={"location": "https://files.example/a?sig=s"})
        return httpx.Response(200, content=b"zip")

    assert client(handler).download(REPO, 1, 100) == b"zip"
    assert seen == {API: "Bearer secret-token", "files.example": None}


@pytest.mark.parametrize("status", [403, 404, 500])
def test_errors_never_show_the_token_or_a_signed_address(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == API:
            return httpx.Response(302, headers={"location": "https://files.example/a?sig=hidden"})
        return httpx.Response(status, text="sig=hidden")

    with pytest.raises(GitHubError) as caught:
        client(handler).download(REPO, 1, 100)
    assert "hidden" not in str(caught.value)
    assert "secret-token" not in str(caught.value)


@pytest.mark.parametrize("content", [b"<html>", b"[]", b'{"jobs": [{"id": 1}]}', b"{}"])
def test_answer_that_is_not_the_expected_json(content: bytes) -> None:
    with pytest.raises(GitHubError, match="unexpected answer"):
        client(lambda _: httpx.Response(200, content=content)).jobs(REPO, RUN)


def test_token_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    def gh(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        assert command[1:] == ["auth", "token"]
        return subprocess.CompletedProcess(command, 0, stdout="from-gh\n")

    monkeypatch.setattr("shutil.which", lambda _: "gh")
    monkeypatch.setattr("subprocess.run", gh)
    monkeypatch.setenv("GITHUB_TOKEN", " from-variable\n")
    assert find_token() == "from-variable"
    monkeypatch.setenv("GITHUB_TOKEN", "")
    assert find_token() == "from-gh"


@pytest.mark.parametrize("path", [None, "gh"])
def test_no_token_names_both_sources(monkeypatch: pytest.MonkeyPatch, path: str | None) -> None:
    def gh(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, stdout="")

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr("shutil.which", lambda _: path)
    monkeypatch.setattr("subprocess.run", gh)
    with pytest.raises(GitHubError, match=r"GITHUB_TOKEN.*gh auth login"):
        find_token()
