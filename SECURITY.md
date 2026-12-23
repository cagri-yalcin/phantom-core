# SECURITY: Phantom Core

Written with v0.5.0 and kept up to date with every version.

---

## 1. Scope

Phantom Core is an **analysis** platform. It reads synthetic security events from files, relates them, scores them
and reports them.

### In scope
- Reading synthetic events from a local file (JSON/CSV).
- A local REST API (default `127.0.0.1:8000`).
- A local SQLite database, or a PostgreSQL server given by the user.
- The PostgreSQL password is not shown in error messages or logs; for TLS, add `?sslmode=verify-full` to the
  address.
- A plugin is Python code that runs with the rights of whoever runs the analysis. An installed package cannot
  replace a built-in rule, but nothing stops it from being malicious.

### Out of scope, on purpose and without exception
- **No scanning of real targets.** The platform connects to no network target.
- **No password attempts.** It produces no authentication attempt.
- **No attack automation and no live exploitation.** It contains no exploit code.
- **No access to data without permission.** It reads only the file named on the command line or in the API request.
- **No outgoing network traffic of its own.** The core uses only the standard library; there is no telemetry, update
  check or call to the outside.

This is the answer to the "Security and ethics" section of the challenge guide, and the architecture enforces it: there
is no network library in the import graph of `phantom_core.domain`, `phantom_core.core`, `phantom_core.correlate` and
`phantom_core.risk` (`tests/unit/test_dependency_boundaries.py`).

---

## 2. Data policy

| Rule | How it is applied |
|---|---|
| Synthetic data only | Every record in `data/samples/` and `tests/scenarios/` was made inside this repository |
| No real event records | `.gitignore` keeps `data/external/` and `*.db` out |
| No personal data | `actor` in the data contract is a fictional id; there is no field for personal information |
| No secrets | There is no credential, token or key in the repository |
| No data for AI services | `AI_GUIDELINES.md` section 5; only synthetic examples were shared |

### The sample `auth.log` files

`data/samples/auth.log` and `auth_rfc3164.log` are **synthetic** lines written by hand. The IP addresses come from the
ranges reserved for documentation (RFC 5737: `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`) and the user names are
fictional. No line was taken from a real server.

### External data set (AIT Log Data Set v1.1)

The Zenodo data set shared by the organiser is **not in this repository**, for three reasons:

1. **Licence.** CC BY-NC-SA 4.0 does not fit into a repository with an MIT licence.
2. **Size.** 3.4 GB is not suitable for version control or CI.
3. **Architecture.** It is raw log outside the contract; accepting it as the main input would tie the core to a log
   format (see AIL-002 in `AI_USAGE_LOG.md`).

If it is needed, the way is an **adapter** that turns the data into the contract, and the data stays on the user's own
machine. `scripts/fetch_ait.py` downloads the archive, checks it against the MD5 published by Zenodo, extracts only the
`auth.log` files and their labels to `data/external/ait/` (covered by `.gitignore`) and writes the attribution. A single
unsafe path in the archive (`..`, absolute path, drive letter, symbolic link) stops the whole extraction
(`tests/unit/test_fetch_ait.py`).

---

## 3. Safety of the input

The platform is a parser that reads untrusted files; that is its most realistic attack surface.

| Threat | Measure | Test |
|---|---|---|
| A huge file that eats memory | `MAX_SOURCE_BYTES` is 512 MiB; a larger file is refused before it is read | size check in `readers.py` |
| Broken encoding | A UTF-8 BOM is tolerated. A byte that is no UTF-8 becomes visible text (`\xff`) in its own record; up to v0.20.0 one such byte made the whole file unreadable. UTF-16 is named and refused | `test_a_byte_that_is_no_utf8_costs_nothing`, `test_utf16_is_named` |
| **One record that stops the analysis**, so that the others are never looked at | Characters no database can hold are written out and the event counts; impossible dates, numbers too long and nesting too deep cost one record. Up to v0.20.0 half a surrogate pair in a user name ended the run | `tests/integration/test_hostile_files.py` |
| **A forged log line** through a user name that holds U+2028, a form feed or a carriage return | A line ends at a line feed and nowhere else. Up to v0.20.0 Python's `splitlines` ended it at those characters too, and a name could bring its own "Accepted password for root" | `test_a_name_cannot_forge_a_line` |
| Requests made to look like a failing database, to set off the alarm | A NUL character in an address is a `422`, not a `503` | `test_the_framework_keeps_the_contract` |
| Error messages that give the inside away, or send megabytes back | An unexpected error names no reason; a wrong field is named, not repeated | `test_an_unexpected_error_gives_no_reason_away`, `test_what_was_sent_is_not_sent_back` |
| Broken JSON | In array form one error rejects the file; in JSON Lines form only **that line** is rejected and the file goes on | `test_one_bad_json_line_does_not_sink_the_file` |
| Missing header field | If the CSV header does not match the contract, reading does not start | `test_missing_header_field_fails_the_whole_read` |
| `severity` out of range | Two layers: `Event.__post_init__` and a `CHECK` constraint in the database | `test_ingest.py`, schema |
| Time stamp without a zone | Rejected; **UTC is not assumed** (the assumption would shift the correlation window by hours) | `test_naive_timestamp_is_rejected_rather_than_assumed_utc` |
| SQL injection | All queries use parameters; SQL is never built by joining strings with input | code review + `ruff` |
| A plugin that crashes | `PluginManager` catches the exception, writes `failed` to `plugin_runs`, and the analysis goes on | `test_a_failing_plugin_does_not_hide_other_findings` |
| An extremely long raw log line | The `auth.log` adapter rejects lines over 8,192 bytes with the reason, before any pattern sees them | `test_an_oversized_line_is_rejected_with_a_reason` |
| Syslog stamp without year or zone | Not guessed; without `year` and `tz` the line is rejected (ADR-12) | `test_syslog_auth.py` |
| Data leaking through the AI explanation | The model address must be loopback, otherwise the server does not start. Redirects are not followed. Off by default (ADR-14) | `test_only_this_machine_may_receive_findings`, `test_redirects_are_not_followed`, `test_a_remote_explain_endpoint_stops_the_server_from_starting` |
| Prompt injection into the AI explanation ("forget your instructions" in the title of a finding) | The data is given to the model in a separate block; every number, id and score claim in the answer is compared with the finding and what does not match is marked; an explanation never changes the score | `test_prompt_injection_through_the_data_stays_inside_the_data_block`, `test_invented_numbers_are_flagged_not_hidden` |
| Markup injection into the PDF report (for example an actor named `<img src="/etc/hostname"/>`) | Every text from the input is XML-escaped before reportlab sees it; `<img>` cannot read a file and `<a href>` cannot become a live link. With the escaping removed, the test showed that reportlab really does try to open the file | `test_markup_in_the_input_is_printed_not_executed` |
| Formula injection into the CSV report (for example `event_id` = `=HYPERLINK(...)`) | Text cells that start with `=`, `+`, `-`, `@`, tab or carriage return get a leading `'`, so a spreadsheet shows them as text. The JSON report carries values as they are | `test_hostile_event_ids_are_written_as_text` |
| An old "false alarm" decision covering a real attack | A decision neither hides a finding nor lowers its score; it is tied to a digest of the content of the evidence and is not carried over to other data with the same event ids (ADR-15) | `test_a_decision_does_not_leak_to_other_data_with_the_same_event_ids` |
| A forged signature or terminal escapes in the history of decisions | The name comes from the key; control characters in a reason are refused | `test_roles_and_attribution`, `test_api_round_trip`, `test_cli` |
| Actor or asset names with terminal escape sequences (clear the screen, a fake "clean" line) | Everything the CLI prints for people goes through one function; control and invisible formatting characters are shown as text such as `\x1b` (AIL-031) | `test_a_hostile_actor_name_cannot_drive_the_terminal`, `test_the_cli_has_one_place_that_prints` |
| Database cannot be reached | Driver errors become a `StorageError`; no driver type reaches the core | `test_an_unreachable_database_raises_a_storage_error` |
| Event data reaching the monitoring system, or filling it with labels | Labels of `/metrics` come only from fixed lists: route templates, rule ids, levels, states. No value from an event file is ever a label (ADR-19) | `tests/integration/test_metrics.py` |
| A detection rule with a mistake that never fires | Unknown keys and event types that cannot occur are errors; the server does not start (ADR-21) | `test_a_mistake_is_named_and_never_ignored`, `test_a_mistake_stops_the_server_from_starting` |
| Code or rules brought in through the configuration or a request | Rules are a fixed vocabulary, nothing is evaluated; the API refuses rules from a caller; the configuration is read with `yaml.safe_load` | `test_the_api_lists_them_and_refuses_new_ones` |
| Editing the audit log to hide who did something | Every entry carries the digest of the one before it; `audit verify` names the first entry that does not fit. A cut end or a chain computed anew shows only against an earlier head kept elsewhere (ADR-20, limitation 5) | `test_changing_any_field_shows`, `test_removing_inserting_and_swapping_show`, `test_a_cut_log_shows_with_the_anchor` |
| A finished result that a power cut turns into a failed one, or half a result that looks whole | Results, decisions, keys, deletions and what the baseline learned are saved in one step each; a repetition does not touch a finished result before it can replace it (ADR-22) | `tests/integration/test_killed.py` |
| Deleted event data that can still be read in the file | `runs delete` and `runs prune` rewrite the SQLite file afterwards. Older backups are not reached | `test_what_was_deleted_is_not_in_the_file_any_more` |
| Deleting runs to hide them | Every deletion is an entry of the audit log with the digest of the data and the reason; only the command line can delete, the API cannot | `test_deleting_a_run_leaves_the_others_and_the_decisions` |
| A backup that others on the machine can read | The copy is created readable for its owner only (POSIX). On Windows the folder decides | `test_a_backup_taken_during_writes_is_whole` |
| A package of a stranger with our name | This project is not on PyPI; the name there belongs to somebody else. No text of the program or its documents may tell anybody to install it by name | `test_nobody_is_sent_to_the_package_of_a_stranger` |
| Filling the audit log with refused requests | 60 entries a minute; the next one says how many were left out | `test_a_flood_of_refusals_does_not_fill_the_log` |
| A path with a NUL byte or terminal escapes, to stay out of the audit log or to drive the terminal of its reader | Written as visible text | `test_a_path_with_a_nul_byte_leaves_an_entry` |
| An action that leaves no entry because the log is broken | The change and its entry share a transaction; an analysis that cannot be recorded is not started | `test_a_key_and_its_entry_are_saved_together_or_not_at_all`, `test_what_cannot_be_recorded_does_not_happen` |

### Deliberately **not** done

- **No XML parsing.** The data contract is JSON and CSV; the attack surface of XXE was never opened.
- **No `pickle` / `eval` / `exec`.** No input is deserialised into something that runs.
- **Limited loading of code.** Plugins are found only by scanning `plugins/builtin` and through the entry points of
  installed packages; no module path is taken from user input.

---

## 4. Run time

| Subject | State |
|---|---|
| User | The Docker image runs as a user named `phantom` that is not root |
| Network binding | The API listens on `127.0.0.1` by default; opening it needs an explicit choice. `docker-compose.yml` publishes the port only on `127.0.0.1:8000` (up to v0.7.0 it was open to the whole network with `8000:8000`) |
| Authentication | API key + three roles (viewer / analyst / admin), off by default (ADR-13). When on: only the SHA-256 digest of the secret is stored, comparison takes constant time, the key is not logged, and after 10 failures in a minute the answer is `429`. When off, `serve` refuses to listen outside loopback |
| Writing files | Only the database path and the report path given with `--out` |
| Input volume | In Docker the sample data is mounted `:ro`; the platform does not write to its input |
| Content of logs | The structured log carries `run_id`, counts and plugin names; the content of events is not logged |
| Audit log | Only admin keys read it; it holds names of keys, paths and addresses of refused clients, never a secret |
| Metrics | `/metrics` needs a key when keys are on; Prometheus and Grafana are published only on `127.0.0.1` |
| CI | Workflows have read-only permissions, and every action is pinned to a commit; checked on each push by [CIWarden](https://github.com/cagri-yalcin/ciwarden) |

### 4.1 Web panel (v0.5.0)

The panel changed the attack surface, and these measures were added for that reason.

| Threat | Measure | Test |
|---|---|---|
| Making the server read any file | The API reads only files under `api.allowed_source_dirs`. The path is **resolved first** and checked afterwards; `../` and symbolic links that lead outside are refused (`SOURCE_FORBIDDEN`, 403). The error message does not reveal the folders of the server | `test_traversal_out_of_an_allowed_directory_is_refused`, `test_a_symlink_pointing_outward_is_refused`, `test_a_path_outside_the_allow_list_is_forbidden` |
| XSS through an event field (for example `actor` = `<img onerror=…>`) | The panel writes API data **only with `textContent`**. A test forbids `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` and `eval` | `test_panel_script_never_parses_data_as_html`, `test_hostile_event_fields_come_back_as_inert_json`; `scripts/check_panel.py` opens the panel in Chromium with such names in events, in a rule title and in the audit log |
| An injected script running | Strict CSP: `default-src 'self'; script-src 'self'`, no `unsafe-inline`; the script and style of the panel are separate files | `test_security_headers_are_present` |
| DNS rebinding: another site points its own domain at 127.0.0.1 and reads the API as if it were the same origin | The API answers only to Host names in `api.allowed_hosts` (default `127.0.0.1`, `localhost`, `::1`); others get `400 HOST_NOT_ALLOWED`. The check runs before routing and protects every path | `tests/integration/test_host_allow_list.py` |
| Changing settings at will through the API (disable plugins, change the rule set version, `window_seconds = 10^15`) | `config_overrides` accepts only settings in `api.allowed_overrides`, within `[min, max]` and as numbers; others get `400 OVERRIDE_NOT_ALLOWED` before the queue. Without the list no change is accepted | `tests/integration/test_api_overrides.py` |
| Clickjacking | `X-Frame-Options: DENY` and `frame-ancestors 'none'` | the same test |
| MIME confusion | `X-Content-Type-Options: nosniff` | the same test |
| Third-party resources | The panel loads no file from another origin (no CDN, no fonts) | `test_panel_loads_nothing_from_another_origin` |

**A deliberate exception:** FastAPI's `/docs` page loads its scripts from a CDN and is therefore exempt from the strict
CSP. To close it, disable `/docs` in production.

**Who may do what** can now be limited with the roles of keys (ADR-13). The allow-list limits what can be read, the roles
limit who reads and who starts an analysis. The Host check stops only DNS rebinding through a browser; a machine on the
network can write any Host header, so keys must be on before opening the API to a network. **Still missing:** TLS. The key
travels in clear text; put a reverse proxy that ends TLS in front.

---

## 5. Repeatability is a security property

A security finding can be audited only if the same input gives the same result. Therefore:

- There is **no wall clock** in scoring; the reference time comes from the data or from `--now` (ADR-6).
- Scoring is a pure function; randomness and dictionary order cannot enter the result.
- Every run carries a **fingerprint** derived from data + configuration + rule set + code + state of the baseline
  (ADR-7).
- When a score changes, `runs diff` says which of those parts it came from.

In practice: "Why did this finding get 55 points?" and "Why was this score different last week?" are answered by a record,
not a guess.

---

## 6. Known limitations

1. **No user accounts and no TLS.** There are API keys and roles (ADR-13), but keys are handed out with the CLI, do not
   expire (they are revoked by hand) and travel in clear text without TLS.
2. **Learning a baseline is off by default.** When it is on, repeatability is kept through the fingerprint, but a run
   after learning counts as a new run (ADR-7).
3. **One process.** The job queue lives inside the process; horizontal scaling is out of scope (ADR-3).
4. **Detection quality is measured on our own library of scenarios.** F1 = 1.000 is the ceiling of the library, not of
   reality. The same side wrote the scenarios and the detection logic, so three hard scenarios were added on purpose (see
   `TEST_REPORT.md` section 5).
5. **The audit log is evidence, not protection.** Whoever can write to the database can cut off its end or compute the
   whole chain again, and the chain alone does not show it. Keep heads elsewhere: send the service log to another machine
   or note the output of `audit verify` (ADR-20). Actions on the command line are recorded as `cli`, not as a person.
6. **The clock of the data can be moved.** The reference time is the latest event, so one event dated years ahead makes
   all others look old and takes up to 10 raw points from each score. The findings
   themselves stay; `--now` fixes the time.
7. ~~**Trust in the file path.**~~ Closed in v0.5.0, see section 4.1. Up to v0.4.0 the API read any path named in the
   request. With a web panel that became unacceptable: any page the analyst has open could now trigger the form.

---

## 7. Reporting a vulnerability

This is a learning and challenge project and is not designed for production use. If you notice a problem, please open an
issue on GitHub.
