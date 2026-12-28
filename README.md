# 🔬 CI Flakiness Analyzer — Finding Unstable Tests in GitHub Actions History

[![CI](https://img.shields.io/github/actions/workflow/status/Kal9941/ci-flakiness-analyzer/ci.yml?branch=main&label=CI&logo=github&style=for-the-badge)](https://github.com/Kal9941/ci-flakiness-analyzer/actions/workflows/ci.yml)
![Typer](https://img.shields.io/badge/Typer-0.30-009688?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white)
[![AI Governance](https://img.shields.io/badge/AI%20Governance-ACF-blueviolet?style=for-the-badge)](#-ai-agent-governance-agents)

> **92 tests** · command line · reads JUnit reports, shows failures and slow tests and keeps the history in SQLite; the goal is to find flaky tests in the history of GitHub Actions, with a visual dashboard for QA. <!-- R-COUNT -->

**Status: v0.2.** It reads the reports of a local folder and stores them in a database. It does **not** detect flaky tests yet: it still has to collect the history from GitHub (v0.3) and compare it (v0.4). What is planned is marked as planned.

---

## ⚡ Executive Summary

| Capability | Implementation | Result |
| :--- | :--- | :--- |
| **Reads real reports** | one parser for nested suites, cases outside a suite and missing fields | 10 reports from 8 of my repositories (pytest, Playwright, Cypress, Cucumber, Surefire, Gradle, node:test, pgTAP): 2,924 results, the same number as in the files (2026-12-28) |
| **Knows the same test in the next run** | identity by repository, workflow, artifact, suite, browser, class, name and position | two consecutive real runs of Playwright, pytest and Cypress: 1,018 results, 509 tests, and the second run added no new test (2026-12-28) |
| **Importing twice changes nothing** | each report is known by the hash of its content; one import is one transaction | the same 6 folders imported again: 0 new reports. An import that is interrupted, or whose process is killed, leaves nothing behind |
| **Never invents a duration** | a missing or invalid time is "no duration", not zero; an ambiguous one (`0,5`) too | 615 of 657 pgTAP and node:test results have no time; they are counted and left out of the ranking |
| **Says what it did not read** | a broken file, an XML that is not JUnit or a folder without permission is listed with the reason | a folder with nothing readable, or with no test, ends with an error and never looks like a success |
| **Order does not matter** | property-based test with Hypothesis over shuffled results | it found a tie between an empty and a missing failure message before the first release |
| **Refuses unsafe XML** | defusedxml, with entities rejected | covered by a test |

### Why this exists

A test that fails and then passes with no code change costs time twice: someone investigates it, and later nobody believes a red build. CI already holds the evidence, but spread over runs, attempts and report files that expire.

The design starts from a measurement of 8 of my public repositories (last 100 runs of each, 2026-12-28):

| Measured | Consequence for the tool |
| :--- | :--- |
| 5 groups of runs share a commit, 188 share the same content | squash merges change the commit id, so "same code" is compared by content (git tree) |
| 15 runs were attempted again; in 7 the first attempt failed and the last passed | attempts are the strongest evidence, and it already exists |
| A new attempt also lists the jobs that did not run again | each job is counted once, or a copy becomes a false execution |
| 345 Playwright results have only 138 distinct class and test names | the browser, the project and the report are part of the identity of a test |

What each term will mean (planned for v0.4):

| Term | Definition |
| :--- | :--- |
| **Confirmed flaky** | failed and passed across attempts of the same run |
| **Probable flaky** | failed and passed on the same content in different runs |
| **Flip rate** | how often the result changes between consecutive executions |
| **Insufficient data** | fewer than 10 executions: the evidence is shown, but no rate |

The tool only **suggests** tests for quarantine. It never changes a test or a CI result.

---

## 🔍 Code Tour

| File | What to look at |
| :--- | :--- |
| [`parsers/junit.py`](src/flakiness/parsers/junit.py) | XML to results: statuses, durations and what is refused |
| [`loader.py`](src/flakiness/loader.py) | a folder to results, plus the files that were skipped and why |
| [`analyzer.py`](src/flakiness/analyzer.py) | results to numbers, as pure functions |
| [`store.py`](src/flakiness/store.py) | schema, migrations and the all-or-nothing import; the only file with SQL |
| [`cli.py`](src/flakiness/cli.py) | arguments and exit codes, no rules |
| [`test_analyzer.py`](tests/test_analyzer.py) | the property that the input order never changes the summary |

---

## 🏗️ Architecture

The local path (folder, parser, SQLite, analyzer, terminal) works today. The collector, the use of the stored history and the HTML dashboard are planned.

```mermaid
graph LR
    G["GitHub API<br/>runs, attempts, jobs, reports"] --> C[Collector]
    F["Local folder<br/>JUnit XML"] --> P[Parser]
    C --> P
    C --> S[(SQLite)]
    P --> S
    S --> A[Analyzer]
    A --> T["Terminal and Markdown"]
    A --> D["HTML dashboard"]
```

Planned tools: Python 3.13, uv, Typer, httpx, SQLite and Jinja2; tested with pytest, Hypothesis, respx and Playwright. The [full design](docs/superpowers/specs/2026-12-28-ci-flakiness-analyzer-design.md) has the rules, the alternatives that were rejected and the known risks.

---

## 🧪 Test Distribution

| File | Tests | Covers |
| :--- | ---: | :--- |
| `tests/test_junit.py` | 31 | statuses, durations, times, identity, broken suites, invalid files |
| `tests/test_cli.py` | 21 | the printed report, the import, exit codes, special characters |
| `tests/test_store.py` | 21 | repeated imports, killed and interrupted imports, files of other programs, migrations |
| `tests/test_formats.py` | 9 | one excerpt of a real report per test tool |
| `tests/test_analyzer.py` | 5 | totals, ranking, order of the input |
| `tests/test_loader.py` | 5 | subfolders, skipped files, unreadable files and folders |
| **Total** | **92** | <!-- R-COUNT --> |

Reports in `tests/fixtures/real/` are excerpts of real runs. Those in `tests/fixtures/synthetic/` are made up, because the real reports collected so far have no failure.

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

Exit codes: `0` done, `1` nothing could be read or stored, `2` invalid usage. Failed tests in a report do not change the exit code.

Run the tests with `uv run pytest`.

### Limitations

- A report with no time and no duration, such as pgTAP, is the same file at every clean run, so repeated runs of it are stored once. v0.3 will tell them apart by the run on GitHub.
- Two files of one folder with the same test are stored as two runs of it, with a warning. Give each part of a run its own `--artifact`.
- The history is stored and not used yet: no command reads flakiness from it.
- A test that is renamed or moved starts a new history.
- Tests with the same name in one file are told apart only by their order.
- The browser is known only in Playwright reports. For the other tools, give each browser its own `--artifact`.
- Only the Playwright `id` in the first line of the report tells that it is from Playwright: a tool that rewrites the file may lose it.
- A suite that breaks outside its tests counts as one failure, named `(whole suite)`.
- Retries hidden inside a run (Surefire `flakyFailure`) are not shown yet.

---

## 🔄 CI/CD

[`ci.yml`](.github/workflows/ci.yml) runs on every pull request and on `main`, on Linux and Windows: ruff, mypy `--strict`, pytest with at least 90% coverage of lines and branches, and the docs lint. On pull requests it also checks the commit messages and lists existing tests that were changed. The JUnit report is kept for 90 days, so that the tool can read its own history.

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
| Intermediate | **v0.3** | Collector: runs, attempts, jobs and reports from the GitHub API |
| Intermediate | **v0.4** | Detection: confirmed and probable flaky tests and jobs, flip and failure rates |
| Advanced | **v0.5** | Report: Markdown and HTML, weekly trend, slow tests |
| Advanced | **v0.6** | QA dashboard: filters, execution grid, page per test and per run, heatmap |
| Advanced | **v0.7** | Always on: daily run over 8 repositories, history kept, GitHub Pages |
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
