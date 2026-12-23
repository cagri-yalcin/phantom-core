# CHANGELOG

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the versions follow
[Semantic Versioning](https://semver.org/).

## [0.25.0] - 2026-12-23

### Fixed
- **The focus was lost** after starting an analysis, choosing a finding and deciding on it; whoever works with the keys
  had to begin at the top of the page every time
- From a finding to its reasons it took one press of Tab per remaining finding (38 in the test). The list is one stop now,
  and the arrow keys move inside it
- Space did not open a run. Rows were clickable table rows; now each holds a real button
- A refused API key was shown only by a red border; it is said in words now
- The severity of an event was shown only by the colour of a dot; the evidence table has a column for it
- On a phone the table of findings and the key form were cut off, and choosing a finding seemed to do nothing, because the
  reasons were out of sight below
- Borders of fields and buttons, and some labels, were too faint
- An error while deciding or explaining appeared in another corner of the page; it stands beside the button now

### Added
- "Skip to the results"; a new view takes the focus to its heading
- `scripts/check_access.py`, in CI (EK-32, ADR-23)

## [0.24.0] - 2026-12-23

### Security
- The error for a missing PDF library told people to install `phantom-core[pdf]` from PyPI. This project is not there; the
  package with that name belongs to somebody else and would have taken the place of this one. README warns of it now

### Fixed
- **An installed package did not start outside the repository** (`configuration file not found`). The default
  configuration is part of the package now
- README: `evidence` and `triage` looked into another database than the commands before them; the API key was revoked
  one line before it was used; `plugins new` was shown twice with the same name
- "No run with id …" names the database that was looked into
- A `config/default.yaml` of another project is no longer taken for ours

### Added
- `phantom-core config` prints the configuration; `python -m phantom_core` works
- `scripts/check_readme.py` types every command of README in a fresh clone, then uses the installed package from an empty
  folder; a job of its own in CI (EK-31)

## [0.23.0] - 2026-12-23

### Fixed
- **A finished result could turn into a failed one:** the repetition of an analysis marked the stored run as `running`, and
  when it was interrupted or failed, the complete result was shown as failed
- **A run that was interrupted while learning was partly learned,** and its repetition counted that part twice (only with
  `risk.baseline.enabled`)
- The schema number of a database was written and never read; a database of a newer version is refused now

### Added
- `db check`, `db backup FILE`, `runs delete RUN_ID …` and `runs prune --older-than DAYS --keep N` (EK-30, ADR-22)
- `tests/integration/test_killed.py`: the program dies before every single SQL statement, on both databases
- `scripts/check_upgrade.py`: databases made by all 19 earlier versions, in CI

### Changed
- The repository port has `update_baselines` (all observations of a run) instead of `update_baseline`

## [0.22.0] - 2026-12-23

### Added
- **Panel:** the audit log with the state of its chain, a comparison with an entry noted earlier and a filter; and the
  detection rules, plugins and those from the configuration (EK-29)
- `scripts/check_panel.py` uses the panel in Chromium, with hostile names in the data; a job of its own in CI

## [0.21.0] - 2026-12-23

### Security
- **A user name could forge a log line.** U+2028, a form feed or a carriage return inside a name ended the line for the
  `auth.log` and JSON Lines readers. A line now ends at a line feed and nowhere else
- **One record could stop a whole analysis:** half a surrogate pair, a date at the edge of the calendar, an impossible
  time in `auth.log`, a very long field or number, and on PostgreSQL a NUL character. Each costs at most its own record now
- One byte that is no UTF-8 no longer makes the whole file unreadable
- A NUL character in an address gave `503` on PostgreSQL, as if the database were down

### Fixed
- Errors made by the framework (unknown path, wrong field, unreadable body, unexpected error) carry `error_code` like all
  others, as FR-7.6 always said
- README did not say where `my.yaml` comes from

### Added
- `scripts/fuzz_api.py`, in CI on both databases (EK-28)

## [0.20.0] - 2026-12-23

### Added
- **Rules without Python (EK-27, ADR-21):** `custom_rules` in the configuration, with patterns, exceptions, groups,
  counts or different values, windows, hours and days. Every rule runs as a plugin of its own and is part of the
  fingerprint. A mistake is an error that names the rule
- `rules check [FILE]`: is every rule well written, and what does it find in this file?

### Fixed
- The numbers of tests in the README section "Tests" were older than the ones above them; a test compares them now

## [0.19.0] - 2026-12-23

### Added
- **Audit log (EK-26, ADR-20):** who started an analysis, decided on a finding, created or revoked a key, and which
  requests were refused. Each entry carries the digest of the one before it; `audit verify` names the first entry
  that was changed, removed or inserted, and `--anchor` also shows a log that was cut off or written anew.
  `audit list`, `audit export`, `GET /api/v1/audit` and `GET /api/v1/audit/verify` (admin only)

### Changed
- Creating and revoking a key now happens in one transaction with its entry in the audit log

## [0.18.0] - 2026-12-23

### Added
- **Metrics for Prometheus (EK-25, ADR-19):** `/metrics` with requests, jobs, stages of an analysis, records
  read and rejected, findings per rule and level, and the database. No value from an event file is ever a
  label. `docker-compose.monitoring.yml` adds Prometheus with six tested alerts and Grafana with a dashboard
  of 12 panels; CI starts all of it and runs every query

### Fixed
- A file of which no record could be read gave "0 findings" and exit code 0, so `--fail-on` let it pass. The
  CLI says that nothing was analysed, and with `--fail-on` it ends with exit code 2 (AIL-042)

### Changed
- `docs/DEMO.mp4` was recorded again with this version (4 min 53 s)
- **The project speaks English:** panel, command line, PDF report, AI explanation and all documents. The
  README keeps a short summary in Turkish. `TESLIM.md` is now `DELIVERY.md`, `docs/ESIKLER.md` is
  `docs/THRESHOLDS.md` and `docs/TEKNIK_RAPOR.pdf` is `docs/TECHNICAL_REPORT.pdf`
- The AI explanation was tried again with the three real models, because its prompt and its check changed
  with the language (AIL-043)

### Security
- CI: read-only token in every job, GitHub actions pinned to commits, the checkout token is not left on disk.
  [CIWarden](https://github.com/cagri-yalcin/ciwarden) found the missing `permissions` block and now checks the
  workflows on every push

## [0.17.0] - 2026-12-22

### Fixed
- The check of the AI explanation did not see numbers that touch their unit ("180s"): it marked right answers
  and missed an invented "99s"
- There was no limit on the length of a model's answer, and the default timeout (30 s) was too short for a
  machine without a graphics card

### Changed
- The contributions that raised the score most are given to the model already ranked

### Added
- `real-model.yml` and `scripts/try_real_model.py`: the explanation was tried with three real models (EK-24)
- A delivery page: every item of the guide and where its evidence is; a test checks its links
- `docs/DEMO.mp4`: a demo of 4 min 35 s, recorded with v0.16.0

## [0.16.0] - 2026-12-22

### Added
- **PostgreSQL support** (`--db postgresql://…`, the `[postgres]` extra, `docker-compose.postgres.yml`). SQLite
  stays the default (EK-22, ADR-18)
- `phantom-core plugins new` and `plugins check`: tools for writing a rule in its own package (EK-23)
- CI: integration and acceptance tests on PostgreSQL 16; a rule in a separate package; compose with PostgreSQL

### Fixed
- Of two identical analyses started at the same moment, one crashed with `UNIQUE constraint failed`
- `PHANTOM_CORE_DB` and `storage.database_url` were documented, but no code read them
- An installed plugin could take the id of a built-in rule and replace it silently
- 18 entries of the AI log had no real commit and test result; a test checks that now

### Changed
- The Docker image takes the database path from `PHANTOM_CORE_DB`

## [0.15.0] - 2026-12-22

### Added
- A triage hint on P-1 findings: "possibly a typing mistake" if there is a successful login between the
  failures. In JSON, CSV, PDF, API, `triage list` and the panel, with a box to hide them. Findings and scores do
  not change (EK-21, ADR-17)
- `benchmark.py --retry-rate` measures how much the result depends on the main assumption of the generator. If
  half of those who mistype do not get in, precision falls to 0.12 (TEST_REPORT 9.3)

### Changed
- A `hint` column in the CSV report (the last one)

## [0.14.0] - 2026-12-22

### Added
- New rule **P-8** `account_pressure`: adds up the failed logins of one account over all assets (EK-20)
- New rule **P-9** `slow_spray`: password spraying spread over hours. People who mistype and get in afterwards are
  not counted
- Three labelled scenarios; one is a busy Monday morning that has to stay quiet. No line of the core changed, and
  the two rules gave no false alarm on 20 synthetic days

### Fixed
- **The detection figure at scale was corrected:** mean precision 0.79 → **0.68**, false alarms 0-4 → **0-9**. The
  earlier value rested on 5 seeds, this one on 20 (AIL-034)

## [0.13.0] - 2026-12-22

### Added
- **Threshold sensitivity (ADR-16, EK-19):** `phantom-core sensitivity FILE` answers on your own data, for every
  detection threshold, "at which value nearby does a finding disappear or appear?"; it saves nothing
- `docs/THRESHOLDS.md` and the script that writes it, `scripts/threshold_report.py`: why each default is where it
  is, measured on labelled scenarios and 60 thousand events
- Four new labelled scenarios (`threshold_*`). Two settings (`spray_benign_success_ratio`,
  `lateral_rare_max_accesses`) had made no difference in any scenario until then, so they were not measured
  (AIL-032). The defaults did not change
- A check in CI: every threshold must be among the best values on the scenarios, must not work at that one value
  only, and must make a difference in at least one scenario

### Fixed
- The number of integration tests in the README and the technical report was out of date (157 → 171)

## [0.12.0] - 2026-12-22

### Added
- **Evidence timeline (EK-18):** `…/findings/{id}/evidence`, `phantom-core evidence`, and in the panel one lane per
  asset and a table of events. Before that only event ids were visible

### Security
- Actor and asset names from the log were printed raw by the CLI: an escape sequence in one could clear the screen or
  draw a false line. `diff` and `explain` were affected too. All output for people now goes through one function
  (AIL-031)

## [0.11.0] - 2026-12-22

### Added
- **Analyst decisions (ADR-15, EK-17):** "real threat" / "false alarm" and a reason on a finding;
  `…/findings/{id}/decisions`, `/api/v1/triage/summary`, `phantom-core triage set|list|history|summary`, and a
  section in the panel. A decision does not change score, fingerprint or reports; it survives a new run and does not
  move to other data with the same event ids (AIL-030)

### Security
- Every path that writes now needs the `analyst` role by default. The earlier rule knew only
  `POST /api/v1/analyses`, so every new writing path would have been open to a viewer

## [0.10.0] - 2026-12-21

### Added
- **AI-assisted explanation (ADR-14, EK-16):** `GET …/findings/{id}/explanation`, a button in the panel,
  `phantom-core explain`. Rule-based by default; with `explain` on, only a local (loopback) model that speaks the
  Ollama API. Numbers, ids and the score claim in the output are compared with the finding; the score and the
  fingerprint never change. All seven extras suggested by the guide are now done

### Fixed
- `GET` returned 404 for a job in the queue; a job that failed before the data was read never appeared; a restart
  lost queued jobs without a trace. The new table `jobs` records a job the moment it gets its id (AIL-028)

### Changed
- The configuration digest in the fingerprint no longer covers `api`, `logging`, `storage` and `explain`: switching on
  API keys or debug logging is not a different analysis. The `config_hash` of older runs does not match those of this
  version (AIL-027)

## [0.9.0] - 2026-12-21

### Added
- **PDF report (EK-15):** `--report pdf --out FILE`, `?format=pdf`, and in the panel. Summary, fingerprint, findings by
  score, contribution bars and reasons for the 25 highest scores, state of the plugins. The same run gives the same
  bytes. Needs the extra `[pdf]`; the DejaVu fonts are part of the package
- Docker image and lock file with the `[pdf]` extra; the smoke test in CI downloads a PDF

### Security
- Text from the input is XML-escaped in the PDF report: reportlab's `<img>` tag could read a file from disk (AIL-026)

## [0.8.0] - 2026-12-21

### Security
- **API keys and roles (ADR-13, EK-14):** `viewer` reads, `analyst` starts analyses, `admin` sends `config_overrides`. Off
  by default (`api.auth.enabled`, `serve --auth`). Only the SHA-256 of the secret is stored, comparison takes constant
  time, the key is not logged, `429` after 10 failures in a minute. `phantom-core keys create|list|revoke`;
  `GET /api/v1/whoami`; a key field in the panel and a button that is disabled by role
- Without keys, `serve` refuses to listen outside loopback; `--allow-unauthenticated` is an explicit choice. The Docker
  image starts with that flag and publishes its port only on the loopback of the host
- DNS rebinding: the API answers only to Host names in `api.allowed_hosts` (default: loopback); others get
  `400 HOST_NOT_ALLOWED`. New: `serve --allow-host NAME`
- `docker-compose.yml` publishes the port only on `127.0.0.1`
- Formula injection in the CSV report is prevented (OWASP "CSV Injection")
- `config_overrides` accepts only settings in `api.allowed_overrides`, within their range; others get
  `400 OVERRIDE_NOT_ALLOWED`

### Changed
- The line about detection quality in the README names the measurement at scale first; F1 1.000 on 11 scenarios is
  labelled as the ceiling of the library

### Added
- MITRE ATT&CK labels on findings: `attack` in JSON and the API, `attack_techniques` in CSV, techniques of the selected
  finding in the panel
- `--report attack-layer` / `?format=attack-layer`: the techniques of the findings as a MITRE ATT&CK Navigator layer
  (format 4.5)
- `scripts/fetch_ait.py`: downloads the AIT data set, checks it against the MD5 from Zenodo and extracts only the
  `auth.log` files with their labels to `data/external/ait/`
- The technical report and `scripts/build_report.py`, which writes it: version, commit and the score table of the
  guide's example come from the code, not from hand

## [0.7.0] - 2026-12-21

### Added
- **`auth.log` adapter (EK-6):** turns sshd and sudo lines into the contract and sends them through the same validator.
  ISO 8601 and RFC 3164 stamps; `--format sshd`, `--year`, `--tz`; `type: "sshd"` in the API. Synthetic samples in
  `data/samples/auth*.log`
- ADR-12: a syslog stamp without year or zone is not guessed
- Property tests with Hypothesis (`tests/unit/test_properties.py`)
- Tests that the documents are true: numbers, paths, rules and the quoted configuration in README and ARCHITECTURE are
  compared with the code
- `scripts/generate_benchmark_data.py`: a labelled benchmark generator that uses only the stdlib and can be copied into other
  projects; `benchmark.py` uses it too
- `requirements/runtime.lock`: the Docker image installs pinned versions

### Changed
- `AI_USAGE_LOG.md` and `AI_GUIDELINES.md` now describe how the AI was really used in this project (AIL-019)
- The configuration quoted in ARCHITECTURE section 12 is taken from the real one
- Licence metadata as an SPDX expression (`setuptools>=77`); `tzdata` for IANA time zones on Windows

## [0.6.0] - 2026-12-21

### Added
- `scripts/benchmark.py`: a realistic day of 100 thousand events with a fixed seed and 4 planted attacks. It measures time, true
  and false alarms, precision and ranking. **NFR-3 met:** 5.4 s on average
- `rule_prior`, the eighth contribution: a configured prior per rule (ADR-11)
- `tests/quality/test_scale_quality.py`: guards quality at scale in CI
- Window helpers `distinct_value_windows` / `distinct_asset_windows`

### Changed
- **Event graph:** asset edges only between failed logins. The largest incident in 100 thousand events went from 91,415 to 79 (ADR-9)
- **P-2 lateral movement:** reaching ≥3 assets that are **rare** for the actor within 10 minutes. False alarms in 100 thousand events
  went from 598 to 0 (ADR-10)
- The largest positive sum of contributions went from 100 to 125 and the score at `S_max` from 89.16 to 93.78; τ did not change
- The worked example of the guide did not change (55.46), because P-1 has a prior of 0

### Measured
- 100 thousand events, 5 seeds: 4 of 4 attacks every time; 0-4 false alarms; mean precision 0.79. The same data at the start: 600 false
  alarms, precision 0.01

## [0.5.0] - 2026-12-21

### Added
- **Web panel** (`/dashboard`): runs, counts, findings, a signed bar chart of the contributions of the selected finding with their
  reasons, incidents, rejected records, the difference between two runs and its cause. No external dependency: no CDN, framework or build
  step
- `GET /api/v1/sources`: event files in the allowed folders
- An allow-list for source files (`api.allowed_source_dirs`, ADR-8). The path is resolved first; `../` and symbolic links that lead outside
  get `SOURCE_FORBIDDEN` (403)
- Security headers: strict CSP (no `unsafe-inline`), `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`
- `data/samples/demo.json` and `scripts/build_demo_dataset.py`: 11 scenarios in one stream, 9 findings
- 18 new tests: serving the panel, security headers, allow-list, path traversal, symbolic links, XSS hygiene, consistent version

### Changed
- Version numbers aligned: `pyproject.toml` said 0.1.0 and the package 0.2.0; both are 0.5.0 now and a test keeps them equal (AIL-015)
- The limitation "trust in the file path" in SECURITY.md is closed

## [0.4.0] - 2026-12-21

### Added in phase 03 (core)
- Domain types: `Event`, `Finding`, `Incident`, `RiskScore`, `Contribution`, `RunMeta`, `Fingerprint`, all immutable (frozen)
- `DataCollector`: schema validation, normalisation to UTC, removing duplicates; reports **every** reason why a record is invalid
- CSV and JSON readers (JSON array and JSON Lines); input limit of 512 MiB
- `GraphCorrelator`: event graph, union-find, P-2 lateral movement, P-3 spraying, P-4 compromise chain
- `ExplainableRiskModel`: 7 named contributions, bounding by saturation, deterministic reasons from templates
- Plugins: `failed_login_threshold` (P-1), `post_access_activity` (P-5)
- `SqliteAnalysisRepository`: 12 tables, idempotent writes, Welford baseline
- Central JSON logging; CLI (`analyze`, `runs`, `diff`, `plugins`, `serve`)

### Added in phase 04 (integration)
- REST API on FastAPI; 9 paths, structured error contract
- `AsyncioJobQueue`: job queue inside the process, state kept in the database, orphan recovery
- JSON and CSV report writers
- Fingerprint of a run (5 parts) and `runs diff`, which names the cause of a difference
- Multi-stage Dockerfile (user that is not root) and docker-compose

### Added in phase 05 (quality and security)
- 168 tests: 113 unit, 44 integration, 7 acceptance, 4 quality measurements
- Conformance suite for plugins (EK-5): every plugin must pass tests for determinism, purity, intact evidence and isolation
- Tests for dependency boundaries: ADR-1 is a check now, not a claim
- Measurement of detection quality (EK-4): 11 labelled scenarios, precision/recall/F1
- GitHub Actions: Ubuntu + Windows × Python 3.10/3.13, static analysis, acceptance through the CLI, Docker smoke test
- `SECURITY.md`, `TEST_REPORT.md`
- New rule **P-6** `sustained_pressure`: persistence over a long window
- New rule **P-7**: a spray across the fleet (≥8 actors, ≥2 assets)
- Suppression for shared terminals: if ≥60% of the failing actors succeed afterwards, P-3 and P-7 stay quiet

### Changed
- `create_run` uses an upsert instead of `INSERT OR REPLACE` (AIL-010)
- Sliding window clusters merge only when they really overlap (AIL-009)
- Learning a baseline is off by default and enters the fingerprint when on (ADR-7, AIL-007)
- `risk.tau` 60.0 → 45.0 (AIL-005)
- P-1 moved from the correlator to the plugin `failed_login_threshold` (AIL-008)
- Window helpers moved from the package `correlate` to `domain/windows.py`, so the plugin contract holds in practice too (AIL-008)

### Fixed
- `task_done()` was called twice in the job queue (AIL-011)
- 22 type errors under `mypy --strict`; the configuration converters are typed

### Measured
- Line coverage 90% (threshold 85%)
- Detection quality: precision 1.000, recall 1.000, F1 1.000. The first measurement was 0.824; three gaps were closed (TEST_REPORT
  section 5.2)

## [0.1.0 to 0.3.0] - 2026-12-21, phases 01-02 (planning and design)

These items had collected under "Unreleased" before there were version tags; they got their own section in v0.8.0.

### Added
- Output of phase 01: `REQUIREMENTS.md`, `ROADMAP.md`, `AI_GUIDELINES.md`, `AI_USAGE_LOG.md`
- Repository skeleton, MIT licence, package configuration (`pyproject.toml`)
- An acceptance example that follows the data contract: `data/samples/acceptance.csv` and `acceptance.json` (the 7-row scenario of the
  guide)
- Output of phase 02, `ARCHITECTURE.md`: component and sequence diagrams (mermaid), table of module responsibilities, domain types, schema
  (DDL), data flow, correlation and risk algorithms, plugin contract, draft of the REST API and error contract
- `config/default.yaml`: every threshold comes from the configuration
- `scripts/risk_scale_check.py`: checks that the risk scale is monotonic and bounded, and where it saturates

### Decided
- The external data set (AIT Log Data Set v1.1) is **not** the main input; it connects through an adapter and stays out of the repository
  (AIL-002)
- The risk score is bounded by saturation, not by clipping (AIL-003)

### Changed
- `risk.tau` 60.0 → 45.0: with τ=60 the highest score that can be reached was 81.1, which made the `critical` threshold (80) practically
  unreachable (AIL-005)

### Fixed
- The claim in ARCHITECTURE 7.2 that "the saturation function never reaches 100": in float64 the score is exactly 100.0 from S ≈ 1685 on. The
  practical limit and the condition for setting τ again are written down (AIL-005)
