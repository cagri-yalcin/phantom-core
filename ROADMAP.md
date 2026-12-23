# ROADMAP: Phantom Core

**Calendar:** 21 December 2026, 00:00 → 4 January 2027, 00:00 (Turkish time, UTC+3)
**Last day of development:** 3 January 2027
**Key:** ⬜ not started · 🟦 in progress · ✅ done · ⚠️ incomplete / known problem

**What really happened when.** The days in the headings of the phases are the **plan**. Phases 01-05 and everything up to v0.7.0
were done on 21 December; the real dates are in the commit history. The remaining time went to things that had not been measured
(see the note on the calendar).

---

## Phase 01: requirements and plan (days 1-2 · 21-22 December)

| Output | State |
|---|---|
| REQUIREMENTS.md: user scenarios, FR/NFR, acceptance criteria, out of scope | ✅ |
| ROADMAP.md: phases, goals, state | ✅ |
| AI_GUIDELINES.md: rules for the AI, project context, constraints | ✅ |
| Repository skeleton, licence, .gitignore, package configuration | ✅ |
| Example files for the data contract (CSV + JSON) | ✅ |
| Open questions on record (Q-1 … Q-5) | ✅ |

**Exit criterion:** every functional requirement has an acceptance criterion, and what is out of scope is written down. → **Met.**

---

## Phase 02: architecture and data model (days 3-4 · 23-24 December)

| Output | State |
|---|---|
| ARCHITECTURE.md: component diagram, data flow | ✅ |
| Database schema (events, findings, incidents, runs, contributions, baselines) | ✅ |
| Ports and interfaces (domain types, protocols) | ✅ |
| Draft of the API (paths, request and response schemas, error codes) | ✅ |
| **Two alternatives for the architecture** and a reasoned decision (ADR-1) | ✅ |
| Contract of the plugin interface | ✅ |
| Default configuration (`config/default.yaml`) | ✅ |
| Script that checks the risk scale (`scripts/risk_scale_check.py`) | ✅ |

**Exit criterion:** the responsibility of a module can be found in the same place in the diagram and in the code; every architecture
decision has a written reason. → **Met.**

**Note:** a claim in the documents was run in this phase, turned out to be false and was corrected (AIL-005 in AI_USAGE_LOG).

---

## Phase 03: core and modules (days 5-8 · 25-28 December)

| Output | State |
|---|---|
| Domain types (Event, Finding, Incident, RiskScore, Run, Contribution) | ✅ |
| Ingest: CSV/JSON reader, schema validation, normalisation, removing duplicates | ✅ |
| Plugin Manager + common interface | ✅ |
| Plugin 1 `failed_login_threshold` (P-1, minimum rule of the contract) | ✅ |
| Plugin 2 `post_access_activity` (P-5, activity after access) | ✅ |
| Plugin 3 `sustained_pressure` (P-6, persistence over a long window) | ✅ |
| Correlation Engine: event graph, connected components, chain patterns (P-2, P-3, P-4, P-7) | ✅ |
| Risk Engine: scoring by contribution, saturation, reasons | ✅ |
| Persist: SQLite repository, schema, idempotent writes, Welford baseline | ✅ |
| Central structured logging | ✅ |
| CLI (`analyze`, `runs`, `diff`, `plugins`, `serve`) | ✅ |
| Unit tests | ✅ 113 tests |

**Exit criterion:** the 7-row example is processed end to end with the CLI; AC-1 … AC-4 pass. → **Met.**

---

## Phase 04: integration (days 9-10 · 29-30 December)

| Output | State |
|---|---|
| REST API paths (start, state, findings, incident, report, runs, diff, plugins, health) | ✅ |
| Asynchronous job queue; state kept in the database; orphan recovery | ✅ |
| Reporting Engine: JSON + CSV | ✅ |
| Fingerprint of a run (5 parts) and `runs diff` | ✅ |
| Dockerfile (multi-stage, user that is not root) + docker-compose | ✅ |
| Integration tests (API + database + CLI) | ✅ 44 tests |

**Exit criterion:** a first version that works end to end; AC-5 and AC-6 pass. → **Met.**

---

## Phase 05: quality and security (days 11-12 · 31 December - 1 January)

| Output | State |
|---|---|
| End-to-end acceptance tests (AC-1 … AC-6) | ✅ 7 tests |
| Tests for edge cases (13 scenarios, TEST_REPORT section 6) | ✅ |
| Measurement of detection quality (precision / recall / F1) | ✅ 11 scenarios (18 since v0.14.0) |
| GitHub Actions CI: Ubuntu + Windows, Python 3.10 and 3.13 | ✅ |
| Coverage threshold (85%) and F1 threshold (0.85) enforced in CI | ✅ |
| SECURITY.md: scope, data policy, input safety, limitations | ✅ |
| Conformance suite for plugins (EK-5) | ✅ 20 tests |
| `mypy --strict` and `ruff` clean | ✅ |
| TEST_REPORT.md: real output and what is not met | ✅ |

**Exit criterion:** 168 tests pass, coverage 90%, detection F1 1.000, real test output in TEST_REPORT.md, known gaps written down. →
**Met.**

---

## Phase 06: delivery (days 13-14 · 2-3 January)

| Output | State |
|---|---|
| README.md: installation, running, API, examples | 🟦 current with every version, last reading on delivery |
| TEST_REPORT.md: commands, environment, real results, exceptions | 🟦 |
| AI_USAGE_LOG.md: prompts, decisions, rejected suggestions, verification | 🟦 |
| CHANGELOG.md current | 🟦 |
| Technical PDF report of 2-3 pages | 🟦 `docs/TECHNICAL_REPORT.pdf` exists; written again for v1.0.0 |
| Demo recording of 3-5 minutes | 🟦 `docs/DEMO.mp4`, 4 min 53 s, v0.18.0; renewed for v1.0.0 |
| Version tag `v1.0.0` | ⬜ |
| Installation from nothing (clean environment) | 🟦 with v0.15.0: new clone from GitHub + new venv, 516 tests passed; repeated for v1.0.0 |

**Exit criterion:** repository link, version tag, PDF and demo are ready; the installation commands work on a clean machine.

---

## Our own additions (beyond the minimum of the guide)

The guide does not ask for these. They were added for the parts of the score table on **algorithm development (20)**, **originality
(10)**, **technical depth (10)**, **productisation (10)** and **openness to extension (10)**.

| # | Addition | Why | Phase |
|---|---|---|---|
| EK-1 | Correlation in several stages on an event graph | Grouping by one field cannot see lateral movement and spraying | 03 ✅ |
| EK-2 | Explainable risk from contributions + bounding by saturation | Clipping destroys the order; a score without a reason is not decision support | 03 ✅ |
| EK-3 | Fingerprint of a run and `runs diff` | Turns "repeatable" into evidence and names the cause of a difference | 04 ✅ |
| EK-4 | Measurement of detection quality (F1 threshold in CI) | A passing test is not enough; how well it detects has to be measured | 05 ✅ |
| EK-5 | Plugin SDK + conformance suite | Shows by test that a plugin is added without changing the core | 05 ✅ |
| EK-6 | Raw log adapter (AIT format) | Turns a source outside the contract into the contract without changing the core | 06 ✅ (sshd/sudo, ADR-12) |
| EK-7 | P-6, P-7 and a suppression that close the gaps the measurement found | F1 0.824 → 1.000; an improvement with evidence | 05 ✅ |
| EK-8 | Web panel: the reasons for a score as a picture, comparing runs, allow-list for sources | Makes explainability visible; the panel widens the reading surface, so it came with ADR-8 | 06 ✅ |
| EK-9 | Benchmark at scale (100k events, true and false alarms) and fixes for the three design mistakes it found | Measures NFR-3; finds mistakes small scenarios cannot show | 06 ✅ |
| EK-10 | Testing the tests: Hypothesis properties, documents compared with behaviour, breaking things on purpose | Evidence that "the tests catch the mistake", not only that "the tests pass" | 06 ✅ |
| EK-11 | A benchmark generator to share (one file, stdlib only, labelled) | Other participants can measure themselves with the same yardstick | 06 ✅ |
| EK-12 | Hardening: Host allow-list against DNS rebinding, CSV formula injection, compose port on loopback, allow-list for settings in the API | The realistic attack surface of a local API without authentication | 06 ✅ |
| EK-13 | MITRE ATT&CK labels on findings (report, API, panel) and export as an ATT&CK Navigator layer | Findings can be searched and filed in the common language of a SOC | 06 ✅ |
| EK-14 | API keys and roles (viewer / analyst / admin), CLI for keys, key field in the panel, a `serve` that refuses to open to a network without keys (ADR-13) | The "RBAC" the guide suggests; a precondition for an API that can be opened to a network | 06 ✅ |
| EK-15 | PDF report per run: summary, ranked findings, contribution bars, fingerprint; deterministic bytes; markup from the input has no effect | The "PDF reporting" the guide suggests; a document for someone who will not open the panel | 06 ✅ |
| EK-16 | AI-assisted explanation: local model (loopback only, no redirects), every number and id compared with the finding, the score claim must match; rule-based text without a model (ADR-14) | The "AI-assisted explanation" the guide suggests; readable without changing the score or letting data out | 06 ✅ |
| EK-17 | Analyst decisions: real threat / false alarm + reason, a history that only grows, hit rate per rule; API, CLI and panel (ADR-15) | Makes the false alarms that remain at scale manageable; not in the guide | 06 ✅ |
| EK-18 | Evidence timeline: the events behind a finding, one lane per asset; API, CLI, panel | The evidence should be as visible as the reason; the shape shows the pattern | 06 ✅ |
| EK-19 | Threshold sensitivity: how findings change at values near every threshold; CLI, a generated document of reasons, a check in CI (ADR-16) | Answers "why this threshold?" with a measurement; found two settings that were not measured | 06 ✅ |
| EK-20 | P-8 and P-9: failed logins spread over many machines or over hours; two plugins without a change in the core | The earlier rules counted per account and asset, within minutes | 06 ✅ |
| EK-21 | "Possibly a typing mistake" on P-1 findings and a measurement of how much the benchmark depends on its assumption (ADR-17) | Most false alarms are P-1; less work for the analyst without breaking the mandatory rule | 06 ✅ |
| EK-22 | PostgreSQL: one repository, two databases; the same tests on both in CI (ADR-18) | Turns "the adapter changes, the core does not" into evidence; the race it found was in SQLite too | 06 ✅ |
| EK-23 | Tools for plugin developers: `plugins new` (installable package), `plugins check` (contract), names of built-in rules are protected | The "plugin interface for developers" the guide suggests; CI installs a separate package every time | 06 ✅ |
| EK-24 | The AI explanation tried with three real models on GitHub's machine; the answers became test data | A scripted server only tests what we imagined; real models found three mistakes | 06 ✅ |
| EK-25 | Metrics for Prometheus, six tested alerts, a Grafana dashboard; no event data in labels (ADR-19) | A queue that stops or a source that changes its format is silent; now somebody is told | 06 ✅ |
| EK-26 | Audit log as a chain of digests: who did what, and a check that names the first entry that was changed (ADR-20) | Roles said who may do something, nothing said who did; a log that can be edited unnoticed proves little | 06 ✅ |
| EK-27 | Rules without Python: a small vocabulary in the configuration, `rules check` tries them on data (ADR-21) | The person who knows what is unusual does not always program | 06 ✅ |
| EK-28 | Hostile input on purpose: 7,000 requests to the API and thousands of damaged files, on both databases, in CI | It found that one character in a user name could stop or forge an analysis | 06 ✅ |
| EK-29 | The audit log and the rules in the panel; the panel is used by a script in a real browser on every push | A feature that only the command line shows is not seen; until now no test had clicked a button of the panel | 06 ✅ |
| EK-30 | Keeping the data: killed before every SQL statement, databases of all 19 earlier versions opened, `db check`, `db backup`, `runs prune` (ADR-22) | None of it had been measured; a finished result could turn into a failed one | 06 ✅ |
| EK-31 | Every command of the README typed in a fresh clone, and the installed package used from an empty folder, on every push | The first five minutes of a reader had never been tested: 6 commands failed, and an installed package did not start at all | 06 ✅ |
| EK-32 | The panel without a mouse, on a phone, at 400 % and for a screen reader; checked with axe-core and with the keys on every push (ADR-23) | Never tried before: 43 problems, 38 presses of Tab from a finding to its reasons | 06 ✅ |

---

## Known gaps and risks

| Risk | Effect | What was done about it |
|---|---|---|
| The common evaluation package has not arrived | The acceptance tests are not final | Written from the contract; fixed to the package when it arrives |
| The AIT data set has 3.4 GB and is CC BY-NC-SA | Cannot enter the repository or be downloaded in CI | The data stays outside; `scripts/fetch_ait.py` downloads it, checks the MD5 published by Zenodo and extracts only the `auth.log` files with their labels to `data/external/ait/`; the attribution is in the script. CI uses small synthetic samples |
| 4 of the 14 days fall on New Year | Phase 05 could get tight | Part of phase 05 was done in phases 03-04 |
| Growing scope (extras) | Required functions could stay weak | Extras only after the exit criterion of their phase was met |

---

## Versions

| Version | Content | Date |
|---|---|---|
| v0.1.0 | Phases 01-02: documents, skeleton, schema | 21 December ✅ |
| v0.2.0 | Phase 03: core, plugins, correlation, risk, database | 21 December ✅ |
| v0.3.0 | Phase 04: API, asynchronous work, reports, Docker, fingerprint | 21 December ✅ |
| v0.4.0 | Phase 05: tests, CI, measurement, security | 21 December ✅ |
| v0.5.0 – v0.10.0 | Panel, scale test, `auth.log`, keys and roles, PDF, AI explanation | 21 December ✅ |
| v0.11.0 – v0.17.0 | Decisions, timeline, sensitivity, P-8 and P-9, triage hint, PostgreSQL, real models | 22 December ✅ |
| v0.18.0 | Metrics and alerts; everything in English | 23 December ✅ |
| v0.19.0 | Audit log | 23 December ✅ |
| v0.20.0 | Rules without Python | 23 December ✅ |
| v0.21.0 | Hostile input: three ways to stop or forge an analysis closed | 23 December ✅ |
| v0.22.0 | Audit log and rules in the panel | 23 December ✅ |
| v0.23.0 | Keeping the data: power cuts, updates, backups, deletion | 23 December ✅ |
| v0.24.0 | The first five minutes: README and installation, typed literally | 23 December ✅ |
| v0.25.0 | The panel for everybody: keys, phone, zoom, screen reader | 23 December ✅ |
| v1.0.0 | Delivery: documents, PDF report, demo | 3 January ⬜ |

**Note on the calendar.** Phases 01-05 were done earlier than planned. The goal is not to finish early; it is to **spend the remaining
time on what has not been measured**. The content of every version is in [CHANGELOG.md](CHANGELOG.md).
