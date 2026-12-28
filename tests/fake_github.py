"""A small GitHub in memory, so that no test uses the network."""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from flakiness.github import GitHub

START = datetime(2026, 12, 22, tzinfo=UTC)


def minute(number: float) -> str:
    return (START + timedelta(minutes=number)).isoformat()


@dataclass
class FakeRepository:
    name: str = "owner/repo"
    id: int = 1
    # Attempts of each run by id, the newest last.
    runs: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    jobs: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    # Zip of each artifact, or the status of the answer to its download.
    zips: dict[int, bytes | int] = field(default_factory=dict)

    def add_run(self, run: int, start: float, conclusion: str = "success") -> None:
        """Add an attempt of ten minutes."""
        attempts = self.runs.setdefault(run, [])
        attempts.append(
            {
                "id": run,
                "name": "CI",
                "path": ".github/workflows/ci.yml",
                "event": "push",
                "status": "completed",
                "conclusion": conclusion,
                "run_attempt": len(attempts) + 1,
                "head_branch": "main",
                "head_sha": f"c{run}",
                "head_commit": {"tree_id": f"t{run}"},
                "created_at": minute(0),
                "run_started_at": minute(start),
                "updated_at": minute(start + 10),
            }
        )

    def add_job(
        self, run: int, attempt: int, name: str, start: float, conclusion: str = "success"
    ) -> None:
        jobs = self.jobs.setdefault(run, [])
        jobs.append(
            {
                "id": run * 1000 + len(jobs),
                "run_attempt": attempt,
                "name": name,
                "conclusion": conclusion,
                "created_at": minute(start),
                "started_at": minute(start),
                "completed_at": minute(start + 1),
            }
        )

    def add_artifact(
        self,
        number: int,
        run: int,
        created: float,
        content: bytes | int,
        name: str = "junit",
        *,
        size: int = 100,
        expired: bool = False,
    ) -> None:
        self.zips[number] = content
        self.artifacts.append(
            {
                "id": number,
                "name": name,
                "size_in_bytes": size,
                "expired": expired,
                "created_at": minute(created),
                "workflow_run": {"id": run},
            }
        )


class FakeGitHub:
    def __init__(self, *repositories: FakeRepository) -> None:
        self.repositories = {r.name.lower(): r for r in repositories}
        # Old name to new one: GitHub redirects it.
        self.renamed: dict[str, str] = {}
        self.requests: list[str] = []

    def client(self) -> GitHub:
        return GitHub("secret-token", httpx.MockTransport(self._answer))

    @property
    def downloads(self) -> list[int]:
        return [int(r.split("/")[-2]) for r in self.requests if r.endswith("/zip")]

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request.url.path)
        found = re.fullmatch(r"/repos/([^/]+/[^/]+)(?:/actions/(.+))?", request.url.path)
        name = found[1].lower() if found else ""
        repository = self.repositories.get(self.renamed.get(name, name))
        if not found or not repository:
            return httpx.Response(404)
        match (found[2] or "").split("/"):
            case [""]:
                return self._json(
                    id=repository.id, full_name=repository.name, default_branch="main"
                )
            case ["runs"]:
                return self._json(workflow_runs=[a[-1] for a in repository.runs.values()])
            case ["runs", run, "attempts", number]:
                return httpx.Response(200, json=repository.runs[int(run)][int(number) - 1])
            case ["runs", run, "jobs"]:
                return self._json(jobs=repository.jobs.get(int(run), []))
            case ["artifacts"]:
                return self._json(artifacts=repository.artifacts)
            case ["artifacts", number, "zip"]:
                content = repository.zips[int(number)]
                if isinstance(content, int):
                    return httpx.Response(content)
                return httpx.Response(200, content=content)
        return httpx.Response(404)

    @staticmethod
    def _json(**value: object) -> httpx.Response:
        return httpx.Response(200, json=value)
