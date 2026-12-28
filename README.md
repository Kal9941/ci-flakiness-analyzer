# 🔬 CI Flakiness Analyzer — Finding Unstable Tests in GitHub Actions History

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white)
[![AI Governance](https://img.shields.io/badge/AI%20Governance-ACF-blueviolet?style=for-the-badge)](#-ai-agent-governance-agents)

> A command-line tool that reads the test history of GitHub Actions, stores it in SQLite and shows which tests are flaky, which got slower and how failures evolve, with a visual dashboard for QA.

**Status:** design approved on 2026-12-28, no code yet. What follows is the proposal; each release replaces a part of it with measured results.

---

## ⚡ Executive Summary

A test that fails and then passes with no code change costs time twice: someone investigates it, and later nobody believes a red build. CI already holds the evidence, but spread over runs, attempts and report files that expire.

The design starts from a measurement of 8 of my public repositories (last 100 runs of each, 2026-12-28):

| Measured | Consequence for the tool |
| :--- | :--- |
| 5 groups of runs share a commit, 188 share the same content | squash merges change the commit id, so "same code" is compared by content (git tree) |
| 15 runs were attempted again; in 7 the first attempt failed and the last passed | attempts are the strongest evidence, and it already exists |
| A new attempt also lists the jobs that did not run again | each job is counted once, or a copy becomes a false execution |
| 345 Playwright results have only 138 distinct class and test names | the browser, the project and the report are part of the identity of a test |

What each term will mean:

| Term | Definition |
| :--- | :--- |
| **Confirmed flaky** | failed and passed across attempts of the same run |
| **Probable flaky** | failed and passed on the same content in different runs |
| **Flip rate** | how often the result changes between consecutive executions |
| **Insufficient data** | fewer than 10 executions: the evidence is shown, but no rate |

The tool only **suggests** tests for quarantine. It never changes a test or a CI result.

---

## 🏗️ Architecture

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

## 🤖 AI Agent Governance (`.agents/`)

AI coding agents work on this repository under the [Agents Context Framework](https://github.com/Kal9941/agents-context-framework) (DEV profile, test-first): rules, system facts, backlog and history live in four files, each split into a hot part read at every session start and a cold part opened on demand.

| File | Holds |
| :--- | :--- |
| [`AGENTS.md`](.agents/AGENTS.md) | operating rules with stable anchors (`[R-*]`) |
| [`PROJECT_CONTEXT.md`](.agents/PROJECT_CONTEXT.md) | architecture, configuration and the test inventory |
| [`ROADMAP.md`](.agents/ROADMAP.md) | releases and backlog |
| [`LOGS.md`](.agents/LOGS.md) | what was validated and delivered |

Session skills in `.agents/skills/`: `init-project-context`, `update-context`, `pre-commit`. `node .agents/lint-agents.js` checks the structure.

---

## 🔮 Roadmap

| Level | Release | Theme |
| :--- | :--- | :--- |
| Basic | **v0.1** | Minimum: read a folder of JUnit files, show totals, failures and the slowest tests; CI |
| Basic | **v0.2** | Memory: SQLite, repeated imports with no duplicates, reports of 8 test tools |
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
