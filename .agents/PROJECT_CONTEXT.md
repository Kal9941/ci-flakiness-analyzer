# PROJECT_CONTEXT.md — Master Architecture and Domain Context · ci-flakiness-analyzer

> **Updated:** 2026-12-30 · Working rules: `AGENTS.md` · Status and backlog: `ROADMAP.md` · History: `LOGS.md`.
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
Command-line tool that reads the test history of GitHub Actions, stores it in SQLite and shows flaky and slow tests in a terminal, Markdown and HTML report and in a dashboard for QA (one offline page). Approach (operator, 2026-12-28): central collector. Design: `docs/superpowers/specs/2026-12-28-ci-flakiness-analyzer-design.md`.

| Type | Qty | Scope | Notes |
|---|---|---|---|
| unit | 462 | `tests/test_*.py` | 2 start a real process, 10 use Hypothesis, none uses the network |
| browser | 96 | `tests/browser/` | Chromium, page opened from disk; only with `-m browser`; Linux only in CI |
| **Total** | **558** | | <!-- R-COUNT --> |

> Tests only, every type included. One row per type; with one row per file, add a `Subtotal <type>` row for each type. The Total row is the source of the count (`AGENTS.md` `[R-COUNT]`).

Current state of exceptions (disabled, pending validation): see `ROADMAP.md` §1. History: `LOGS.md` §1.

---

## 2. Technology Stack
- Python 3.13 · uv · Typer (CLI) · pytest (chosen by the operator)
- In use: defusedxml, SQLite (standard library, since v0.2), httpx (since v0.3; tests use its `MockTransport`, not respx), Jinja2 (since v0.5, only for the HTML page); Hypothesis, ruff, mypy, pytest-cov.
- Browser tests (since v0.6): Playwright with `pytest-playwright`, axe-core through `axe-playwright-python`. The page itself has no library: plain JavaScript, embedded Figtree font (OFL).
- A new dependency enters only in the release that needs it (design §10).

> `[R-STACK]`: read it from the code. No code yet → ask the operator for the language, the main framework and the test tool; never choose for them.

---

## 3. Directory Structure
```text
.agents/   project memory (ACF)
src/flakiness/   parsers/junit.py · models.py · loader.py · archive.py · github.py · collector.py · config.py · store.py · analyzer.py · detector.py · speed.py · trend.py · overview.py · dashboard.py · report/ (terminal · flaky · text · markdown · html.py, page.html.j2 · dashboard.py, assets/) · cli.py
tests/     test_*.py · browser/ (history.py: made-up history of the page) · fake_github.py (API in memory) · fixtures/real (excerpts of real runs) · fixtures/github (recorded answers) · fixtures/synthetic
flakiness.toml   the repositories that this project collects
.github/   ci.yml · history.yml (daily: collect, save, publish)
.claude/   hooks of the guards
docs/      design, plans and the image of the README (made-up data)
```

---

## 4. Environment Variables and Configuration
- `GITHUB_TOKEN`: read-only, for `collect`; falls back to `gh auth token`. Never stored or logged.

---

## 5. Architecture
- Today: folder → `loader` → `parsers.junit`, then `analyzer.summarize` → `report.terminal` (`analyze`) or `store.Store.add` (`import`).
- GitHub: `github` (HTTP only) → `collector` (what is new, attempts, copies) → `archive` → `parsers.junit` → `store`. One transaction per run and per artifact.
- Report: `store` (`test_results`, `job_results`) → `overview` (`detector.detect`, `speed.measure`, `trend.weekly`) → one renderer per format (`report`). Shared sentences live in `report.flaky` and `report.text`. Tests and jobs are the same record, `Result`.
- Dashboard: `overview` + `store.runs`, `store.failure_messages` → `dashboard.dashboard` (state, reason, patterns) → `report.dashboard.render_dashboard` (JSON inside one page) → `assets/dashboard.js`. **Python decides, the script filters and draws.**

---

<!-- end-hot -->

# On-demand sections (cold) — open through the Map; §10.0 is the only hot block below this point

## 6. Business and Domain Rules
### Flakiness
- Definitions of flaky, flip rate, failure rate, slow and insufficient data: design §5.
- Results of one attempt are joined first: failed if any failed, else passed if any passed. Two files of one attempt are never evidence.
- Job: `success` passed; `failure` and `timed_out` failed; any other conclusion is left out.
- The status of a test is its final result: failed tries before a pass are evidence, but not in the failure rate.
- Speed: only passed results with a duration, on every branch, compared inside one report (repository, workflow, artifact); slow has a floor of 0.5 s.
- Mocha writes the title of the test as the class and `<suite> <class>` as the name: only the shown title is shortened, never the identity.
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
| `flakiness report` | `--db` required and must exist; `--config` optional, only for `ignore_jobs`; `--format terminal\|md\|html`; `--out` replaces the file (UTF-8, `\n`), required by `html`, never the database or the configuration (exit 2); cannot write is exit 1; otherwise exit 0 when it can read | v0.4, v0.5 |
| `flakiness dashboard` | `--db` and `--out` required, `--config` optional; same refusals and exit codes as `report` | v0.6 |
| address in the dashboard | `#overview`, `#patterns`, `#test-<key>`, `#job-<key>`, `#run-<id>`; key = 12 first digits of the SHA-256 of the JSON list with the identity. Changing it breaks the saved links | v0.6 |
| `flakiness collect` | `--config` and `--db` required; invalid configuration is exit 2; a repository or a download that fails does not stop the others (exit 1); the rate limit, a refused token or 3 downloads in a row with no answer do | v0.3 |
| `flakiness verify` | `--db` and `--previous` required, must exist and be two files (exit 2); exit 1 when one is damaged or has no run, or a run, attempt, job, artifact, report, test or execution of `--previous` is missing or changed (every column but the repository name); it upgrades both files | v0.7 |
| release `history` | copies `flakiness-<YYYYMMDDTHHMMSSZ>.db.gz`, UTC time of the collection; the last name is the newest; 7 kept. Only `history.yml` writes it, after `verify`; the first copy is added by hand | v0.7 |
| `flakiness.toml` | `[[repository]]`: `name`, `artifacts` (patterns, default `junit*`), `aliases` (old name → name today; part of the test identity), `ignore_jobs` (patterns, default none, since v0.4). Unknown keys are refused | v0.3 |
| `flakiness import` | `--db` and `--repository` required; `--workflow` and `--artifact` empty by default | v0.2 |

## 9. Dashboard
- Design, words and limits of each screen: `docs/superpowers/specs/2026-12-29-v0.6-dashboard-design.md`.
- Words: Flaky = confirmed, Maybe flaky = probable, Failed only, Getting slower, Slow, Healthy, Never ran, Not enough data; try = attempt. The reason of an item and the headlines of a run and of Patterns come from `dashboard.py`; the script only counts for the headline of Home.
- Data enters the page only through `el()`, as text nodes; the policy allows one script, by its SHA-256.
- Headline of a run: "Everything passed" and "Passed on try N" only when GitHub says `success`: a run can be red or cancelled with every compared job green (13 of 628 real runs, 2026-12-29). A test with no report in the last try does not decide it.
- A date is the start of the attempt, which can be days after the run.
- Status: always a shape or a word next to the color. Failed is taller and has a ×, also in forced colors.
- Stable ids `[R-TESTID]`: `kind-jobs`, `kind-tests`, `start`, `list`, `summary`, `ring`, `text`, `show`, `show-…`, `more-filters`, `repository`, `workflow`, `report`, `days`, `pipeline` (Home); `results`, `facts`, `evidence`, `messages`, `seconds`, `siblings` (test or job); `jobs`, `tests`, `totals` (run); `pattern`, `map-box`, `map` (Patterns); `main`, `data`.
- After a change of the look: `uv run pytest -m browser`, and open the page with real data. The tests do not see everything.

## 10. Canonical Inventory of tests
> **How to use:** Grep by route, PR, name or tag — the §10.0 index says where it is; each §10.x row has the location (`L:` checked by Grep), the name and what it does/validates. Sync: `AGENTS.md` `[R-SYNC]`.

### 10.0 Index `[HOT]`
| File · group | Identifiers | Qty | Area | Routes · PR |
|---|---|---|---|---|
| `tests/test_junit.py` | parser | 32 | XML → executions | — |
| `tests/test_github.py` | client | 34 | paging, limits, retries, secrets | — |
| `tests/test_store.py` | database | 71 | loss since a copy, import, runs, identity, foreign files | — |
| `tests/test_cli.py` | command | 66 | printed report, import, collect, verify, report, dashboard, exit codes | — |
| `tests/test_config.py` | configuration | 23 | values and mistakes | — |
| `tests/test_collector.py` | collection | 23 | what is new, attempts, copies | — |
| `tests/test_detector.py` | detection | 28 | evidence, rates, durations, order | — |
| `tests/test_speed.py` | speed | 29 | slow and slower | — |
| `tests/test_trend.py` | trend | 8 | weeks, gaps, totals | — |
| `tests/test_text_report.py` | whole text | 15 | speed, weeks, percentages, titles | — |
| `tests/test_markdown_report.py` | Markdown | 7 | tables, escape, limits | — |
| `tests/test_html_report.py` | page | 18 | no network, escape, charts | — |
| `tests/test_dashboard.py` | dashboard data | 57 | states, reasons, how a run ended, patterns | — |
| `tests/test_dashboard_page.py` | dashboard page | 11 | data, escape, policy | — |
| `tests/browser/test_home.py` | Home | 21 | filters, search, empty states | — |
| `tests/browser/test_detail.py` | test or job | 15 | evidence, messages, time | — |
| `tests/browser/test_run.py` | run | 9 | tries, links, going back | — |
| `tests/browser/test_patterns.py` | map | 8 | failures by test and try | — |
| `tests/browser/test_access.py` | access | 43 | axe-core, 360 px, keyboard, colors | — |
| `tests/test_flaky_report.py` | text | 10 | findings to text | — |
| `tests/test_archive.py` | zip | 11 | damaged and oversized archives | — |
| `tests/test_formats.py` | samples | 9 | 8 test tools | — |
| `tests/test_analyzer.py` | summary | 5 | totals, ranking, order | — |
| `tests/test_loader.py` | folder | 5 | subfolders, skipped files and folders | — |

### 10.1 What each file validates
| # | Location | Name | What it does/validates |
|---|---|---|---|
| 1 | `tests/test_junit.py` | 14 functions, 32 cases | statuses, stated retries, unusable times (9), error of a whole suite, namespace, message limit, nested suites, invalid files (4), 2 real excerpts, Playwright project and occurrence, time of the report (8), hash |
| 2 | `tests/test_cli.py` | 58 functions, 66 cases | verify (12: grew, lost, damaged (3), no run (2), same file, missing (2), foreign (2)), import (9), report (18: text, ignored jobs, import, missing file, configuration, foreign file, Markdown, HTML, `--out` (7), invalid options, old file kept), dashboard (page, `--out` that is an input, folder, foreign file, no database), escaped title, collect (7: text, configuration, token, rate limit, missing repository, foreign file), project in the title, full text, `--slowest`, exit codes 0, 1 and 2, legacy console in a real process |
| 3 | `tests/test_analyzer.py` | 5 functions | ranking without skipped or untimed tests; order property (Hypothesis) |
| 4 | `tests/test_loader.py` | 5 functions | Windows junctions, relative names, any case of `.xml`, unreadable file and folder |
| 5 | `tests/test_store.py` | 47 functions, 71 cases | what was lost since a copy (19: grew, changed or deleted rows (14), empty, renamed, older version, foreign file), damaged file, value and references (4), durations of tests and jobs, runs, failure messages, upgrade from versions 1 and 2, results of jobs (6) and tests, default branch (4), attempts and artifacts (7), killed import (real process), locked file, migrations (2), import twice, two runs, other source (3), interrupted import, not a database, newer version, order and repetition (Hypothesis) |
| 6 | `tests/test_formats.py` | 2 functions, 9 cases | first identity of each tool; no data of the machine in the excerpts |
| 7 | `tests/test_archive.py` | 6 functions, 11 cases | order, file that is not JUnit, limits per file and in total, damaged archives (6), nothing written to the disk |
| 8 | `tests/test_github.py` | 18 functions, 34 cases | recorded answers, pages, runs left out, rate limit (5), refusals (4), three tries (6), expired and oversized download, token only on the API host, errors without secrets (3), unexpected answers (4), token sources (3) |
| 9 | `tests/test_collector.py` | 20 functions, 23 cases | second collection, copies (real case), attempt by time (Hypothesis), new attempt, re-run during the collection, interruption, expired, unusable, alias, patterns, name of the API, renamed repository (2), failed downloads (6), archive larger than it said |
| 10 | `tests/test_config.py` | 4 functions, 23 cases | values with and without byte order mark, mistakes (19), no job to ignore, the file of this repository |
| 11 | `tests/test_detector.py` | 17 functions, 28 cases | longest duration (4), attempts (3), skip in another file (2), order by the last failure, stated retries, same code (3), no evidence (6), rates (3), order, nothing; properties (3, Hypothesis): order and repetition, never failed, range of the rates |
| 12 | `tests/test_flaky_report.py` | 10 functions | whole text, address of a run, retries, long evidence, many runs, every attempt, repeated test, nothing found, no run, name with a line break |
| 13 | `tests/test_speed.py` | 18 functions, 29 cases | limit per report (3), one long execution (2), the ten before, floor (4), 10 and 20 executions, last ten, slower (7), only what passed (2), no duration, order; properties (3, Hypothesis) |
| 14 | `tests/test_trend.py` | 8 functions | Monday in UTC, empty weeks, last 12, ten executions, two files, skipped, nothing; property (Hypothesis) |
| 15 | `tests/test_text_report.py` | 8 functions, 15 cases | whole text, nothing found, too few executions, long lists, no result, no run, percentages (5), Mocha titles (4) |
| 16 | `tests/test_markdown_report.py` | 7 functions | whole text, escape, hostile name, both medians, long lists, no run, no result |
| 17 | `tests/test_html_report.py` | 13 functions, 18 cases | nothing loaded, document, whole report, charts, bar of each week, chart with no rate, hostile names, every row, no run, nothing found, same bytes, bars (7) |
| 18 | `tests/test_dashboard.py` | 21 functions, 57 cases | state and reason, headline of a run (16), no failure (4), order, facts, key, grouped messages, patterns (one item, the environment, none; 40 tries), median of the attempts that passed |
| 19 | `tests/test_dashboard_page.py` | 11 functions | hostile text, evidence with two different runs, name of the same test elsewhere, policy and hash of the script, no other address, data of tests, runs and patterns, same bytes |
| 20 | `tests/browser/test_home.py` | 19 functions, 21 cases | headline, cards, older failures, search, state, period from the newest run, more filters, more rows, empty states, page with no script |
| 21 | `tests/browser/test_detail.py` | 15 functions | from Home to GitHub, what never ran, date of a late try, tries in order, results, messages, chart of the time, other browsers, unknown address |
| 22 | `tests/browser/test_run.py` | 9 functions | passed on another try, what changed first, run with no job or test, links to a try, back keeps filters and place |
| 23 | `tests/browser/test_patterns.py` | 8 functions | first pattern, other pipeline and kind, column with many failures, rows by failures, 30 rows and more, newest try in sight, no failure, no run |
| 24 | `tests/browser/test_access.py` | 8 functions, 43 cases | look of each status (10), axe-core on 7 screens in 2 themes and with everything open (16), 360 px (7), 44 px (7), keyboard only, reduced motion, forced colors |
