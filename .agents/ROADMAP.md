# ROADMAP.md — Status, Prioritized Backlog and Coordination · ci-flakiness-analyzer

> **Updated:** 2026-12-28 · **How to read:** hot up to `<!-- end-hot -->` — §1 numbers, §2 backlog table (title + 1 line), §3 pointer, §4 multi-session. Cold: §5 body of each item (open with `Grep "#### P1-01"`). Validation and delivery history: `LOGS.md`.

## 1. Status
- **92 tests** — (count per file/group, numbers only; same source as `PROJECT_CONTEXT.md` §1) <!-- R-COUNT -->
- **Resume here:** v0.2.0 released (2026-12-28); next is P1-02 (v0.3): write its plan from design §8 and the notes of §5. Best before 2027-03-21, when the first JUnit reports expire.
- Active exceptions (disabled, pending validation, intentionally red): none.

---

## 2. Active Prioritized Backlog
> One row per item: priority in the ID (`P0` infra/stability · `P1` pending rule/feature · `P2` continuous improvement), title, 1-line summary and where the body lives (§5, cold). A delivered item leaves this table and becomes ≤ 3 lines in `LOGS.md` §2. Never write investigation notes in this table — they go in §5.

| ID | Item | Summary | Detail |
|---|---|---|---|
| P1-02 | v0.3 Collector | runs, attempts, jobs and artifacts from GitHub | §5 |
| P1-03 | v0.4 Detection | confirmed and probable flaky, tests and jobs | §5 |
| P1-04 | v0.5 Report | Markdown and HTML with weekly trend | §5 |
| P1-05 | v0.6 QA dashboard | filters, grid, test and run pages, heatmap | §5 |
| P1-06 | v0.7 Always on | daily run, history kept, GitHub Pages | §5 |
| P2-01 | v0.8 Confidence | intervals, insufficient data, quarantine suggestion | §5 |
| P2-02 | v1.0 Proof | simulator, precision and recall, real results | §5 |
| P2-04 | Findings of the v0.1 review | small robustness and CI items | §5 |
| P2-03 | v1.1 In the PR | reusable Action that comments on known flaky tests | §5 |

---

## 3. Delivery Log
> Lives in `LOGS.md` §2 (write-only; look up by Grep of issue/PR). New delivery: ≤ 3 lines there, never here.

---

## 4. Uncommitted Changes per Session (multi-session coordination, `AGENTS.md` `[R-MULTI]`)
> When a file is done in the turn, register it here (BEFORE releasing the lock, if the project uses locks — `AGENTS.md` `[R-SKILL]`). Before preparing a commit, read this table and the active locks, if any. Delete a row in the same commit that carries its files; the docs lint fails on a row with nothing left to commit (`[R-FRESH]`).

| Session | When (ISO) | Files | Summary |
|---|---|---|---|
| | | | |

---

<!-- end-hot -->

## 5. Backlog Item Details (cold — full body of each ID in table §2)
> Open with `Grep "#### <ID>"`. When updating an item: the body changes here; the §2 table row only if the title/summary changes.

### 🔴 P0 — Infrastructure and stability

### 🟡 P1 — Pending rules and features
#### P1-02 v0.3 Collector
- Scope and "done when": design §8.
- The key of a report must include run and attempt, not only the content: a pgTAP report has no time and is the same file at every clean run (review of v0.2).
- Several files of one artifact and attempt are one set, not several runs. Take the repository name as the API writes it.
- The oldest JUnit artifacts expire on 2027-03-21 (`pytest-wallet-api-suite`) and 2027-03-24 (the other 7 repositories); job results do not depend on them.
- The database changes by a new migration: the `UNIQUE` of `reports` has to be rebuilt (`AGENTS.md` §3.7, SQLite).
- Check first whether the default token of one repository can download artifacts of another public one (design §11).
#### P1-03 v0.4 Detection
- Scope and "done when": design §8.
- An occurrence above 1 is weaker evidence: the number shifts when repeated tests are reordered or filtered.
#### P1-04 v0.5 Report
- Scope and "done when": design §8.
#### P1-05 v0.6 QA dashboard
- Scope and "done when": design §8.
#### P1-06 v0.7 Always on
- Scope and "done when": design §8.

### 🟢 P2 — Continuous improvements
#### P2-01 v0.8 Confidence
- Scope and "done when": design §8.
#### P2-02 v1.0 Proof
- Scope and "done when": design §8.
#### P2-03 v1.1 In the PR
- Scope and "done when": design §8.
#### P2-04 Findings of the v0.1 review
- Names and messages: escape control characters and line breaks before printing (a name can imitate a section of the report).
- A failure with only `type` shows no reason: fall back to `type`.
- 3,000 nested suites end in a `RecursionError` traceback: report the file as invalid.
- A report with no test, next to a good one, is counted as read with no note.
- CI: newer major versions of the actions (Node 20 is deprecated); `uv sync --locked` instead of `--frozen`.
- `time="-0"` is printed as `-0.00s`.
