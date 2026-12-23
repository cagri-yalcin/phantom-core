# ARCHITECTURE: Phantom Core

Written in phase 02 (2026-12-21) and extended with every version. Read [REQUIREMENTS.md](REQUIREMENTS.md) first.

---

## 1. What the architecture is for

Two requirements decide it:

- **US-06 / FR-2.1:** a new analysis plugin can be added without changing core code.
- **FR-5.2:** changing the database does not affect the core.

These are not "nice to have"; they are requirements whose **acceptance is shown by git diff**. So the
architecture has to give this separation as a **structural guarantee**, not as a convention.

---

## 2. Two alternatives and the decision

### Alternative A: classic layers

```
api/  →  services/  →  repositories/  →  sqlite
```

Every layer imports the one below it directly.

| | |
|---|---|
| **Advantage** | Few files, little abstraction, a quick start; easy to read for a small team |
| **Risk** | `services` imports `repositories.sqlite` directly, so moving to PostgreSQL touches the service layer (breaks FR-5.2). The core imports plugins as concrete modules, so a new plugin needs a change in `engine.py` (breaks US-06) |
| **Cost** | Lowest at the start; the cost of change grows with every new plugin or database |
| **Testing** | Service tests need a real database; unit tests become slow |

### Alternative B: hexagonal (ports & adapters)

```
            ┌───────────── adapters (outside) ───────────┐
   CSV/JSON │                                            │ FastAPI
   SQLite   │   ports (Protocol)  ←  core  →  domain     │ JSON/CSV report
            └────────────────────────────────────────────┘
```

`domain` and `core` know only the `Protocol` types under `ports`. Every concrete implementation (file reader,
SQLite, HTTP, report writer) is an adapter, and dependencies point **inwards**.

| | |
|---|---|
| **Advantage** | Adding a plugin does not change the core; that is a result of the structure, not of discipline. Two import formats and two databases are only adapters. Unit tests run with in-memory fakes and no database |
| **Risk** | More files and one level of indirection; dependencies have to be wired somewhere (composition root); may look like too much engineering for a small project |
| **Cost** | About one extra day at the start (ports and wiring); afterwards a constant cost per adapter |
| **Testing** | Core tests need no infrastructure; integration tests are for the adapters only |

### Alternative C: event-driven pipeline (message queue), *rejected*

Every stage (ingest / analyze / correlate / risk) is a separate consumer with a broker between them.

**Why it was rejected:** distributed operation is **out of scope** in the requirements (section 6). A broker
(Redis/RabbitMQ) breaks "installation in 3 commands" (NFR-4) and adds a service to CI. The requirement for
asynchronous work is only that an API request is not blocked (FR-8.1), and that needs no broker.

### ADR-1: the decision is **alternative B (hexagonal)**

**Reason.** Two acceptance criteria of the project are directly about the direction of dependencies (US-06,
FR-5.2). In a layered architecture they hold only as long as developers pay attention, and one import line can break
them silently. In a hexagonal architecture "the core does not import adapters" can be enforced by a test
(`tests/unit/test_dependency_boundaries.py`: no adapter module may appear in the import graph of
`phantom_core.domain` and `phantom_core.core`).

**The price.** The number of files and one level of indirection. The extensions in the requirements (EK-5, EK-6) add
two more adapters, which pays it back.

---

## 3. Components

```mermaid
flowchart LR
    subgraph adapters_in["Input adapters"]
        CSV[CsvEventSource]
        JSON[JsonEventSource]
        AIT[SshdAuthLogSource · EK-6]
    end

    subgraph core["Core · knows no infrastructure"]
        ENG[AnalysisEngine]
        COL[DataCollector<br/>validate · normalise · remove duplicates]
        PM[PluginManager]
        COR[CorrelationEngine<br/>event graph]
        RSK[RiskEngine<br/>scoring by contribution]
        FP[RunFingerprint · EK-3]
    end

    subgraph domain["Domain · pure types"]
        MODELS[Event · Finding · Incident<br/>Contribution · RiskScore · RunMeta]
    end

    subgraph plugins["Analysis plugins"]
        P1[failed_login_threshold]
        P2[post_access_activity]
        PN[… a new plugin]
    end

    subgraph adapters_out["Output adapters"]
        DB[(Repository<br/>SQLite / PostgreSQL)]
        REP[Json/Csv/Pdf report]
        API[FastAPI · /api/v1]
        JOB[AsyncioJobQueue]
        MET[/metrics · EK-25]
    end

    CSV --> COL
    JSON --> COL
    AIT --> COL
    COL --> ENG
    ENG --> PM --> plugins
    plugins --> ENG
    ENG --> COR --> RSK --> ENG
    ENG --> FP
    ENG --> DB
    ENG --> REP
    API --> JOB --> ENG
    API --> MET
    core -.uses.-> domain
```

**How to read it:** the direction of an arrow is the direction of a dependency. No `import` leads out of the `core` and
`domain` boxes; adapters import the inside, never the other way round.

### 3.1 Who is responsible for what

| Module | Package | Responsibility | Depends on |
|---|---|---|---|
| Domain | `phantom_core.domain` | Immutable data types and domain errors | stdlib only |
| Ports | `phantom_core.ports` | `Protocol` interfaces | `domain` only |
| Core Engine | `phantom_core.core.engine` | Runs the flow, passes on state and errors | `domain`, `ports` |
| Data Collector | `phantom_core.ingest.collector` | Schema and type checks, normalisation, removing duplicates | `domain`, `ports` |
| Readers (adapter) | `phantom_core.ingest.readers` | Reads CSV/JSON, registry of formats (`source_for`) | `ports` |
| sshd adapter | `phantom_core.ingest.syslog_auth` | Turns raw `auth.log` lines into contract records (ADR-12) | `ports`, stdlib |
| Plugin Manager | `phantom_core.plugins.manager` | Finds plugins and selects them from the configuration | `ports` |
| Correlation | `phantom_core.correlate.graph` | Event graph, components, chain patterns | `domain` |
| Risk | `phantom_core.risk.model` | Contributions, saturation, reasons | `domain` |
| Persist | `phantom_core.persist.repository` | Repository, shared SQL and schema (ADR-18) | `ports` |
| Database | `phantom_core.persist.database` | Differences between SQLite and PostgreSQL: connection, write lock, types | `sqlite3`, optional `psycopg` |
| Report | `phantom_core.report` | Writes JSON, CSV, PDF and the ATT&CK layer | `domain`, `ports` |
| API | `phantom_core.api` | HTTP paths, starting jobs, mapping errors | `ports`, FastAPI |
| Observability | `phantom_core.observability` | Structured log with `run_id`, metrics (ADR-19) | stdlib |
| Audit log | `phantom_core.domain.audit`, `phantom_core.persist.audit` | The chain and its check (pure); storing it in the caller's transaction (ADR-20) | stdlib; `persist.database` |

---

## 4. Data model

### 4.1 Domain types

```python
@dataclass(frozen=True, slots=True)
class Event:
    event_id: str
    timestamp: datetime      # tz-aware, UTC
    source: str
    asset_id: str
    event_type: str
    severity: int            # 0-4
    actor: str

@dataclass(frozen=True, slots=True)
class RejectedRecord:
    line_no: int
    raw: Mapping[str, str]
    reasons: tuple[str, ...]      # several violations are reported at once

@dataclass(frozen=True, slots=True)
class Contribution:
    name: str                # "severity_base", "volume", ...
    value: float             # signed; may be negative
    weight: float
    inputs: Mapping[str, float | str]
    reason: str              # built from a template, deterministic

@dataclass(frozen=True, slots=True)
class RiskScore:
    raw: float               # sum of the contributions (before saturation)
    score: float             # 0-100
    level: str               # info | low | medium | high | critical
    contributions: tuple[Contribution, ...]

@dataclass(frozen=True, slots=True)
class Finding:
    finding_id: str          # derived from the content, not from the run
    rule_id: str
    plugin: str
    title: str
    evidence: tuple[str, ...]        # event_ids, sorted
    incident_id: str | None
    risk: RiskScore

@dataclass(frozen=True, slots=True)
class Incident:
    incident_id: str
    actors: frozenset[str]
    assets: frozenset[str]
    started_at: datetime
    ended_at: datetime
    stages: tuple[str, ...]          # recon_access | access | post_access
    event_ids: tuple[str, ...]
```

**Why `finding_id` does not depend on the run:** `sha256(rule_id | "\x00".join(sorted(evidence)))[:16]`. The same data
gives the same id for a finding. That keeps records from multiplying when the analysis runs again (AC-6) and makes it
possible to compare two runs (US-08).

### 4.2 Database schema

```sql
CREATE TABLE runs (
    run_id          TEXT PRIMARY KEY,
    fingerprint     TEXT NOT NULL UNIQUE,
    created_at      TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN
                      ('queued','running','completed','failed')),
    data_hash       TEXT NOT NULL,
    config_hash     TEXT NOT NULL,
    ruleset_version TEXT NOT NULL,
    code_version    TEXT NOT NULL,
    reference_time  TEXT,
    valid_count     INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    invalid_count   INTEGER NOT NULL DEFAULT 0,
    error_code      TEXT,
    error_message   TEXT
);

CREATE TABLE events (
    run_id     TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    event_id   TEXT NOT NULL,
    timestamp  TEXT NOT NULL,
    source     TEXT NOT NULL,
    asset_id   TEXT NOT NULL,
    event_type TEXT NOT NULL,
    severity   INTEGER NOT NULL CHECK (severity BETWEEN 0 AND 4),
    actor      TEXT NOT NULL,
    PRIMARY KEY (run_id, event_id)
);
CREATE INDEX idx_events_actor_time ON events(run_id, actor, timestamp);
CREATE INDEX idx_events_asset_time ON events(run_id, asset_id, timestamp);

CREATE TABLE rejected_records (
    run_id   TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    line_no  INTEGER NOT NULL,
    raw      TEXT NOT NULL,
    reasons  TEXT NOT NULL,
    PRIMARY KEY (run_id, line_no)
);

CREATE TABLE incidents (
    run_id      TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    incident_id TEXT NOT NULL,
    actors      TEXT NOT NULL,
    assets      TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    ended_at    TEXT NOT NULL,
    stages      TEXT NOT NULL,
    PRIMARY KEY (run_id, incident_id)
);

CREATE TABLE findings (
    run_id         TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    finding_id     TEXT NOT NULL,
    incident_id    TEXT,
    rule_id        TEXT NOT NULL,
    plugin         TEXT NOT NULL,
    title          TEXT NOT NULL,
    level          TEXT NOT NULL,
    score          REAL NOT NULL CHECK (score BETWEEN 0 AND 100),
    raw_score      REAL NOT NULL,
    PRIMARY KEY (run_id, finding_id)
);

CREATE TABLE finding_evidence (
    run_id     TEXT NOT NULL,
    finding_id TEXT NOT NULL,
    event_id   TEXT NOT NULL,
    position   INTEGER NOT NULL,
    PRIMARY KEY (run_id, finding_id, event_id),
    FOREIGN KEY (run_id, finding_id) REFERENCES findings(run_id, finding_id)
        ON DELETE CASCADE
);

CREATE TABLE contributions (
    run_id     TEXT NOT NULL,
    finding_id TEXT NOT NULL,
    name       TEXT NOT NULL,
    value      REAL NOT NULL,
    weight     REAL NOT NULL,
    inputs     TEXT NOT NULL,
    reason     TEXT NOT NULL,
    PRIMARY KEY (run_id, finding_id, name),
    FOREIGN KEY (run_id, finding_id) REFERENCES findings(run_id, finding_id)
        ON DELETE CASCADE
);

CREATE TABLE plugin_runs (
    run_id      TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    plugin      TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('ok','failed','skipped')),
    duration_ms INTEGER NOT NULL DEFAULT 0,
    findings    INTEGER NOT NULL DEFAULT 0,
    error       TEXT,
    PRIMARY KEY (run_id, plugin)
);

-- Baseline: running statistics by Welford (for EK-2)
CREATE TABLE baselines (
    scope TEXT NOT NULL,          -- 'actor_asset' | 'asset' | 'actor'
    key   TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    n     INTEGER NOT NULL,
    mean  REAL NOT NULL,
    m2    REAL NOT NULL,
    PRIMARY KEY (scope, key, rule_id)
);

-- Who did what (ADR-20). No statement in the code changes or removes a row.
CREATE TABLE audit_log (
    seq      INTEGER PRIMARY KEY,   -- 1, 2, 3, ... without a gap
    at       TEXT NOT NULL,
    actor    TEXT NOT NULL,         -- 'name (key id)', 'local', 'cli' or 'unknown'
    action   TEXT NOT NULL,
    target   TEXT NOT NULL,
    detail   TEXT NOT NULL,         -- JSON, hashed as the exact text
    previous TEXT NOT NULL UNIQUE,  -- digest of entry seq - 1
    digest   TEXT NOT NULL          -- SHA-256 over all fields above
);

CREATE TABLE schema_version (version INTEGER NOT NULL);
```

**Repeat check (FR-5.3).** `runs.fingerprint` has a `UNIQUE` constraint. A second run with the same fingerprint opens no
new row; the existing `run_id` is returned and the findings are written to the same keys. The number of records stays the
same.

---

## 5. Data flow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant Q as JobQueue
    participant E as AnalysisEngine
    participant D as DataCollector
    participant P as Plugins
    participant R as Correlation+Risk
    participant S as Repository

    C->>A: POST /api/v1/analyses
    A->>S: create the run (status=queued)
    A->>Q: put the job in the queue
    A-->>C: 202 {run_id, status:queued}
    Q->>E: run(run_id)
    E->>S: status=running
    E->>D: read + validate + normalise + remove duplicates
    D-->>E: valid events, duplicates, rejected records
    E->>S: write events and rejected records
    E->>P: run every plugin in isolation
    P-->>E: findings (a failing plugin is marked)
    E->>R: event graph → incident → score from contributions
    R-->>E: scored findings
    E->>S: write incident, finding, evidence, contribution
    E->>S: status=completed + counts + fingerprint
    C->>A: GET /api/v1/analyses/{run_id}/findings
    A->>S: query
    A-->>C: 200 findings + reasons
```

**When something goes wrong.** A plugin error does not stop the flow (`plugin_runs.status='failed'`). Invalid data does not
stop it either (`rejected_records`). Only if the source cannot be read or the storage fails does the run become `failed`,
with an `error_code`.

---

## 6. Correlation (EK-1)

### 6.1 Why a graph and not grouping by one field

`groupby(actor, asset)` sees one dimension of a relation. But:

- **Lateral movement** is the same `actor` on **different** `asset_id`s: grouped by asset it breaks into separate findings.
- **Password spraying** is the same `asset_id` with **different** `actor`s: grouped by actor, everyone stays under the
  threshold and nothing shows.

The graph holds both kinds of edge at once, so both patterns appear in one structure.

### 6.2 How it is built

- **Node:** a validated event.
- **Actor edge:** `|t_i − t_j| ≤ W` **and** `actor_i = actor_j`.
- **Asset edge:** `|t_i − t_j| ≤ W` **and** `asset_i = asset_j` **and** both events are in the `recon_access` stage (a
  failed login). See ADR-9.
- **Component:** connected components by union-find → `Incident`.

**Complexity.** The naive way is O(n²). The implementation sorts events into buckets by `actor` and `asset_id`, sorts each
bucket by time and links neighbours in a sliding window: **O(n log n)**. The full graph is never built; only the union-find
structure is kept.

**Determinism.** Events are processed in the order `(timestamp, event_id)`, and a component is represented by its smallest
`event_id`. `incident_id` therefore does not change from run to run: the iteration order of sets and dictionaries cannot
enter the result.

### ADR-9: asset edges only between failed logins

**Problem.** The first design linked **every** pair of events that shared an asset within the window. Neither the 7-row example
nor the scenario library showed anything wrong. In the benchmark with 100 thousand events, a busy server always has another
event within a few seconds, so the whole environment was chained into **one incident of 91,415 events**. Every finding
inherited the stage depth of that incident, `chain_depth` was +20 everywhere, and 370 of 606 findings came out as `high`.

**Decision.** Only one pattern needs a link between actors through an asset: password spraying, which is failed logins.
Lateral movement and the compromise chain are events of one actor, and the actor edge already links them.

**Result.** The largest incident went from 91,415 events to 64-95 (5 different seeds).

**Price.** Successful sessions of different actors on the same machine are no longer related. Two separate accounts working on
one machine at the same time do not appear as one incident.

### 6.3 Stages

| Stage | Event types (from the configuration) |
|---|---|
| `recon_access` | `login_failed` |
| `access` | `login_success` |
| `post_access` | `file_changed`, `error`, `privilege_change` |

### 6.4 Patterns

| Code | Pattern | Condition | Origin |
|---|---|---|---|
| P-1 | Burst of failed logins | same actor + asset, ≥3 `login_failed` in ≤5 min | **minimum rule of the guide**, plugin `failed_login_threshold` |
| P-2 | Lateral movement | same actor, `access` to **≥3 different assets that are rare for this actor within 10 min** (ADR-10) | EK-1 |
| P-3 | Password spraying | same asset, ≥N different actors with `login_failed` | EK-1 |
| P-4 | Successful compromise chain | same actor: `recon_access`+ → `access` → `post_access`, in order of time | EK-1 |
| P-5 | Activity after access | same actor + asset: ≥3 `file_changed` / `privilege_change` / `error` in the window, at least one with severity ≥3 | plugin `post_access_activity` |
| P-6 | Sustained pressure | same actor + asset, ≥15 `login_failed` in 2 hours | EK-7, plugin `sustained_pressure` |
| P-7 | Spray across the fleet | ≥8 different actors, ≥2 assets with `login_failed` in the window; shared terminals are suppressed | EK-7 |
| P-8 | Total pressure on one account | same actor, ≥15 `login_failed` in 2 hours, ≥2 assets; left to P-6 if one asset alone is enough for P-6 | EK-20, plugin `account_pressure` |
| P-9 | Slow spray | same asset, ≥12 different actors who fail within 2 hours and do not get in within 5 min either; left to P-3 if it is fast enough for P-3 | EK-20, plugin `slow_spray` |

P-1 is the minimum function, so it is implemented **as a plugin** and not inside the correlator: otherwise the same rule would
exist in two places and one of them would silently go stale. The correlator produces only the patterns that need the graph (P-2,
P-3, P-4, P-7).

P-5 differs from P-4 in that it does not look for failed logins first: an actor who enters with valid credentials does not
trigger P-4, but does trigger P-5.

### ADR-10: lateral movement is defined by novelty

**Problem.** The first P-2 counted different assets in all of the analysed data. On a realistic day almost every user logs in to the
2-3 machines they are used to, and the benchmark gave **598 false alarms**. Adding a time window was not enough and made it
**1,461**: busy users go back and forth between their usual machines within minutes.

**Decision.** What sets lateral movement apart is neither speed nor breadth but **novelty**. An intruder reaches machines once; a user
returns to the same machines dozens of times. An asset counts only if this actor accessed it at most 2 times in the analysed data, and
the rule fires when ≥3 such assets are reached within 10 minutes. Novelty is computed from the input itself, so the rule stays a pure
function of its data (there is no stored history).

**Result.** False alarms of P-2 went from 598 to 0. The planted attacker was caught with every one of the 20 seeds.

**Known limit.** Novelty is judged only within the analysed data. Judging it across runs would need a history of first sightings, which
depends on the baseline store that is off by default (ADR-7).

---

## 7. Risk (EK-2)

### 7.1 Contributions

Finding `F`, evidence events `E` (|E| = n), rule threshold `thr`, reference time `T₀`.

| # | Contribution | Formula | Sign | Why |
|---|---|---|---|---|
| 1 | `severity_base` | `w₁ · max(sev)/4` | + | The worst event sets the base |
| 1b | `rule_prior` | `min(w, prior[rule_id])` (from the configuration, 0-25) | + | How serious the pattern itself is; see ADR-11 |
| 2 | `volume` | `w₂ · min(1, ln(1+n/thr) / ln(1+V))` | + | Going from 3 to 6 means more than going from 300 to 600; logarithmic |
| 3 | `velocity` | `w₃ · min(1, rate/R)`, `rate = n/max(span_min,1)` | + | 3 attempts in 10 seconds are not 3 attempts in 5 minutes (automation) |
| 4 | `asset_criticality` | `w₄ · (crit(asset) − 0.5) · 2` | ± | An asset that is not listed is neutral (Q-4) |
| 5 | `chain_depth` | `w₅ · (stages − 1)/(S_max − 1)` | + | An incident with several stages is a sign of a real breach |
| 6 | `baseline_deviation` | `w₆ · tanh(z/3)`, `z = (n − μ)/max(σ,1)` | ± | 5 attempts on a server that never sees failed logins weigh more than 5 on a kiosk |
| 7 | `recency_decay` | `−w₇ · (1 − e^(−Δt/H))` | − | An old finding loses priority; `Δt = T₀ − ended_at` |

Without a baseline, contribution 6 is 0 and its reason says *"no baseline available"*: not silently zero, but **openly** zero.

### ADR-11: a prior for the pattern (the eighth contribution)

**Problem.** The model was blind to the rule. Severity is assigned per event by the source, and a successful login has severity 1
everywhere. In the benchmark the lateral movement finding of the real attacker came **last with 27.88 points**; even an ordinary user
who mistyped a password three times (51.88) was above it.

**Decision.** A configured `rule_prior` contribution per rule (0-25): P-1 0, P-5 5, P-3 10, P-6 10, P-7 15, P-8 15, P-9 15, P-2 20, P-4 25.
P-1 stayed at 0 because it is the contract rule, so the published worked example (55.46) did not change.

**Result.** Lateral movement 27.88 → 53.76. The full compromise chain 73.04 → 84.53 (`critical`). With 16 of 20 seeds every real attack is
above every false alarm.

**Where we stopped on purpose.** With seed 2, a false P-3 exactly on the threshold (5 actors) that could not be suppressed came out above
two real attacks. The priors could have been moved further to fix that; they were not. From that point on it would have been tuning to data
we generate ourselves. The measurement is reported as it is (TEST_REPORT section 9).

### 7.2 Bounding: saturation

```
S = max(0, Σ cᵢ)
score = 100 · (1 − e^(−S/τ))
```

| Property | Consequence | Checked by |
|---|---|---|
| Rises monotonically with `S` | The order is always kept | `scripts/risk_scale_check.py` |
| `0 ≤ score ≤ 100` | The required range holds | the same script |
| The ceiling is not reached in practice | The largest positive sum of the current contributions is `S_max = 125` (100 before ADR-11), which gives `93.78` | the same script |

**A correction (2026-12-21).** The first draft of this section said "the function is asymptotic, it never reaches 100, so two different `S` never
get the same score". Running the script showed that this is **false in float64**: with `τ = 45` the score is exactly `100.0` from `S ≈ 1685` on.
The claim is true in mathematics and false in floating point. The right statement is:

> The order is kept for `S < 1685`. The largest positive sum of the current contributions is `S_max = 125`, so no realistic finding comes near that
> limit. If contributions added later push the sum above 1685, `τ` has to be set again.

Recorded in `AI_USAGE_LOG.md` as AIL-005.

**Why `τ = 45`.** With the first set of contributions `S_max = 100` gave `89.16` points, and the gap of about 11 points at the top was left on purpose
so that a new contribution would not force a new scale. The pattern prior of ADR-11 used exactly that gap: `S_max = 125` → `93.78` with τ unchanged.
`τ = 60` was tried as an alternative; `S_max` gave `81.1`, which made the `critical` threshold (80) almost unreachable.

**ADR-2: saturation instead of clipping.** With `min(S, 100)`, 10 failed logins and 500 failed logins both get 100 points and the analyst's order of work is
gone. That contradicts the idea of the project directly. Saturation covers the same range without losing the order. *Price:* less resolution at the top (the
difference between 90 and 95 is not a small difference in `S`). That is intended: at the top the distinction no longer changes what anyone does; what matters
is that 40 and 70 are far apart.

### 7.3 Determinism (NFR-2)

- The reference time `T₀` is derived from the data (time of the latest event) or given with `--now`. **The wall clock does not enter scoring.**
- Contributions are a pure function: `score(events, config, T₀)`.
- The order of floating-point addition is fixed (contributions are added in a fixed order).
- Reports round to 2 decimals; the database keeps full precision for sorting.

### ADR-7: learning a baseline is off by default

**Problem.** `baseline_deviation` reads a learned state from the database. With learning on, the first run writes the baseline and the second one reads it, so
**the same data and settings give a different score**. That contradicts NFR-1 (repeatability) and AC-6 (running again). The contradiction appeared while writing
the test that runs twice; it had been missed in the design.

**Rejected.** "Keep the baseline out of the fingerprint, the difference is small anyway." A score that changes without an explanation is the exact opposite of what
this project is for.

**Decision.**
1. `risk.baseline.enabled` is `false` by default. When off, the contribution is a **declared zero**: its reason says that there is no baseline, it is not skipped
   silently. The run is a pure function of its input.
2. When on, a digest of the baseline table (`baseline_state`) becomes the **fifth part** of the fingerprint. A run after learning has a different fingerprint, so it
   counts honestly as **a new run** and not as a repetition, and `runs diff` names `baseline_state` as the cause.

**Price.** The baseline is switched off in the default flow, and the user has to turn it on deliberately. Accepted, because a score that changes silently does more harm
than a feature that is missing.

**Evidence.** `tests/e2e/test_acceptance.py::test_acceptance_rerun_idempotent` runs the same file twice and the same data once as JSON; all three give the same `run_id`,
fingerprint and scores, and the number of rows does not change.

### 7.4 Worked example: E01-E03 of the guide

Input: 3 × `login_failed`, `severity = 2`, `actor = u1`, `asset = LAB-01` (criticality 0.8), from 10:00 to 10:02 (span 2 min), threshold 3. The incident also holds E04
(`login_success`), so there are 2 stages. No baseline. Reference time = 11:00 (the latest event, E05); the newest evidence is E03 at 10:02, so its age is **58 minutes**.

| Contribution | Value | Reason |
|---|---:|---|
| `severity_base` | +12.50 | Highest severity 2 of 4 |
| `rule_prior` | +0.00 | P-1 is the contract rule, no prior |
| `volume` | +5.78 | 3 events, threshold 3: exactly on the threshold |
| `velocity` | +2.25 | 1.50 events/min, below the automation reference (10/min) |
| `asset_criticality` | +6.00 | LAB-01 has criticality 0.80 (above neutral) |
| `chain_depth` | +10.00 | 2 of 3 stages: failed logins + successful login |
| `baseline_deviation` | +0.00 | No baseline for this actor + asset |
| `recency_decay` | −0.13 | The evidence is 0.97 hours old (half-life 72 hours) |
| **S (sum)** | **+36.397935** | |
| **Score** | **55.46** | `100 · (1 − e^(−36.397935/45))` → level `medium` |

These numbers come from two independent places that have to agree: `python scripts/risk_scale_check.py` (the formulas written by hand) and `ExplainableRiskModel` (the
production code). The first draft assumed an age of 1 hour and gave −0.14 for `recency_decay`; running the production code showed that the real age is 58 minutes, and the
table was corrected. The scenario is fixed in `tests/e2e/test_acceptance.py::test_acceptance_risk`.

**Why `medium` is right:** three failed logins followed by a successful one can also be a user who struggles to remember a password. `high` would raise the cost of false
alarms. If the same actor goes on to further machines, P-2 (lateral movement) produces a separate finding with its own score.

### 7.5 Thresholds of the levels (from the configuration)

| Score | Level |
|---|---|
| < 20 | `info` |
| 20-39 | `low` |
| 40-59 | `medium` |
| 60-79 | `high` |
| ≥ 80 | `critical` |

---

## 8. Plugin interface

```python
class AnalysisPlugin(Protocol):
    plugin_id: str
    rule_ids: tuple[str, ...]
    version: str

    def configure(self, settings: Mapping[str, object]) -> None: ...

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]: ...
```

**The contract (enforced by the conformance tests, EK-5):**

1. **Deterministic:** same input, same output, order included.
2. **Pure:** it does not change the input sequence or the `Event` objects (the types are `frozen`).
3. **Evidence:** every `Finding` carries only `event_id`s that are in the input.
4. **Empty input:** an empty result, not an exception.
5. **Isolated:** an exception in a plugin does not bring down the caller; `PluginManager` catches it and writes `failed` to `plugin_runs`.
6. **Independent of the core:** a plugin imports only `domain` and `ports`.

Rules without Python: section 13.11.

**Discovery.** Modules under `plugins/` are scanned and the entry point group `phantom_core.plugins` is read; the active plugins are selected from the list in
`config/default.yaml`. Adding a plugin is one file and one line of configuration. The core does not change (US-06).

---

## 9. REST API

Base path: `/api/v1`. The full list of paths is in the [README](README.md#rest-api).

| Method | Path | Answer |
|---|---|---|
| `POST` | `/analyses` | `202` `{run_id, status}` |
| `GET` | `/analyses/{run_id}` | `200` state + counts + fingerprint |
| `GET` | `/analyses/{run_id}/findings` | `200` findings (filters `min_score`, `level`) |
| `GET` | `/analyses/{run_id}/incidents` | `200` incidents |
| `GET` | `/analyses/{run_id}/report?format=json\|csv` | `200` report |
| `GET` | `/runs` | `200` history of runs |
| `GET` | `/runs/diff?a=&b=` | `200` the difference and its cause (EK-3) |
| `GET` | `/health` | `200` `{status, schema_version, code_version}` |
| `GET` | `/sources` | `200` event files in the allowed folders |
| `GET` | `/audit`, `/audit/verify?anchor=` | `200` the audit log and the state of its chain (admin, ADR-20) |

### 9.1 Example request

```json
POST /api/v1/analyses
{
  "source": { "type": "csv", "path": "data/samples/acceptance.csv" },
  "config_overrides": { "correlation.window_seconds": 300 }
}
```

### 9.2 Error contract (FR-7.6)

```json
{ "error_code": "VALIDATION_ERROR", "message": "...", "details": {...}, "run_id": null }
```

| `error_code` | HTTP | Meaning |
|---|---|---|
| `VALIDATION_ERROR` | 400, 422 | The request does not match the contract: 422 when a field is wrong (`details.problems` says where and why, without repeating what was sent), 400 when the body cannot be read or a value makes no sense |
| `HOST_NOT_ALLOWED` | 400 | The Host header is not in `api.allowed_hosts` (DNS rebinding) |
| `OVERRIDE_NOT_ALLOWED` | 400 | `config_overrides` asks for a setting that is not on the allowed list, or a value out of range |
| `AUTH_REQUIRED` | 401 | No key, or an invalid one (ADR-13) |
| `ROLE_FORBIDDEN` | 403 | The role of the key is not enough (ADR-13) |
| `SOURCE_FORBIDDEN` | 403 | The path is outside the allowed folders (ADR-8) |
| `RUN_NOT_FOUND` | 404 | There is no such `run_id` |
| `NOT_FOUND`, `METHOD_NOT_ALLOWED` | 404, 405 | There is no such path, or not with this method |
| `UNSUPPORTED_FORMAT` | 415 | `source.type` is not supported |
| `SOURCE_UNREADABLE` | 422 | The file could not be read or parsed |
| `STORAGE_ERROR` | 503 | The database cannot be reached |
| `INTERNAL_ERROR` | 500 | An unexpected error (found in the log by `run_id`) |

**A plugin error is not an HTTP error.** The analysis completes and the plugin appears as `failed` under `plugin_runs` in the report. One rule that crashes must not hide the
findings of the others.

---

## 10. Asynchronous work

**ADR-3: an `asyncio` job queue inside the process.**

*Alternative:* Celery + Redis. *Why it was rejected:* an external broker breaks NFR-4 (installation in 3 commands) and makes CI depend on a service, and distributed operation is
out of scope. *Decision:* `asyncio.Queue` with a limited number of workers. The state of a job is kept **in the database**, not in memory: `queued` and `running` jobs stay visible
after a restart, and on start-up jobs left in `running` are marked `failed` (orphan recovery). *Price:* the limit of one process. That is enough, because the requirement is "do not
block"; if scaling is needed, a Celery adapter goes behind the `JobQueue` port.

---

## 11. Fingerprint of a run (EK-3)

```
fingerprint = sha256(
    data_hash | config_hash | ruleset_version | code_version | baseline_state
)
```

| Part | Where it comes from |
|---|---|
| `data_hash` | Hash of the canonical form of the normalised events (without file name and row order) |
| `config_hash` | Hash of the canonical JSON of the active configuration |
| `ruleset_version` | List of `plugin_id@version` of the active plugins |
| `code_version` | Version of the package |
| `baseline_state` | Digest of the learned baseline table; the constant `disabled` while learning is off (ADR-7) |

`data_hash` depends neither on the file name nor on the order of the rows: the same set of events in another order gives the same hash. "The same data" is thereby defined formally.

`runs diff A B` shows findings that were added, removed or changed their score, **and** which part of the fingerprint differs. "Why did the score change?" is answered by a record, not
a guess.

---

## 12. Configuration

The single source of truth is [`config/default.yaml`](config/default.yaml). The excerpt below comes from that file, and `tests/unit/test_docs_match_behaviour.py` checks that every value is
the same as there; if this block goes stale, CI fails.

```yaml
# config/default.yaml (excerpt)
correlation:
  window_seconds: 300
  failed_login_threshold: 3
  spray_distinct_actors: 5
  spray_fleet_distinct_actors: 8
  spray_fleet_distinct_assets: 2
  spray_benign_success_ratio: 0.6
  lateral_distinct_assets: 3
  lateral_window_seconds: 600
  lateral_rare_max_accesses: 2
  sustained_window_seconds: 7200
  sustained_threshold: 15
  slow_spray_distinct_actors: 12
  stages:
    recon_access: [login_failed]
    access: [login_success]
    post_access: [file_changed, error, privilege_change]
risk:
  tau: 45.0
  volume_reference: 10
  rate_reference_per_min: 10.0
  recency_half_life_hours: 72
  max_stages: 3
  rule_priors: {P-1: 0, P-2: 20, P-3: 10, P-4: 25, P-5: 5, P-6: 10, P-7: 15, P-8: 15, P-9: 15}
  weights: {severity_base: 25.0, rule_prior: 25.0, volume: 20.0, velocity: 15.0, asset_criticality: 10.0,
    chain_depth: 20.0, baseline_deviation: 10.0, recency_decay: 10.0}
  levels: {low: 20, medium: 40, high: 60, critical: 80}
plugins:
  enabled: [failed_login_threshold, post_access_activity, sustained_pressure, account_pressure, slow_spray]
api:
  allowed_source_dirs: [data]
```

No threshold is a constant in code (FR-3.5). The configuration enters the fingerprint through `config_hash`: changing a setting changes the result, and the change can be traced.

---

## 13. Dependency boundaries enforced by tests

`tests/unit/test_dependency_boundaries.py`:

1. The import graph of `phantom_core.domain` holds only the stdlib.
2. The graphs of `phantom_core.core`, `phantom_core.correlate` and `phantom_core.risk` do **not** hold `persist`, `api` or `report`.
3. The import graph of every active plugin stays within `domain` and `ports`.

These three tests turn the reason for ADR-1 from a claim into evidence.

---

## 13.1 Web panel (v0.5.0)

The panel is **one more adapter** beside the API: it does not touch the core and only calls the REST paths. There is no build step, framework or CDN; three static files
(`api/static/index.html`, `app.js`, `style.css`) are part of the package and served by FastAPI.

| Screen | Source |
|---|---|
| List of runs and their counts | `GET /runs` |
| Cards for records / valid / duplicate / invalid | `GET /analyses/{id}/report?format=json` |
| Table of findings (ordered by score) | `GET /analyses/{id}/findings` |
| **Why this score**: a signed bar chart of 8 contributions | the same path, field `contributions` |
| Incidents and their stages | `GET /analyses/{id}/incidents` |
| Difference between two runs and **its cause** | `GET /runs/diff` |
| File picker for a new analysis | `GET /sources` |
| Detection rules (v0.22.0) | `GET /plugins` |
| Audit log and its state (v0.22.0) | `GET /audit`, `GET /audit/verify` |

The panel exists to make the idea of the project visible: contribution bars are drawn on both sides of zero, so a negative one such as `recency_decay` visibly pulls the score **down**.

### ADR-8: an allow-list for source files

**Problem.** Up to v0.4.0 the API read any path named in the request. For a local service used from the command line that was acceptable, and SECURITY.md listed it as a limitation. The panel
changed that: any page open in the browser could now trigger the analysis form.

**Rejected.** "The panel is local anyway." Being local does not mean that a browser cannot be used to reach it.

**Decision.** `api.allowed_source_dirs` (default `data`). The path is resolved with `Path.resolve()` first and then checked for being under one of the allowed roots, which catches `../` and
symbolic links that lead outside. A path outside gives `SOURCE_FORBIDDEN` (403), a missing file inside gives `SOURCE_UNREADABLE` (422): "forbidden" and "missing" are different things.

**Price.** A file has to be put into an allowed folder before it can be analysed.

---

## 13.2 Raw log adapter (v0.7.0)

The only data link in the guide is the AIT Log Data Set, whose servers write a plain syslog `auth.log`. That format is not the contract of seven fields. There were two ways: teach the core a new
format, or translate the format into the contract at the edge. The first one breaks ADR-1. The adapter does the second, and the records it produces go through **the same** `DataCollector` validation
as CSV and JSON, so even a wrong record from the adapter cannot enter the core; it is rejected with the reason.

```mermaid
flowchart LR
    L[auth.log] --> A[SshdAuthLogSource] -->|RawRecord| C[DataCollector] --> E[AnalysisEngine]
    F[CSV / JSON] --> R[readers] -->|RawRecord| C
```

| Line | `event_type` | `severity` |
|---|---|---|
| `Failed password for <user>` | `login_failed` | 2 |
| `Failed password for invalid user <user>` | `login_failed` | 3 |
| `Accepted ... for <user>` | `login_success` | 1 |
| `sudo: <user> : ... COMMAND=` | `privilege_change` | 3 |

Lines such as `Invalid user`, `pam_unix` and `Connection closed` are skipped on purpose: each repeats one of the lines above, and counting them would count every failure twice. `event_id` is derived from
the SHA-256 of the line, so reading the same file twice gives the same ids and the fingerprint does not change (NFR-2).

**The limit of the contract.** The source IP is read, but there is no field for it. `actor` is an account name in the contract; analysis by IP needs an extension of the contract.

### ADR-12: a time stamp without year and zone is not guessed

**Context.** An RFC 3164 stamp (`Dec 31 23:58:10`) carries neither a year nor a time zone.

**Options.** (a) Assume the current year and the local zone of the machine; (b) derive them from the modification time of the file; (c) ask for both explicitly.

**Decision.** (c). If they are missing, every line is rejected with a message that says how to fix it. The change from December to January inside the file moves the year forward.

**Reason.** (a) and (b) tie the result to the machine and the day of the analysis: the same file would give two fingerprints on two machines (against ADR-6). A wrong zone shifts every correlation window
by hours. It is the same reason why the collector rejects ISO stamps without a zone, and the adapter applies the same rule.

---

## 13.3 API keys and roles (v0.8.0)

### ADR-13: key, role and default

**Context.** The guide suggests RBAC as an optional extra. More important: when an API without authentication is opened to a network, everyone who reaches it starts analyses and reads every result. The Host
allow-list does not prevent that; it only stops DNS rebinding through a browser.

**Options.** (a) User accounts and passwords; (b) signed JWTs; (c) API keys that are stored on the server and can be revoked.

**Decision.** (c), with three roles. Each one includes the one before:

| Role | Permission |
|---|---|
| viewer | Paths that read |
| analyst | + `POST /api/v1/analyses`, `POST …/decisions`; new writing paths need this role by default |
| admin | + `config_overrides`, the audit log |

```mermaid
flowchart LR
    R[request] --> H{Host allowed?} -->|no| E1[400 HOST_NOT_ALLOWED]
    H -->|yes| P{open path?} -->|yes| OK[path]
    P -->|no| L{address locked?} -->|yes| E2[429]
    L -->|no| K{valid key?} -->|no| E3[401 AUTH_REQUIRED]
    K -->|yes| G{role enough?} -->|no| E4[403 ROLE_FORBIDDEN]
    G -->|yes| OK
```

**Reason.**
- (a) means accounts, password resets and sessions; it is out of scope and enlarges the attack surface. (b) a JWT cannot be revoked before it expires, while a key dies with the next request after `keys revoke`.
- `config_overrides` belongs to admin, because it changes what the score means.
- Key management is not in the API: a stolen key cannot create new keys.
- A key looks like `pck_<id>_<secret>`. The id is public (logs and lists show it), and only the SHA-256 of the secret is stored. A slow salted hash is not needed: the secret is 256 random bits, not a password
  chosen by a person. An unknown id and a wrong secret are refused in the same time.
- Off by default, because the acceptance flow of the guide and local use by one person must work without a key. The risk of that default is closed by `serve`: without keys it refuses to listen outside loopback, and
  `--allow-unauthenticated` makes that an explicit choice. The Docker image starts with that flag and publishes its port only on the loopback of the host.

**Known limit.** No TLS, and keys do not expire. Put a reverse proxy that ends TLS in front before opening it to a network.

---

## 13.4 AI-assisted explanation (v0.10.0)

### ADR-14: local, checked, and separate from the score

**Context.** The guide suggests "AI-assisted explanation on synthetic data", and the same guide forbids uploading real records to AI services. The score is already explained by its contributions; what is missing is
one paragraph for someone who does not want to read the table.

**Options.** (a) A cloud LLM API; (b) let the explanation enter the score (the model says "serious" and the score rises); (c) a local model whose output is checked and does not touch the score.

**Decision.** (c).

```mermaid
flowchart LR
    F[finding] --> X[facts: score, contributions, number of events, ATT&CK]
    X -->|DATA block| M[local model<br/>127.0.0.1 / ::1]
    M --> V{are the numbers and ids<br/>in the finding?<br/>is the score claim right?}
    V -->|yes| OK[verified]
    V -->|no| W[the part that does not match is marked]
    M -.not reachable.-> T[rule-based text]
```

**Reason.**
- (a) takes the data off the machine. If the address is not loopback the server does not start; redirects are not followed, so a server on loopback cannot pass the request on either.
- (b) makes the score non-deterministic, and the fingerprint could no longer reproduce it. An explanation changes neither the score nor the level nor the fingerprint; the `explain` section does not even enter the
  configuration hash (AIL-027).
- A model can invent things. So the output is compared before it is shown: every number and every `P-n` / `Tnnnn` id must occur in the finding, and a claim about the score must match the score (AIL-029). What does not
  match is marked, not hidden.
- Titles of findings carry names from the input file, so an injection can come from the data. The data is given to the model in a separate block marked as data. That alone is no guarantee; the guarantee is the check of the
  returned text.
- Temperature 0 and a fixed seed: the same finding gives the same text, as far as the model allows.
- The three contributions that raised the score most are given to the model **already ranked** (v0.17.0). With the whole table, real models often picked the wrong ones; ranking is not the model's job.
- The length of the answer is limited; a model can repeat one sentence without end.

**Known limit.** Tried with three real models (TEST_REPORT 9.5, AIL-041, AIL-043). The check does not guarantee that a sentence is *true*, only that it holds no number or id that is not in the finding.

---

## 13.5 Analyst decisions (v0.11.0)

### ADR-15: a decision stands beside the score and is tied to the content of the evidence

**Context.** In a scale test 2 of 8 findings were false alarms. An analyst who saw that had nowhere to write it down, and looked at the same finding again after every run.

**Options.** (a) Lower the score of a finding called a false alarm, or hide it; (b) tie the decision to the run; (c) tie it to `finding_id` only; (d) `finding_id` + a digest of the content of the evidence events, in a table
apart from the score.

**Decision.** (d).

**Reason.**
- (a) would stop the score from being a pure function of the input and make one person's mistake invisible to everyone. A decision is shown beside the score and does not enter it.
- (b) loses the decision when a setting changes or the data grows.
- (c) is dangerous: `finding_id` is derived from the rule and the **event ids**. Two unrelated files that number their events `E-1, E-2, …` can give the same id, and a "false alarm" would stick to a real attack. A test really
  produces that collision.
- The digest covers all fields of the evidence events. A finding whose evidence is unchanged keeps its decision; one more event in the evidence drops it, and somebody has to look again.

**Record.** The table `decisions` only grows; changing one's mind is a new row. It has no foreign key to `runs` on purpose: findings are deleted and written again in every run, decisions are not. The name of the person comes from
the key.

**Known limit.** `triage summary` is the hit rate the analyst saw, not the truth: it counts only findings that were looked at and cannot see missed attacks. Reports (JSON, CSV, PDF) do not carry the decision, so the same run keeps
producing the same bytes.

---

## 13.6 Threshold sensitivity (v0.13.0)

### ADR-16: the question about a threshold is answered with data, and findings are matched by evidence

**Context.** That version had eleven detection thresholds, each of them somebody's choice. The only answer to "why 3?" was "F1 is 1.000", which does not say what 4 or 2 would do.

**Decision.** `core/sensitivity.py` changes one setting, evaluates the same events again and compares the set of findings with that of the current setting.

- **Matching is not by `finding_id`** but by the same rule and at least one shared evidence event. The id is derived from the evidence; with a wider window the same detection gets a new id, and comparing ids would invent one loss
  and one gain.
- **Nothing is saved.** `AnalysisEngine.evaluate` does not touch the store; while sensitivity runs, an object that raises on every access takes its place. Hypothetical runs do not fill the list of runs.
- **A plugin that crashes is an error.** A crashed rule gives no findings, and that must not be reported as "the finding disappeared".
- **CLI only.** One request means dozens of analyses; opening it in the API would be a cheap way to deny service.

**Known limit.** One setting changes at a time, so the joint effect of two thresholds is not visible. The tool does not say "better", it says "different": on data without labels it cannot know which finding is right. The labelled
measurement is in `docs/THRESHOLDS.md`.

---

## 13.7 Triage hint (v0.15.0)

### ADR-17: P-1 is not silenced; what happened in between is written beside it

**Context.** 56 of the 63 false alarms over 20 seeds are P-1. In all of them the same person logs in to the same machine successfully between the failures. In the attacks the failures follow each other.

**Options.** (a) Do not produce P-1 when a login comes in between; (b) lower the score; (c) leave the finding alone and put a mark beside it.

**Decision.** (c). P-1 is the rule of the data contract, and (a) breaks the contract. (b) would show an interpretation as if it were a measured contribution. The mark is a reading, not evidence.

**When the mark is given.** Three conditions together: the run of failures stays under the threshold, there is at least one successful login in between, and no other rule fired in the same incident. If time stamps are equal, the order
is unknown and the login does not count as "in between".

**Known limit.** The mark is an interpretation and can be wrong. That is why the finding is never removed and hiding is off by default in the panel. Findings stored by an older version have no mark.

---

## 13.8 A second database (v0.16.0)

### ADR-18: one repository, two databases

**Context.** ADR-4 said "only the adapter changes when moving to PostgreSQL". That claim had never been tried.

**Options.** (a) A second repository class; (b) an ORM such as SQLAlchemy; (c) shared SQL and a small `Database` interface that holds the differences.

**Decision.** (c). (a) means two copies of 700 lines that drift apart over time. (b) rewrites SQL that works and brings a large dependency. The real difference is in three places: connecting, starting a write transaction, and column
types.

**What trying the claim showed.**
- The core, correlation and risk code was **not touched**. The one exception is a line in the engine: `create_run` now returns the stored run.
- That line closed a real bug: of two identical analyses started at the same moment, one hit the unique fingerprint and crashed. SQLite had it too (AIL-038).
- `REAL` has 4 bytes in PostgreSQL; scores would have come back rounded. `DOUBLE PRECISION`.
- PostgreSQL sorts text by the language of the server, so the order of findings and evidence would have depended on the machine. Text columns use `COLLATE "C"`. The tests deliberately run on a database with Turkish sorting.
- SQLite's `BEGIN IMMEDIATE` guaranteed one writer; its counterpart is an advisory lock that lasts for the transaction.

**Known limit.** The queue still lives in the process (ADR-3): one `serve` per database. PostgreSQL text cannot hold a NUL character; since v0.21.0 the collector writes one as `\x00` on both databases. There is no tool that moves an SQLite history to PostgreSQL; the files are analysed again.

---

## 13.9 Metrics (v0.18.0)

### ADR-19: the service can be measured, and event data stays out of it

**Context.** The log answers "what happened to this run?". Nothing answered "is the service well?": a queue that stopped moving, a source that changed its format, a rule that started to fail. Each of those is silent; the panel only
shows fewer findings.

**Options.** (a) Send measurements to a monitoring service; (b) the `prometheus-client` library; (c) a `/metrics` path in the Prometheus text format, written here.

**Decision.** (c). (a) breaks "no outgoing traffic". (b) is a good library, and it is used **in the tests** as a parser to check our output, but the format fits on one page and three types (counter, gauge, histogram) are enough; a run-time
dependency was not worth it.

- **No value from an event file becomes a label.** Actor and asset names would hand the content of the logs to everyone who may read the monitoring, and every new name would open a new time series; a file with a million names would fill
  the monitoring system. A test analyses a file with a distinctive name and looks for it in the output.
- **Every label has a small, known set of values.** The path label is the route template (`/api/v1/analyses/{run_id}`), never the path that was asked for; unknown paths are counted together.
- **The core measures nothing.** `AnalysisEngine` calls an optional `on_stage(name, seconds)`; the metrics live in the adapter. Without it, nothing changes, and the time never enters a result (NFR-2).
- **`/metrics` is an ordinary path for keys and hosts:** with keys on it needs a viewer key.
- **Alerts are part of the project and are tested.** `promtool test rules` feeds invented measurements and checks that each of the six alerts fires when it should and stays quiet when it should not. CI also starts Prometheus and Grafana, runs an
  analysis and runs every query of the dashboard.

**Known limit.** The numbers live in the process and start at zero after a restart; Prometheus handles that for counters. They describe the platform, not the quality of detection: a rule that finds the wrong things quickly looks healthy here.

---

## 13.10 Audit log (v0.19.0)

### ADR-20: an audit log that shows when it was changed

**Context.** Roles decide who *may* do something (ADR-13), but nothing kept who *did*. A decision named its author, while the start of an analysis with a moved threshold, a new admin key or a series of refused requests left only a line in the
service log. A log of that kind also has to answer a second question: can it be believed?

**Options.** (a) Lines in the service log only; (b) an ordinary table; (c) a table whose entries are chained by digest; (d) signed entries, or a separate service that only accepts new ones.

**Decision.** (c). (a) is not tied to the change it describes and rotates away. (b) says nothing about a row that somebody edited. (d) is stronger, but a signing key on the same machine is within reach of the same attacker, and a second service
breaks the condition that one command starts everything.

- **The entry is written in the transaction of the change.** A decision without its entry, or an entry for a key that does not exist, cannot be saved. An analysis runs later in the queue, so its entry comes first; if it cannot be written, the
  analysis is not started.
- **The write lock keeps the chain single.** Two writers at the same moment would otherwise continue the same entry; `previous` is `UNIQUE` as a second barrier.
- **The digest covers a JSON list of the fields,** not joined text: `("ab", "c")` and `("a", "bc")` must differ. The detail is hashed as the text that is stored, so no parser stands between the two.
- **Recorded:** `analysis.requested`, `finding.decided`, `key.created`, `key.revoked`, `access.refused`, and since v0.23.0 `run.deleted` and `database.copied`. Reading is not recorded; it would bury the rest. Secrets never enter an entry; for a wrong key only its public id does.
- **Refusals have a budget** of 60 entries a minute. They cost a stranger nothing and could fill the disk; the next entry says how many were left out. If a refusal cannot be written, the request stays refused.
- **A refused request chooses its own path.** Control and invisible characters are written as `\x00`; PostgreSQL would refuse a NUL byte, and such a request would leave no trace.

**Known limit.** The chain is evidence, not protection. Whoever can write to the database can also cut off the end, or compute every digest again from the start; both chains look intact (`test_a_cut_end_and_a_new_chain_need_the_anchor`). An earlier
head kept elsewhere shows both. That is why each new head goes to the service log and why `audit verify` prints it. The command line has no login, so its entries say `cli`. Entries are never deleted, so the table only grows.

---

## 13.11 Rules in the configuration (v0.20.0)

### ADR-21: simple rules are written down, not programmed

**Context.** A plugin is one Python file (US-06), but the person who knows that nobody logs in to the backup server at night is often not the one who writes Python. The guide's idea of a platform that is extended without changing the core
stops at that border.

**Options.** (a) Only Python plugins; (b) expressions in a text, evaluated at run time; (c) Sigma rules; (d) a small fixed vocabulary in the configuration.

**Decision.** (d). (b) means `eval` or a language of our own, with its own holes. (c) is the standard for log *fields*, but the data contract has seven of them and none of Sigma's log sources; most rules could not be mapped, and those that can fit
into (d) as well. The built-in rules mostly say "so many events, or so many different values, per group and window", and that is what the vocabulary says.

- **Each rule is a plugin.** `PluginManager` makes one `DeclaredPlugin` per rule. Isolation, contract check, scoring and storage are the ones that exist; `core`, `correlate`, `risk` and `persist` did not change.
- **No second switch.** A rule that is written down runs. A rule that is written down and quietly not enabled would be the worse surprise.
- **Strict reading.** Unknown keys, impossible event types, a misspelt section name and a night without `utc_offset` (whose night? compare ADR-12) are errors, all in one message. The server does not start with a broken rule.
- **The rules are configuration,** so the fingerprint covers them; the version of a rule is the digest of its content.
- **Ids start with `C-`.** A rule cannot take the place of P-1.

**Verification.** P-1 and P-6 were written in the vocabulary and compared with their Python versions on random events (Hypothesis): the same evidence every time.

**Known limit.** No order of steps, no comparison between groups, no ATT&CK label. `except` with several parts holds only when all of them do. Offsets are fixed; daylight saving time is not followed.

---

## 13.12 Keeping the data (v0.23.0)

### ADR-22: what is stored stays true, whatever happens to the program

**Context.** Three questions had never been asked with an experiment: what is in the database after a power cut, can today's program read a database of last week's, and how does old data ever leave?

**What was measured.** A child process kills itself with SIGKILL before SQL statement 1, the next one before statement 2, and so on until one gets through (`tests/integration/test_killed.py`): 186 deaths over an analysis, its repetition, an analysis that learns,
a decision, a new key and a deletion, on both databases. Two mistakes came out (AIL-048). And every one of the 19 earlier versions made a database that today's program then used (`scripts/check_upgrade.py`): no mistake there.

**Decision.**

- **A finished run is not touched by its repetition** before `save_result` replaces it in one transaction. Before, the repetition marked it as `running` first; interrupted there, a complete result was shown as failed. A repetition that fails leaves it as well: its
  caller gets the error, the stored result is still true.
- **A run learns as a whole.** The observations of one run go into the baseline in one transaction, or not at all.
- **The schema number is read.** It had been written since v0.2.0 and checked by nothing. A higher number is refused by the repository, the keys and the audit log. No table has changed its meaning so far, so there is no migration framework; the first change will bring one.
- **A backup is a copy made by the database,** not of its file: SQLite's own interface gives a consistent state while others write. The copy is checked before it gets its name. PostgreSQL has `pg_dump`, and the command names it.
- **Deletion is for the command line,** recorded in the audit log in the same transaction. Decisions stay (ADR-15): they hold ids and a note, and the same analysis later finds them again. SQLite's file is rewritten, because deleted rows stay readable in it otherwise.

**Known limit.** Dying *inside* a commit is left to the databases, which are made for it; the test dies between statements. The observations of a run are saved after its result: killed between the two, the run is complete and has not been learned from until it is repeated.
A run that was interrupted on the command line stays `running` until it is repeated, deleted, or `serve` starts; `db check` says so.

### ADR-23: a panel that needs no mouse

**Context.** The panel had been tried with a mouse on a wide screen only. With the keys, every redraw of a list dropped the focus to the
top of the page, and each finding was a stop of its own on the way to the reasons for a score, which are the point of the panel.

**Decision.** The title of a finding and a run are real buttons; the row stays clickable for the mouse. A list is one stop for Tab; the
arrow keys, Home and End move inside it. `redraw()` builds a list anew and puts the focus back. A busy button is marked with
`aria-disabled` and ignores presses, because a disabled one drops the focus. Opening a view moves the focus to its heading.

**Rejected.** `role="grid"`: it promises the behaviour of a spreadsheet and takes the reading keys of a screen reader away. A component
library: it would bring a build step and a dependency, and the panel is three files on purpose.

**Known limit.** Not every user expects arrow keys on buttons, so a line above the list says it.

---

## 14. Summary of decisions

| ADR | Decision | Rejected | Main reason |
|---|---|---|---|
| ADR-1 | Hexagonal architecture | Layers, event-driven | US-06 and FR-5.2 need a structural guarantee |
| ADR-2 | Bounding by saturation | Clipping | Clipping destroys the order of priority |
| ADR-3 | asyncio queue inside the process | Celery + Redis | A broker breaks the conditions for installation and CI |
| ADR-4 | SQLite + repository port | PostgreSQL directly | Nothing to operate; Postgres stays possible as an adapter (added in ADR-18) |
| ADR-5 | Event graph + union-find | Grouping by one field | Lateral movement and spraying do not show in a grouping |
| ADR-6 | Reference time derived from the data | `datetime.now()` | The wall clock breaks repeatability |
| ADR-7 | Learning a baseline is off by default; when on it enters the fingerprint | Learning outside the fingerprint | A score that changes silently contradicts the idea of the project |
| ADR-8 | Resolved path + allow-list for source files | Reading the path as it was sent | The panel opens the reading surface to a browser |
| ADR-9 | Asset edges only between failed logins | Linking every event that shares an asset | One incident of 91,415 events in 100k |
| ADR-10 | Lateral movement = reaching rare assets in a short time | Counting different assets in all data or in a window | 598, then 1,461 false alarms |
| ADR-11 | A pattern prior per rule | A model blind to the rule | The real attacker came last |
| ADR-12 | A syslog stamp without year or zone is not guessed; `year` and `tz` are required | Assuming the current year and local zone | A guess shifts every window by hours and ties the result to the machine |
| ADR-13 | API key + three roles; settings only for admin; key management only in the CLI; off by default, but opening to a network without keys is refused | Accounts with passwords; JWT; authentication always on | Accounts are out of scope; a JWT cannot be revoked; always on would make local use and the acceptance flow of the guide harder |
| ADR-14 | AI explanation only from a local model, checked and separate from the score; rule-based text without a model | Cloud LLM API; letting it enter the score; showing it unchecked | Data must not leave (rule of the guide); the score stays deterministic; a model can invent |
| ADR-15 | Analyst decisions in a separate table that only grows, tied to finding id + digest of the evidence | Lowering or hiding the score; tying it to the run or to the finding id only | The score stays a pure function; a decision must not leak to other data with the same event ids |
| ADR-16 | Threshold sensitivity: one setting changes, findings match by shared evidence, nothing is saved, CLI only | Comparing by finding id; saving the results as runs; an API path | The id changes with the evidence; hypothetical runs must not pollute the history; one request means dozens of analyses |
| ADR-17 | A "possibly a typing mistake" mark on P-1; score and finding unchanged | Not producing the finding; lowering the score | P-1 is the rule of the contract; an interpretation must not look like a measured contribution |
| ADR-18 | Shared SQL + a small `Database` interface; SQLite by default, PostgreSQL as an option | A second copy of the repository; an ORM | Copies drift apart; an ORM rewrites SQL that works |
| ADR-19 | `/metrics` in the Prometheus format, written here; no event data in labels; tested alerts | Sending measurements out; a run-time dependency | No outgoing traffic; the content of logs must not reach the monitoring |
| ADR-20 | Audit log as a chain of digests, written in the transaction of the change; anchors kept elsewhere show a cut or a new chain | Service log only; a plain table; signatures or a second service | A row somebody edited has to show; a signing key on the same machine would not add much |
| ADR-21 | Simple rules in the configuration with a small fixed vocabulary; each runs as a plugin | Only Python; evaluated expressions; Sigma | The people who know what is unusual do not always program; a text that is evaluated is an attack surface |
| ADR-22 | Every result saved in one step; a finished run is not touched by a repetition; schema number checked; `db check`, `db backup`, `runs prune` on the command line | A write-ahead queue of our own; a migration framework; deletion through the API | SQLite and PostgreSQL already have transactions; no table has changed yet; deletion through a network needs more protection than its use here is worth |
| ADR-23 | Real buttons inside a real table, one Tab stop per list with arrow keys, focus kept across a redraw; checked in a browser on every push | Clickable rows with `tabindex`; `role="grid"`; a component library | A row is not a control for a screen reader; a grid role takes its reading keys away; the panel stays without dependencies |
