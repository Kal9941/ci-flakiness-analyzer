"""GitHub Actions over HTTP. It only reads: every request is a GET."""

import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from types import TracebackType
from typing import Any, Self

import httpx

from flakiness.models import Artifact, Attempt, Job, Repository, Run

PAGE_SIZE = 100
TIMEOUT = 30.0
# Seconds before the second and the third try.
RETRY_PAUSES = (1.0, 2.0)
# When GitHub asks to slow down without saying for how long.
DEFAULT_WAIT = 60


class GitHubError(Exception):
    """GitHub gave no usable answer. The text never has the token or a signed address."""


class ExpiredError(GitHubError):
    """The artifact no longer exists."""


class RateLimitError(GitHubError):
    def __init__(self, resume_at: datetime) -> None:
        super().__init__("GitHub rate limit reached")
        self.resume_at = resume_at


class TooLargeError(GitHubError):
    """The file is over the limit of the caller."""


class TokenError(GitHubError):
    """The token does not work: nothing else will."""


class TemporaryError(GitHubError):
    """Worth another try."""


def find_token() -> str:
    if token := os.environ.get("GITHUB_TOKEN", "").strip():
        return token
    if gh := shutil.which("gh"):
        got = subprocess.run(  # noqa: S603
            [gh, "auth", "token"], capture_output=True, text=True, check=False
        )
        if got.returncode == 0 and (token := got.stdout.strip()):
            return token
    raise GitHubError("No GitHub token: set GITHUB_TOKEN or run gh auth login")


class GitHub:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(
            base_url="https://api.github.com",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "User-Agent": "ci-flakiness-analyzer",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=TIMEOUT,
            transport=transport,
            # A download is a redirect to another host, where httpx does not send the token.
            follow_redirects=True,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._http.close()

    def repository(self, name: str) -> Repository:
        return self._one(
            f"/repos/{name}",
            lambda item: Repository(int(item["id"]), item["full_name"], item["default_branch"]),
        )

    def runs(self, repository: str) -> Iterator[Run]:
        """The finished runs of the workflows, without the ones GitHub starts for itself."""
        for item in self._items(f"/repos/{repository}/actions/runs", "workflow_runs"):
            with _expected(repository):
                if item["status"] != "completed" or item["event"] == "dynamic":
                    continue
                run = _run(repository, item)
            yield run

    def attempt(self, repository: str, run_id: int, number: int) -> Attempt:
        return self._one(f"/repos/{repository}/actions/runs/{run_id}/attempts/{number}", _attempt)

    def jobs(self, repository: str, run_id: int) -> list[Job]:
        """The jobs of every attempt, with the copies GitHub makes of the ones not run again."""
        path = f"/repos/{repository}/actions/runs/{run_id}/jobs"
        jobs: list[Job] = []
        for item in self._items(path, "jobs", filter="all"):
            with _expected(repository):
                jobs.append(_job(item))
        return jobs

    def artifacts(self, repository: str) -> Iterator[Artifact]:
        for item in self._items(f"/repos/{repository}/actions/artifacts", "artifacts"):
            with _expected(repository):
                artifact = _artifact(item)
            yield artifact

    def download(self, repository: str, artifact_id: int, limit: int) -> bytes:
        """The zip of an artifact, up to a number of bytes."""
        return self._get(f"/repos/{repository}/actions/artifacts/{artifact_id}/zip", {}, limit)

    def _one[T](self, path: str, build: Callable[[Any], T]) -> T:
        content = self._get(path, {})
        with _expected(path):
            return build(json.loads(content))

    def _items(self, path: str, key: str, **params: str) -> Iterator[Any]:
        page = 1
        while True:
            content = self._get(path, {**params, "per_page": str(PAGE_SIZE), "page": str(page)})
            with _expected(path):
                items = list(json.loads(content)[key])
            yield from items
            if len(items) < PAGE_SIZE:
                return
            page += 1

    def _get(self, path: str, params: dict[str, str], limit: int | None = None) -> bytes:
        for pause in RETRY_PAUSES:
            try:
                return self._try(path, params, limit)
            except TemporaryError:
                time.sleep(pause)
        return self._try(path, params, limit)

    def _try(self, path: str, params: dict[str, str], limit: int | None) -> bytes:
        try:
            with self._http.stream("GET", path, params=params) as response:
                _check(path, response)
                content = bytearray()
                for chunk in response.iter_bytes():
                    content += chunk
                    if limit is not None and len(content) > limit:
                        raise TooLargeError(f"{path} is larger than {limit} bytes")
                return bytes(content)
        except httpx.HTTPError as error:
            # Only the kind of error: its text can have the address of a download.
            raise TemporaryError(f"{path}: {type(error).__name__}") from error


def _check(path: str, response: httpx.Response) -> None:
    status = response.status_code
    if status == HTTPStatus.OK:
        return
    headers = response.headers
    if status in {HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS}:
        reset = headers.get("x-ratelimit-reset", "")
        if headers.get("x-ratelimit-remaining") == "0" and reset.isdecimal():
            raise RateLimitError(datetime.fromtimestamp(int(reset), UTC))
        wait = headers.get("retry-after", "")
        # The secondary limit can come with no header at all.
        secondary = b"secondary rate limit" in response.read()
        if wait or secondary or status == HTTPStatus.TOO_MANY_REQUESTS:
            seconds = int(wait) if wait.isdecimal() else DEFAULT_WAIT
            raise RateLimitError(datetime.now(UTC) + timedelta(seconds=seconds))
        raise GitHubError(f"{path}: not allowed with this token")
    if status == HTTPStatus.UNAUTHORIZED:
        raise TokenError("GitHub refused the token")
    if status == HTTPStatus.NOT_FOUND:
        raise GitHubError(f"{path}: not found, or not visible to this token")
    if status == HTTPStatus.GONE:
        raise ExpiredError(f"{path}: expired")
    kind = TemporaryError if status >= HTTPStatus.INTERNAL_SERVER_ERROR else GitHubError
    raise kind(f"{path}: GitHub answered {status}")


@contextmanager
def _expected(path: str) -> Iterator[None]:
    """Turn an answer with another shape into a GitHubError."""
    try:
        yield
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise GitHubError(f"{path}: unexpected answer from GitHub") from error


def _run(repository: str, item: Any) -> Run:
    commit = str(item["head_sha"])
    return Run(
        id=int(item["id"]),
        repository=repository,
        workflow=str(item["name"] or item["path"]),
        event=str(item["event"]),
        branch=str(item["head_branch"] or ""),
        commit=commit,
        # Without the tree, only the same commit is the same code.
        tree=str((item["head_commit"] or {}).get("tree_id") or commit),
        created_at=_time(item["created_at"]),
        last_attempt=_attempt(item),
    )


def _attempt(item: Any) -> Attempt:
    return Attempt(
        number=int(item["run_attempt"]),
        conclusion=str(item["conclusion"] or ""),
        started_at=_time(item["run_started_at"]),
        updated_at=_time(item["updated_at"]),
    )


def _job(item: Any) -> Job:
    completed_at = item["completed_at"]
    return Job(
        id=int(item["id"]),
        attempt=int(item["run_attempt"]),
        name=str(item["name"]),
        conclusion=str(item["conclusion"] or ""),
        # A job cancelled in the queue never started.
        started_at=_time(item["started_at"] or item["created_at"]),
        completed_at=None if completed_at is None else _time(completed_at),
    )


def _artifact(item: Any) -> Artifact:
    return Artifact(
        id=int(item["id"]),
        run_id=int(item["workflow_run"]["id"]),
        name=str(item["name"]),
        size=int(item["size_in_bytes"]),
        created_at=_time(item["created_at"]),
        expired=bool(item["expired"]),
    )


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)
