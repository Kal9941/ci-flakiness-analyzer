import json
import re
from base64 import b64encode
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from html.parser import HTMLParser

from flakiness.dashboard import Dashboard, dashboard, key
from flakiness.models import Attempt, FailureMessage, Result, Status, StoredRun, Subject
from flakiness.overview import History
from flakiness.report.dashboard import payload, render_dashboard

START = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
NAME = "</script><script>alert(1)</script>"
SAID = "<!-- \u2028 \u2029 & <script>"
TEST = Subject("me/app", "CI", NAME, "junit", "s", "", "firefox")
JOB = Subject("me/app", "CI", "UI tests")


def run(number: int, *conclusions: str) -> StoredRun:
    at = START + timedelta(days=number)
    attempts = [Attempt(n, c, at, at + timedelta(minutes=3)) for n, c in enumerate(conclusions, 1)]
    return StoredRun(number, "me/app", "CI", "push", "main", at, tuple(attempts))


def result(subject: Subject, number: int, attempt: int, status: Status, tries: int = 0) -> Result:
    at = START + timedelta(days=number, minutes=attempt)
    return Result(subject, number, attempt, f"t{number}", True, at, status, tries, 1.23456)


def small() -> Dashboard:
    return dashboard(
        [
            result(TEST, 1, 1, Status.FAILED),
            result(TEST, 1, 2, Status.PASSED),
            result(TEST, 2, 1, Status.PASSED, 2),
            result(TEST, 3, 1, Status.SKIPPED),
        ],
        [result(JOB, 1, 1, Status.PASSED)],
        [run(1, "failure", "success"), run(2, "success"), run(3, "success")],
        [FailureMessage(TEST, 1, 1, SAID)],
        History(3, ignored_jobs=2, imported_reports=1),
    )


class Scripts(HTMLParser):
    """The scripts of a page, as a browser would find them."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.found: list[tuple[dict[str, str | None], str]] = []
        self.policy = ""
        self.inside = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.inside = tag == "script"
        if self.inside:
            self.found.append((dict(attrs), ""))
        if tag == "meta" and dict(attrs).get("http-equiv") == "Content-Security-Policy":
            self.policy = dict(attrs)["content"] or ""

    def handle_data(self, data: str) -> None:
        if self.inside:
            attributes, text = self.found.pop()
            self.found.append((attributes, text + data))

    def handle_endtag(self, tag: str) -> None:
        self.inside = False


def test_payload_of_a_test() -> None:
    (test,) = payload(small())["tests"]["items"]
    assert test == {
        "key": key(TEST),
        "name": f"s > {NAME} [firefox]",
        "repository": "me/app",
        "workflow": "CI",
        "report": "junit · firefox",
        "state": "flaky",
        "reason": "Failed 1 of 3 times, and passed in the same run, with the same code.",
        "failed": 1,
        "ran": 3,
        "rate": "Not enough data",
        # The place of the run, the attempt, the status, the seconds and the failed tries.
        "results": [[0, 1, "f", 1.23], [0, 2, "p", 1.23], [1, 1, "r", 1.23, 2], [2, 1, "s", 1.23]],
        "retried": {"runs": [1, 0], "more": 0},
        "same": {"pairs": [], "more": 0},
        "messages": [{"count": 1, "run": 0, "attempt": 1, "text": SAID}],
        "siblings": [],
    }


def test_payload_of_the_rest() -> None:
    data = payload(small())
    assert data["history"] == {
        **{"runs": 3, "ignored": 2, "imported": 1},
        **{"first": "2026-12-02T09:31Z", "last": "2026-12-03T09:31Z"},
    }
    assert data["runs"][0] == [
        *(1, "me/app", "CI", "push", "main", "2026-12-02T09:30Z"),
        # The start of each attempt.
        [[1, "2026-12-02T09:30Z"], [2, "2026-12-02T09:30Z"]],
        "Passed on try 2, with the same code",
    ]
    assert data["weeks"] == ["2026-11-30"]
    assert data["tests"]["weeks"] == [[1, 3, None, "Not enough data"]]
    assert data["pipelines"] == [{"repository": "me/app", "workflow": "CI", "minutes": [3.0]}]
    (pattern,) = data["tests"]["patterns"]
    assert pattern["many"] == [False] * 4
    assert pattern["tries"] == [[0, 1], [0, 2], [1, 1], [2, 1]]
    assert (pattern["failures"], pattern["headline"]) == (
        [1, 0, 0, 0],
        "Failures come one at a time",
    )


def test_evidence_shows_the_newest_five_runs() -> None:
    statuses = ((1, Status.FAILED), (2, Status.PASSED))
    results = [result(JOB, number, *one) for number in range(1, 8) for one in statuses]
    same = [
        *(result(TEST, number, 1, Status.FAILED) for number in range(1, 4)),
        result(TEST, 4, 1, Status.PASSED),
    ]
    results += [replace(r, tree="t") for r in same]
    runs = [run(number, "failure", "success") for number in range(1, 8)]
    data = payload(dashboard([], results, runs, [], History(7)))
    by_name = {item["name"]: item for item in data["jobs"]["items"]}
    assert by_name["UI tests"]["retried"] == {"runs": [6, 5, 4, 3, 2], "more": 2}
    # The newest failure and the newest pass of that code.
    assert by_name[f"s > {NAME} [firefox]"]["same"] == {"pairs": [[2, 3]], "more": 0}


def test_evidence_of_the_same_code_has_two_runs() -> None:
    """Also when every run of that code failed and passed."""
    statuses = ((1, Status.FAILED), (2, Status.PASSED))
    results = [replace(result(JOB, n, *one), tree="t") for n in (1, 2) for one in statuses]
    runs = [run(number, "failure", "success") for number in (1, 2)]
    (job,) = payload(dashboard([], results, runs, [], History(2)))["jobs"]["items"]
    assert job["same"]["pairs"] == [[1, 0]]


def test_the_same_test_elsewhere_has_a_name_of_its_own() -> None:
    base = replace(TEST, name="pays", class_name="Checkout")
    others = [
        replace(base, project="webkit"),
        replace(base, workflow="Nightly"),
        replace(base, suite="other"),
    ]
    results = [result(subject, 1, 1, Status.PASSED) for subject in (base, *others)]
    data = payload(dashboard(results, [], [run(1, "success")], [], History(1)))
    by_key = {item["key"]: item for item in data["tests"]["items"]}
    assert dict(by_key[key(base)]["siblings"]) == {
        key(others[0]): "junit · webkit",
        key(others[1]): "Nightly · junit · firefox",
        key(others[2]): "junit · firefox · other",
    }


def test_hostile_text_stays_text() -> None:
    page = Scripts(render_dashboard(small()))
    data, script = page.found
    assert data[0] == {"type": "application/json", "id": "data"}
    assert json.loads(data[1]) == json.loads(json.dumps(payload(small())))
    assert not re.search("[<>&\u2028\u2029]", data[1])
    assert "alert(1)" not in script[1]


def test_policy_allows_only_the_script_of_the_page() -> None:
    page = Scripts(render_dashboard(small()))
    digest = b64encode(sha256(page.found[1][1].encode()).digest()).decode()
    assert page.policy == (
        f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline';"
        " font-src data:; base-uri 'none'; form-action 'none'"
    )


def test_page_has_no_other_address() -> None:
    addresses = set(
        re.findall(r"(?:https?:)?//[\w.-]+\.\w+[^\s\"'`<>)$]*", render_dashboard(small()))
    )
    assert addresses <= {
        *("https://github.com/", "http://www.w3.org/2000/svg", "https://openfontlicense.org"),
    }


def test_page_is_the_same_every_time() -> None:
    assert render_dashboard(small()) == render_dashboard(small())


def test_script_never_writes_html() -> None:
    script = Scripts(render_dashboard(small())).found[1][1]
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", script)


def test_empty_history_has_a_page() -> None:
    page = Scripts(render_dashboard(dashboard([], [], [], [], History(0, imported_reports=2))))
    data = json.loads(page.found[0][1])
    assert data["history"] == {
        **{"runs": 0, "ignored": 0, "imported": 2, "first": None, "last": None}
    }
    assert (data["weeks"], data["tests"]["items"]) == ([], [])
