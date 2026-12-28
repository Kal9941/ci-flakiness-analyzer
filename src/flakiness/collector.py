"""What is new on GitHub, and to which attempt each report belongs."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from fnmatch import fnmatchcase

from flakiness.archive import ArchiveError, read_archive
from flakiness.github import (
    ExpiredError,
    GitHub,
    GitHubError,
    RateLimitError,
    TemporaryError,
    TokenError,
    TooLargeError,
)
from flakiness.loader import LoadedReport
from flakiness.models import Artifact, ArtifactState, Attempt, Job, Run
from flakiness.store import Source, Store

# Bytes of the zip.
ARCHIVE_LIMIT = 50 * 1024 * 1024
# Downloads without an answer, one after the other, that mean GitHub is not answering at all.
MAX_SILENT = 3


@dataclass(frozen=True, slots=True)
class Target:
    """A repository and the artifacts to read from it."""

    name: str
    # Patterns such as "junit*".
    artifacts: tuple[str, ...] = ("junit*",)
    # Old name of an artifact to its name today, so that its tests keep one history.
    aliases: Mapping[str, str] = field(default_factory=dict)
    # Patterns of the jobs whose result depends on more than the code.
    ignore_jobs: tuple[str, ...] = ()


@dataclass(slots=True)
class Progress:
    """What was stored so far. It changes in place, so an interruption does not lose it."""

    runs: int = 0
    jobs: int = 0
    reports: int = 0
    executions: int = 0
    expired: int = 0
    # Artifacts of an attempt that is not in the list of runs yet.
    waiting: int = 0
    unusable: list[str] = field(default_factory=list)
    # Not recorded: the next collection tries them again.
    failed: list[str] = field(default_factory=list)


def collect(github: GitHub, store: Store, target: Target, progress: Progress) -> None:
    """Store what is new in a repository. Each run and each artifact is stored on its own."""
    repository = github.repository(target.name)
    store.add_repository(repository)
    # The runs first: every artifact of a finished run is in a list that is read later.
    runs = {run.id: run for run in github.runs(repository.name)}
    known = store.known_attempts(repository.name)
    for run in runs.values():
        stored = known.get(run.id, ())
        if not stored or stored[-1].number < run.last_attempt.number:
            known[run.id] = _add_run(github, store, run, progress)
    done = store.known_artifacts(repository.name)
    silent = 0
    for artifact in github.artifacts(repository.name):
        if (
            artifact.id in done
            or artifact.run_id not in runs
            or not any(fnmatchcase(artifact.name, pattern) for pattern in target.artifacts)
        ):
            continue
        # Listed twice when a new one arrives between two pages.
        done.add(artifact.id)
        attempt = attempt_of(artifact.created_at, known[artifact.run_id])
        if attempt is None:
            progress.waiting += 1
            continue
        source = Source(
            repository.name,
            runs[artifact.run_id].workflow,
            target.aliases.get(artifact.name, artifact.name),
            artifact.run_id,
            attempt,
        )
        try:
            _add_artifact(github, store, artifact, source, progress)
            silent = 0
        except (RateLimitError, TokenError):
            raise
        except GitHubError as error:
            # One bad artifact does not hide the next ones, which expire too.
            progress.failed.append(f"{artifact.name} of run {artifact.run_id}: {error}")
            silent = silent + 1 if isinstance(error, TemporaryError) else 0
            if silent == MAX_SILENT:
                raise


def own_jobs(jobs: Iterable[Job]) -> list[Job]:
    """The jobs without copies: a new attempt lists again the ones that did not run again."""
    first_attempt: dict[tuple[str, datetime], int] = {}
    own = []
    for job in sorted(jobs, key=lambda job: (job.attempt, job.id)):
        if first_attempt.setdefault((job.name, job.started_at), job.attempt) == job.attempt:
            own.append(job)
    return own


def attempt_of(created_at: datetime, attempts: Sequence[Attempt]) -> int | None:
    """The attempt that was running, or None when it is not one of these."""
    if created_at > attempts[-1].updated_at:
        return None
    started = [a.number for a in attempts if a.started_at <= created_at]
    return max(started, default=None)


def _add_run(github: GitHub, store: Store, run: Run, progress: Progress) -> tuple[Attempt, ...]:
    last = run.last_attempt
    earlier = (github.attempt(run.repository, run.id, n) for n in range(1, last.number))
    attempts = (*earlier, last)
    # A new attempt can start after the list of runs was read.
    jobs = [j for j in github.jobs(run.repository, run.id) if j.attempt <= last.number]
    new_jobs = store.add_run(run, attempts, own_jobs(jobs))
    progress.runs += 1
    progress.jobs += new_jobs
    return attempts


def _add_artifact(
    github: GitHub, store: Store, artifact: Artifact, source: Source, progress: Progress
) -> None:
    state = ArtifactState.STORED
    too_large = f"larger than {ARCHIVE_LIMIT // 1024**2} MB"
    problems: list[str] = []
    reports: tuple[LoadedReport, ...] = ()
    if artifact.expired:
        state = ArtifactState.EXPIRED
    elif artifact.size > ARCHIVE_LIMIT:
        state = ArtifactState.UNUSABLE
        problems = [too_large]
    else:
        try:
            loaded = read_archive(github.download(source.repository, artifact.id, ARCHIVE_LIMIT))
            reports = loaded.reports
            problems = [f"{file.path}: {file.reason}" for file in loaded.skipped]
            if not reports:
                state = ArtifactState.UNUSABLE
                problems = problems or ["no JUnit report"]
        except ExpiredError:
            state = ArtifactState.EXPIRED
        except TooLargeError:
            state = ArtifactState.UNUSABLE
            problems = [too_large]
        except ArchiveError as error:
            state = ArtifactState.UNUSABLE
            problems = [str(error)]
    got = store.add_artifact(artifact, source, state, "\n".join(problems), reports)
    progress.reports += got.new_reports
    progress.executions += got.new_executions
    progress.expired += state is ArtifactState.EXPIRED
    progress.unusable += [f"{artifact.name} of run {artifact.run_id}: {p}" for p in problems]
