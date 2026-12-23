"""Command line interface.

Subcommands:

``analyze``   run the pipeline over a file and write a report
``runs``      list stored runs, delete or prune them
``db``        check the database, save a copy of it
``config``    print the configuration that is used
``diff``      compare two runs and attribute the difference
``plugins``   list discovered plugins
``rules``     check the rules written in the configuration, on data if given
``evidence``  show the events behind one finding
``sensitivity``  show which findings depend on where a threshold is set
``triage``    record and review analyst decisions
``audit``     who did what, and whether that log was changed
``serve``     start the REST API
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TextIO

from phantom_core import CODE_VERSION
from phantom_core.config import (
    DEFAULT_CONFIG_PATH,
    SHIPPED_CONFIG_PATH,
    apply_overrides,
    load_config,
)
from phantom_core.core.engine import AnalysisEngine
from phantom_core.correlate.graph import reference_time_of
from phantom_core.domain.audit import Anchor, from_line, to_line, verify_chain
from phantom_core.domain.errors import (
    ConfigurationError,
    PhantomCoreError,
    RunNotFoundError,
    StorageError,
    ValidationError,
)
from phantom_core.domain.models import Event, RunStatus, Verdict
from phantom_core.domain.triage import clean_note
from phantom_core.ingest.collector import DataCollector
from phantom_core.ingest.readers import source_for
from phantom_core.observability.logging import configure_logging
from phantom_core.persist import open_audit_log, open_repository
from phantom_core.persist.database import SqliteDatabase, database_target, open_database
from phantom_core.plugins.conformance import check_plugin
from phantom_core.plugins.declared import (
    SETTING,
    DeclaredPlugin,
    DeclaredRule,
    declared_plugins,
)
from phantom_core.plugins.manager import discover_plugins
from phantom_core.plugins.scaffold import create_plugin_package
from phantom_core.ports import AnalysisContext
from phantom_core.report.hints import hints_for
from phantom_core.report.writers import writer_for

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2

LEVEL_ORDER = ("info", "low", "medium", "high", "critical")


def printable(text: str, keep: str = "") -> str:
    """Show control and invisible formatting characters instead of sending them.

    Actor and asset names come from the analysed log, so an attacker can choose
    them. Printed raw, an escape sequence in a user name could clear the screen
    or repaint a finding as harmless (AIL-031).
    """
    return "".join(
        c if c in keep or unicodedata.category(c) not in ("Cc", "Cf")
        else c.encode("unicode_escape").decode("ascii")
        for c in text
    )


def _say(text: str = "", file: TextIO | None = None) -> None:
    """The only way the CLI writes text for people."""
    print(printable(text), file=file)


def _parse_overrides(pairs: Sequence[str]) -> dict[str, object]:
    out: dict[str, object] = {}
    for pair in pairs:
        if "=" not in pair:
            raise PhantomCoreError(f"--set expects key=value, got '{pair}'")
        key, _, raw = pair.partition("=")
        try:
            out[key.strip()] = json.loads(raw)
        except json.JSONDecodeError:
            out[key.strip()] = raw
    return out


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="phantom-core",
        description="Modular security event analysis platform.",
    )
    parser.add_argument("--version", action="version", version=f"phantom-core {CODE_VERSION}")
    parser.add_argument("--config", type=Path, default=None, help="path to the YAML config")
    parser.add_argument(
        "--db",
        default=None,
        help="SQLite file or postgresql:// URL "
        "(default: PHANTOM_CORE_DB, then storage.database_url in the config)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("config", help="print the configuration that is used without --config")

    analyze = sub.add_parser("analyze", help="run an analysis over an event file")
    analyze.add_argument("path", type=Path, help="input file")
    analyze.add_argument("--format", choices=("csv", "json", "sshd"), default=None)
    analyze.add_argument(
        "--year", type=int, default=None,
        help="sshd: year for RFC 3164 timestamps, which carry none",
    )
    analyze.add_argument(
        "--tz", default=None,
        help="sshd: time zone of RFC 3164 timestamps (UTC, +03:00 or an IANA name)",
    )
    analyze.add_argument(
        "--report", choices=("json", "csv", "attack-layer", "pdf"), default="json"
    )
    analyze.add_argument("--out", type=Path, default=None, help="write the report here")
    analyze.add_argument(
        "--now",
        default=None,
        help="ISO 8601 reference time; defaults to the latest event (never the wall clock)",
    )
    analyze.add_argument(
        "--fail-on",
        choices=LEVEL_ORDER,
        default=None,
        help="exit with code 1 when a finding reaches this level",
    )
    analyze.add_argument("--set", dest="overrides", action="append", default=[])

    runs = sub.add_parser("runs", help="list, delete or prune stored runs")
    runs.add_argument("--limit", type=int, default=20)
    runs_sub = runs.add_subparsers(dest="runs_command")
    delete = runs_sub.add_parser("delete", help="remove runs with their events and findings")
    delete.add_argument("run_ids", nargs="+", metavar="RUN_ID")
    prune = runs_sub.add_parser("prune", help="remove old runs")
    prune.add_argument("--older-than", type=int, metavar="DAYS", default=None)
    prune.add_argument("--keep", type=int, metavar="N", default=None, help="keep the N newest")
    prune.add_argument("--dry-run", action="store_true", help="only say what would go")

    db = sub.add_parser("db", help="check the database, or save a copy of it (ADR-22)")
    db_sub = db.add_subparsers(dest="db_command", required=True)
    db_sub.add_parser("check", help="exit code 1 if something in it cannot be true")
    backup = db_sub.add_parser("backup", help="a consistent copy, also while the service runs")
    backup.add_argument("file", type=Path)

    diff = sub.add_parser("diff", help="compare two runs")
    diff.add_argument("run_a")
    diff.add_argument("run_b")

    rules = sub.add_parser("rules", help="rules written in the configuration (ADR-21)")
    rules_sub = rules.add_subparsers(dest="rules_command", required=True)
    try_rules = rules_sub.add_parser(
        "check", help="is every rule well written, and what does it find in a file?"
    )
    try_rules.add_argument("path", type=Path, nargs="?", help="events to try the rules on")
    try_rules.add_argument("--format", choices=["csv", "json", "sshd"], default=None)
    try_rules.add_argument("--year", type=int, default=None)
    try_rules.add_argument("--tz", default=None)

    plugins = sub.add_parser("plugins", help="list, check or start writing plugins")
    plugins_sub = plugins.add_subparsers(dest="plugins_command")
    check = plugins_sub.add_parser("check", help="does a rule keep the plugin contract?")
    check.add_argument("plugin_id")
    new = plugins_sub.add_parser("new", help="create an installable package for a new rule")
    new.add_argument("name", help="for example error_storm")
    new.add_argument("--out", type=Path, default=Path(), help="parent folder (default: here)")

    explain_cmd = sub.add_parser(
        "explain", help="plain-language explanation of one finding (see the explain config)"
    )
    explain_cmd.add_argument("run_id")
    explain_cmd.add_argument("finding_id", nargs="?", help="default: the highest-scoring finding")

    evidence = sub.add_parser("evidence", help="the events behind one finding, in time order")
    evidence.add_argument("run_id")
    evidence.add_argument("finding_id", nargs="?", help="default: the highest-scoring finding")
    evidence.add_argument("--limit", type=int, default=50)

    what_if = sub.add_parser(
        "sensitivity", help="would the findings change if a threshold were a little different?"
    )
    what_if.add_argument("path", type=Path, help="input file")
    what_if.add_argument("--format", choices=("csv", "json", "sshd"), default=None)
    what_if.add_argument("--year", type=int, default=None, help="as for analyze")
    what_if.add_argument("--tz", default=None, help="as for analyze")
    what_if.add_argument(
        "--key", action="append", default=[],
        help="setting to vary (repeatable); default: every number under correlation",
    )
    what_if.add_argument("--values", default=None, help="with one --key: values to try, as 2,3,4")
    what_if.add_argument("--set", dest="overrides", action="append", default=[])
    what_if.add_argument("--json", dest="as_json", action="store_true")

    triage = sub.add_parser("triage", help="record and review analyst decisions (ADR-15)")
    triage_sub = triage.add_subparsers(dest="triage_command", required=True)
    decide = triage_sub.add_parser("set", help="record a decision about one finding")
    decide.add_argument("run_id")
    decide.add_argument("finding_id")
    decide.add_argument("verdict", choices=[v.value for v in Verdict])
    decide.add_argument("--note", default="", help="why; kept in the history")
    listing = triage_sub.add_parser("list", help="findings of a run with their decisions")
    listing.add_argument("run_id")
    history = triage_sub.add_parser("history", help="every decision about one finding")
    history.add_argument("run_id")
    history.add_argument("finding_id")
    triage_sub.add_parser("summary", help="analyst-observed precision per rule")

    serve = sub.add_parser("serve", help="start the REST API")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    serve.add_argument(
        "--allow-host",
        action="append",
        default=[],
        metavar="NAME",
        help="extra Host name the API answers to (repeatable); see api.allowed_hosts",
    )
    serve.add_argument(
        "--auth",
        action="store_true",
        help="require API keys for this run even if api.auth.enabled is false",
    )
    serve.add_argument(
        "--allow-unauthenticated",
        action="store_true",
        help="listen beyond loopback without API keys (anyone who can reach it can use it)",
    )

    keys = sub.add_parser("keys", help="manage API keys (see api.auth in the config)")
    keys_sub = keys.add_subparsers(dest="keys_command", required=True)
    create = keys_sub.add_parser("create", help="create a key; it is printed once")
    create.add_argument("--name", required=True, help="who or what uses the key")
    create.add_argument("--role", required=True, choices=["viewer", "analyst", "admin"])
    keys_sub.add_parser("list", help="list keys (ids, names, roles; never secrets)")
    revoke = keys_sub.add_parser("revoke", help="revoke a key by its id")
    revoke.add_argument("key_id")

    audit = sub.add_parser("audit", help="who did what, in a log that shows changes (ADR-20)")
    audit_sub = audit.add_subparsers(dest="audit_command", required=True)
    entries = audit_sub.add_parser("list", help="the latest entries, newest first")
    entries.add_argument("--limit", type=int, default=20)
    entries.add_argument("--action", default=None, help="only this kind, as key.created")
    verify = audit_sub.add_parser("verify", help="exit code 1 if the log was changed")
    verify.add_argument(
        "--anchor", default=None, metavar="SEQ:DIGEST",
        help="an earlier head, kept elsewhere; without it a log cut off at the end looks intact",
    )
    verify.add_argument("--file", type=Path, default=None, help="check an export instead")
    export = audit_sub.add_parser("export", help="every entry as JSON Lines")
    export.add_argument("--out", type=Path, required=True)

    return parser


def _format_from_path(path: Path, explicit: str | None) -> str:
    if explicit:
        return explicit
    suffix = path.suffix.lower()
    if suffix in {".json", ".jsonl"}:
        return "json"
    if suffix == ".log" or path.name.startswith("auth.log"):
        return "sshd"
    return "csv"


def _cmd_analyze(args: argparse.Namespace, settings: dict[str, object]) -> int:
    settings = apply_overrides(settings, _parse_overrides(args.overrides))
    repository = open_repository(args.db)
    repository.initialise()

    reference = None
    if args.now:
        parsed = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        reference = parsed.astimezone(timezone.utc)

    source = source_for(
        _format_from_path(args.path, args.format), args.path, year=args.year, tz=args.tz
    )
    open_audit_log(args.db).record(
        actor="cli", action="analysis.requested", target=args.path.name,
        detail={"config_overrides": _parse_overrides(args.overrides)},
    )
    result = AnalysisEngine(repository).run(source, settings, reference_time=reference)

    if args.report == "pdf":
        from phantom_core.report.pdf import render_pdf

        if not args.out:
            raise ConfigurationError("--report pdf needs --out FILE; a PDF is not terminal text")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(render_pdf(result))
        _say(f"report written to {args.out}")
    else:
        report = writer_for(args.report).write(result)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(report, encoding="utf-8")
            _say(f"report written to {args.out}")
        else:
            # Machine-readable output stays byte-exact in a pipe or a file.
            print(printable(report, keep="\n\t") if sys.stdout.isatty() else report)

    _say(
        f"run {result.run.run_id}: {result.ingest.valid_count} valid, "
        f"{result.ingest.duplicate_count} duplicate, {result.ingest.invalid_count} invalid, "
        f"{len(result.findings)} finding(s)",
        file=sys.stderr,
    )
    for plugin_run in result.plugin_runs:
        if plugin_run.error:
            _say(f"plugin {plugin_run.plugin} failed: {plugin_run.error}", file=sys.stderr)

    # "No findings" is only an answer if something was looked at. A gate in a
    # pipeline must not pass because the format was wrong (AIL-042).
    if not result.ingest.valid_count:
        _say("no valid record: nothing was analysed; check the file and --format", file=sys.stderr)
        if args.fail_on:
            return EXIT_ERROR
    if args.fail_on:
        cutoff = LEVEL_ORDER.index(args.fail_on)
        for finding in result.findings:
            if finding.risk and LEVEL_ORDER.index(finding.risk.level.value) >= cutoff:
                return EXIT_FINDINGS
    return EXIT_OK


def _cmd_runs(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    repository.initialise()
    runs = repository.list_runs(args.limit)
    if not runs:
        _say("no runs stored")
        return EXIT_OK
    _say(f"{'run_id':16} {'status':10} {'valid':>6} {'dup':>4} {'bad':>4}  fingerprint")
    for run in runs:
        _say(
            f"{run.run_id:16} {run.status.value:10} {run.valid_count:6} "
            f"{run.duplicate_count:4} {run.invalid_count:4}  {run.fingerprint.value[:16]}"
        )
    return EXIT_OK


def _cmd_runs_remove(args: argparse.Namespace) -> int:
    _must_exist(args.db)
    repository = open_repository(args.db)
    repository.initialise()
    if args.runs_command == "delete":
        doomed, reason = list(dict.fromkeys(args.run_ids)), "asked for by id"
    else:
        if args.older_than is None and args.keep is None:
            raise ConfigurationError("say what may go: --older-than DAYS, --keep N, or both")
        if min(args.older_than or 0, args.keep or 0) < 0:
            raise ConfigurationError("--older-than and --keep take no negative number")
        before = None
        if args.older_than is not None:
            before = datetime.now(timezone.utc) - timedelta(days=min(args.older_than, 36_500))
        chosen = repository.runs_to_prune(before=before, keep=args.keep)
        for run in chosen:
            _say(f"{run.run_id}  {run.created_at:%Y-%m-%d %H:%M}  {run.valid_count} events")
        if args.dry_run or not chosen:
            _say(f"{len(chosen)} run(s) would go; nothing was deleted")
            return EXIT_OK
        doomed = [run.run_id for run in chosen]
        rule = {"--older-than": args.older_than, "--keep": args.keep}
        reason = "prune " + " ".join(f"{k} {v}" for k, v in rule.items() if v is not None)
    count = repository.delete_runs(doomed, actor="cli", reason=reason)
    open_database(args.db).compact()
    _say(f"{count} run(s) deleted; decisions and the audit log are kept")
    return EXIT_OK


def _must_exist(target: str) -> None:
    """Opening creates a missing file, and an empty database has nothing wrong with it."""
    database = open_database(target)
    if isinstance(database, SqliteDatabase) and not Path(database.label).is_file():
        raise StorageError(f"there is no database {database.label}")


def _problems(target: str) -> tuple[list[str], str]:
    """Everything wrong with a database, and one line about what is in it."""
    problems = open_database(target).damage()
    if problems:
        return problems, ""  # asking damaged pages for more would only raise
    repository = open_repository(target)
    repository.initialise()
    audit = open_audit_log(target).verify()
    problems = repository.contradictions()
    if audit.problem:
        problems.append(f"audit log: {audit.problem}")
    runs = repository.list_runs(1_000_000)
    waiting = sum(run.status in (RunStatus.RUNNING, RunStatus.QUEUED) for run in runs)
    summary = f"{len(runs)} run(s), {audit.entries} audit entries"
    if waiting:
        summary += (
            f"; {waiting} not finished: still being computed, or interrupted "
            "(repeat the analysis, or runs delete)"
        )
    return problems, summary + (f"\naudit head: {audit.head}" if audit.head else "")


def _cmd_db(args: argparse.Namespace) -> int:
    _must_exist(args.db)
    if args.db_command == "check":
        problems, summary = _problems(args.db)
        for problem in problems:
            _say(f"PROBLEM: {problem}", file=sys.stderr)
        _say(summary or "the rest was not looked at")
        _say("no problem found" if not problems else f"{len(problems)} problem(s)")
        return EXIT_FINDINGS if problems else EXIT_OK

    target: Path = args.file
    if target.exists():
        raise ConfigurationError(f"{target} exists; a backup never replaces a file")
    # Written beside its name and renamed at the end: a file with the right name
    # is always a whole backup. Readable for its owner only, like the data in it.
    partial = target.with_name(target.name + ".partial")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(partial, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600))
        open_database(args.db).backup(partial)
        problems, summary = _problems(str(partial))
        if problems:
            raise StorageError(f"the copy is not sound, so it was not kept: {problems[0]}")
        partial.replace(target)
    except OSError as exc:
        raise StorageError(f"cannot write {target}: {exc.strerror}") from exc
    finally:
        partial.unlink(missing_ok=True)
    open_audit_log(args.db).record(
        actor="cli", action="database.copied", target=target.name, detail={}
    )
    _say(f"{summary}\nchecked and saved as {target}")
    return EXIT_OK


def _cmd_diff(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    repository.initialise()
    run_a = repository.get_run(args.run_a)
    run_b = repository.get_run(args.run_b)
    if run_a is None or run_b is None:
        missing = args.run_a if run_a is None else args.run_b
        _say(f"run not found: {missing}", file=sys.stderr)
        return EXIT_ERROR

    differences = run_a.fingerprint.differences(run_b.fingerprint)
    _say(f"comparing {run_a.run_id} -> {run_b.run_id}")
    _say("fingerprint differs in: " + (", ".join(differences) if differences else "nothing"))

    findings_a = {f.finding_id: f for f in repository.get_findings(args.run_a)}
    findings_b = {f.finding_id: f for f in repository.get_findings(args.run_b)}

    for finding_id in sorted(set(findings_b) - set(findings_a)):
        finding = findings_b[finding_id]
        _say(f"  + {finding.rule_id} {finding_id} {finding.title}")
    for finding_id in sorted(set(findings_a) - set(findings_b)):
        finding = findings_a[finding_id]
        _say(f"  - {finding.rule_id} {finding_id} {finding.title}")
    for finding_id in sorted(set(findings_a) & set(findings_b)):
        before, after = findings_a[finding_id], findings_b[finding_id]
        if before.risk and after.risk and before.risk.score != after.risk.score:
            _say(
                f"  ~ {after.rule_id} {finding_id} "
                f"{before.risk.score:.2f} -> {after.risk.score:.2f}"
            )
    return EXIT_OK


def _cmd_plugins(args: argparse.Namespace, settings: dict[str, object]) -> int:
    if args.plugins_command == "new":
        folder = create_plugin_package(args.name, args.out)
        _say(f"created {folder}")
        _say(f"next: pip install -e {folder} && phantom-core plugins check {args.name}")
        return EXIT_OK
    registry = discover_plugins()
    if args.plugins_command == "check":
        if args.plugin_id not in registry:
            raise ConfigurationError(
                f"unknown plugin '{args.plugin_id}'; available: {', '.join(sorted(registry))}"
            )
        problems = check_plugin(registry[args.plugin_id], settings)
        for problem in problems:
            _say(f"- {problem}")
        verdict = "breaks" if problems else "keeps"
        _say(f"{args.plugin_id} {verdict} the plugin contract")
        return EXIT_ERROR if problems else EXIT_OK
    if not registry:
        _say("no plugins discovered")
        return EXIT_OK
    _say(f"{'plugin_id':28} {'version':10} rules")
    for plugin_id in sorted(registry):
        factory = registry[plugin_id]
        rules = ", ".join(getattr(factory, "rule_ids", ()))
        _say(f"{plugin_id:28} {getattr(factory, 'version', '?'):10} {rules}")
    for declared in declared_plugins(settings):
        _say(f"{declared.plugin_id:28} {declared.version:10} {declared.rule.rule_id}")
    return EXIT_OK


def _cmd_rules(args: argparse.Namespace, settings: dict[str, object]) -> int:
    declared = declared_plugins(settings)
    if not declared:
        _say(f"the configuration holds no {SETTING}")
        return EXIT_OK
    events: tuple[Event, ...] = ()
    if args.path:
        source = source_for(
            _format_from_path(args.path, args.format), args.path, year=args.year, tz=args.tz
        )
        events = DataCollector().collect(source).events
        if not events:
            raise ValidationError(f"{args.path.name} holds no readable event to try the rules on")
    priors = settings.get("risk")
    priors = priors.get("rule_priors") if isinstance(priors, Mapping) else None
    broken = False
    for plugin in declared:
        rule = plugin.rule
        _say(f"{rule.rule_id}  {rule.title}")

        def fresh(rule: DeclaredRule = rule) -> DeclaredPlugin:
            return DeclaredPlugin(rule)

        for problem in check_plugin(fresh, settings):
            broken = True
            _say(f"  - {problem}")
        if not isinstance(priors, Mapping) or rule.rule_id not in priors:
            _say(f"  no prior: it scores by its evidence alone (risk.rule_priors.{rule.rule_id})")
        if events:
            context = AnalysisContext("rules-check", reference_time_of(events), settings)
            found = plugin.analyze(events, context)
            counted = sum(rule.counts(e) for e in events)
            _say(f"  {counted} of {len(events)} events count, {len(found)} finding(s)")
            for finding in sorted(found, key=lambda f: -len(f.evidence))[:3]:
                _say(f"    {finding.title}")
    _say(f"{len(declared)} rule(s) are " + ("broken" if broken else "well written"))
    return EXIT_ERROR if broken else EXIT_OK


LOOPBACK = ("127.0.0.1", "localhost", "::1")


def check_exposure(host: str, auth_enabled: bool, allow_unauthenticated: bool) -> None:
    """Refuse to put an API without keys on the network by accident (ADR-13)."""
    if host in LOOPBACK or auth_enabled or allow_unauthenticated:
        return
    raise ConfigurationError(
        f"refusing to listen on {host} without API keys: anyone who can reach it could "
        "start analyses and read every result. Turn on api.auth.enabled (or pass --auth) "
        "and create keys with `phantom-core keys create`, or pass --allow-unauthenticated "
        "if the network itself is trusted"
    )


def _cmd_explain(args: argparse.Namespace, settings: dict[str, object]) -> int:
    from phantom_core.explain import explain

    repository = open_repository(args.db)
    run_id = repository.resolve_run_id(args.run_id)
    findings = sorted(
        repository.get_findings(run_id),
        key=lambda f: -(f.risk.score if f.risk else 0.0),
    )
    if args.finding_id:
        findings = [f for f in findings if f.finding_id == args.finding_id]
    if not findings:
        raise RunNotFoundError(f"no matching finding in run {args.run_id}")
    finding = findings[0]
    result = explain(finding, settings)
    _say(f"{finding.finding_id}  {finding.title}")
    _say()
    for line in result.text.splitlines():
        _say(line)
    _say()
    label = "AI, local model" if result.source.startswith("llm:") else "rule-based"
    verified = "yes" if result.verified else "NO"
    _say(f"source: {result.source} ({label}); verified: {verified}")
    if result.unverified:
        _say(f"not in the finding: {', '.join(result.unverified)}")
    for note in result.notes:
        _say(f"note: {note}")
    return EXIT_OK


def _cmd_evidence(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    repository.initialise()
    if repository.get_run(args.run_id) is None:
        raise RunNotFoundError(f"no run with id '{args.run_id}'")
    run_id = repository.resolve_run_id(args.run_id)
    finding_id = args.finding_id
    if finding_id is None:
        findings = repository.get_findings(run_id)
        if not findings:
            raise RunNotFoundError(f"run {args.run_id} has no findings")
        finding_id = findings[0].finding_id
        _say(f"{finding_id}  {findings[0].title}")
    total, events = repository.get_evidence(run_id, finding_id, max(1, args.limit))
    for e in events:
        offset = (e.timestamp - events[0].timestamp).total_seconds()
        when = e.timestamp.isoformat(timespec="seconds")
        _say(
            f"{when}  +{offset:>7.0f}s  sev {e.severity}  {e.event_type:18} "
            f"{e.actor:16} {e.asset_id:14} {e.event_id}"
        )
    if total > len(events):
        _say(f"first {len(events)} of {total} events (--limit)")
    return EXIT_OK


def _cmd_sensitivity(args: argparse.Namespace, settings: dict[str, object]) -> int:
    from phantom_core.core.sensitivity import numeric_keys, sweep

    settings = apply_overrides(settings, _parse_overrides(args.overrides))
    values = None
    if args.values is not None:
        if len(args.key) != 1:
            raise ConfigurationError("--values needs exactly one --key")
        try:
            values = [json.loads(v) for v in args.values.split(",")]
        except json.JSONDecodeError:
            raise ConfigurationError(f"--values must be numbers, got '{args.values}'") from None
    source = source_for(
        _format_from_path(args.path, args.format), args.path, year=args.year, tz=args.tz
    )

    def progress(key: str) -> None:
        if sys.stderr.isatty():
            _say(f"trying other values of {key} ...", file=sys.stderr)

    keys = args.key or numeric_keys(settings)
    study = sweep(source, settings, keys, values, progress=progress)

    if args.as_json:
        for line in json.dumps(study.as_dict(), indent=2).splitlines():
            _say(line)
        return EXIT_OK
    _say(f"{study.events} events, {study.findings} finding(s) with the current settings")
    _say()
    width = max(len(s.key) for s in study.settings)
    _say(f"{'setting':{width}}  {'now':>7}  {'same findings for':20} what changes outside it")
    for s in study.settings:
        low, high = s.stable_range
        same = f"{low:g}" if low == high else f"{low:g} to {high:g}"
        tried = [o.value for o in s.outcomes]
        if low == min(tried) and high == max(tried):
            same += " (all)"
        changes = "; ".join(o.summary() for o in s.first_changes()) or "nothing in the values tried"
        _say(f"{s.key:{width}}  {s.current:>7g}  {same:20} {changes}")
    _say()
    _say("Only values that were tried count. A setting that changes nothing here may matter "
         "on other data.")
    return EXIT_OK


def _cmd_triage(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    repository.initialise()
    if args.triage_command == "summary":
        rules = repository.triage_summary()
        if not rules:
            _say("no decisions recorded")
            return EXIT_OK
        _say(f"{'rule':6} {'confirmed':>9} {'false_pos':>9} {'precision':>9}")
        for r in rules:
            _say(f"{r.rule_id:6} {r.confirmed:9} {r.false_positive:9} {r.precision or 0.0:9.2f}")
        _say("decided findings only; findings nobody reviewed are not counted")
        return EXIT_OK

    if repository.get_run(args.run_id) is None:
        raise RunNotFoundError(f"no run with id '{args.run_id}'")
    run_id = repository.resolve_run_id(args.run_id)
    if args.triage_command == "set":
        try:
            note = clean_note(args.note)
        except ValueError as exc:
            raise ValidationError(str(exc)) from None
        repository.add_decision(
            run_id, args.finding_id, Verdict(args.verdict),
            note=note, decided_by="cli", decided_at=datetime.now(timezone.utc),
        )
        _say(f"{args.finding_id}: {args.verdict}")
        return EXIT_OK
    if args.triage_command == "history":
        for d in repository.decision_history(run_id, args.finding_id):
            when = d.decided_at.isoformat(timespec="seconds")
            _say(f"{when}  {d.verdict.value:14} {d.decided_by}  {d.note}")
        return EXIT_OK
    decisions = repository.current_decisions(run_id)
    findings = repository.get_findings(run_id)
    hints = hints_for(findings)
    for f in findings:
        verdict = decisions[f.finding_id].verdict if f.finding_id in decisions else Verdict.OPEN
        score = f.risk.score if f.risk else 0.0
        _say(f"{f.finding_id}  {score:6.2f}  {f.rule_id:4} {verdict.value:14} {f.title}")
        if f.finding_id in hints:
            _say(f"{'':26}{hints[f.finding_id].text}")
    return EXIT_OK


def _cmd_keys(args: argparse.Namespace) -> int:
    from phantom_core.api.auth import KeyStore, Role

    store = KeyStore(args.db)
    if args.keys_command == "create":
        record, key = store.create(args.name, Role(args.role))
        _say(f"key_id: {record.key_id}  name: {record.name}  role: {record.role.value}")
        _say(f"key:    {key}")
        _say("Store it now; it is not saved anywhere and cannot be shown again.")
        return EXIT_OK
    if args.keys_command == "list":
        for r in store.list():
            state = f"revoked {r.revoked_at}" if r.revoked_at else "active"
            _say(f"{r.key_id}  {r.role.value:8} {r.name:24} created {r.created_at}  {state}")
        return EXIT_OK
    if store.revoke(args.key_id):
        _say(f"revoked {args.key_id}")
        return EXIT_OK
    _say(f"no active key with id {args.key_id}", file=sys.stderr)
    return EXIT_ERROR


def _cmd_audit(args: argparse.Namespace) -> int:
    if args.audit_command == "verify":
        try:
            anchor = Anchor.parse(args.anchor) if args.anchor else None
            if args.file:
                with args.file.open(encoding="utf-8") as lines:
                    check = verify_chain((from_line(line) for line in lines), anchor)
            else:
                check = open_audit_log(args.db).verify(anchor)
        except (OSError, ValueError) as exc:
            raise ValidationError(f"cannot check the audit log: {exc}") from None
        if check.problem:
            _say(f"CHANGED: {check.problem}", file=sys.stderr)
            _say(f"{check.entries} entries before that are in order", file=sys.stderr)
            return EXIT_FINDINGS
        _say(f"{check.entries} entries, unbroken")
        if check.head:
            _say(f"head: {check.head}")
            _say("Keep the head outside this machine and pass it to --anchor next time.")
        return EXIT_OK
    log = open_audit_log(args.db)
    if args.audit_command == "export":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        with args.out.open("w", encoding="utf-8", newline="\n") as out:
            for entry in log.everything():
                out.write(to_line(entry) + "\n")
                count += 1
        _say(f"{count} entries written to {args.out}")
        return EXIT_OK
    for entry in log.entries(max(1, args.limit), action=args.action):
        when = entry.at[:19].replace("T", " ")
        detail = "" if entry.detail == "{}" else entry.detail
        _say(f"{entry.seq:5}  {when}  {entry.action:18} {entry.actor:28} {entry.target}  {detail}")
    return EXIT_OK


def _cmd_serve(args: argparse.Namespace, settings: dict[str, object]) -> int:
    import uvicorn

    from phantom_core.api.app import DEFAULT_ALLOWED_HOSTS, create_app

    api_cfg = settings.get("api", {})
    if not isinstance(api_cfg, dict):
        api_cfg = {}
    auth_cfg = api_cfg.get("auth", {})
    auth_enabled = bool(args.auth) or (
        isinstance(auth_cfg, dict) and bool(auth_cfg.get("enabled", False))
    )
    host = args.host or api_cfg.get("host", "127.0.0.1")
    check_exposure(str(host), auth_enabled, bool(args.allow_unauthenticated))
    port = args.port or api_cfg.get("port", 8000)
    allowed = [str(h) for h in api_cfg.get("allowed_hosts", DEFAULT_ALLOWED_HOSTS)]
    allowed += list(args.allow_host)
    # Binding to one specific address is an explicit choice to be reached there.
    if str(host) not in ("0.0.0.0", "::"):
        allowed.append(str(host))
    app = create_app(settings, args.db, allowed_hosts=allowed, auth_enabled=auth_enabled)
    uvicorn.run(app, host=str(host), port=int(port))
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        settings = load_config(args.config)
        configure_logging(settings)
        args.db = database_target(args.db, os.environ.get("PHANTOM_CORE_DB"), settings)

        if args.command == "config":
            path = DEFAULT_CONFIG_PATH if DEFAULT_CONFIG_PATH.exists() else SHIPPED_CONFIG_PATH
            for line in path.read_text(encoding="utf-8").splitlines():
                _say(line)
            return EXIT_OK
        if args.command == "analyze":
            return _cmd_analyze(args, settings)
        if args.command == "runs":
            return _cmd_runs_remove(args) if args.runs_command else _cmd_runs(args)
        if args.command == "db":
            return _cmd_db(args)
        if args.command == "diff":
            return _cmd_diff(args)
        if args.command == "plugins":
            return _cmd_plugins(args, settings)
        if args.command == "rules":
            return _cmd_rules(args, settings)
        if args.command == "serve":
            return _cmd_serve(args, settings)
        if args.command == "keys":
            return _cmd_keys(args)
        if args.command == "audit":
            return _cmd_audit(args)
        if args.command == "evidence":
            return _cmd_evidence(args)
        if args.command == "sensitivity":
            return _cmd_sensitivity(args, settings)
        if args.command == "triage":
            return _cmd_triage(args)
        if args.command == "explain":
            return _cmd_explain(args, settings)
    except PhantomCoreError as exc:
        # Most often the run is fine and the database is another one.
        where = ""
        if isinstance(exc, RunNotFoundError):
            where = f" (looked in {open_database(args.db).label}; --db names another)"
        _say(f"{exc.error_code}: {exc}{where}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:  # pragma: no cover
        return EXIT_ERROR
    return EXIT_ERROR


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
