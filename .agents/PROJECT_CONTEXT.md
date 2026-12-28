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
| unit | 92 | `tests/test_*.py` | 2 start a real process, 2 use Hypothesis |
| **Total** | **92** | | <!-- R-COUNT --> |

> Tests only, every type included. One row per type; with one row per file, add a `Subtotal <type>` row for each type. The Total row is the source of the count (`AGENTS.md` `[R-COUNT]`).

Current state of exceptions (disabled, pending validation): see `ROADMAP.md` §1. History: `LOGS.md` §1.

---

## 2. Technology Stack
- Python 3.13 · uv · Typer (CLI) · pytest (chosen by the operator)
- In use: defusedxml, SQLite (standard library, since v0.2); Hypothesis, ruff, mypy, pytest-cov.
- Planned by release: httpx, Jinja2; respx; Playwright and axe-core for the dashboard. Each one enters only in the release that needs it (design §10).

> `[R-STACK]`: read it from the code. No code yet → ask the operator for the language, the main framework and the test tool; never choose for them.

---

## 3. Directory Structure
```text
.agents/   project memory (ACF)
src/flakiness/   parsers/junit.py · models.py · loader.py · store.py · analyzer.py · report/terminal.py · cli.py
tests/     test_*.py · fixtures/real (excerpts of real runs) · fixtures/synthetic
.github/   CI
.claude/   hooks of the guards
docs/      design and plans
```

---

## 4. Environment Variables and Configuration
- `GITHUB_TOKEN`: read-only, for the collector (from v0.3); falls back to `gh auth token`. Never stored or logged.

---

## 5. Architecture
- Today: folder → `loader` → `parsers.junit`, then `analyzer.summarize` → `report.terminal` (`analyze`) or `store.Store.add` (`import`). Planned: collector (design §6).

---

<!-- end-hot -->

# On-demand sections (cold) — open through the Map; §10.0 is the only hot block below this point

## 6. Business and Domain Rules
### Flakiness
- Definitions of flaky, flip rate, failure rate, slow and insufficient data: design §5.
- The tool suggests a quarantine list; it never changes a test or a CI result.

## 7. Permissions and Access
- (no records yet)

## 8. Contracts per Route / Interface `[ROUTE]`
| `[ROUTE]` | Contract | Source (PR/issue) |
|---|---|---|
| database, version 1 | tables `reports`, `tests`, `executions`; `application_id` = "FLKY", `user_version` = number of migrations. A released migration is never edited | v0.2 |
| test identity | repository, workflow, artifact, suite, project, class, name, occurrence (inside one file). Changing it breaks the history of every test | v0.2 |
| `flakiness import` | `--db` and `--repository` required; `--workflow` and `--artifact` empty by default | v0.2 |

## 9. Dashboard
- (no records yet)

## 10. Canonical Inventory of tests
> **How to use:** Grep by route, PR, name or tag — the §10.0 index says where it is; each §10.x row has the location (`L:` checked by Grep), the name and what it does/validates. Sync: `AGENTS.md` `[R-SYNC]`.

### 10.0 Index `[HOT]`
| File · group | Identifiers | Qty | Area | Routes · PR |
|---|---|---|---|---|
| `tests/test_junit.py` | parser | 31 | XML → executions | — |
| `tests/test_cli.py` | command | 21 | printed report, import, exit codes | — |
| `tests/test_store.py` | database | 21 | import, identity, foreign files | — |
| `tests/test_formats.py` | samples | 9 | 8 test tools | — |
| `tests/test_analyzer.py` | summary | 5 | totals, ranking, order | — |
| `tests/test_loader.py` | folder | 5 | subfolders, skipped files and folders | — |

### 10.1 What each file validates
| # | Location | Name | What it does/validates |
|---|---|---|---|
| 1 | `tests/test_junit.py` | 13 functions, 31 cases | statuses, unusable times (9), error of a whole suite, namespace, message limit, nested suites, invalid files (4), 2 real excerpts, Playwright project and occurrence, time of the report (8), hash |
| 2 | `tests/test_cli.py` | 21 functions | import (9), project in the title, full text, `--slowest`, exit codes 0, 1 and 2, legacy console in a real process |
| 3 | `tests/test_analyzer.py` | 5 functions | ranking without skipped or untimed tests; order property (Hypothesis) |
| 4 | `tests/test_loader.py` | 5 functions | Windows junctions, relative names, any case of `.xml`, unreadable file and folder |
| 5 | `tests/test_store.py` | 19 functions, 21 cases | killed import (real process), locked file, migrations (2), import twice, two runs, other source (3), interrupted import, not a database, newer version, order and repetition (Hypothesis) |
| 6 | `tests/test_formats.py` | 2 functions, 9 cases | first identity of each tool; no data of the machine in the excerpts |
