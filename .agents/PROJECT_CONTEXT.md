# PROJECT_CONTEXT.md — Master Architecture and Domain Context · ci-flakiness-analyzer

> **Updated:** 2026-12-28 · Working rules: `AGENTS.md` · Status and backlog: `ROADMAP.md` · History: `LOGS.md`.
> **How to read:** hot up to `<!-- end-hot -->` (§1–§5) plus §10.0 `[HOT]`; the rest is cold, opened on demand through the **Map** below. Numbering preserved.

## Reading map (on demand)
> **Hot** = §1–§5 + §10.0 (index, `[HOT]`). **Cold** = §6–§9 and §10.1+; open with `Grep` (route, identifier, name, tag).

| Section (cold) | What it answers | Read when |
|---|---|---|
| §6 Business rules | domain rules, states, transitions | the task touches that rule; before stating the expected behavior |
| §7 Permissions and access | who can do what, by scope | a task/test ties a permission to a behavior |
| §8 Contracts per route / interface | measured status, fields, errors | **always** before writing against a route/interface: `Grep` the route |
| §9 Dashboard | pages, visual rules and accessibility | the task touches Dashboard |
| §10.1+ Inventory | each test with its location and what it does | duplicates before creating; impact of an issue/PR; locating by symptom |

---

## 1. Overview and Canonical Count
Command-line tool that reads the test history of GitHub Actions, stores it in SQLite and shows flaky and slow tests in a terminal, Markdown and HTML report, with a dashboard for QA. Approach (operator, 2026-12-28): central collector. Design: `docs/superpowers/specs/2026-12-28-ci-flakiness-analyzer-design.md`.

| Type | Qty | Scope | Notes |
|---|---|---|---|
| unit | 253 | `tests/test_*.py` | 2 start a real process, 6 use Hypothesis, none uses the network |
| **Total** | **253** | | <!-- R-COUNT --> |

> Tests only, every type included. One row per type; with one row per file, add a `Subtotal <type>` row for each type. The Total row is the source of the count (`AGENTS.md` `[R-COUNT]`).

Current state of exceptions (disabled, pending validation): see `ROADMAP.md` §1. History: `LOGS.md` §1.

---

## 2. Technology Stack
- Python 3.13 · uv · Typer (CLI) · pytest (chosen by the operator)
- In use: defusedxml, SQLite (standard library, since v0.2), httpx (since v0.3; tests use its `MockTransport`, not respx); Hypothesis, ruff, mypy, pytest-cov.
- Planned by release: Jinja2; Playwright and axe-core for the dashboard. Each one enters only in the release that needs it (design §10).

> `[R-STACK]`: read it from the code. No code yet → ask the operator for the language, the main framework and the test tool; never choose for them.

---

## 3. Directory Structure
```text
.agents/   project memory (ACF)
src/flakiness/   parsers/junit.py · models.py · loader.py · archive.py · github.py · collector.py · config.py · store.py · analyzer.py · detector.py · report/terminal.py · report/flaky.py · cli.py
tests/     test_*.py · fake_github.py (API in memory) · fixtures/real (excerpts of real runs) · fixtures/github (recorded answers) · fixtures/synthetic
flakiness.toml   the repositories that this project collects
.github/   CI
.claude/   hooks of the guards
docs/      design and plans
```

---

## 4. Environment Variables and Configuration
- `GITHUB_TOKEN`: read-only, for `collect`; falls back to `gh auth token`. Never stored or logged.

---

## 5. Architecture
- Today: folder → `loader` → `parsers.junit`, then `analyzer.summarize` → `report.terminal` (`analyze`) or `store.Store.add` (`import`).
- GitHub: `github` (HTTP only) → `collector` (what is new, attempts, copies) → `archive` → `parsers.junit` → `store`. One transaction per run and per artifact.
- Detection: `store` (`test_results`, `job_results`) → `detector.detect` → `report.flaky` (`report`). Tests and jobs are the same record, `Result`.

---

<!-- end-hot -->

# On-demand sections (cold) — open through the Map; §10.0 is the only hot block below this point

## 6. Business and Domain Rules
### Flakiness
- Definitions of flaky, flip rate, failure rate, slow and insufficient data: design §5.
- Results of one attempt are joined first: failed if any failed, else passed if any passed. Two files of one attempt are never evidence.
- Job: `success` passed; `failure` and `timed_out` failed; any other conclusion is left out.
- The status of a test is its final result: failed tries before a pass are evidence, but not in the failure rate.
- The tool suggests a quarantine list; it never changes a test or a CI result.

## 7. Permissions and Access
- (no records yet)

## 8. Contracts per Route / Interface `[ROUTE]`
| `[ROUTE]` | Contract | Source (PR/issue) |
|---|---|---|
| database, version 1 | tables `reports`, `tests`, `executions`; `application_id` = "FLKY", `user_version` = number of migrations. A released migration is never edited | v0.2 |
| test identity | repository, workflow, artifact, suite, project, class, name, occurrence (inside one file). Changing it breaks the history of every test | v0.2 |
| database, version 2 | adds `repositories` (the GitHub `id` finds a renamed one and moves its history), `runs`, `attempts`, `jobs`, `artifacts` (state `stored`, `expired`, `unusable`); `reports` has `run_id` and `attempt`, both empty in an import | v0.3 |
| database, version 3 | adds `executions.failed_tries`: tries that failed before the pass, 0 in what was stored before | v0.4 |
| `flakiness report` | `--db` required and must exist; `--config` optional, only for `ignore_jobs`; always exit 0 when it can read | v0.4 |
| `flakiness collect` | `--config` and `--db` required; invalid configuration is exit 2; a repository or a download that fails does not stop the others (exit 1); the rate limit, a refused token or 3 downloads in a row with no answer do | v0.3 |
| `flakiness.toml` | `[[repository]]`: `name`, `artifacts` (patterns, default `junit*`), `aliases` (old name → name today; part of the test identity), `ignore_jobs` (patterns, default none, since v0.4). Unknown keys are refused | v0.3 |
| `flakiness import` | `--db` and `--repository` required; `--workflow` and `--artifact` empty by default | v0.2 |

## 9. Dashboard
- (no records yet)

## 10. Canonical Inventory of tests
> **How to use:** Grep by route, PR, name or tag — the §10.0 index says where it is; each §10.x row has the location (`L:` checked by Grep), the name and what it does/validates. Sync: `AGENTS.md` `[R-SYNC]`.

### 10.0 Index `[HOT]`
| File · group | Identifiers | Qty | Area | Routes · PR |
|---|---|---|---|---|
| `tests/test_junit.py` | parser | 32 | XML → executions | — |
| `tests/test_github.py` | client | 34 | paging, limits, retries, secrets | — |
| `tests/test_store.py` | database | 43 | import, runs, identity, foreign files | — |
| `tests/test_cli.py` | command | 35 | printed report, import, collect, report, exit codes | — |
| `tests/test_config.py` | configuration | 23 | values and mistakes | — |
| `tests/test_collector.py` | collection | 23 | what is new, attempts, copies | — |
| `tests/test_detector.py` | detection | 24 | evidence, rates, order | — |
| `tests/test_flaky_report.py` | text | 9 | findings to text | — |
| `tests/test_archive.py` | zip | 11 | damaged and oversized archives | — |
| `tests/test_formats.py` | samples | 9 | 8 test tools | — |
| `tests/test_analyzer.py` | summary | 5 | totals, ranking, order | — |
| `tests/test_loader.py` | folder | 5 | subfolders, skipped files and folders | — |

### 10.1 What each file validates
| # | Location | Name | What it does/validates |
|---|---|---|---|
| 1 | `tests/test_junit.py` | 14 functions, 32 cases | statuses, stated retries, unusable times (9), error of a whole suite, namespace, message limit, nested suites, invalid files (4), 2 real excerpts, Playwright project and occurrence, time of the report (8), hash |
| 2 | `tests/test_cli.py` | 35 functions | import (9), report (6: text, ignored jobs, import, missing file, configuration, foreign file), escaped title, collect (7: text, configuration, token, rate limit, missing repository, foreign file), project in the title, full text, `--slowest`, exit codes 0, 1 and 2, legacy console in a real process |
| 3 | `tests/test_analyzer.py` | 5 functions | ranking without skipped or untimed tests; order property (Hypothesis) |
| 4 | `tests/test_loader.py` | 5 functions | Windows junctions, relative names, any case of `.xml`, unreadable file and folder |
| 5 | `tests/test_store.py` | 33 functions, 43 cases | upgrade from versions 1 and 2, results of jobs (6) and tests, default branch (4), attempts and artifacts (7), killed import (real process), locked file, migrations (2), import twice, two runs, other source (3), interrupted import, not a database, newer version, order and repetition (Hypothesis) |
| 6 | `tests/test_formats.py` | 2 functions, 9 cases | first identity of each tool; no data of the machine in the excerpts |
| 7 | `tests/test_archive.py` | 6 functions, 11 cases | order, file that is not JUnit, limits per file and in total, damaged archives (6), nothing written to the disk |
| 8 | `tests/test_github.py` | 18 functions, 34 cases | recorded answers, pages, runs left out, rate limit (5), refusals (4), three tries (6), expired and oversized download, token only on the API host, errors without secrets (3), unexpected answers (4), token sources (3) |
| 9 | `tests/test_collector.py` | 20 functions, 23 cases | second collection, copies (real case), attempt by time (Hypothesis), new attempt, re-run during the collection, interruption, expired, unusable, alias, patterns, name of the API, renamed repository (2), failed downloads (6), archive larger than it said |
| 10 | `tests/test_config.py` | 4 functions, 23 cases | values with and without byte order mark, mistakes (19), no job to ignore, the file of this repository |
| 11 | `tests/test_detector.py` | 16 functions, 24 cases | attempts (3), skip in another file (2), order by the last failure, stated retries, same code (3), no evidence (6), rates (3), order, nothing; properties (3, Hypothesis): order and repetition, never failed, range of the rates |
| 12 | `tests/test_flaky_report.py` | 9 functions | whole text, retries, long evidence, many runs, every attempt, repeated test, nothing found, no run, name with a line break |
