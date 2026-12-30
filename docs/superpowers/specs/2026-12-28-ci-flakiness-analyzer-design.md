# ci-flakiness-analyzer: design

**Date:** 2026-12-28 · **Status:** approved by the operator (2026-12-28) · **Items marked (call)** are proposals of the author of this document, open to correction.

## 1. Intent

A command-line tool that reads the test history of GitHub Actions, stores it in SQLite and shows which tests and jobs are flaky, which got slower and how failures evolve. It has a visual dashboard that a QA can use to investigate, not only a list of numbers.

It is a portfolio project: here the product is the tool, not a test suite. It starts at the minimum that runs and grows by releases until it uses the available data to the full. It runs on real data from the owner's public repositories.

**Success:** a QA opens the dashboard, sees in less than a minute what is unstable, and reaches the failing run on GitHub in at most three clicks (call).

## 2. Goals, non-goals and anti-goals

**Goals**
- Find flaky tests and jobs with a written definition and visible evidence for each one.
- Read the JUnit of pytest, Playwright, Cypress, Cucumber JVM, Surefire, Gradle, node:test and pgTAP (converted).
- Preserve history beyond the 90-day retention of the artifacts.
- Measure the tool's own accuracy before v1.0.

**Non-goals**
- A hosted service, accounts, or a database server.
- CI systems other than GitHub Actions.
- The employer's private repositories.
- Finding the root cause of a flaky test. The tool shows evidence; a person decides.

**Anti-goals** (failure even if it works)
- Hiding real failures: the tool suggests a quarantine list and never changes a test or a CI result.
- Stating a conclusion from too little data.
- Presenting synthetic data as real.

## 3. What was measured (2026-12-28)

Source: GitHub API, last 100 runs of each of 8 public repositories; one JUnit artifact per tool.

| Finding | Effect on the design |
|---|---|
| 5 groups of runs share a workflow and commit; 188 share a workflow and git tree | squash merges change the SHA, so "same code" is the tree, not the commit |
| 15 runs have more than one attempt; in 7 the first failed and the last passed | attempts are the strongest signal and already exist |
| Artifacts of every attempt are kept, with the same name and no attempt number | link an artifact to an attempt by its creation time |
| Attempt 2 lists jobs that did not run again, with a new id, `run_attempt=2` and the old `started_at` | count a job once by name + `started_at`, or a copy becomes a false execution |
| 4 groups with the same tree have both a failure and a success | candidates only: a job that checks the PR title can fail and pass with no code change |
| Playwright: 345 cases, 138 unique by class + name, 323 with suite and project | identity needs more fields, and repeated cases need an occurrence number |
| JUnit artifacts are only days old; older runs have job results only | two levels of analysis: job (long history) and test (short history) |
| `appium-save-the-stickman` publishes no artifact | job level only |

## 4. Approaches

| Approach | Trade-off | Decision |
|---|---|---|
| **A. Central collector** | reads the past and changes no other repository; depends on API limits and retention | **chosen by the operator** |
| B. An Action in each repository | immediate, but loses the past and changes 8 CIs | rejected; a small Action returns in v1.1 as a reader, not a collector |
| C. Job results only | simplest, but cannot name the test | rejected alone; kept as the job level inside A |

## 5. Definitions

These go to the README word for word: without them "flaky" is not a metric.

| Term | Definition |
|---|---|
| Execution | one result of one test (or job) in one attempt of one run |
| Same code | same repository, workflow and git tree |
| Flaky, **confirmed** | failed and passed across attempts of the same run, or inside one attempt when the report states its failed tries (added in v0.4, approved by the operator) |
| Flaky, **probable** | failed and passed on the same code in different runs |
| Flip rate | result changes between consecutive executions ÷ (executions − 1), ordered by time, on the default branch |
| Failure rate | failures ÷ executions that were not skipped |
| Slow | the median of the last 10 executions is above the 95th percentile of the suite, and at least 0.5 s (floor added in v0.5, approved by the operator) |
| Slower | the median of the last 10 executions is at least 1.5 times the median of the previous 10, and at least 0.5 s more (call) |
| Insufficient data | fewer than 10 executions (call): the tool shows the evidence, but no rate or ranking |

Rules:
- Slow and slower (v0.5): only executions that passed and have a duration count, on every branch. The suite is one report (repository, workflow and artifact), and the percentile is taken over the medians of its tests with 10 executions. Slower needs 20 executions.
- `error` counts as a failure. `skipped` is stored and left out of the rates.
- A cancelled job is not a failure. A test with a result inside a cancelled run still counts.
- A pull request run tests the merge with the base branch, so the same tree can hide a change in the base. This is why this evidence is only *probable*.
- Jobs that depend on more than the code (PR title, deploy, external service) are listed in the configuration and left out of the job level.
- In-process retries are only visible when the report states them (`flakyFailure` and `flakyError` of Surefire, and of Playwright with `includeRetries`; the Cypress reporter writes a plain pass). The README lists what each tool does not reveal.

## 6. Architecture

```text
GitHub API ─> collector ─┐
                         ├─> store (SQLite) ─> analyzer ─> report (terminal, Markdown, HTML)
local folder ─> parser ──┘
```

| Unit | Does | Depends on |
|---|---|---|
| `models.py` | typed records: run, attempt, job, execution, finding | nothing |
| `parsers/junit.py` | XML → executions; no network, no database | models |
| `github.py` | HTTP only: paging, token, rate limit, retries of the request | httpx |
| `collector.py` | decides what is new, links artifacts to attempts, removes copied jobs | github, parser, store |
| `store.py` | schema, migrations, idempotent writes, queries | sqlite3 |
| `analyzer.py` | pure functions: executions → findings | models |
| `report/` | findings → terminal, Markdown, HTML | Jinja2 |
| `cli.py` | commands and exit codes, no rules | all |

**Test identity:** repository, workflow, artifact name, suite, project (the JUnit `hostname`, only when the report is from Playwright), class, name and occurrence. For other tools `hostname` is the runner machine and changes every time, so it is ignored. A renamed test starts a new history (limitation).

**Tables:** `runs`, `attempts`, `jobs`, `artifacts`, `tests`, `executions`, `schema_version`. Unique keys make a second import a no-op. Failure messages are cut at 4 KB (call).

**Commands (final form)**

```text
flakiness analyze <folder>            read JUnit files, no database
flakiness import <folder> --db F      store local reports
flakiness collect --config flakiness.toml
flakiness report --format terminal|md|html --out <path>
```

Exit codes: `0` done, `1` error, `2` invalid usage. Flaky tests do not change the exit code, unless `--fail-on confirmed` is given (call).

**Errors**
- An invalid XML is reported with its file name and skipped; the summary says how many were skipped. All of them invalid is an error.
- An expired artifact is recorded as expired, never as "no failures".
- Rate limit reached: save what was collected, say when to resume, exit `1`. The next run continues from there.
- An archive is read in memory with a size limit, never extracted to disk. XML entities are refused.

**Security:** the token comes from `GITHUB_TOKEN` or `gh auth token`, is read-only and is never stored or logged. Text from reports is always escaped in the HTML.

## 7. Dashboard

> Built in v0.6 from its own design, `2026-12-29-v0.6-dashboard-design.md`, which replaces the layout and the words below.

Static HTML with no server: it opens from disk and from GitHub Pages. The data is embedded, and charts are inline SVG with a small script for filters; no chart library (call).

**Overview**

```text
 CI Flakiness                       8 repos · <period> · updated <date>
 [Repository ▾] [Workflow ▾] [Browser ▾] [Period ▾] [search test...]
 +-----------+ +-----------+ +-----------+ +-----------+
 | Confirmed | | Probable  | | Failure   | | Slower    |
 |    <n>    | |    <n>    | | rate <n>% | |    <n>    |
 +-----------+ +-----------+ +-----------+ +-----------+
 Failure rate per week   ▁▂▁▅▂▁        Suite duration   ▃▃▄▄▅▅

 Test                    Last 30 executions               Evidence   Fail
 checkout · firefox      ■■■□■■■■□■■■■■■■■■■■■■■■■■■■■■   confirmed  <n>%
 login · webkit          ■■■■■■■■■■■■■■□■■■■■■■■■■■■■■■   probable   <n>%
```

**Test page:** grid of executions (each cell links to its run), duration chart, failure messages grouped by similarity, results per browser, and the evidence in words: "failed in attempt 1 and passed in attempt 2 of run X".

**Run page:** attempts side by side, with the tests that changed result highlighted.

**Heatmap:** tests × runs. It separates a test that fails alone (suspect test) from a column where many fail together (suspect environment).

Rules: status never by color alone (shape or text too), keyboard access, light and dark, axe-core with no serious violation, usable at 360 px. "Insufficient data" is a visible state, and an empty dashboard explains why it is empty.

## 8. Releases

Each release is usable alone, ends with a tag, and updates README and limitations.

| Level | Release | Delivers | Done when |
|---|---|---|---|
| Basic | **v0.1** Minimum | `analyze` on a folder: totals, failures, slowest tests; CI with lint, types and tests | it reads a real pytest report and a broken file |
| Basic | **v0.2** Memory | SQLite, `import`, test identity, reports of all 8 formats | importing twice changes nothing; the Playwright sample gives 345 executions with no collision |
| Intermediate | **v0.3** Collector | `collect`: runs, attempts, jobs, artifacts; incremental | a second collection downloads nothing; copied jobs count once |
| Intermediate | **v0.4** Detection | confirmed and probable, flip and failure rates, test and job level | the 7 known fail-then-pass runs are found, or each absence is explained |
| Advanced | **v0.5** Report | Markdown for the job summary; HTML with overview, weekly trend and slow tests | the page opens from disk with no network |
| Advanced | **v0.6** QA dashboard | filters, execution grid, test and run pages, heatmap, grouped messages | Playwright tests of the page and axe-core are green |
| Advanced | **v0.7** Always on | daily run over the 10 repositories of `flakiness.toml`, history kept, GitHub Pages | 7 scheduled runs in a row with no lost history |
| Complex | **v0.8** Confidence | Wilson interval, insufficient data, quarantine suggestion with its reasons | property tests hold; few executions never enter the list |
| Complex | **v1.0** Proof | simulator with known flaky tests, precision and recall, mutation testing, real results published | accuracy published with its method, seed and limitations |
| Complex | **v1.1** In the PR | reusable Action that comments when a failure matches a known flaky test | shown on a real pull request; it never turns a red check green |

**History (v0.7, call):** the SQLite file is an asset of a fixed `history` release. Each day adds a copy with its date, after a check that it is healthy and lost nothing, and the newest 7 are kept; a file is never replaced (plan of v0.7, approved by the operator). A binary in git would grow at every run, and the Actions cache can be evicted.

## 9. Testing

- **Unit and golden files:** small excerpts of real reports, one per tool, with runner paths and properties removed. Synthetic files are in a folder of their own and labeled as synthetic.
- **Properties (Hypothesis):** reordering the input does not change counts; importing twice equals once; rates stay between 0 and 1; a test that always passes is never flaky.
- **HTTP:** respx with recorded responses for paging, rate limit, expired artifact and copied jobs. No test in CI depends on the live API.
- **Dashboard (v0.6):** Playwright for Python and axe-core.
- **Accuracy (v1.0):** a simulator with a fixed seed creates stable, flaky, broken and slow tests plus environment failures.
- Each fix starts with a failing test. Coverage gate: 90% (call), as in the wallet project.

## 10. Tools

Python 3.13, uv, Typer, httpx, SQLite (standard library), Jinja2, defusedxml. Development: pytest, pytest-cov, Hypothesis, respx, ruff, mypy strict, pre-commit; Playwright and axe-core from v0.6; a mutation tool chosen in v1.0. Names and versions are checked in the official registry when each one is added, and only in the release that needs it.

## 11. Known risks

- **Little history per test.** Rates may stay at "insufficient data" for weeks. The job level and the simulator still show value, and the README says so.
- **Few real flaky tests.** The result may be "almost none". It is published as it is.
- **Token in the scheduled run.** Whether the default token of one repository can download artifacts of another public one is checked in v0.3. If not, a fine-grained read-only token is needed, created by the operator.
- **Browser jobs of short retention.** Some Playwright reports are kept for 1 day; only the merged `junit` artifact (90 days) is used.

## 12. Left to the builder

Internal names, SQL details, template layout, exact colors within the rules of §7, and how similar messages are grouped.
