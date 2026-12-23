# REQUIREMENTS: Phantom Core

**Project:** Phantom Core, a modular platform for analysing security events
**Challenge:** Operation Phantom / Challenge 002
**Owner:** İbrahim Çağrı Yalçın
**Written:** 2026-12-21 (phase 01); later additions are marked with their version

---

## 1. Purpose and problem

A fictional security team wants to collect events from different sources (`auth`, `app`, `file`) in one
platform, relate them to each other and put them in order of priority. The problem today is not that
events **cannot be collected**. It is that they **cannot be ranked**: an analyst does not know which of
thousands of events to look at first.

Phantom Core solves this: it turns a raw stream of events into a list of findings whose scores **can be
explained** and which **come out the same for the same input**.

### 1.1 The idea

> A risk score whose reason cannot be read, or that cannot be produced again, is not decision support.
> It is noise.

Three design decisions follow from it:

1. Every score comes with a **list of signed contributions** (one number is not enough).
2. Scoring is **independent of the clock**: the reference time is derived from the data or given from
   outside. The wall clock never enters a score.
3. Every run is stored with a **fingerprint**; two runs can be compared and the cause of a difference
   (data / configuration / rule set / code) can be named.

---

## 2. Stakeholders and user scenarios

| Role | Need |
|---|---|
| Security analyst | See which finding to look at first, and why it has its score |
| Detection engineer | Add a rule or plugin without changing the core |
| Team lead | See where the difference between two analyses comes from |
| Auditor | Confirm that a result can be produced again from the same input |

### US-01: start an analysis from a file
**As an analyst** I want to load my JSON/CSV event file and start an analysis, **so that** I can see what
happened on which asset.
*Accepted when:* `POST /api/v1/analyses` returns `202` and a `run_id` in under 10 seconds and the analysis
goes on in the background.

### US-02: a result in spite of broken data
**As an analyst** I want the analysis to complete even if the file has broken rows, **so that** one bad
record does not stop the work.
*Accepted when:* invalid records are rejected and reported with the reason, and valid ones are processed.

### US-03: see the reason for a score
**As an analyst** I want to see which parts make up the 0-100 score of a finding, **so that** I can decide
whether to trust it.
*Accepted when:* every finding carries a list of contribution name, value and readable reason, and the sum
of the contributions is consistent with the final score.

### US-04: go back to the evidence
**As an analyst** I want to see which events produced a finding, **so that** I can go down to the raw
record.
*Accepted when:* every finding keeps its list of source `event_id`s, and those ids match events in the
database.

### US-05: see an attack in several steps as one incident
**As an analyst** I want to see "failed logins → successful login → file change" as one chain and not as
three findings, **so that** I do not examine a real incident in pieces.
*Accepted when:* findings linked through the same actor or asset within the time window are collected under
one `incident`, and the depth of the chain shows in the risk score.

### US-06: add a rule
**As a detection engineer** I want to add an analysis plugin without changing core code, **so that** I do
not have to fork the platform.
*Accepted when:* a new plugin works after adding a file under `plugins/` and one line of configuration; no
file changes under `src/phantom_core/domain`, `core` or `api`. Shown by git diff.

### US-07: run again
**As an auditor** I want a second run with the same data and settings to give the same result, **so that**
I can trust the report.
*Accepted when:* both runs have the same fingerprint, finding ids and scores are the same, and the number of
records in the database does not grow.

### US-08: compare two runs
**As a team lead** I want to compare last week's analysis with today's, **so that** I know whether a change
came from the data or from a setting.
*Accepted when:* `runs diff A B` reports findings that were added, removed or changed their score, and the
cause of the difference (data hash, configuration hash, rule set version).

---

## 3. Functional requirements

### FR-1: import
- FR-1.1 Import from CSV and JSON (the same data contract).
- FR-1.2 Schema validation: required fields, types, `severity` in 0-4, `timestamp` in ISO 8601 UTC.
- FR-1.3 Repeated `event_id`s are detected and removed; their number is reported.
- FR-1.4 An invalid record is rejected and reported with **line number and reason**.
- FR-1.5 Normalisation: time stamps to UTC, text fields to a canonical form.
- FR-1.6 Raw log adapter (extension): an adapter interface that turns a source outside the contract into
  the 7 fields. The core does not know that source.
- FR-1.7 (v0.21.0) No content of a record can stop the analysis of the others or add a record that was not there.

### FR-2: analysis and plugins
- FR-2.1 A common `AnalysisPlugin` interface; plugins are chosen through the configuration.
- FR-2.2 At least two working plugins.
- FR-2.3 A plugin error does not stop the analysis; that plugin is marked `failed`, the others go on, and it
  is visible in the report.
- FR-2.4 Every finding carries its list of source `event_id`s.
- FR-2.5 Conformance suite: every plugin must pass tests for determinism, not changing the core, keeping
  evidence ids, and empty input.
- FR-2.6 (v0.20.0) A simple rule can be written in the configuration without Python; a mistake in it is an error.

### FR-3: correlation
- FR-3.1 **Minimum rule (contract):** ≥3 `login_failed` within 5 minutes for the same `actor` + `asset_id`
  → a related finding.
- FR-3.2 **Extension:** correlation on an event graph. A node is an event, an edge is a shared `actor` or
  `asset_id` within the time window.
- FR-3.3 Connected components of the graph are grouped as an `incident`.
- FR-3.4 Chain patterns: lateral movement (one actor, several assets), password spraying (one asset, several
  actors), activity after access (`file_changed` / `error` after a successful login).
- FR-3.5 The correlation window and all thresholds are read from the configuration; they are not constants in
  code.

### FR-4: risk scoring
- FR-4.1 A score between 0 and 100 for every finding.
- FR-4.2 The score combines named contributions; each one carries a value and a reason.
- FR-4.3 Contributions: base severity, volume (logarithmic), velocity, asset criticality, chain depth,
  deviation from the baseline, age of the evidence. *Added in v0.6.0:* the pattern prior (`rule_prior`). The
  benchmark showed that a model blind to the rule put the real attacker last; see ADR-11 in ARCHITECTURE.
- FR-4.4 The score is bounded by **saturation**, not by clipping; the order is kept.
- FR-4.5 Scoring is a pure function: the same (events, configuration, reference time) gives the same output.
  The wall clock, randomness and dictionary order cannot enter a score.
- FR-4.6 The thresholds of the risk levels (`info`/`low`/`medium`/`high`/`critical`) are read from the
  configuration.

### FR-5: persistence
- FR-5.1 SQLite (and PostgreSQL as an option since v0.16.0); tables `events`, `findings`, `incidents`, `runs`,
  `contributions`.
- FR-5.2 A repository interface; changing the database does not affect the core.
- FR-5.3 Repeat check: a run with the same fingerprint adds no rows (idempotent).
- FR-5.4 The history of analyses is permanent and can be queried.
- FR-5.5 A database error gives a controlled result; the process does not crash.
- FR-5.6 *(v0.23.0)* An interruption at any moment leaves a stored result complete or marked as unfinished.
- FR-5.7 *(v0.23.0)* A database of any earlier version can be used without a step by hand; one of a newer version is
  refused and left unchanged.
- FR-5.8 *(v0.23.0)* Runs can be deleted by id, age or number; the deletion is recorded.

### FR-6: fingerprint of a run (extension)
- FR-6.1 A fingerprint for every run = hash(content of the data + rule set version + configuration + code
  version).
- FR-6.2 The parts of the fingerprint are stored separately.
- FR-6.3 Two runs can be compared, and the part that differs is reported.

### FR-7: REST API
- FR-7.1 `POST /api/v1/analyses` starts an analysis and returns `202` + `run_id`.
- FR-7.2 `GET /api/v1/analyses/{run_id}` gives the state: `queued`/`running`/`completed`/`failed`.
- FR-7.3 `GET /api/v1/analyses/{run_id}/findings` gives findings and the reasons for their risk.
- FR-7.4 `GET /api/v1/analyses/{run_id}/report?format=json|csv` gives the report.
- FR-7.5 `GET /api/v1/health` is the health check.
- FR-7.6 Error answers are clear and consistent: HTTP code + a machine-readable `error_code` + a readable
  message.

### FR-8: asynchronous work
- FR-8.1 An analysis does not block the API request.
- FR-8.2 The state of a job is permanent; it survives a restart of the process.
- FR-8.3 A failed job has the state `failed` and the reason for the error.

### FR-9: reporting
- FR-9.1 JSON and CSV output.
- FR-9.2 The report holds the numbers of valid, duplicate and invalid records.
- FR-9.3 The report holds findings, evidence ids and the reasons for the risk.

### FR-10: logging and error handling
- FR-10.1 Central, structured (JSON) logging; every record carries the `run_id`.
- FR-10.2 Three classes of error are handled separately: invalid data, plugin error, database error.
- FR-10.3 No error is swallowed silently; each one is logged and shows in the result.
- FR-10.4 (v0.18.0) The state of the service can be measured from outside: `/metrics` for Prometheus. No value
  from an event file becomes a label.
- FR-10.5 (v0.19.0) Who started an analysis, decided on a finding or created or revoked a key, and which requests
  were refused, is recorded in a log that shows when an entry was changed, removed or inserted.

---

## 4. Acceptance criteria (common minimum checks)

The 7-row example of the guide is a mandatory acceptance test in `tests/e2e`.

| # | Scenario | Expected | Test |
|---|---|---|---|
| AC-1 | Import | 5 valid unique events, 1 duplicate and 1 invalid from 7 rows | `test_acceptance_ingest` |
| AC-2 | Correlation | A related finding for E01-E03 | `test_acceptance_correlation` |
| AC-3 | Risk | The finding gets a score of 0-100 with reasons, repeatable | `test_acceptance_risk` |
| AC-4 | Evidence | The finding keeps the ids E01, E02, E03 | `test_acceptance_evidence` |
| AC-5 | Reporting | The report shows 5 valid / 1 duplicate / 1 invalid | `test_acceptance_report` |
| AC-6 | Run again | The second run gives the same result and records do not multiply | `test_acceptance_rerun_idempotent` |

**Why E06 is invalid:** two separate violations. `timestamp` is not ISO 8601 (`invalid`) and `severity` is out
of range (`7` > 4). The report lists both reasons.

---

## 5. Non-functional requirements

| Code | Requirement | Measure |
|---|---|---|
| NFR-1 | Repeatability | Same input + same configuration → the same report, byte for byte |
| NFR-2 | Determinism | No wall clock, randomness or dictionary order in scoring |
| NFR-3 | Speed | 100,000 events in under 60 seconds on one machine |
| NFR-4 | Installation | Works from nothing with 3 commands |
| NFR-5 | Types | Full type signatures under `src/`; `mypy --strict` clean |
| NFR-6 | Test coverage | Line coverage ≥ 85%, enforced in CI |
| NFR-7 | Detection quality | F1 ≥ 0.85 on labelled scenarios, enforced in CI |
| NFR-8 | Portability | CI green on Linux and Windows, Python 3.10-3.13 |
| NFR-9 | Dependencies | Core analysis/correlation/risk logic uses only the standard library |

---

## 6. Out of scope

Left out on purpose, and stated as such in the delivery:

- Scanning real targets, trying passwords, automating attacks, live exploitation.
- Processing or uploading real event records, personal data or secrets.
- Distributed operation, a queue over several nodes, horizontal scaling.
- User accounts, passwords and single sign-on. *Note (v0.8.0):* API keys and three roles were added later as the
  extra the guide suggests (ADR-13); what stays out of scope is account management.
- Real-time (streaming) intake; the platform works in batches.
- Detection by machine learning. The baseline is statistical and can be explained; no black-box model is used.
- Production deployment, high availability. *Note (v0.23.0):* a checked copy of the SQLite database was added
  (ADR-22); a schedule for it and its storage elsewhere stay out of scope.

---

## 7. Assumptions and open questions

| # | Subject | Assumption | State |
|---|---|---|---|
| Q-1 | Common evaluation package | The contract of the 7-row example in the guide is taken as binding; the acceptance tests will be fixed to the package when it arrives | Open |
| Q-2 | External data set | AIT Log Data Set v1.1 is raw log outside the contract. An adapter turns it into the contract; the data **does not enter** the repository (CC BY-NC-SA) | Decided |
| Q-3 | Vocabulary of `event_type` | The three types in the example are not binding; an unknown type is not rejected, it is processed as `unknown` and reported | Decided |
| Q-4 | Asset criticality | Not in the data contract; read from the configuration, with a neutral value for an asset that is not listed | Decided |
| Q-5 | Reference time | Time of the latest event in the data; can be replaced with `--now` | Decided |

---

## 8. How requirements are verified

Every requirement is matched with at least one automatic test. The table is in `TEST_REPORT.md` and is published
together with the CI output. A requirement without a test does not count as done.
