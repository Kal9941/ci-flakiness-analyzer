# LOGS.md — Validation and Delivery Changelog · ci-flakiness-analyzer

> **Write-only:** never read at session start; look up by `Grep` of issue, PR, identifier (test name) or date. Writing rules in `AGENTS.md` §0.1 `[R-DOC]` and §6.2.
> **Read triggers (`AGENTS.md` Map):** (1) operator cited an issue/PR → `Grep` the number before acting: already validated? partially covered? (2) `[F-CREATE]` step 1 → something removed/discarded on purpose is not recreated; (3) an item documented as validated is breaking → on what date and how it was validated, with what caveat; (4) question about what was done in an issue/session; (5) `update-context` before writing → complete the existing entry, do not duplicate it.

> **What goes where:** §1 = one line per event (validation, sign-off, revalidation, closed request `[R-QUEUE]`, fix or rule change outside the backlog) · §2 = only delivered **backlog items** (≤ 3 lines; detail stays in the PR/commit) · §3 = undated or pre-ACF history. Every §1/§2 entry starts with `- YYYY-MM-DD`, newest first; lines ≤ 600 characters (the lint checks all of it).

## 1. Validations and increments
> One line per event, most recent first: `- <YYYY-MM-DD> (<session>) · <file/identifiers> · Issue/PR · result`. Closed request: `- <YYYY-MM-DD> (<session>) · <ID> (<origin>) · — · <done/refused/passed…>: <result in one sentence>`.

## 2. Executive Delivery Log (most recent first)
> A delivered backlog item becomes ≤ 3 lines here: `- <YYYY-MM-DD> · <ID> <title> · PR/commit · result`, plus at most 2 indented lines of coverage — `AGENTS.md` `[R-SYNC]`. The lint fails while the ID is still in the `ROADMAP.md` backlog table.

- 2026-12-29 · P1-05 v0.6 QA dashboard · PR #7, tag `v0.6.0` · `flakiness dashboard`: one offline page with home, test or job, run and patterns; 523 tests, 96 of them in a browser.
  Real history: 7 flaky, 2 maybe and 17 failed only jobs, 1 flaky and 3 failed only tests, 21 maps, all equal to a separate script; 3.4 MB, 3.9 s to write, 0.3 s to open. The first look was refused by the operator; the second, friendlier, was approved before any code.
- 2026-12-29 · P1-04 v0.5 Report · PR #6, tag `v0.5.0` · `flakiness report --format terminal|md|html --out`: slow and slower tests, failure rate by week, page with no network; 348 tests.
  Real history: 59 slow and 1 slower test, jobs per week equal to a separate script; page of 40 KB, light, dark and 360 px; Markdown rendered by GitHub.
- 2026-12-28 · P1-03 v0.4 Detection · PR #5, tag `v0.4.0` · `flakiness report`: confirmed and probable flaky tests and jobs, with evidence and rates; 253 tests.
  628 real runs: 1 flaky test (Cypress run 50938632972), 7 confirmed and 2 probable jobs, equal to a separate SQL query; 2.6 s.
- 2026-12-28 · P1-02 v0.3 Collector · PR #4, tag `v0.3.0` · `flakiness collect`: runs, attempts, jobs and reports of GitHub Actions; 194 tests.
  10 real repositories: 625 runs, 541 artifacts, 69,022 results; the second collection downloaded nothing.
- 2026-12-28 · P1-01 v0.2 Memory · PR #2, tag `v0.2.0` · `flakiness import`: SQLite, test identity, samples of 8 tools; 92 tests.
  Two consecutive real runs of 3 repositories: 509 tests, 1,018 executions; the second import added nothing.
- 2026-12-28 · P0-01 v0.1 Minimum · PR #1, tag `v0.1.0` · `flakiness analyze`: 41 tests; 10 real reports of 8 repositories read with the same totals as the files (2,924 results).

## 3. Historical notes
> Free form: project creation, migrations, history from before this log (no date required).
- Project created with ACF v2.12.0, DEV profile, before any code.
