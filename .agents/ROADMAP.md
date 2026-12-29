# ROADMAP.md — Status, Prioritized Backlog and Coordination · ci-flakiness-analyzer

> **Updated:** 2026-12-28 · **How to read:** hot up to `<!-- end-hot -->` — §1 numbers, §2 backlog table (title + 1 line), §3 pointer, §4 multi-session. Cold: §5 body of each item (open with `Grep "#### P1-01"`). Validation and delivery history: `LOGS.md`.

## 1. Status
- **253 tests**, all unit <!-- R-COUNT -->
- **Resume here:** v0.4.0 released (2026-12-28); next is P1-04 (v0.5): write its plan from design §8 and the notes of §5.
- Active exceptions (disabled, pending validation, intentionally red): none.

---

## 2. Active Prioritized Backlog
> One row per item: priority in the ID (`P0` infra/stability · `P1` pending rule/feature · `P2` continuous improvement), title, 1-line summary and where the body lives (§5, cold). A delivered item leaves this table and becomes ≤ 3 lines in `LOGS.md` §2. Never write investigation notes in this table — they go in §5.

| ID | Item | Summary | Detail |
|---|---|---|---|
| P1-04 | v0.5 Report | Markdown and HTML with weekly trend | §5 |
| P1-05 | v0.6 QA dashboard | filters, grid, test and run pages, heatmap | §5 |
| P1-06 | v0.7 Always on | daily run, history kept, GitHub Pages | §5 |
| P2-01 | v0.8 Confidence | intervals, insufficient data, quarantine suggestion | §5 |
| P2-02 | v1.0 Proof | simulator, precision and recall, real results | §5 |
| P2-04 | Findings of the reviews | small robustness and CI items | §5 |
| P2-05 | Faster first collection | 28 minutes for 10 repositories, all of it waiting | §5 |
| P2-06 | Failed step of a job | tells the environment from the tests | §5 |
| P2-03 | v1.1 In the PR | reusable Action that comments on known flaky tests | §5 |

---

## 3. Delivery Log
> Lives in `LOGS.md` §2 (write-only; look up by Grep of issue/PR). New delivery: ≤ 3 lines there, never here.

---

## 4. Uncommitted Changes per Session (multi-session coordination, `AGENTS.md` `[R-MULTI]`)
> When a file is done in the turn, register it here (BEFORE releasing the lock, if the project uses locks — `AGENTS.md` `[R-SKILL]`). Before preparing a commit, read this table and the active locks, if any. Delete a row in the same commit that carries its files; the docs lint fails on a row with nothing left to commit (`[R-FRESH]`).

| Session | When (ISO) | Files | Summary |
|---|---|---|---|
| CI Flakiness | 2026-12-28 | `.agents/AGENTS.md`, `.agents/ROADMAP.md` | Two lessons of v0.4 (§1.2.1, §2.3); ready to commit, may go with v0.5. Suggested commit: `docs(agents): record the lessons of v0.4` |

---

<!-- end-hot -->

## 5. Backlog Item Details (cold — full body of each ID in table §2)
> Open with `Grep "#### <ID>"`. When updating an item: the body changes here; the §2 table row only if the title/summary changes.

### 🔴 P0 — Infrastructure and stability

### 🟡 P1 — Pending rules and features
#### P1-04 v0.5 Report
- Scope and "done when": design §8, plus `slow` and `slower` of §5.
- `report` prints text only: add `--format` and `--out`.
- Mocha titles repeat the suite in the class and in the name: shorten them without changing the identity.
#### P1-05 v0.6 QA dashboard
- Scope and "done when": design §8.
#### P1-06 v0.7 Always on
- Scope and "done when": design §8.
- The default token of the workflow is enough for the public repositories (tested in PR #4).
- The first JUnit artifacts expire on 2027-03-21: collect before that, by hand until this release exists. The local database is `flakiness.db`, out of git.

### 🟢 P2 — Continuous improvements
#### P2-01 v0.8 Confidence
- Scope and "done when": design §8.
#### P2-02 v1.0 Proof
- Scope and "done when": design §8.
#### P2-03 v1.1 In the PR
- Scope and "done when": design §8.
#### P2-05 Faster first collection
- Measured on 2026-12-28: 0.9 s per list of jobs and 0.7 s per download, one at a time; 4 at a time gave 0.6 s and 0.3 s. Parsing and database take almost nothing.
- GitHub asks for serial requests, and the next collections take half a minute: only worth it if a full collection has to be repeated.
#### P2-06 Failed step of a job
- 6 of the 11 runs where a job failed and passed stopped in "Warm up the Maven Wrapper" or "Install browsers" (2026-12-28). With the name of the step, the report separates the environment from the tests.
- The answer of the jobs request already has `steps`; what is stored needs a new collection (28 minutes).
#### P2-04 Findings of the reviews
- Failure messages and the file names inside an artifact: escape control characters before printing, as the titles do since v0.4 (`printable`).
- `collect` (review of v0.3): a `GITHUB_TOKEN` that is not ASCII ends in a traceback; two collections at once on one database fail with a `UNIQUE` message; a database error in the middle loses the line of that repository.
- `report` (review of v0.4): warn about an `ignore_jobs` pattern or a repository that matches nothing; mark number 1 of a repeated test name too; print the event of each run in the *probable* evidence; an empty file given as `--db` becomes a database.
- A failure with only `type` shows no reason: fall back to `type`.
- 3,000 nested suites end in a `RecursionError` traceback: report the file as invalid.
- A report with no test, next to a good one, is counted as read with no note.
- CI: newer major versions of the actions (Node 20 is deprecated); `uv sync --locked` instead of `--frozen`.
- `time="-0"` is printed as `-0.00s`.
