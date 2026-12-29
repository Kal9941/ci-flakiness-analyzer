from flakiness.detector import CodeEvidence, Detection, Finding, Kind, Rate, RunEvidence
from flakiness.models import Subject
from flakiness.overview import History
from flakiness.report.flaky import render_flaky

TEST = Subject("me/app", "CI", "pays", "junit-ui", "checkout", "cart", "firefox")
JOB = Subject("me/app", "CI", "UI tests")
NONE = Detection((), 0, 0)
LITTLE = Rate(1, 9, None)

REPORT = """\
12 runs: 30 tests, 4 jobs (2 ignored by the configuration)
1 imported report left out: it has no run

Flaky tests (1 confirmed, 0 probable)
  confirmed  me/app · CI · junit-ui
    checkout > cart > pays [firefox]
    failed in attempt 1, passed in attempt 2: https://github.com/me/app/actions/runs/5
    same code: failed in run 5, passed in run 4: https://github.com/me/app/actions/runs/5
    failure rate 1.4% (1 of 70)
    flip rate: insufficient data (9 executions on the default branch)

Flaky jobs (0 confirmed, 1 probable)
  probable  me/app · CI
    UI tests
    same code: failed in runs 7, 8, passed in run 6: https://github.com/me/app/actions/runs/8
    failure rate: insufficient data (1 of 9)
    flip rate 18.2% (2 changes in 12 executions on the default branch)

Failed, and never seen passing on the same code: 3 tests, 1 job"""


def finding(
    subject: Subject = TEST,
    runs: tuple[RunEvidence, ...] = (),
    codes: tuple[CodeEvidence, ...] = (),
    failures: Rate = LITTLE,
    flips: Rate = LITTLE,
) -> Finding:
    kind = Kind.CONFIRMED if runs else Kind.PROBABLE
    return Finding(subject, kind, runs, codes, failures, flips)


def rendered(found: Finding) -> list[str]:
    text = render_flaky(Detection((found,), 1, 0), NONE, History(runs=1))
    return text.splitlines()


def test_whole_text() -> None:
    test = finding(
        runs=(RunEvidence(5, (1,), (2,), 0),),
        codes=(CodeEvidence("t", (5,), (4,)),),
        failures=Rate(1, 70, 1 / 70),
    )
    job = finding(JOB, codes=(CodeEvidence("t", (7, 8), (6,)),), flips=Rate(2, 12, 2 / 11))
    got = render_flaky(
        Detection((test,), 30, 3),
        Detection((job,), 4, 1),
        History(runs=12, ignored_jobs=2, imported_reports=1),
    )
    assert got == REPORT


def test_retries_inside_an_attempt() -> None:
    url = "https://github.com/me/app/actions/runs/5"
    lines = rendered(finding(runs=(RunEvidence(5, (), (1,), 2),)))
    assert f"    failed 2 times before it passed in attempt 1: {url}" in lines
    lines = rendered(finding(runs=(RunEvidence(5, (1, 2), (3,), 1),)))
    assert f"    failed in attempts 1, 2, passed in attempt 3 after 1 failed try: {url}" in lines


def test_long_evidence_shows_the_newest_first() -> None:
    lines = rendered(finding(runs=tuple(RunEvidence(n, (1,), (2,), 0) for n in range(1, 8))))
    shown = [line.rpartition("/")[2] for line in lines if "actions/runs" in line]
    assert shown == ["7", "6", "5", "4", "3"]
    assert "    and 2 more" in lines


def test_many_runs_of_one_code_are_cut() -> None:
    (line,) = (
        line
        for line in rendered(finding(codes=(CodeEvidence("t", (9,), tuple(range(1, 9))),)))
        if "same code" in line
    )
    assert "passed in runs 6, 7, 8 and 5 more:" in line


def test_repeated_test_shows_its_number() -> None:
    subject = Subject("me/app", "CI", "pays", occurrence=2)
    assert "    pays (number 2 with this name)" in rendered(finding(subject))


def test_nothing_found() -> None:
    assert render_flaky(Detection((), 2, 0), Detection((), 1, 0), History(runs=1)) == (
        "1 run: 2 tests, 1 job\n\nFlaky tests: none found\n\nFlaky jobs: none found"
    )


def test_no_run() -> None:
    assert render_flaky(NONE, NONE, History(runs=0)) == "No run collected yet"
    assert render_flaky(NONE, NONE, History(runs=0, imported_reports=2)) == (
        "No run collected yet\n2 imported reports left out: they have no run"
    )


def test_a_name_cannot_imitate_a_line_of_the_report() -> None:
    lines = rendered(finding(Subject("me/app", "CI", "a\nFlaky jobs\x1b[2J")))
    assert "    a\\nFlaky jobs\\x1b[2J" in lines
    lines = rendered(finding(Subject("me/app", "C\nI", "n", "j\x1b", project="fire\nfox")))
    assert "  probable  me/app · C\\nI · j\\x1b" in lines
    assert "    n [fire\\nfox]" in lines


def test_every_attempt_is_named() -> None:
    lines = rendered(finding(runs=(RunEvidence(5, (1,), (2, 3, 4, 5), 0),)))
    assert any("passed in attempts 2, 3, 4, 5: " in line for line in lines)


def test_the_address_of_a_run_cannot_be_broken_by_a_name() -> None:
    lines = rendered(finding(Subject('me/a "b>', "CI", "n"), (RunEvidence(5, (1,), (2,), 0),)))
    assert any(
        line.endswith(": https://github.com/me/a%20%22b%3E/actions/runs/5") for line in lines
    )
