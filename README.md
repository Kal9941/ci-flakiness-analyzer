# 🔬 CI Flakiness Analyzer — Finding Unstable Tests in GitHub Actions History

[![CI](https://img.shields.io/github/actions/workflow/status/Kal9941/ci-flakiness-analyzer/ci.yml?branch=main&label=CI&logo=github&style=for-the-badge)](https://github.com/Kal9941/ci-flakiness-analyzer/actions/workflows/ci.yml)
![Typer](https://img.shields.io/badge/Typer-0.30-009688?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white)
[![AI Governance](https://img.shields.io/badge/AI%20Governance-ACF-blueviolet?style=for-the-badge)](#-ai-agent-governance-agents)

> **558 tests** · command line and a page that works offline · collects runs, jobs and JUnit reports from GitHub Actions, keeps the history in SQLite, finds the tests and jobs that fail and pass on the same code and the tests that are slow, and shows it in a dashboard for QA, as text, Markdown or HTML. <!-- R-COUNT -->

**Status: v0.7, whose daily run is being turned on.** It collects the history of GitHub Actions into a database and writes a dashboard for QA: what needs a look, why, what it said when it failed, and whether one test or the whole environment broke. The same findings also come as a report in the terminal, in Markdown or in HTML. What is planned is marked as planned.

![Home of the dashboard, with made-up data: three jobs need a look, each with its last 30 results and the reason](docs/images/dashboard.png)

---

## ⚡ Executive Summary

| Capability | Implementation | Result |
| :--- | :--- | :--- |
| **Reads real reports** | one parser for nested suites, cases outside a suite and missing fields | 10 reports from 8 of my repositories (pytest, Playwright, Cypress, Cucumber, Surefire, Gradle, node:test, pgTAP): 2,924 results, the same number as in the files (2026-12-28) |
| **Finds flaky tests and jobs** | a test or job that failed and passed in the same run is *confirmed*; on the same content in different runs, *probable* | 628 runs of 10 repositories: 1 flaky test and 9 flaky jobs (7 confirmed, 2 probable), the same as a separate SQL query. Of the 9 runs that failed first and passed last, 8 are listed; the other is a job ignored by the configuration (2026-12-28) |
| **States no rate from little data** | under 10 executions it says "insufficient data" | the load test of one repository failed 9 of 41 times, but its flip rate is not shown: it ran only 8 times on the default branch |
| **Finds slow tests** | the median of the last 10 executions against the other tests of the same report, and against the 10 before | 1,976 tests with enough executions: 59 slow, the same as a separate script, and 1 of 1,197 slower (4.87 s to 7.45 s) (2026-12-29) |
| **From a failure to its cause** | one page with four connected screens: home, test or job, run, patterns | the real history (4,661 tests, 131 jobs) is a file of 3.4 MB that opens in 0.3 s and answers a search in 30 ms; its counts and 21 maps are the same as in a separate script (2026-12-29) |
| **One page, no network** | style, font, data and script inside the file; a security policy in the page refuses anything from outside and any other script | 96 browser tests, all from disk: axe-core with no serious problem in light and dark, 360 px, keyboard only |
| **Collects only what is new** | each run, attempt, job and artifact is stored once, on its own; an interrupted collection continues from there | 10 repositories: 625 runs, 541 artifacts, 69,022 results. The second collection downloaded no artifact and found the one run that ended in between. Reading the lists of the 10 repositories takes 44 requests (2026-12-28) |
| **Puts each report in its attempt** | by the time the artifact was created; copied jobs are dropped by name and start time | 541 of 541 artifacts inside the time of their attempt; the test that failed and then passed in one real Cypress run is stored with both results |
| **Knows the same test in the next run** | identity by repository, workflow, artifact, suite, browser, class, name and position | two consecutive real runs of Playwright, pytest and Cypress: 1,018 results, 509 tests, and the second run added no new test (2026-12-28) |
| **Never trades the history for a smaller one** | `verify` compares each run, job, artifact, report and result with an earlier copy, by its key; the daily run saves only after it | on two copies of the real history (628 runs, 69,618 results), one deleted result is found (2026-12-30) |
| **Importing twice changes nothing** | each report is known by the hash of its content; one import is one transaction | the same 6 folders imported again: 0 new reports. An import that is interrupted, or whose process is killed, leaves nothing behind |
| **Says what it did not read** | a broken file, an XML that is not JUnit or a folder without permission is listed with the reason | a folder with nothing readable, or with no test, ends with an error and never looks like a success |

### Why this exists

A test that fails and then passes with no code change costs time twice: someone investigates it, and later nobody believes a red build. CI already holds the evidence, but spread over runs, attempts and report files that expire.

The design starts from a measurement of 8 of my public repositories (last 100 runs of each, 2026-12-28):

| Measured | Consequence for the tool |
| :--- | :--- |
| 5 groups of runs share a commit, 188 share the same content | squash merges change the commit id, so "same code" is compared by content (git tree) |
| 15 runs were attempted again; in 7 the first attempt failed and the last passed | attempts are the strongest evidence, and it already exists |
| A new attempt also lists the jobs that did not run again | each job is counted once, or a copy becomes a false execution |
| 345 Playwright results have only 138 distinct class and test names | the browser, the project and the report are part of the identity of a test |

What each term means:

| Term | Definition |
| :--- | :--- |
| **Confirmed flaky** | failed and passed across attempts of the same run, or inside one attempt when the report says that it was tried again |
| **Probable flaky** | failed and passed on the same content in different runs |
| **Failure rate** | failures ÷ executions that were not skipped or cancelled, on every branch |
| **Flip rate** | how often the result changes between consecutive executions, on the default branch |
| **Slow** | the median of the last 10 executions that passed is above the 95th percentile of its report, and at least 0.5 s |
| **Slower** | the median of the last 10 executions that passed is at least 1.5 times the median of the previous 10, and at least 0.5 s more |
| **Insufficient data** | fewer than 10 executions, or 20 to compare the speed: the evidence is shown, but no rate or ranking |

The dashboard uses plainer words: *Flaky* is confirmed, *Maybe flaky* is probable, *Failed only* failed with nothing that shows flakiness, *Not enough data* is insufficient data, and a *try* is an attempt.

The tool only **suggests** tests for quarantine. It never changes a test or a CI result.

---

## 🔍 Code Tour

| File | What to look at |
| :--- | :--- |
| [`parsers/junit.py`](src/flakiness/parsers/junit.py) | XML to results: statuses, durations and what is refused |
| [`loader.py`](src/flakiness/loader.py) | a folder to results, plus the files that were skipped and why |
| [`detector.py`](src/flakiness/detector.py) | what counts as evidence of flakiness, and the rates; pure functions |
| [`speed.py`](src/flakiness/speed.py) | what is slow and what got slower; pure functions |
| [`trend.py`](src/flakiness/trend.py) | the failure rate of each week, with the empty weeks in their place |
| [`dashboard.py`](src/flakiness/dashboard.py) | the state of each test and job, the reason in words, and what a pattern means; pure functions |
| [`report/assets/dashboard.js`](src/flakiness/report/assets/dashboard.js) | filters and draws what `dashboard.py` decided; data enters the page only as text |
| [`report/`](src/flakiness/report) | one function per format; [`page.html.j2`](src/flakiness/report/page.html.j2) is the page |
| [`analyzer.py`](src/flakiness/analyzer.py) | the totals of one folder, as pure functions |
| [`collector.py`](src/flakiness/collector.py) | what is new, which attempt a report belongs to, which jobs are copies |
| [`github.py`](src/flakiness/github.py) | paging, rate limit, retries; the token never leaves the API host or enters a message |
| [`archive.py`](src/flakiness/archive.py) | a zip read in memory, with limits on what it can expand to |
| [`store.py`](src/flakiness/store.py) | schema, migrations and the all-or-nothing writes; the only file with SQL |
| [`history.yml`](.github/workflows/history.yml) | the daily run: collect with a token that only reads, save, publish |
| [`cli.py`](src/flakiness/cli.py) | arguments and exit codes, no rules |
| [`tests/browser/`](tests/browser) | the page in a real browser: screens, keyboard, axe-core, 360 px |
| [`test_detector.py`](tests/test_detector.py) | each rule of the definition, plus properties: what never failed is never flaky |

---

## 🏗️ Architecture

Three paths work today: GitHub to SQLite (`collect`), SQLite to the dashboard (`dashboard`) or to the report in three formats (`report`), and a local folder to the terminal (`analyze`) or to SQLite (`import`).

```mermaid
graph LR
    G["GitHub API<br/>runs, attempts, jobs, reports"] --> C[Collector]
    F["Local folder<br/>JUnit XML"] --> P[Parser]
    C --> P
    C --> S[(SQLite)]
    P --> S
    S --> A["Detector, speed, trend"]
    A --> T["Terminal and Markdown"]
    A --> D["Dashboard and HTML page"]
```

Tools: Python 3.13, uv, Typer, httpx, Jinja2 and SQLite; tested with pytest, Hypothesis, Playwright and axe-core. The [full design](docs/superpowers/specs/2026-12-28-ci-flakiness-analyzer-design.md) has the rules, the alternatives that were rejected and the known risks; the dashboard has [its own](docs/superpowers/specs/2026-12-29-v0.6-dashboard-design.md).

---

## 🧪 Test Distribution

| File | Tests | Covers |
| :--- | ---: | :--- |
| `tests/test_junit.py` | 32 | statuses, retries, durations, times, identity, broken suites, invalid files |
| `tests/test_github.py` | 34 | real answers of the API, paging, rate limit, retries, expired files, what an error may show |
| `tests/test_store.py` | 71 | what an earlier copy has and this one lost, damaged files, repeated imports, history of tests and jobs, attempts, killed and interrupted writes, files of other programs, migrations |
| `tests/test_cli.py` | 66 | the check of the history, the printed reports, the report in a file, the import, the collection, exit codes, special characters |
| `tests/test_config.py` | 23 | values, defaults and mistakes in the configuration file |
| `tests/test_collector.py` | 23 | second collection, copied jobs, attempts, interruptions, unusable artifacts, renamed repositories |
| `tests/test_detector.py` | 28 | evidence, what is not evidence, rates, durations, order; 3 properties |
| `tests/test_speed.py` | 29 | limits of slow and slower, what is left out, order; 3 properties |
| `tests/browser/test_access.py` | 43 | axe-core on each screen, 360 px, 44 px controls, keyboard, reduced motion, forced colors |
| `tests/test_dashboard.py` | 57 | states, reasons, how a run ended, messages, patterns, durations of the pipelines |
| `tests/browser/test_home.py` | 21 | filters, search, period, empty states, hostile names, no script allowed |
| `tests/browser/test_detail.py` | 15 | evidence, results, messages, time, the same test in other browsers |
| `tests/browser/test_run.py` | 9 | what changed between tries, links to GitHub, going back |
| `tests/browser/test_patterns.py` | 8 | the map, failures per try, long lists, scroll |
| `tests/test_dashboard_page.py` | 11 | data of the page, escape, security policy, same bytes |
| `tests/test_html_report.py` | 18 | nothing loaded from outside, hostile names, charts, empty states |
| `tests/test_text_report.py` | 15 | slow tests, weeks, percentages, shortened titles |
| `tests/test_archive.py` | 11 | damaged, encrypted and oversized archives |
| `tests/test_flaky_report.py` | 10 | the text of each kind of evidence, long lists, empty database |
| `tests/test_formats.py` | 9 | one excerpt of a real report per test tool |
| `tests/test_trend.py` | 8 | weeks in UTC, gaps, totals; 1 property |
| `tests/test_markdown_report.py` | 7 | whole text, escaped names, long lists |
| `tests/test_analyzer.py` | 5 | totals, ranking, order of the input |
| `tests/test_loader.py` | 5 | subfolders, skipped files, unreadable files and folders |
| **Total** | **558** | <!-- R-COUNT --> |

Reports in `tests/fixtures/real/` are excerpts of real runs. Those in `tests/fixtures/synthetic/` are made up, because the excerpts were taken from runs with no failure. No test uses the network: the answers of the API in `tests/fixtures/github/` are recorded, cut to the fields in use.

---

## ⚙️ Getting Started

You need [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Kal9941/ci-flakiness-analyzer
cd ci-flakiness-analyzer
uv sync
uv run flakiness analyze tests/fixtures/synthetic
```

```text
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
```

`--slowest N` changes the size of the list.

To keep the results, import the folder into a database, which is created when it does not exist:

```bash
uv run flakiness import tests/fixtures/real --db history.db --repository me/app
```

```text
8 new reports, 0 already known: 31 executions, 31 new tests
Database history.db: 31 tests, 31 executions
```

Use the same `--repository`, `--workflow` and `--artifact` at every import: they are part of the identity of a test.

### Collect from GitHub

List the repositories in a file. [`flakiness.toml`](flakiness.toml) is the one of this project:

```toml
[[repository]]
name = "me/app"
artifacts = ["junit*", "reports-ui"]     # default: ["junit*"]
aliases = { reports-ui = "junit-ui" }    # an old name of the same report: one history per test
ignore_jobs = ["Commit messages*"]       # jobs that can fail and pass with no change in the code
```

```bash
uv run flakiness collect --config flakiness.toml --db flakiness.db
```

End of the first collection of this project (2026-12-28):

```text
Kal9941/playwright-e2e-suite: 124 new runs, 1778 jobs, 2 reports, 690 executions
Kal9941/pytest-wallet-api-suite: 80 new runs, 654 jobs, 146 reports, 34986 executions
Kal9941/selenium-java-cucumber-suite: 76 new runs, 561 jobs, 278 reports, 9632 executions
Database flakiness.db: 4661 tests, 69022 executions
```

It took 28 minutes, nearly all of it waiting for GitHub, one request at a time. The next one took 29 seconds.

The token comes from `GITHUB_TOKEN` or, without it, from `gh auth token`. Reading is enough: the tool only makes GET requests, and never stores or prints the token. When the rate limit of GitHub is reached, it says when to run it again and continues from there. A download that fails is listed, does not stop the others, and is tried again next time. A repository that is renamed keeps its history.

### Find what is flaky or slow

```bash
uv run flakiness report --db flakiness.db --config flakiness.toml
```

Part of the real output (2026-12-28; the addresses are cut here):

```text
628 runs: 4661 tests, 131 jobs (20 ignored by the configuration)

Flaky tests (1 confirmed, 0 probable)
  confirmed  Kal9941/cypress-bdd-suite · Cypress E2E Tests Pipeline · cypress-test-reports
    ... Should wait for every product image to load
    failed in attempt 1, passed in attempt 2: https://github.com/.../runs/50938632972
    same code: failed in run 50938632972, passed in run 50937765690: https://github.com/...
    failure rate 3.6% (1 of 28)
    flip rate 15.4% (2 changes in 14 executions on the default branch)
```

And its end:

```text
Slow tests (59 of 1976 with 10 executions or more)
  67.95s  Kal9941/pytest-wallet-api-suite · CI · junit-wallet
          pytest > tests.fuzz.test_schema > test_api_matches_its_contract (last run 2026-12-24)
  ...
  and 49 more

Slower tests (1 of 1197 with 20 executions or more)
  4.87s to 7.45s  Kal9941/selenium-java-cucumber-suite · Selenium Tests Pipeline · junit-ui-firefox
                  Cucumber > Authentication > Should block direct access to the inventory without a session (last run 2026-12-24)

Failure rate by week (UTC, from Monday; the last one may be incomplete)
  ...
  2026-12-14  tests: no data             jobs: 1.5% (1 of 65)
  2026-12-21  tests: <0.1% (4 of 63568)  jobs: 1.5% (35 of 2304)
  2026-12-28  tests: 0.0% (0 of 6050)    jobs: 0.0% (0 of 70)
```

### Keep it every day

[`history.yml`](.github/workflows/history.yml) collects every day into the newest copy of the release `history`, checks it, adds the new copy and publishes the dashboard on GitHub Pages. Before it saves anything, it runs:

```bash
uv run flakiness verify --db flakiness.db --previous previous.db
```

```text
Nothing lost: 628 runs (0 new), 69618 executions (0 new)
```

Everything of the earlier copy has to be in the new one, unchanged; only the name of a repository may differ. When it is not, the command says what is missing (`History lost: 1 execution`), ends with `1`, and nothing is saved or published. A damaged file or one with no run also ends with `1`.

The workflow never starts a history by itself. The first copy is made with `collect` and added by hand:

```bash
gzip --stdout flakiness.db > flakiness-20261230T062300Z.db.gz
gh release create history flakiness-20261230T062300Z.db.gz --prerelease --latest=false --title "Collected history" --notes "Written by the workflow Daily history. Do not delete."
```

To use the newest copy on your computer, download them all; the last name is the newest:

```bash
gh release download history --pattern "flakiness-*.db.gz" --dir copies
```

### Look into it in the dashboard

```bash
uv run flakiness dashboard --db flakiness.db --config flakiness.toml --out dashboard.html
```

```text
Dashboard written to dashboard.html
```

Open the file in a browser: it needs no server and no network, only the links to GitHub do.

- **Home** says how many jobs or tests need a look and starts with the worst. Search and filters are below.
- **A test or a job** shows the evidence, every result, what it said when it failed, how long it takes and the same test in other browsers.
- **A run** puts its tries side by side, and first what changed between them.
- **Patterns** is a map of tests or jobs by try: a row of failures points to one test, a column to the environment.

The address of each screen can be kept: `dashboard.html#run-51143418549` opens that run. The page shows failure messages as the tests wrote them: **read them before you publish the file**.

### Write a report

The report of the section above as a page that opens from disk, or as Markdown:

```bash
uv run flakiness report --db flakiness.db --config flakiness.toml --format html --out report.html
uv run flakiness report --db flakiness.db --config flakiness.toml --format md --out report.md
```

`--out` replaces the file, and refuses the database and the configuration that the command reads, also in `dashboard`. The page always needs it. In a workflow on Linux, `flakiness report ... --format md >> "$GITHUB_STEP_SUMMARY"` shows the report in the run. The terminal and Markdown list 10 tests per speed list, and Markdown 50 flaky tests or jobs; the page lists all.

`--config` is only for `ignore_jobs`. Ignored jobs are counted in the first line, so nothing disappears in silence.

A flaky job does not always have a flaky test: in 6 of the 11 runs where a job failed and passed, it stopped while it installed Maven or the browsers, before any test.

### Exit codes

`0` done, `1` something could not be read, collected or stored, or `verify` found a loss, `2` invalid usage. Failed or flaky tests do not change the exit code.

### Run the tests

```bash
uv run pytest                            # everything but the browser
uv run playwright install chromium       # once
uv run pytest -m browser                 # the dashboard in Chromium
```

### Limitations

- GitHub deletes artifacts after at most 90 days: what was not collected before that is lost. Runs and jobs stay longer.
- The runs that GitHub starts for itself (Pages, Dependabot) are not collected.
- A run is collected only when it ends.
- The daily run stops when the repository has no activity for 60 days: GitHub turns the schedule off, and it is turned on again by hand. GitHub can also delay or skip a day; the next one collects what is missing.
- The published page is up to a day late, and a run of the daily workflow itself appears a day after.
- Only the 7 newest copies of the history are kept.
- The history of a repository that becomes private, or is deleted, stays in the copies and on the page until someone removes it.
- A report that was imported by hand and also collected counts twice.
- `import`: a report with no time and no duration, such as pgTAP, is the same file at every clean run, so repeated runs of it are stored once. `collect` tells them apart by run and attempt.
- `import`: two files of one folder with the same test are stored as two runs of it, with a warning. Give each part of a run its own `--artifact`.
- A pull request run tests the merge with its base branch, so the same content can hide a change in the base. A job can also do something else on a push than on a pull request. That is why this evidence is only *probable*.
- The report of a flaky job does not say in which step it failed: open the run.
- Slow is relative to the other tests of the same report. The speed also depends on the machine: a slower runner looks like a slower test.
- A test that was renamed or deleted stays in the speed lists; the day of its last run tells.
- The weekly rate puts all repositories together. Its bars are relative to the worst week: read the number above them.
- Imported reports have no run, so `report` and `dashboard` leave them out and say how many.
- The dashboard is one file with the whole history: it grows with it (3.4 MB for 72,797 results). Each failure message is cut at 2,000 characters.
- A test that is renamed or moved starts a new history.
- Tests with the same name in one file are told apart only by their order: when the order changes, two of them can look flaky.
- A failure that has a name only when it fails, such as `(whole suite)` or a Mocha `"before each" hook`, is never compared with a pass. It is counted as "never seen passing"; the flaky job usually shows it.
- `ignore_jobs`: a pattern that matches no job gives no warning, and `[` has to be written `[[]`.
- Opening a database of an older version upgrades it, also with `report` and `dashboard`; the older version cannot open it anymore.
- The browser is known only in Playwright reports. For the other tools, give each browser its own `--artifact`.
- Only the Playwright `id` in the first line of the report tells that it is from Playwright: a tool that rewrites the file may lose it.
- A suite that breaks outside its tests counts as one failure, named `(whole suite)`.
- Retries inside a run are seen only when the report states them: Surefire does, Playwright does with `includeRetries`. The Cypress reporter writes a plain pass, so a test that Cypress tried again looks stable. A retry written as a second result with the same name is read as another test.
- A Playwright or Surefire report that was stored before v0.4 keeps no record of its retries.

---

## 🔄 CI/CD

[`ci.yml`](.github/workflows/ci.yml) runs on every pull request and on `main`, on Linux and Windows: ruff, mypy `--strict`, pytest with at least 90% coverage of lines and branches, and the docs lint. The dashboard is tested in Chromium on Linux. On pull requests it also checks the commit messages and lists existing tests that were changed. The JUnit reports are kept for 90 days, so that the tool can read its own history.

[`history.yml`](.github/workflows/history.yml) runs every day at 06:23 UTC, in three jobs with separate permissions:

| Job | Permission | Does |
| :--- | :--- | :--- |
| collect | reads | newest copy, `collect`, `verify`, the page, and the Markdown report in the summary of the run |
| save | writes the release | adds the new copy, compares it with the file that GitHub stored, and then deletes the ones older than the newest 7 |
| publish | writes Pages | the dashboard |

When one repository cannot be collected, the rest is saved and published, and the run still ends red.

---

## 🤖 AI Agent Governance (`.agents/`)

AI coding agents work on this repository under the [Agents Context Framework](https://github.com/Kal9941/agents-context-framework) (DEV profile, test-first): rules, system facts, backlog and history live in four files, each split into a hot part read at every session start and a cold part opened on demand.

| File | Holds |
| :--- | :--- |
| [`AGENTS.md`](.agents/AGENTS.md) | operating rules with stable anchors (`[R-*]`) |
| [`PROJECT_CONTEXT.md`](.agents/PROJECT_CONTEXT.md) | architecture, configuration and the test inventory |
| [`ROADMAP.md`](.agents/ROADMAP.md) | releases and backlog |
| [`LOGS.md`](.agents/LOGS.md) | what was validated and delivered |

Session skills in `.agents/skills/`: `init-project-context`, `update-context`, `pre-commit`. `node .agents/lint-agents.js` checks the structure in CI.

---

## 🔮 Roadmap

| Level | Release | Theme |
| :--- | :--- | :--- |
| Basic | **v0.1** ✅ | Minimum: read a folder of JUnit files, show totals, failures and the slowest tests; CI |
| Basic | **v0.2** ✅ | Memory: SQLite, repeated imports with no duplicates, reports of 8 test tools |
| Intermediate | **v0.3** ✅ | Collector: runs, attempts, jobs and reports from the GitHub API |
| Intermediate | **v0.4** ✅ | Detection: confirmed and probable flaky tests and jobs, flip and failure rates |
| Advanced | **v0.5** ✅ | Report: Markdown and HTML, weekly trend, slow tests |
| Advanced | **v0.6** ✅ | QA dashboard: filters, execution grid, page per test and per run, heatmap |
| Advanced | **v0.7** | Always on: daily run over the repositories, history kept, GitHub Pages |
| Complex | **v0.8** | Confidence: intervals, insufficient data, quarantine suggestions with reasons |
| Complex | **v1.0** | Proof: a simulator with known flaky tests, precision and recall, real results published |
| Complex | **v1.1** | In the pull request: an Action that comments when a failure matches a known flaky test |

---

## 👤 Author

**Klismam Monteiro** — QA Automation Engineer
* **LinkedIn:** [klismam-monteiro](https://www.linkedin.com/in/klismam-monteiro-17bb37201)
* **GitHub:** [@Kal9941](https://github.com/Kal9941)
* **Email:** [klismammonteiro1994@gmail.com](mailto:klismammonteiro1994@gmail.com)

**License:** distributed under the MIT License — see [LICENSE](LICENSE).
