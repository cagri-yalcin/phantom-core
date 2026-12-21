"""Command line interface.

Subcommands:

``analyze``   run the pipeline over a file and write a report
``runs``      list stored runs
``diff``      compare two runs and attribute the difference
``plugins``   list discovered plugins
``serve``     start the REST API
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from phantom_core import CODE_VERSION
from phantom_core.config import apply_overrides, load_config
from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.errors import PhantomCoreError
from phantom_core.ingest.readers import source_for
from phantom_core.observability.logging import configure_logging
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from phantom_core.plugins.manager import discover_plugins
from phantom_core.report.writers import writer_for

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2

LEVEL_ORDER = ("info", "low", "medium", "high", "critical")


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
    parser.add_argument("--db", type=Path, default=Path("phantom_core.db"), help="SQLite path")
    sub = parser.add_subparsers(dest="command", required=True)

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
    analyze.add_argument("--report", choices=("json", "csv", "attack-layer"), default="json")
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

    runs = sub.add_parser("runs", help="list stored runs")
    runs.add_argument("--limit", type=int, default=20)

    diff = sub.add_parser("diff", help="compare two runs")
    diff.add_argument("run_a")
    diff.add_argument("run_b")

    sub.add_parser("plugins", help="list discovered plugins")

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
    repository = SqliteAnalysisRepository(args.db)
    repository.initialise()

    reference = None
    if args.now:
        parsed = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        reference = parsed.astimezone(timezone.utc)

    source = source_for(
        _format_from_path(args.path, args.format), args.path, year=args.year, tz=args.tz
    )
    result = AnalysisEngine(repository).run(source, settings, reference_time=reference)

    report = writer_for(args.report).write(result)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"report written to {args.out}")
    else:
        print(report)

    print(
        f"run {result.run.run_id}: {result.ingest.valid_count} valid, "
        f"{result.ingest.duplicate_count} duplicate, {result.ingest.invalid_count} invalid, "
        f"{len(result.findings)} finding(s)",
        file=sys.stderr,
    )
    for plugin_run in result.plugin_runs:
        if plugin_run.error:
            print(f"plugin {plugin_run.plugin} failed: {plugin_run.error}", file=sys.stderr)

    if args.fail_on:
        cutoff = LEVEL_ORDER.index(args.fail_on)
        for finding in result.findings:
            if finding.risk and LEVEL_ORDER.index(finding.risk.level.value) >= cutoff:
                return EXIT_FINDINGS
    return EXIT_OK


def _cmd_runs(args: argparse.Namespace) -> int:
    repository = SqliteAnalysisRepository(args.db)
    repository.initialise()
    runs = repository.list_runs(args.limit)
    if not runs:
        print("no runs stored")
        return EXIT_OK
    print(f"{'run_id':16} {'status':10} {'valid':>6} {'dup':>4} {'bad':>4}  fingerprint")
    for run in runs:
        print(
            f"{run.run_id:16} {run.status.value:10} {run.valid_count:6} "
            f"{run.duplicate_count:4} {run.invalid_count:4}  {run.fingerprint.value[:16]}"
        )
    return EXIT_OK


def _cmd_diff(args: argparse.Namespace) -> int:
    repository = SqliteAnalysisRepository(args.db)
    repository.initialise()
    run_a = repository.get_run(args.run_a)
    run_b = repository.get_run(args.run_b)
    if run_a is None or run_b is None:
        missing = args.run_a if run_a is None else args.run_b
        print(f"run not found: {missing}", file=sys.stderr)
        return EXIT_ERROR

    differences = run_a.fingerprint.differences(run_b.fingerprint)
    print(f"comparing {run_a.run_id} -> {run_b.run_id}")
    print("fingerprint differs in: " + (", ".join(differences) if differences else "nothing"))

    findings_a = {f.finding_id: f for f in repository.get_findings(args.run_a)}
    findings_b = {f.finding_id: f for f in repository.get_findings(args.run_b)}

    for finding_id in sorted(set(findings_b) - set(findings_a)):
        finding = findings_b[finding_id]
        print(f"  + {finding.rule_id} {finding_id} {finding.title}")
    for finding_id in sorted(set(findings_a) - set(findings_b)):
        finding = findings_a[finding_id]
        print(f"  - {finding.rule_id} {finding_id} {finding.title}")
    for finding_id in sorted(set(findings_a) & set(findings_b)):
        before, after = findings_a[finding_id], findings_b[finding_id]
        if before.risk and after.risk and before.risk.score != after.risk.score:
            print(
                f"  ~ {after.rule_id} {finding_id} "
                f"{before.risk.score:.2f} -> {after.risk.score:.2f}"
            )
    return EXIT_OK


def _cmd_plugins() -> int:
    registry = discover_plugins()
    if not registry:
        print("no plugins discovered")
        return EXIT_OK
    print(f"{'plugin_id':28} {'version':10} rules")
    for plugin_id in sorted(registry):
        factory = registry[plugin_id]
        rules = ", ".join(getattr(factory, "rule_ids", ()))
        print(f"{plugin_id:28} {getattr(factory, 'version', '?'):10} {rules}")
    return EXIT_OK


def _cmd_serve(args: argparse.Namespace, settings: dict[str, object]) -> int:
    import uvicorn

    from phantom_core.api.app import DEFAULT_ALLOWED_HOSTS, create_app

    api_cfg = settings.get("api", {})
    if not isinstance(api_cfg, dict):
        api_cfg = {}
    host = args.host or api_cfg.get("host", "127.0.0.1")
    port = args.port or api_cfg.get("port", 8000)
    allowed = [str(h) for h in api_cfg.get("allowed_hosts", DEFAULT_ALLOWED_HOSTS)]
    allowed += list(args.allow_host)
    # Binding to one specific address is an explicit choice to be reached there.
    if str(host) not in ("0.0.0.0", "::"):
        allowed.append(str(host))
    app = create_app(settings, args.db, allowed_hosts=allowed)
    uvicorn.run(app, host=str(host), port=int(port))
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        settings = load_config(args.config)
        configure_logging(settings)

        if args.command == "analyze":
            return _cmd_analyze(args, settings)
        if args.command == "runs":
            return _cmd_runs(args)
        if args.command == "diff":
            return _cmd_diff(args)
        if args.command == "plugins":
            return _cmd_plugins()
        if args.command == "serve":
            return _cmd_serve(args, settings)
    except PhantomCoreError as exc:
        print(f"{exc.error_code}: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:  # pragma: no cover
        return EXIT_ERROR
    return EXIT_ERROR


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
