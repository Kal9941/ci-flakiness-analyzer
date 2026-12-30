"""A made-up history with every state of the dashboard. None of it is real."""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta

from flakiness.dashboard import Dashboard, dashboard
from flakiness.models import Attempt, FailureMessage, Result, Status, StoredRun, Subject
from flakiness.overview import History

START = datetime(2026, 10, 5, 9, 0, tzinfo=UTC)
STATUS = {"P": Status.PASSED, "F": Status.FAILED, "S": Status.SKIPPED, "R": Status.PASSED}
SHOP, API = "me/shop", "me/api"
HOSTILE = "</script><script>alert(1)</script><img src=x onerror=alert(2)>"
SAID = "<!-- \u2028 <b>refused</b> &amp; -->"

# The number of a run is its day: 1 to 45 are the pipeline of the shop.
SHOP_RUNS = range(1, 46)
# They have a test report.
TESTED = range(21, 46)
API_RUNS = range(101, 113)
NIGHTLY_RUNS = range(201, 204)


def day(run: int) -> int:
    return run if run < 100 else 3 * (run - 100) if run < 200 else 10 * (run - 200)


def results(subject: Subject, runs: Iterable[int], special: dict[int, str]) -> list[Result]:
    """Each run passes in one try, unless its tries are given: "FP", or "R" for a retry inside."""
    found = []
    for run in runs:
        for attempt, letter in enumerate(special.get(run, "P"), 1):
            if letter == ".":
                continue
            at = START + timedelta(days=day(run), minutes=10 * attempt)
            # Two runs of the API have the same code.
            tree = "same" if run in (101, 102) else f"t{run}"
            tries = 1 if letter == "R" else 0
            seconds = 60.0 if not subject.artifact else 0.1
            found.append(
                Result(subject, run, attempt, tree, True, at, STATUS[letter], tries, seconds)
            )
    return found


def job(name: str, workflow: str = "CI", repository: str = SHOP) -> Subject:
    return Subject(repository, workflow, name)


def test(name: str, browser: str = "", suite: str = "") -> Subject:
    return Subject(SHOP, "CI", name, "junit-ui", suite, suite, browser)


def timed(found: Sequence[Result], seconds: Sequence[float]) -> list[Result]:
    return [
        Result(r.subject, r.run_id, r.attempt, r.tree, True, r.at, r.status, r.failed_tries, s)
        for r, s in zip(found, seconds, strict=True)
    ]


JOBS = [
    # 7 runs of evidence, all of them older than the last 30 results.
    *results(job("ui chrome"), SHOP_RUNS, dict.fromkeys(range(1, 8), "FP")),
    *results(job("deploy"), SHOP_RUNS, {44: "PFP"}),
    *results(job("build", repository=API), API_RUNS, {101: "F"}),
    *results(job("publish"), SHOP_RUNS, {45: "F"}),
    *results(job("notify"), SHOP_RUNS, {45: "F"}),
    *results(job("unit"), SHOP_RUNS, {}),
    *(r for n in "abc" for r in results(job(f"night {n}", "Nightly"), NIGHTLY_RUNS, {201: "F"})),
]
TESTS = [
    *results(test("pays", "firefox", "Checkout"), TESTED, {44: "FPP"}),
    *results(test("pays", "webkit", "Checkout"), TESTED, {44: "PPP"}),
    *results(test("uploads"), TESTED, {43: "R"}),
    *results(test("legacy"), TESTED, {30: "F", 31: "F", 32: "F"}),
    *timed(results(test("search"), TESTED, {}), [9.0] * 25),
    *timed(results(test("export"), TESTED, {}), [1.0] * 15 + [2.0] * 10),
    *results(test("later"), TESTED, dict.fromkeys(TESTED, "S")),
    *(r for n in range(1, 61) for r in results(test(f"usual {n:02}"), TESTED, {})),
    *results(Subject(API, "CI", HOSTILE, "junit-api"), range(108, 113), {110: "F"}),
]
MESSAGES = [
    FailureMessage(test("pays", "firefox", "Checkout"), 44, 1, "expected 3 items"),
    FailureMessage(test("legacy"), 30, 1, "timeout after 30s"),
    FailureMessage(test("legacy"), 31, 1, "timeout after 45s"),
    FailureMessage(test("legacy"), 32, 1, "refused"),
    FailureMessage(Subject(API, "CI", HOSTILE, "junit-api"), 110, 1, SAID),
]


def runs() -> list[StoredRun]:
    tries = {44: 3, **dict.fromkeys(range(1, 8), 2)}
    found = []
    for number in (*SHOP_RUNS, *API_RUNS, *NIGHTLY_RUNS):
        at = START + timedelta(days=day(number))
        repository = API if number in API_RUNS else SHOP
        workflow = "Nightly" if number in NIGHTLY_RUNS else "CI"
        last = tries.get(number, 1)
        failed = {45: 1, 101: 1, 110: 1, 201: 1}
        attempts = tuple(
            Attempt(
                *(n, "failure" if n < last or number in failed else "success"),
                *(at + timedelta(minutes=10 * n), at + timedelta(minutes=10 * n + 4)),
            )
            for n in range(1, last + 1)
        )
        found.append(StoredRun(number, repository, workflow, "push", "main", at, attempts))
    # Only a job that is not compared: the configuration ignores it.
    at = START + timedelta(days=20)
    attempt = Attempt(1, "success", at, at + timedelta(minutes=1))
    found.append(StoredRun(999, SHOP, "CI", "schedule", "main", at, (attempt,)))
    return sorted(found, key=lambda run: (run.created_at, run.id))


def synthetic() -> Dashboard:
    found = runs()
    return dashboard(TESTS, JOBS, found, MESSAGES, History(len(found), 2, 1))


def healthy() -> Dashboard:
    """Nothing failed."""
    found = [run for run in runs() if run.id in range(8, 44)]
    jobs = [r for r in JOBS if r.run_id in range(8, 44) and r.subject.name == "unit"]
    return dashboard([], jobs, found, [], History(len(found)))


def empty() -> Dashboard:
    return dashboard([], [], [], [], History(0, 0, 2))
