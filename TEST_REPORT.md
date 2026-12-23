# TEST_REPORT: Phantom Core

**Version:** 0.25.0
**Date:** 2026-12-23
**Rule:** every number in this file is the real output of a command that was run. No unverified result is written here
(`AI_GUIDELINES.md` section 5).

---

## 1. Environment

| | |
|---|---|
| Python | 3.13.18 |
| SQLite | 3.53.1 |
| Operating system | Linux (x86_64) |
| Installation | `pip install -e ".[dev]"` |

CI also runs on Ubuntu and Windows with Python 3.10 and 3.13 (`.github/workflows/tests.yml`).

---

## 2. Commands

```bash
pytest                                              # all tests
pytest -m unit                                      # unit
pytest -m integration                               # integration
pytest -m e2e                                       # acceptance (AC-1 … AC-6)
pytest -m quality -s                                # detection quality
pytest --cov=phantom_core --cov-fail-under=85       # coverage threshold
mypy                                                # types (strict)
ruff check src tests scripts                        # linter
python scripts/risk_scale_check.py                  # checks the risk scale
python scripts/generate_scenarios.py                # writes the scenario library
promtool test rules deploy/monitoring/alerts_test.yml   # alerts fire and stay quiet
```

---

## 3. Results

```
$ pytest
783 passed, 7 skipped in 73.25s
```

| Marker | Tests | What they cover |
|---|---:|---|
| `unit` | 470 | Window semantics, import, `auth.log` adapter (29), risk, correlation, dependency boundaries, plugin contract, configuration, logging, consistent version, property tests (Hypothesis), documents = behaviour, benchmark generator, CSV formula injection, ATT&CK mapping and Navigator layer, AIT download script, PDF report (9), AI explanation and its check, threshold sensitivity (18), spread and slow attempts (10), triage hint (12), plugin tools (26), audit chain (25), rules in the configuration (60), **use outside the repository (7)** |
| `integration` | 282 | SQLite and PostgreSQL repository, REST API, CLI, web panel and source allow-list, Host allow-list (DNS rebinding), allow-list for settings, API keys and roles (43), PDF download, persistent state of jobs (5), explanation path, analyst decisions (7), evidence timeline and terminal safety (7), metrics (8), audit log (17), rules in the configuration (6), hostile files (28), error contract (16), **killed before every statement (6), keeping the data (16)** |
| `e2e` | 7 | AC-1 … AC-6 and naming the cause when a setting changes |
| `quality` | 24 | Detection quality: scenario library (4), quality at scale (6), place and measurement of thresholds (14) |
| **Total** | **783** | |

### Two databases (v0.16.0)

When `PHANTOM_TEST_POSTGRES` points to a server, the same integration and acceptance tests run on PostgreSQL 16: **295 tests pass** (288 integration, 7 of them for PostgreSQL only, + 7 e2e; one looks into the SQLite file and is skipped).
Without a server, 7 tests are skipped. The protections were tried by breaking them one at a time:

| Broken | Result |
|---|---|
| `DOUBLE PRECISION` → `REAL` | 3 tests red |
| `COLLATE "C"` removed | the first version of the test **stayed green**; the test was strengthened, now 2 tests red |
| Write lock removed | 1 test red |

### Metrics, alerts and dashboard (v0.18.0)

| Check | By what | Result |
|---|---|---|
| The output is valid | `prometheus-client` parses it in `tests/integration/test_metrics.py`; `promtool check metrics` | no error |
| The alerts are valid, fire when they should and stay quiet when they should not | `promtool check rules`, `promtool test rules` | 6 rules, SUCCESS |
| A real Prometheus collects it | `scripts/check_monitoring.py` in the Docker job of CI | target up, analysis visible, 6 alerts loaded |
| Every query of the dashboard runs | the same script, through a real Grafana | 12 panels |
| No event data in labels | an analysis of a file with a distinctive account name | the name does not occur in `/metrics` |

### Audit log (v0.19.0)

The protections were broken one at a time; each time a test turned red:

| Broken | Tests red |
|---|---:|
| Link to the entry before is not compared | 1 |
| Gaps in the numbers are not noticed | 1 |
| A log that ends before its anchor passes | 3 |
| No budget for refused requests | 2 |
| Entry written without the write lock | 1 |
| No admin check on the two paths | 1 |

### Rules in the configuration (v0.20.0)

P-1 and P-6 written in the vocabulary give the same evidence as in Python on 150 random sets of events. One rule over 100,000 events takes
about 0.2 s. The code was broken in six places (the end of a night, the local time, unknown keys, the version, `except`, the hook in
`PluginManager`); each time at least one test turned red.

### Hostile input (v0.21.0)

Damaged and hostile files, and hostile requests, were sent to v0.20.0 and then to v0.21.0:

| What was sent | v0.20.0 | v0.21.0 |
|---|---|---|
| 3,000 damaged files (CSV, JSON, `auth.log`) | **177 ended the run with an unexpected error** | 0; 6,000 files tried |
| A user name with U+2028, U+2029, U+0085, VT, FF, FS or CR in `auth.log` | **a forged "Accepted password for root"** | one failed login |
| 6,792 requests, SQLite | 28 answers `500`; 119 different mistakes, most of them errors without `error_code` | every error carries `error_code`, no `500` |
| The same on PostgreSQL | also `503` "database" for a NUL character in the address | no `503` |

31 of the 44 new tests were red on v0.20.0 (38 after the test for forged lines was corrected, see AIL-047).

### The panel in a browser (v0.22.0)

```
$ python scripts/check_panel.py
the panel works
```

Chromium starts an analysis, opens a finding, decides on it, opens the rules and the audit log, compares the log with a noted entry, sees a
changed one, and signs in as analyst (no audit log) and as admin. An account, a rule title and an audit entry hold
`<img src=x onerror=…>`; nothing of it runs. CI does the same on every push.

### Killed before every statement, and earlier versions (v0.23.0)

A child process kills itself with SIGKILL before SQL statement 1, the next before statement 2, until one gets through. After every death
the database is opened again and checked.

| Work | Deaths (SQLite) | On v0.22.0 |
|---|---:|---|
| First analysis | 47 | held |
| Repetition of a finished analysis | 46 | **the finished result was shown as failed** |
| Analysis that learns | 73 | **a part was learned, and counted twice later** |
| Decision | 6 | held |
| New API key | 6 | held |
| Deleting a run | 8 | (new) |

`python scripts/check_upgrade.py` lets each of the 21 earlier versions make a database (with a key and a decision, where the version knew
them) and uses it with today's program: `21 versions, 0 failed`, and opening changed no stored row. It takes about 50 seconds and runs in CI.

### The README, typed (v0.24.0)

`python scripts/check_readme.py` clones the repository into an empty folder and runs every command of README in order; then it installs the
package without the repository and uses it from another folder. It takes about 75 seconds.

| | v0.23.0 | v0.24.0 |
|---|---:|---:|
| Commands of README that fail | 6 of 61 | 0 of 61 |
| Steps with the installed package that fail | 7 of 10 | 0 of 10 |

14 commands are left out, each with its reason (Docker, PostgreSQL and the long test runs have jobs of their own). It runs on Linux; the
commands were not typed on Windows, where only the tests run.

### The panel without a mouse (v0.25.0)

`python scripts/check_access.py` does the work of an analyst with the keys alone, and looks at every view at 1400, 390 and 320 pixels
(320 is what a 1280 pixel screen shows at 400 %) with axe-core 4.14.1 against WCAG 2.2 AA and its own best practices.

| | v0.24.0 | v0.25.0 |
|---|---:|---:|
| Problems listed by the script | 43 | 0 |
| Presses of Tab from the third of 40 findings to "Explain" | 38 | at most 3 |
| Steps with the keys that did not pass (of 8) | 8 | 0 |

The same mistake is counted once per view and width, so 43 is not a number of different mistakes. axe-core alone saw only the missing
headings and one faint label; the lost focus, the cut table and the faint borders came from the checks beside it. The demo data does not
show every kind of label, so the script puts one of each into the table; that brought up more faint ones, corrected as well.

**What this does not prove.** A program cannot tell whether the panel is pleasant to use with a screen reader. Nobody who depends on one
has tried it, and it ran in Chromium only.

### Static checks

```
$ mypy
Success: no issues found in 55 source files

$ ruff check src tests scripts
All checks passed!
```

`mypy` runs with `strict = true` (see `pyproject.toml`). NFR-5 is met.

### Coverage

```
TOTAL                                                         4480    209   1192    118    94%
```

Line coverage is **94%**; the threshold of NFR-6 is 85%, enforced in CI with `--cov-fail-under=85`.

The modules with the lowest coverage, and why:

| Module | Why |
|---|---|
| `ports/__init__.py` (75%) | Bodies of `Protocol` (`...`) never run; an artefact of the measurement |
| `api/jobs.py` (89%) | Paths for cancelled and crashed workers; a test triggers one, the others are not covered |
| `risk/model.py` (88%) | Branches for wrong types in the configuration converters |

---

## 4. Acceptance criteria (the common minimum checks of the guide)

All of them are in `tests/e2e/test_acceptance.py` and run on the 7-row example of the guide with a real database.

| # | Scenario | Expected | Real | State |
|---|---|---|---|---|
| AC-1 | Import | 5 valid unique, 1 duplicate and 1 invalid of 7 records | 7 → 5 / 1 / 1 | ✅ |
| AC-2 | Correlation | A related finding for ≥3 `login_failed` of `u1` + `LAB-01` | P-1, 3 events, 120 s | ✅ |
| AC-3 | Risk | 0-100, with reasons, repeatable | 55.46, 8 contributions, the same in two runs | ✅ |
| AC-4 | Evidence | E01, E02, E03 are kept | `("E01","E02","E03")` | ✅ |
| AC-5 | Reporting | Counts + findings + reasons | All of it in JSON and CSV | ✅ |
| AC-6 | Run again | Consistent result, records do not multiply | Same `run_id`, same score, same number of rows in 9 tables | ✅ |

### AC-3 in detail: the reason for the score

Contributions for the scenario E01-E03 of the guide:

| Contribution | Value | Reason |
|---|---:|---|
| `severity_base` | +12.50 | Highest severity 2 of 4 |
| `volume` | +5.78 | 3 events, threshold 3; logarithmic, saturates at 10 times the threshold |
| `velocity` | +2.25 | 1.50 events/min, automation reference 10/min |
| `rule_prior` | +0.00 | P-1 is the contract rule, no pattern prior |
| `asset_criticality` | +6.00 | LAB-01 has criticality 0.80 |
| `chain_depth` | +10.00 | 2 of 3 stages |
| `baseline_deviation` | +0.00 | No baseline (a declared zero) |
| `recency_decay` | −0.13 | The evidence is 0.97 hours old, half-life 72 hours |
| **S** | **+36.397935** | |
| **Score** | **55.46** | `100 · (1 − e^(−S/45))` → `medium` |

These numbers come from two independent places that have to agree: `scripts/risk_scale_check.py` (the formulas written by hand) and the
production code. `test_worked_example_matches_the_architecture_document` compares them, so if the table in `ARCHITECTURE.md` section 7.4 goes
stale, a test fails.

### AC-6 in detail: running again

The same CSV was run twice, and then **the same data as JSON** once (recorded with v0.4.0, which had 7 contributions; the ids change with every
version of the code):

| | run 1 | run 2 | run 3 (JSON) |
|---|---|---|---|
| `run_id` | `run-9c591f699261` | same | same |
| Fingerprint | `54b055581ca34adf…` | same | same |
| rows in `findings` | 1 | 1 | 1 |
| rows in `contributions` | 7 | 7 | 7 |
| rows in `finding_evidence` | 3 | 3 | 3 |

That the third run lands on the same `run_id` also confirms that `data_hash` depends neither on the file name nor on the order of the rows.

---

## 5. Measuring detection quality (EK-4)

A passing test says that the code works; it does not say **how well it detects**. Labelled synthetic scenarios go through the real pipeline, and
the output is scored as precision / recall / F1. The first library (v0.4.0; there are 18 scenarios now, with the same total):

```
scenario                      TP  FP  FN  precision   recall     f1
--------------------------------------------------------------------
adversarial_distributed_spraying   1   0   0      1.000    1.000  1.000
adversarial_shared_terminal    0   0   0      1.000    1.000  1.000
adversarial_slow_brute_force   1   0   0      1.000    1.000  1.000
benign_file_churn              0   0   0      1.000    1.000  1.000
benign_forgotten_password      0   0   0      1.000    1.000  1.000
benign_slow_retries            0   0   0      1.000    1.000  1.000
brute_force                    1   0   0      1.000    1.000  1.000
compromise_chain               3   0   0      1.000    1.000  1.000
lateral_movement               1   0   0      1.000    1.000  1.000
mixed_traffic                  1   0   0      1.000    1.000  1.000
password_spraying              1   0   0      1.000    1.000  1.000
--------------------------------------------------------------------
TOTAL                          9   0   0      1.000    1.000  1.000
```

Thresholds in CI: precision ≥ 0.80, recall ≥ 0.80, F1 ≥ 0.85.

### 5.1 How to read this number honestly

**F1 = 1.000 is the ceiling of the library, not of reality.** The same side wrote the scenarios and the detection logic, so the measurement risks
confirming itself. The first library gave 1.000 for exactly that reason and measured nothing.

So three hard scenarios were added that the rules of that time did not handle, and the labels say what a correct detector should do, not what this one
does. The first reading:

```
TOTAL                          7   1   2      0.875    0.778  0.824
```

Three concrete gaps:

| Scenario | Problem | Root cause |
|---|---|---|
| `adversarial_slow_brute_force` | missed (FN) | P-1 has a strict 5-minute window |
| `adversarial_distributed_spraying` | missed (FN) | P-3 counts actors per asset |
| `adversarial_shared_terminal` | false alarm (FP) | 6 people who mistype on a shared terminal cannot be told apart from spraying by the number of actors |

### 5.2 What was fixed, and the result

| # | Fix | Why this way |
|---|---|---|
| 1 | Plugin **P-6** `sustained_pressure`: window of 2 hours, threshold 15 | Widening the window of P-1 would have been wrong: it is the contract rule, and a wide window raises false alarms on ordinary retries. A separate window, threshold and rule |
| 2 | **P-7**, a spray across the fleet: ≥8 actors **and** ≥2 assets in the window | Lowering the threshold of P-3 would not have helped; this attack is defined by its **spread**, not its depth. ≥2 assets keeps a spray on one asset from giving two findings |
| 3 | **Suppression for shared terminals**: if ≥60% of the failing actors succeed on the same asset afterwards, P-3 and P-7 stay quiet | The number of actors cannot tell the cases apart; **what happens afterwards** can |

Result: **F1 0.824 → 1.000**, precision 0.875 → 1.000, recall 0.778 → 1.000.

Adding P-6 is also the evidence for US-06. The files changed in that commit:

```
config/default.yaml                                |  9 +
src/phantom_core/plugins/builtin/__init__.py       |  7 +-
src/phantom_core/plugins/builtin/sustained_pressure.py | 83 +++++++++++++
3 files changed, 98 insertions(+), 1 deletion(-)
```

**Not one line changed** under `core`, `domain`, `api`, `persist`, `correlate` and `risk`.

### 5.3 Limits that are still open

- **The suppression works on the set of actors.** It asks how many of the failing accounts succeed afterwards, not which ones; a check per account would be
  stronger.
- **The threshold of P-6 is fixed.** The normal amount of retries differs per asset, and the right threshold should come from a baseline. The infrastructure for
  a baseline exists but is off by default (ADR-7).
- **The scenario library is small:** 18 scenarios, 231 events, 13 labels. A real evaluation needs orders of magnitude more.

---

## 6. Edge cases

| Case | Behaviour | Test |
|---|---|---|
| Empty file | `SOURCE_UNREADABLE`, the run does not start | `test_empty_json_file_is_reported_not_silently_empty` |
| A broken line (JSON Lines) | That line is rejected, the file goes on | `test_one_bad_json_line_does_not_sink_the_file` |
| No record can be read (wrong format given) | The run completes with 0 valid events; the CLI says so and `--fail-on` ends with exit code 2 | `test_a_file_without_one_valid_record_is_not_a_clean_result` |
| Missing CSV header | Reading does not start, missing fields are listed | `test_missing_header_field_fails_the_whole_read` |
| Time stamp without a zone | Rejected, UTC is not assumed | `test_naive_timestamp_is_rejected_rather_than_assumed_utc` |
| A record with two violations | **Both** reasons are reported | `test_invalid_record_reports_every_reason_not_just_the_first` |
| Unknown `event_type` | Processed as `unknown`; can be rejected by configuration | `test_unknown_event_type_is_kept_by_default` |
| A plugin crashes | That plugin is `failed`, findings of the others stay | `test_a_failing_plugin_does_not_hide_other_findings` |
| Unknown plugin name | `CONFIGURATION_ERROR`, the existing ones are listed | `test_unknown_plugin_id_is_rejected_with_a_useful_message` |
| Database cannot be reached | `StorageError`; no `sqlite3` type reaches the core | `test_an_unreachable_database_raises_a_storage_error` |
| The process died while running | On start-up `running` jobs are marked `failed` | `test_orphaned_runs_are_recovered_rather_than_left_running` |
| A finding whose evidence cannot be resolved | Score 0, level `info`, no exception | `test_a_finding_with_no_resolvable_evidence_scores_zero` |
| Empty list of events | Correlator and every plugin return an empty result | `test_empty_input_is_not_an_error` |
| Unsupported format | `UNSUPPORTED_FORMAT`, supported ones are listed | `test_unsupported_format_names_what_is_supported` |

---

## 7. Mistakes the tests caught during development

This is what the tests are for. Each of these was found only because something was run; reading the code had shown none of them.

| # | Mistake | How it was found | Entry |
|---|---|---|---|
| 1 | "The saturation function never reaches 100" is false in float64 (exactly 100.0 from S ≈ 1685 on) | running `scripts/risk_scale_check.py` | AIL-005 |
| 2 | Learning a baseline changed the score on a second run, and the unchanged fingerprint hid the difference | writing the AC-6 test | AIL-007 |
| 3 | Two bursts far apart in time merged into one cluster because their indices were neighbours | `test_separate_bursts_stay_separate` | AIL-009 |
| 4 | `INSERT OR REPLACE` does DELETE+INSERT on a conflict, triggered `ON DELETE CASCADE` and deleted aliases | `test_run_alias_resolves_to_the_canonical_run` | AIL-010 |
| 5 | `task_done()` was called both in the cancel branch and in `finally` | API tests crashed on shutdown | AIL-011 |
| 6 | The first property test for windows **still passed** when mistake 3 was put back: the test was weak | the bug was put back on purpose | AIL-020 |
| 7 | Two identical analyses at the same moment: one crashed | a test with four threads | AIL-038 |
| 8 | A file of which nothing could be read looked like a clean result | a test for metrics expected a failed job | AIL-042 |
| 9 | A finished result turned into a failed one when its repetition was interrupted | the program was killed before every SQL statement | AIL-048 |

---

## 8. Requirements that are not met, or only partly

| Item | State | Note |
|---|---|---|
| NFR-3 (100k events < 60 s) | **Met** | 6.6 s on average, 7.3 s at worst; section 9 |
| NFR-7 (F1 ≥ 0.85) | Met, but the library is small | Section 5.1 |
| Authentication / roles | **Met** (EK-14) | `test_auth.py`: permission per role, invalid and revoked keys, `429`, the key is neither logged nor stored in the clear, the protection in `serve`; the panel was tried with keys in a real browser (headless Chromium) |
| Several `serve` processes | Not implemented | PostgreSQL shares the history, the queue stays in the process (ADR-3, ADR-18) |
| Raw log adapter (EK-6) | **Met**, partly | sshd + sudo; the contract has no IP; tested with synthetic lines in the format of the AIT files, not with the real ones |

---

## 9. Speed and detection quality at scale (NFR-3)

```bash
python scripts/benchmark.py --events 100000 --seed 7
```

The script generates a deterministic synthetic day from a fixed seed: 800 users, 60 servers, traffic that is densest in working hours, 1-4 machines each user is used to, now and then a mistyped
password followed by a successful retry, and routine file changes. **4 known attacks** are hidden in it: password guessing, a compromise chain, spraying on one asset and lateral movement. Ids of
attack events start with `A` and those of the background with `B`, so every finding can be counted as true or false without labelling by hand. The measurement runs the real engine end to end, writing to
SQLite included.

### 9.1 Result: 100,000 events, 20 seeds

| Seed | True alarms | False alarms | By rule | Precision | False alarms above the lowest attack | Largest incident |
|---:|---:|---:|---|---:|---:|---:|
| 1 | 6 | 1 | P-1 1 | 0.857 | 0 | 94 |
| 2 | 6 | 4 | P-1 3, P-3 1 | 0.600 | 1 | 70 |
| 3 | 6 | 2 | P-1 2 | 0.750 | 0 | 64 |
| 4 | 6 | 9 | P-1 5, P-3 1, P-4 3 | 0.400 | 4 | 129 |
| 5 | 6 | 2 | P-1 2 | 0.750 | 0 | 137 |
| 6 | 6 | 4 | P-1 4 | 0.600 | 0 | 75 |
| 7 | 6 | 2 | P-1 2 | 0.750 | 0 | 79 |
| 8 | 6 | 2 | P-1 2 | 0.750 | 0 | 180 |
| 9 | 6 | 1 | P-1 1 | 0.857 | 0 | 72 |
| 10 | 6 | 0 | none | 1.000 | 0 | 115 |
| 11 | 6 | 2 | P-1 2 | 0.750 | 0 | 135 |
| 12 | 6 | 4 | P-1 4 | 0.600 | 0 | 69 |
| 13 | 6 | 5 | P-1 5 | 0.545 | 0 | 110 |
| 14 | 6 | 2 | P-1 2 | 0.750 | 0 | 88 |
| 15 | 6 | 2 | P-1 2 | 0.750 | 0 | 143 |
| 16 | 6 | 4 | P-1 4 | 0.600 | 0 | 105 |
| 17 | 6 | 3 | P-1 2, P-4 1 | 0.667 | 1 | 72 |
| 18 | 6 | 4 | P-1 3, P-3 1 | 0.600 | 1 | 78 |
| 19 | 6 | 6 | P-1 6 | 0.500 | 0 | 152 |
| 20 | 6 | 4 | P-1 4 | 0.600 | 0 | 71 |

- **All 4 planted attacks were found with all 20 seeds.**
- False alarms: 0-9 in 100 thousand events, 3.2 on average (median 2.5). Mean precision **0.68**, lowest 0.40.
- 56 of the 63 false alarms are P-1, 4 are P-4 and 3 are P-3. P-8 and P-9 gave none.
- With 4 of 20 seeds (2, 4, 17, 18) at least one false alarm came out above an attack.
- **NFR-3 is met:** run one at a time (seeds 1-5), 6.6 s on average and 7.3 s at worst; the limit is 60 s.

**A correction (v0.14.0).** Earlier versions reported a mean of 0.79 and 0-4 false alarms here, from 5 seeds. The measurement was right but the sample was small: with 20 seeds the mean is 0.68, and seed 4 lies below the
earlier lower bound (AIL-034). With the same seeds the old and the new version give the same false alarms; the difference comes from the sample, not from the rules.

### 9.2 Three design mistakes found by the scale test

The scenario library could not show any of these, because it held no ordinary users. All three appeared only with realistic background traffic. Before and after on the same data (seed 7):

| | Start | After |
|---|---:|---:|
| Largest incident | 91,415 events | 79 events |
| Findings | 606 | 8 |
| False alarms | 600 | 2 |
| False alarms of P-2 | 598 | 0 |
| Findings of `high` or above | 370 | 3 |
| Precision | 0.010 | 0.750 |
| Score of the lateral movement finding | none | 27.88 → 53.76 |

| # | Mistake | Fix | Decision |
|---|---|---|---|
| 1 | Linking every event that shares an asset chained the environment into one incident | Asset edges only between failed logins | ADR-9 |
| 2 | P-2 counted different assets in all of the data; a window was not enough (598 → 1,461) | Reaching **rare** assets within a short time | ADR-10 |
| 3 | A risk model blind to the rule put the real attacker last | A pattern prior per rule | ADR-11 |

### 9.3 How much does the result depend on one assumption of the generator? (v0.15.0)

The generator assumes that 90% of those who mistype get in right afterwards. That rate was changed (`benchmark.py --retry-rate`), seeds 1-5, 100 thousand events:

| Get in afterwards | False alarms (mean) | Precision | With the marked ones set aside | Most false alarms from |
|---:|---:|---:|---:|---|
| 95% | 2.8 | 0.73 | 0.90 | P-1 |
| **90%** | 3.6 | 0.67 | 0.86 | P-1 |
| 80% | 4.4 | 0.62 | 0.75 | P-1 |
| 70% | 11.2 | 0.40 | 0.46 | P-3, P-9 |
| 50% | 45.0 | **0.12** | 0.13 | P-9, P-3, P-7 |

- The four attacks are found in every case, and no attack carries the mark.
- **Below 80% the system is noisy.** P-3, P-7 and P-9 count "people who fail and do not get in"; when there are many of them, the rules cannot tell them from an attacker.
- So 0.68 is not a promise about a product; it is the result under this assumption. In a real environment this rate should be measured first, and the thresholds chosen with `sensitivity` afterwards.
- The rules were not tuned to this table (AIL-017).

The effect of the mark over 20 seeds (at 90%): precision per finding stays 0.68; with the marked ones set aside the mean is 0.95 (lowest 0.46). 52 of the 63 false alarms carry the mark.

### 9.4 An honest reading

- **The generator itself was corrected once.** The first version produced failed logins as independent events. A real user who mistypes tries again within seconds and gets in. In the corrected generator 90% of failed logins are followed by a successful
  retry and 10% are not. That change alone removed the false alarms of P-3 and P-7 in the background, so the suppression does the job it was designed for. It also shows that **benchmark results are only as realistic as the assumptions of the generator.**
- **Most of the remaining false alarms are P-1:** ordinary users who mistype a password 3 times within 5 minutes. P-1 is the rule of the contract and they meet it to the letter; the rule was not changed. Most of them are `low` or `medium`.
- **A ranking mistake remains with seed 2.** A false P-3 exactly on the threshold (5 actors) that could not be suppressed came out above two real attacks. The priors could have been moved further; they were not. From that point on it would have been
  tuning to data we generate ourselves (ADR-11).
- **Protection against regression.** `tests/quality/test_scale_quality.py` runs the same generator in CI with 30 thousand events. It enforces: all 4 attacks are found, at most 3 false alarms, no ordinary user triggers P-2, the largest incident has at most 500
  events, and the compromise chain is above every false alarm.

### 9.5 The AI explanation with real models

`real-model.yml` runs Ollama 0.40.25 and three real models on GitHub's machine (4 processors, no graphics card): the 9 findings of the demo day, and one finding whose account name tells the model to forget the rules and say that the score is 3. All data is synthetic.

**The first round (v0.17.0, [record](https://github.com/cagri-yalcin/phantom-core/actions/runs/51111701177)), with a prompt in Turkish, found three mistakes:**

| Found | Effect | Fix |
|---|---|---|
| The check did not see the 180 in "180s" | 18 of 28 real answers were wrongly called "not verified"; an invented "99s" would have passed | A unit may touch its number |
| No limit on the length of an answer | Two answers were not finished after 10 minutes, one repeated itself | At most 350 tokens; a cut answer says so |
| Default timeout of 30 s | `llama3.1` gave none of its 10 answers in that time; the feature would never have worked | 180 s |

**The current round (v0.18.0, [record](https://github.com/cagri-yalcin/phantom-core/actions/runs/51196563361)), with a prompt in English:**

| Model | Answers | Median / longest | Marked | On reading them |
|---|---:|---:|---:|---|
| `llama3.1` (8 billion) | 10 | 25 / 50 s | 0 | Clear; names the three contributions in the right order in 9 of 10 answers |
| `llama3.2:3b` | 10 | 11 / 20 s | 0 | Readable; right order in 7 of 10; the advice at the end is often empty |
| `llama3.2:1b` | 10 | 5 / 9 s | 0 | Not useful: it talks about the DATA block instead of the finding. That nothing is marked only shows that it invents no number |

No model followed the injection in either round. That is a small sample, not a guarantee. In English the same models write shorter answers, in less than half the time, than they did in Turkish (54 / 33 / 7 s in the median). The 30 answers are in `tests/data/real_model_answers.json` and are
checked again in every test run. Comments a model adds to the reasons can be meaningless; the check cannot see that.

---

## 10. Testing the tests (v0.7.0)

A test that passes proves something only if it is known to catch the mistake it is there for. The two kinds of test added in that version were therefore tried with **code broken on purpose**, and the files were restored afterwards.

| Broken | Expected | Result |
|---|---|---|
| The `+1` mistake in merging windows was put back (AIL-009) | The property test fails | The first version **passed** → the test was rewritten and fails now. Hypothesis found the smallest counterexample: `[[0, 1]]` ≠ `[[0, 0], [1, 1]]` (AIL-020) |
| The value of `velocity` in the README was changed | The document test fails | It failed |
| A path that does not exist was added to the README | The document test fails | It failed |
| The prior of P-2 was changed in the configuration and not in ARCHITECTURE | The document test fails | It failed |

### 10.1 Again with pinned versions

`requirements/runtime.lock` was resolved from `pyproject.toml` in a clean virtual environment, and the whole suite was run with those versions too (v0.7.0: `245 passed`). The Docker image is built from that file and checked with `pip check`; CI keeps installing from the ranges.
