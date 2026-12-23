# Phantom Core

A modular platform for analysing security events. It reads synthetic security
events, examines them with plugins, joins related findings into incidents,
gives each finding an **explainable and repeatable** risk score, and serves the
results through a REST API and a web panel.

> Operation Phantom / Challenge 002: *"AI writes the code. You engineer the system."*

![tests](https://github.com/cagri-yalcin/phantom-core/actions/workflows/tests.yml/badge.svg)

[Türkçe özet](#türkçe-özet) · **Judging this project? Start with [DELIVERY.md](DELIVERY.md).**

| | |
|---|---|
| **Tests** | 783 passing · 94% line coverage |
| **Speed** | 100,000 events in about 7 s (limit 60 s) · 3.2 false alarms on average in 100k events (0-9) |
| **Detection quality** | At scale (100k events, 20 seeds): 4 of 4 planted attacks found with every seed, mean precision 0.68 (0.40-1.00) · F1 1.000 on our own 18 scenarios, which is the ceiling of that library ([limitation 4](#known-limitations)) |
| **Static analysis** | `mypy --strict` clean · `ruff` clean |
| **CI** | Ubuntu + Windows × Python 3.10 / 3.13, PostgreSQL, Docker, Prometheus + Grafana |

![The Phantom Core panel](docs/assets/panel.png)

*The panel: findings ordered by score. On the right, the eight contributions that
make up the score of the selected finding, drawn on both sides of zero. A negative
contribution (here, the age of the evidence) visibly pulls the score down.*

---

## The idea

> A risk score whose reason cannot be read, or that cannot be produced again, is
> not decision support. It is noise.

The whole platform follows from that sentence:

**Risk made of contributions.** A score is not one opaque number. It is built from
eight named, signed contributions, and each one says which input it came from and
why it moved the score.

**Saturation, not clipping.** `min(sum, 100)` gives ten failed logins and five
hundred failed logins the same score and destroys the analyst's order of work. A
saturating function covers the same range and keeps the order.

**Correlation on a graph.** Events are linked through both the actor and the
asset. Grouping by actor breaks a password spray into noise per actor; grouping by
asset breaks lateral movement into unrelated findings. A graph shows both in one
structure.

**A fingerprint for every run.** Each analysis carries a fingerprint derived from
the data, the configuration, the rule set, the code and the state of the baseline.
"Why did this score change?" is answered by a record, not a guess.

**Measured detection quality.** A passing test says the code works, not how well it
detects. Precision, recall and F1 are measured on labelled scenarios and enforced
as a threshold in CI.

---

## Installation

```bash
git clone https://github.com/cagri-yalcin/phantom-core.git
cd phantom-core
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Three commands after the clone. No external service, broker or database server is needed.

---

## Quick start

```bash
phantom-core --db phantom.db analyze data/samples/acceptance.csv
```

Real output for the 7-row example of the challenge guide:

```
SUMMARY: {"valid_events": 5, "duplicate_records": 1, "invalid_records": 1,
          "total_records": 7, "incidents": 2, "findings": 1}
FINDING: P-1  55.46  medium  |  3 failed logins for 'u1' on LAB-01 within 120s
```

The reason for the score, from the report itself:

| Contribution | Value | Reason |
|---|---:|---|
| `severity_base` | +12.50 | Highest severity 2 of 4 |
| `rule_prior` | +0.00 | P-1 is the contract rule; it carries no pattern prior |
| `volume` | +5.78 | 3 events against a threshold of 3; logarithmic |
| `velocity` | +2.25 | 1.50 events/min against an automation reference of 10/min |
| `asset_criticality` | +6.00 | LAB-01 has criticality 0.80 |
| `chain_depth` | +10.00 | 2 of 3 stages |
| `baseline_deviation` | +0.00 | No baseline (a declared zero) |
| `recency_decay` | −0.13 | The evidence is 0.97 hours old |
| **Score** | **55.46** | `100 · (1 − e^(−36.40/45))` → `medium` |

`--db` names the database; without it, `phantom_core.db` in the current folder is used. Installed with
`pip install .`, the command works from any folder: outside this repository it uses the configuration
inside the package, which `phantom-core config` prints.

> **Do not run `pip install phantom-core`.** This project is not on PyPI. The package with that name there belongs
> to somebody else, has nothing to do with this one, and would take its place.

### Other commands

```bash
phantom-core plugins                              # the rules that were discovered
phantom-core plugins check slow_spray             # does a rule keep the contract?
phantom-core plugins new night_shift              # an installable skeleton for a new rule
phantom-core --db phantom.db runs                 # history of runs
phantom-core --db phantom.db runs prune --older-than 90   # let old runs go; --dry-run only says which
phantom-core --db phantom.db db backup copy.db    # a checked copy, also while the service runs
phantom-core --db phantom.db diff RUN_A RUN_B     # compare two runs
phantom-core --db phantom.db serve                # start the REST API and the panel
phantom-core --db phantom.db serve --allow-host phantom.lab   # if it is reached by another name

# CSV report into a file
phantom-core --db phantom.db analyze events.json --report csv --out report.csv

# Change a setting for one run (it enters the fingerprint, so it leaves a trace)
phantom-core --db phantom.db analyze events.csv --set correlation.window_seconds=600

# Fix the reference time: scoring never looks at the wall clock
phantom-core --db phantom.db analyze events.csv --now 2026-06-01T00:00:00Z

# Use it as a gate in a pipeline: exit code 1 for a finding of medium or above
phantom-core --db phantom.db analyze events.csv --fail-on medium

# The ATT&CK techniques of the findings as a MITRE ATT&CK Navigator layer
phantom-core --db phantom.db analyze events.json --report attack-layer --out layer.json

# A PDF report for someone who will not open the panel (pip install -e ".[pdf]")
phantom-core --db phantom.db analyze events.json --report pdf --out report.pdf
```

The PDF report holds a summary, the findings ordered by score and, for the 25
highest-scoring findings, contribution bars with their reasons. The same run always
gives **the same bytes** (no time stamp or random id is embedded). Every text that
comes from the input is escaped: in reportlab's markup `<img src=…>` reads a file
from disk, so an unescaped event file could place a file of the analyst's machine
inside the report (AIL-026).

### Plain Linux `auth.log` (sshd / sudo)

The servers in the AIT data set that the guide points to do not write the contract
format, they write a plain syslog `auth.log`. An adapter turns those lines into the
contract and sends them through **the same validator**; the core does not know that
the adapter exists (ADR-1).

```bash
# A log with ISO 8601 stamps (the rsyslog default): directly
phantom-core --db phantom.db analyze data/samples/auth.log

# The classic "Dec 31 23:58:10" stamp has no year and no time zone: both are required
phantom-core --db phantom.db analyze data/samples/auth_rfc3164.log --year 2025 --tz +03:00
```

`.log` and `auth.log*` are recognised as the `sshd` format (`--format sshd` selects
it too). Without a year or a time zone the lines are **not guessed but rejected with
the reason** (ADR-12): a wrongly guessed time zone shifts every correlation window by
hours. The sample files are synthetic and their IP addresses come from the
documentation range (RFC 5737).

For the real AIT data, `python scripts/fetch_ait.py` downloads the archive (3.4 GB),
checks it against the published MD5 and extracts only the `auth.log` files with their
labels to `data/external/ait/`. If you downloaded it by hand, pass `--zip FILE`. The
data is CC BY-NC-SA 4.0; it never enters this repository.

---

## Web panel

```bash
phantom-core --db phantom.db serve
# in the browser: http://127.0.0.1:8000/dashboard
```

| What it shows | |
|---|---|
| Runs | Past analyses with their counts |
| Summary | Total / valid / duplicate / invalid records, incidents and findings |
| Findings | Ordered by score, coloured by level |
| **Why this score** | The 8 contributions of the selected finding with their reasons, as a signed bar chart |
| Incidents | Actors, assets and stages |
| Compare | The difference between two runs **and its cause** (data / configuration / rule set / code) |
| Fingerprint | The five parts of the run |
| Detection rules | Every plugin and every rule written in the configuration, with its version |
| **Audit log** | Who did what, whether the chain is unbroken, and a comparison with an entry noted earlier (admin) |

For a rich example pick `data/samples/demo.json`: 11 scenarios in one stream, 9
findings, 1 duplicate and 1 invalid record. `python scripts/build_demo_dataset.py`
builds it again.

**Without a mouse.** Every step works with the keys: Tab leads from part to part, the arrow keys move inside the list of
findings, Enter opens. It fits a phone and a zoom of 400 %, and nothing is told by colour alone.
`scripts/check_access.py` checks it on every push with axe-core (WCAG 2.2 AA) and with the keyboard; no person who
depends on a screen reader has tried it yet.

The panel has no external dependency: no CDN, no framework, no build step. Data
reaches the page only through `textContent` under a strict CSP; details are in
[SECURITY.md](SECURITY.md), section 4.1.

---

## Speed, and quality at scale

```bash
python scripts/benchmark.py --events 100000 --seed 7
```

One synthetic day with a fixed seed: 800 users, 60 servers and 4 known attacks
hidden inside. Results over 20 seeds:

| | |
|---|---|
| Time | **6.6 s** on average, 7.3 s at worst (the limit of NFR-3 is 60 s) |
| Planted attacks | **4 of 4** with every seed |
| False alarms | 0-9 in 100 thousand events, 3.2 on average |
| Precision | 0.68 on average (0.40-1.00) |
| With "possibly a typing mistake" set aside | 0.95 on average; no attack carries that mark |

The scale test exposed three design mistakes that small scenarios could not show. In
the first run, 100 thousand events gave **600 false alarms** and the whole environment
was joined into one incident of 91,415 events. The mistakes and their fixes are in
[TEST_REPORT.md](TEST_REPORT.md) section 9; the decisions are ADR-9, 10 and 11 in
ARCHITECTURE.

### For the other participants: benchmark data to share

`scripts/generate_benchmark_data.py` is **one file that needs only the standard
library**; copy it into any project and run it. It writes CSV and JSON in the seven
fields of the contract, and a `labels.json` that says which events belong to a planted
attack:

```bash
python scripts/generate_benchmark_data.py --events 100000 --seed 7 --out bench/
```

Ids of attack events start with `A`, ids of background events with `B`. If most of the
evidence of a finding is `B`, that finding is a false alarm raised in ordinary traffic.
A small hand-written example cannot give you that number. The data that measures this
platform and the data given to others are identical (same seed, same output;
`test_benchmark_generator.py`).

---

## REST API

```bash
phantom-core --db phantom.db serve        # http://127.0.0.1:8000
```

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/v1/health` | Health, schema and code version, whether a key is needed |
| `GET` | `/api/v1/whoami` | Name and role of the key that was sent |
| `POST` | `/api/v1/analyses` | Starts an analysis → `202` + `run_id` |
| `GET` | `/api/v1/analyses/{run_id}` | State, counts, fingerprint |
| `GET` | `/api/v1/analyses/{run_id}/findings` | Findings (filters `min_score`, `level`) |
| `GET` | `/api/v1/analyses/{run_id}/findings/{finding_id}/explanation` | The finding in plain words (ADR-14) |
| `GET` | `/api/v1/analyses/{run_id}/findings/{finding_id}/evidence` | The evidence events themselves, in order of time (`limit` ≤ 1000) |
| `POST` | `/api/v1/analyses/{run_id}/findings/{finding_id}/decisions` | Records an analyst decision: `open`, `confirmed`, `false_positive` + reason (ADR-15) |
| `GET` | `/api/v1/analyses/{run_id}/findings/{finding_id}/decisions` | History of the decision: who, when, why |
| `GET` | `/api/v1/triage/summary` | Per rule, how many decided findings were real |
| `GET` | `/api/v1/analyses/{run_id}/incidents` | Incidents |
| `GET` | `/api/v1/analyses/{run_id}/report` | `?format=json\|csv\|attack-layer\|pdf` |
| `GET` | `/api/v1/runs` | History of runs |
| `GET` | `/api/v1/runs/diff` | `?a=&b=`: the difference and its cause |
| `GET` | `/api/v1/plugins` | The rules that were discovered |
| `GET` | `/api/v1/sources` | Event files that may be read |
| `GET` | `/api/v1/audit` | Who did what, newest first (`limit`, `before`, `action`); admin only (ADR-20) |
| `GET` | `/api/v1/audit/verify` | Was the audit log changed? `?anchor=` compares it with an earlier head; admin only |
| `GET` | `/metrics` | Measurements for Prometheus (ADR-19) |
| `GET` | `/dashboard` | The web panel |

An analysis does not block the request. The job is written to the database the moment
it gets its id: it can be queried while it waits, it says why if it fails before the
data is read, and after a restart an unfinished job does not vanish silently, it is
marked as failed (AIL-028).

```bash
curl -X POST localhost:8000/api/v1/analyses \
  -H 'content-type: application/json' \
  -d '{"source":{"type":"csv","path":"data/samples/acceptance.csv"}}'
# {"run_id":"job-...","status":"queued"}

curl localhost:8000/api/v1/analyses/job-.../findings
```

Interactive documentation: `http://127.0.0.1:8000/docs`. The API reads only files under
`api.allowed_source_dirs` (default `data/`). The path is resolved first and checked
afterwards, so `../` and symbolic links that lead outside get `SOURCE_FORBIDDEN`.

### Evidence timeline

Click a finding in the panel and its evidence events appear on one lane per asset, in
order of time: password guessing is a dense row of dots on one lane, lateral movement is
a staircase from lane to lane. On the command line:

```bash
phantom-core --db phantom.db evidence RUN_ID [FINDING_ID]     # default: the highest-scoring finding
```

### A hint for triage: a typing mistake? (ADR-17)

P-1 is the rule of the guide: 3 failed logins in 5 minutes, whatever happened in
between. In ordinary traffic that is usually someone who mistypes, gets in, and mistypes
again. In password guessing the failures follow each other. If there is a successful
login in between and the run of failures never reaches the threshold, the finding is
marked **"possibly a typing mistake"**: as `hint` in the API and JSON, and in the CSV,
the PDF, `triage list` and the panel. The finding is not removed and its score does not
change; the panel can hide the marked ones. No mark is given if another rule also fired
in the same incident.

### Threshold sensitivity (ADR-16)

"Why is the threshold 3? What would we miss with 4?", answered on your own data:

```bash
phantom-core sensitivity data/samples/demo.json
phantom-core sensitivity events.json --key correlation.failed_login_threshold --values 2,3,4,5
```

```
setting                                      now  same findings for    what changes outside it
correlation.failed_login_threshold             3  3 to 5               at 2: +1 P-1; at 6: -1 P-1, -1 P-4
correlation.spray_distinct_actors              5  5 to 8               at 4: +1 P-3; at 10: -1 P-3
```

One setting changes at a time and nothing is saved. It speaks only about the values that
were tried. The labelled measurement on our own data, and the reason for each default:
[docs/THRESHOLDS.md](docs/THRESHOLDS.md). For 100 thousand events, all settings take
about 3 minutes.

### Analyst decisions (ADR-15)

Whoever looks at a finding can call it a real threat or a false alarm: **Analyst
decision** in the panel, `…/decisions` in the API, or on the command line:

```bash
phantom-core --db phantom.db triage list RUN_ID
phantom-core --db phantom.db triage set RUN_ID FINDING_ID false_positive --note "backup account"
phantom-core --db phantom.db triage history RUN_ID FINDING_ID
phantom-core --db phantom.db triage summary          # per rule, how many were real
```

- A decision does not change the score, the fingerprint or the reports, and it does not
  hide the finding.
- It survives a new run and a changed setting. It is **not** carried over to other data
  that has the same event ids with different content.
- The history only grows. The name of the person comes from the API key, not from the
  request.
- `summary` counts only findings with a decision and says nothing about the others.

### AI-assisted explanation (ADR-14)

`GET /api/v1/analyses/{run_id}/findings/{finding_id}/explanation`, the **Explain** button
in the panel, or `phantom-core explain RUN_ID [FINDING_ID]`.

By default it writes a paragraph **by fixed rules** from the contribution table. With
`explain.enabled: true` it uses a **local** model that speaks the Ollama API:

- It never changes the score, the level or the fingerprint; an explanation is not an input
  to any decision.
- The model must be on this machine (`127.0.0.1`, `::1`, `localhost`); with any other
  address the server does not start. Redirects are not followed. The finding never leaves
  the machine.
- The answer is **checked** before it is shown: every number and every rule or ATT&CK id in
  it must occur in the finding, and a claim about the score must match the score. What does
  not match is marked "not verified"; it is not hidden.
- Titles of findings carry names from the input file, so an instruction to the model can
  arrive through the data. The data is given to the model in a separate block marked as data
  and not instructions, and the answer goes through the same check.
- **Tried with real models** (TEST_REPORT 9.5). `llama3.1` is recommended; on a machine
  without a graphics card one answer takes 40-100 seconds.
- Without a model, or without an answer, it falls back to the rule-based text and says so.

```yaml
explain:
  enabled: true
  endpoint: "http://127.0.0.1:11434"   # ollama serve
  model: "llama3.1"
```

### API keys and roles (ADR-13)

Off by default: a local installation for one person works as it is. When it is on, every
request needs a key and the role of the key decides what is allowed.

| Role | What it may do |
|---|---|
| `viewer` | Read results: runs, findings, incidents, reports, differences, metrics |
| `analyst` | + start an analysis with the configured settings, decide on findings |
| `admin` | + change scoring settings for one analysis (`config_overrides`, still within the allowed list and ranges), read the audit log |

```bash
phantom-core --db phantom.db keys create --name "SOC team" --role analyst   # the key is shown once
phantom-core --db phantom.db keys list                                      # id, name, role; never the secret
phantom-core --db phantom.db serve --auth
curl -H "Authorization: Bearer pck_…" 127.0.0.1:8000/api/v1/runs
phantom-core --db phantom.db keys revoke 7c1cf552d8a4                       # invalid at once
```

- Why changing settings needs `admin`: an analyst who can move a threshold can make a finding
  disappear from someone else's queue. A setting changes what the score means.
- Key management is deliberately **not** in the API, only in the CLI on the machine that holds
  the database: a stolen key cannot create new keys.
- The database holds only the SHA-256 digest of the secret. The key is never logged, and the
  panel does not put it in a URL or in the page (it stays in session storage).
- After 10 wrong attempts within a minute, an address gets `429` for up to 60 seconds.
- Without keys, `serve` **refuses** to listen on anything but `127.0.0.1`; on a trusted network
  `--allow-unauthenticated` makes that an explicit choice.
- Errors: no key or an invalid one → `401 AUTH_REQUIRED`; the role is not enough →
  `403 ROLE_FORBIDDEN`.

### Audit log (ADR-20)

Who started an analysis, who decided on a finding, who created or revoked a key, and which
requests were refused. Every entry carries the SHA-256 of the entry before it, so a changed,
removed or inserted entry no longer fits:

```bash
phantom-core --db phantom.db audit list
phantom-core --db phantom.db audit verify                    # exit code 1 if something was changed
#   CHANGED: entry 1 was changed
phantom-core --db phantom.db audit verify --anchor 42:9f86…  # is entry 42 still the one I wrote down?
phantom-core --db phantom.db audit export --out audit.jsonl
```

- A decision or a key and its entry are saved in the same transaction: both or neither. An
  analysis that cannot be recorded is not started.
- **What the chain cannot show alone:** someone who can write to the database can cut off the
  end or compute the whole chain again. That shows only with an earlier head (`--anchor`) kept
  somewhere else. Every new head is therefore written to the service log, which can leave the
  machine.
- The command line has no login: what is done there is recorded as `cli`, not as a person.

### Keeping the data (ADR-22)

```bash
phantom-core --db phantom.db db check                         # exit code 1 if something in it cannot be true
phantom-core --db phantom.db db backup /safe/phantom-1.db     # copied, then checked; never replaces a file
phantom-core --db phantom.db runs prune --older-than 90 --keep 20 --dry-run
phantom-core --db phantom.db runs delete RUN_ID
```

- **A power cut spoils nothing.** A test kills the program before every single SQL statement, 186 times on
  SQLite: a result is there completely or marked as unfinished, and a finished one stays finished.
- **Updating is safe.** `scripts/check_upgrade.py` takes all 21 earlier versions out of git, lets each make a
  database, and opens it with today's program. A database made by a *newer* version is refused, unchanged.
- Deleting takes the events, findings and reasons of a run with it, out of the SQLite file as well, and is
  recorded in the audit log. Decisions stay, so the hit rate of a rule does not change.
- `db backup` is for SQLite; for PostgreSQL it names the `pg_dump` command. A copy is a security matter: it
  holds the events and the hashes of the keys.

### Error contract

```json
{ "error_code": "SOURCE_UNREADABLE", "message": "...", "details": null }
```

`VALIDATION_ERROR` 400 or 422 · `HOST_NOT_ALLOWED` / `OVERRIDE_NOT_ALLOWED` 400 · `SOURCE_FORBIDDEN` 403 ·
`RUN_NOT_FOUND` / `NOT_FOUND` 404 · `METHOD_NOT_ALLOWED` 405 · `UNSUPPORTED_FORMAT` 415 · `SOURCE_UNREADABLE` / `CONFIGURATION_ERROR` 422 ·
`STORAGE_ERROR` 503. `python scripts/fuzz_api.py` sends about 7,000 hostile requests and accepts no other
kind of answer.

**A failing plugin is not an HTTP error.** The analysis completes and the plugin appears as
`failed` under `plugin_runs`. One broken rule must not hide the findings of the others.

### Changing settings (`config_overrides`)

A request can change settings for one analysis, and the change enters the fingerprint. Only
settings in `api.allowed_overrides` are accepted, within the range given there and as numbers.
Examples: `correlation.window_seconds` 10-86400 s, `risk.rule_priors.*` 0-25. Disabling plugins,
changing the rule set version or the readable folders is not possible through the API; the
request gets `400 OVERRIDE_NOT_ALLOWED` before it reaches the queue. `--set` on the command line
is the choice of the local user and is not limited.

---

## Docker

```bash
docker compose up --build
curl localhost:8000/api/v1/health
```

The port is published only on the machine itself (`127.0.0.1:8000`), because the image starts
without API keys. Switch the keys on before you open it to a network.

The image is built in stages; there is no build tool at run time and it runs as a user named
`phantom` that is not root. Dependencies are installed from the **pinned versions** in
`requirements/runtime.lock`, so the same commit gives the same image next month. CI, on purpose,
installs from the ranges in `pyproject.toml`: if a new version of a dependency breaks something,
CI sees it first.

### With PostgreSQL (ADR-18)

The default store is one SQLite file and needs no server. To keep the same history in
PostgreSQL, only the address changes, not the code:

```bash
pip install -e ".[postgres]"
phantom-core --db postgresql://phantom@localhost:5432/phantom analyze data/samples/acceptance.csv

# or with Docker, server included
export POSTGRES_PASSWORD=your-own-password
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up --build
```

The address is taken from `--db`, then `PHANTOM_CORE_DB`, then `storage.database_url` in the
configuration. Use `PGPASSWORD` or `~/.pgpass` instead of writing the password into the address.
The integration and acceptance tests run on both databases in CI. 100 thousand events take 5.4 s
on SQLite and 10.3 s on a PostgreSQL server on the same machine. Connect only one `serve` to a
database.

### With Prometheus and Grafana (ADR-19)

```bash
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up --build
# Grafana: http://127.0.0.1:3000   Prometheus: http://127.0.0.1:9090
```

`/metrics` says how the platform itself is doing: requests and their duration, jobs waiting,
running and failed, the time each stage of an analysis takes, records read and rejected,
findings per rule and level, size of the database. Two things come with it:

- **A dashboard with 12 panels**, loaded into Grafana by itself
  ([phantom-core.json](deploy/monitoring/grafana/dashboards/phantom-core.json)).
- **Six alerts** ([alerts.yml](deploy/monitoring/alerts.yml)): the service does not answer, it
  cannot reach its database, more than one in five analyses fails, analyses wait and none
  finishes, one in ten takes longer than the 60 s limit, more than a quarter of the records is
  rejected. Each one is tested with invented measurements, both that it fires and that it stays
  quiet (`promtool test rules`).

No value from an event file ever becomes a label: an account name in a log cannot reach your
monitoring, and a file with a million names cannot fill it. With keys switched on, `/metrics`
needs a key like every other path. CI starts all three containers, runs an analysis and checks
that Prometheus collects it and that every query of the dashboard runs.

---

## Data contract

| Field | Type |
|---|---|
| `event_id` | unique text id; duplicates are handled |
| `timestamp` | ISO 8601, UTC; a stamp without a time zone is **rejected** |
| `source` | `auth`, `app`, `file` … |
| `asset_id` | id of the asset (for example `LAB-01`) |
| `event_type` | `login_failed`, `login_success`, `file_changed` … |
| `severity` | integer, 0-4 |
| `actor` | id of a fictional user or process |

CSV and JSON (an array or JSON Lines) are supported. The same set of events gives **the same
fingerprint** in both formats: `data_hash` depends on neither the file name nor the order of the
rows.

Only local, synthetic data is processed: [SECURITY.md](SECURITY.md).

---

## Detection rules

| Rule | Where | What it catches | MITRE ATT&CK |
|---|---|---|---|
| **P-1** | plugin `failed_login_threshold` | Same actor and asset, ≥3 `login_failed` in 5 min (*the minimum rule of the contract*) | T1110.001 |
| **P-2** | correlator | Lateral movement: within 10 min an actor enters ≥3 assets that are **rare for that actor** | T1021, T1078 |
| **P-3** | correlator | Password spraying: ≥5 different actors fail on one asset | T1110.003 |
| **P-4** | correlator | Compromise chain: failed logins → successful login → activity afterwards | T1110, T1078 |
| **P-5** | plugin `post_access_activity` | A cluster of activity after access (≥1 event of severity ≥3) | T1078 |
| **P-6** | plugin `sustained_pressure` | Persistence over a long window: ≥15 failed logins in 2 hours | T1110.001 |
| **P-7** | correlator | A spray across the fleet: ≥8 actors, ≥2 assets | T1110.003 |
| **P-8** | plugin `account_pressure` | Failed logins of one account added up over all assets: ≥15 in 2 hours | T1110.001 |
| **P-9** | plugin `slow_spray` | A slow spray: ≥12 accounts that fail on one asset within 2 hours and do not get in later either | T1110.003 |

No threshold is fixed in code; all of them are in [`config/default.yaml`](config/default.yaml) and
enter the configuration fingerprint.

The ATT&CK label is on every finding: `attack` in JSON and the API, `attack_techniques` in CSV, and
in the panel. It does not enter the score. The table is `src/phantom_core/report/attack.py`; each
rule is mapped to the narrowest technique its evidence supports.

`--report attack-layer` (`?format=attack-layer` in the API) gives the same techniques as a layer for
the [ATT&CK Navigator](https://mitre-attack.github.io/attack-navigator/) (format 4.5). Open it with
"Open Existing Layer": each technique is coloured by the highest score behind it, and its comment
names the rules and findings. The file is named after the fingerprint; the same data and settings
give the same file, byte for byte.

### Adding a rule without Python (ADR-21)

Write it into the configuration. This one finds administrators who log in at night, Istanbul time:

```yaml
custom_rules:
  - id: C-1
    title: Admin login at night
    where:
      event_type: login_success
      actor: ["admin*", root]
      hours: "22:00-06:00"
      utc_offset: "+03:00"
    except:
      asset_id: "BACKUP-*"
```

| Key | Meaning |
|---|---|
| `where`, `except` | `event_type`, `actor`, `asset_id`, `source` (texts or patterns with `*`), `min_severity`, `hours`, `days`. All parts have to hold |
| `group_by` | Events are counted per these fields; default `[actor, asset_id]` |
| `at_least` or `distinct` | So many events (default 1), or so many different values, as `{asset_id: 3}` |
| `within_seconds` | The window; default 3600 |

```bash
cp config/default.yaml my.yaml            # put your rules into it
phantom-core --config my.yaml rules check data/samples/demo.json   # well written? what does it find here?
```

- **A mistake is an error, never silence.** `event_typ` or an event type that does not exist stops the
  start and names the rule. A rule that quietly matches nothing looks like a quiet network.
- Each rule runs as a plugin of its own: isolated, scored with its reasons
  (`risk.rule_priors.C-1`), and part of the fingerprint, because it is part of the configuration.
- P-1 and P-6, written this way, give exactly the findings of their Python versions on 150 random sets
  of events. What needs more than counting, such as an order of steps, stays Python.
- The API does not accept rules from a caller.

### Adding a rule in Python

One file and one line of configuration. Lines changed in the core when P-6, P-8 and P-9 were added:
**zero**.

```python
# src/phantom_core/plugins/builtin/my_rule.py
from phantom_core.domain.models import Event, Finding
from phantom_core.plugins.base import BasePlugin
from phantom_core.ports import AnalysisContext


class MyRulePlugin(BasePlugin):
    plugin_id = "my_rule"
    rule_ids = ("R-100",)
    version = "1.0.0"

    def analyze(self, events, ctx):
        ...
```

```yaml
# config/default.yaml
plugins:
  enabled: [failed_login_threshold, post_access_activity, sustained_pressure, my_rule]
```

The plugin must pass the conformance suite: deterministic, does not change its input, evidence is
intact, copes with empty input, isolated from the others:

```bash
pytest tests/unit/test_plugin_contract.py
```

The suite applies itself to every plugin it discovers, so nobody has to remember to write those tests
for a new rule. A rule can also live in its own package, without touching this repository:

```bash
phantom-core plugins new error_storm
pip install -e phantom-plugin-error-storm
phantom-core plugins check error_storm      # the same contract, without pytest
```

An installed package cannot take the name of a built-in rule: `P-1` cannot be replaced silently. Every
CI run installs a real package with these three commands and checks that nothing under `src/` changed.

---

## Architecture

```
            ┌───────────── adapters ─────────────┐
   CSV/JSON │                                     │ FastAPI
   SQLite   │   ports (Protocol) ← core → domain  │ JSON/CSV/PDF
            └─────────────────────────────────────┘
```

Dependencies point **inwards**. `domain` and `core` import no adapter module; that is not a habit but a
rule enforced by `tests/unit/test_dependency_boundaries.py`.

Full diagrams, the data model, the schema, details of the algorithms and twenty-two architecture decisions
(ADR-1 … ADR-23) are in [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Tests

```bash
pytest                                      # 790 tests (7 of them need PostgreSQL and are skipped without it)
pytest -m unit                              # 470 (Hypothesis property tests included)
pytest -m integration                       # 289
pytest -m e2e                               # 7  (AC-1 … AC-6)
pytest -m quality -s                        # 24 (scenario library, quality at scale, thresholds)
python scripts/benchmark.py --events 100000 # NFR-3: time, true and false alarms
pytest --cov=phantom_core --cov-fail-under=85
mypy && ruff check src tests scripts
python scripts/risk_scale_check.py          # checks the risk scale without the engine
python scripts/check_upgrade.py             # databases of all earlier versions (needs the git history)
python scripts/check_readme.py              # clones this repository and types every command of this file
```

Three kinds of test are worth describing:

- **Property tests** (`test_properties.py`, Hypothesis): instead of picking examples, they try rules
  such as "every record is either accepted or rejected, never both", "the order of the events does not
  change the correlation" and "the score is monotonic and bounded" on hundreds of random inputs. The
  strength of the window test was shown by putting an old bug back and watching the test catch it
  (AIL-020).
- **Tests that the documents are true** (`test_docs_match_behaviour.py`): the contribution table, the
  sample output, the paths, the list of rules and the `--set` keys of this README, and the quoted
  configuration in ARCHITECTURE, are compared with the real code. If a number here moves away from the
  code, CI fails.
- **Quality at scale** (`test_scale_quality.py`): 30 thousand events of realistic traffic fix that 4
  attacks are found and how many false alarms there are.

Real output, requirements that are not met, and the mistakes that tests and benchmarks caught during
development: [TEST_REPORT.md](TEST_REPORT.md).

---

## Documents

| File | Content |
|---|---|
| [DELIVERY.md](DELIVERY.md) | **Start here:** every item of the challenge guide and where its evidence is |
| [REQUIREMENTS.md](REQUIREMENTS.md) | User scenarios, FR/NFR, acceptance criteria, out of scope |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Diagrams, data model, algorithms, panel, ADR-1 … ADR-23 |
| [ROADMAP.md](ROADMAP.md) | Phases, state, own contributions, known gaps |
| [AI_GUIDELINES.md](AI_GUIDELINES.md) | Rules for the AI, project context, constraints |
| [AI_USAGE_LOG.md](AI_USAGE_LOG.md) | How the AI was used as an agent; 50 entries, **45 of them a rejection or a correction**, each tied to a real commit |
| [docs/THRESHOLDS.md](docs/THRESHOLDS.md) | The measured reason for every detection threshold; generated from code |
| [TEST_REPORT.md](TEST_REPORT.md) | Commands, environment, real results, limits |
| [SECURITY.md](SECURITY.md) | Scope, data policy, input safety |
| [CHANGELOG.md](CHANGELOG.md) | Versions and changes |
| [docs/DEMO.mp4](docs/DEMO.mp4) | The demo, 4 min 53 s, silent with captions; in the AI scene a scripted stand-in plays the local model |
| [docs/TECHNICAL_REPORT.pdf](docs/TECHNICAL_REPORT.pdf) | 3 pages: architecture, algorithm, tests, use of AI, limits. `scripts/build_report.py` generates it from code, and the example score table is computed by running the engine |

---

## Known limitations

1. There are API keys and roles (ADR-13), but no user accounts, passwords or single sign-on; keys are
   handed out with the CLI. There is no TLS: put a reverse proxy that ends TLS in front before opening
   it to a network, or the key travels in clear text.
2. Learning a baseline is off by default. When it is on, repeatability is kept through the fingerprint,
   but a run after learning counts as a new run (ADR-7).
3. The job queue lives in one process (ADR-3). PostgreSQL shares the history, not the work: a second
   `serve` marks the running jobs of the first one as interrupted when it starts.
4. **F1 = 1.000 is the ceiling of the scenario library, not of reality.** The same side wrote both the
   library and the detection logic. The first measurement was 0.824; after deliberately hard scenarios
   were added, three gaps were found and closed. Details: TEST_REPORT section 5.
5. Most false alarms at scale come from P-1, the rule of the contract (users who mistype a password 3
   times in 5 minutes); the rule was not changed. Benchmark results are only as realistic as the
   assumptions of the generator (TEST_REPORT section 9.3).
6. The `auth.log` adapter reads only sshd and sudo lines. It reads the source IP, but the contract has no
   field for it; analysis by IP needs an extension of the contract, not a cleverer adapter. The adapter was
   tested with synthetic lines in the format of the AIT files, not with the real files: the rules forbid
   uploading real data and personal information.

---

## Türkçe özet

Phantom Core, sentetik güvenlik olaylarını okuyan, eklentilerle analiz eden, ilişkili bulguları olay
zincirlerinde birleştiren ve her bulguya **açıklanabilir, tekrar üretilebilir** bir risk puanı veren bir
platform. Sonuçlar REST API, web paneli ve JSON / CSV / PDF rapor olarak alınır.

- **Puan sekiz isimli katkıdan oluşur;** her katkı puanı neden oynattığını söyler.
- **Her çalıştırmanın bir parmak izi vardır:** veri, konfigürasyon, kural seti, kod ve taban çizgisi.
- **Dokuz kural (P-1 … P-9),** MITRE ATT&CK eşlemesiyle; yeni kural çekirdeğe dokunmadan eklenir.
- **100 bin olay yaklaşık 7 saniye;** 20 farklı tohumda gömülü 4 saldırının 4'ü de bulundu, 100 bin olayda
  ortalama 3,2 yanlış alarm.
- **PostgreSQL, Docker, Prometheus ve Grafana** desteği isteğe bağlıdır; varsayılan kurulum tek bir SQLite
  dosyasıyla çalışır.

```bash
pip install -e ".[dev]"
phantom-core --db phantom.db analyze data/samples/acceptance.csv
phantom-core --db phantom.db serve      # panel: http://127.0.0.1:8000/dashboard
```

Yarışma rehberinin her maddesi ve kanıtının yeri: [DELIVERY.md](DELIVERY.md).

---

## Licence

MIT, see [LICENSE](LICENSE).
