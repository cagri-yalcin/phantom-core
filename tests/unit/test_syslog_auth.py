"""auth.log adapter: line classification, timestamps, identity and end-to-end use."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.errors import ConfigurationError
from phantom_core.ingest.collector import DataCollector
from phantom_core.ingest.readers import source_for
from phantom_core.ingest.syslog_auth import MAX_LINE_LENGTH, SshdAuthLogSource, parse_timezone
from phantom_core.persist.sqlite import SqliteAnalysisRepository
from tests.conftest import SAMPLES

pytestmark = pytest.mark.unit

ISO = "2026-03-02T09:14:01.100000+03:00"


def _records(tmp_path: Path, *lines: str, **options: Any) -> list[dict[str, str]]:
    path = tmp_path / "auth.log"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [dict(r) for _, r in SshdAuthLogSource(path, **options).read()]


# ------------------------------------------------------------ classification


FAILED_FOR = "Failed password for"
SSHD_CASES = [
    (f"{FAILED_FOR} deploy from 203.0.113.7 port 40110 ssh2", "login_failed", "2", "deploy"),
    (f"{FAILED_FOR} invalid user admin from 198.51.100.23 port 5 ssh2",
     "login_failed", "3", "admin"),
    ("Failed publickey for git from 2001:db8::7 port 22 ssh2", "login_failed", "2", "git"),
    ("Accepted password for deploy from 203.0.113.7 port 40122 ssh2",
     "login_success", "1", "deploy"),
    ("Accepted publickey for alice from 192.0.2.10 port 51122 ssh2: ED25519 X",
     "login_success", "1", "alice"),
]


@pytest.mark.parametrize(("message", "event_type", "severity", "actor"), SSHD_CASES)
def test_sshd_lines_map_to_the_contract(
    tmp_path: Path, message: str, event_type: str, severity: str, actor: str
) -> None:
    (record,) = _records(tmp_path, f"{ISO} db-01 sshd[2210]: {message}")
    assert record["event_type"] == event_type
    assert record["severity"] == severity
    assert record["actor"] == actor
    assert record["asset_id"] == "db-01"
    assert record["source"] == "auth"


def test_sudo_becomes_privilege_change(tmp_path: Path) -> None:
    (record,) = _records(
        tmp_path,
        f"{ISO} db-01 sudo:   deploy : TTY=pts/0 ; PWD=/root ; USER=root ; COMMAND=/bin/bash",
    )
    assert (record["event_type"], record["severity"], record["actor"]) == (
        "privilege_change", "3", "deploy",
    )


@pytest.mark.parametrize(
    "message",
    [
        "Invalid user admin from 198.51.100.23 port 50001",
        "pam_unix(sshd:auth): authentication failure; logname= uid=0 user=deploy",
        "Connection closed by authenticating user deploy 203.0.113.7 port 1 [preauth]",
        "Received disconnect from 198.51.100.23 port 50016:11: Bye Bye [preauth]",
        "pam_unix(sshd:session): session opened for user alice(uid=1001) by (uid=0)",
    ],
)
def test_lines_that_duplicate_a_counted_line_are_ignored(tmp_path: Path, message: str) -> None:
    """Counting these as well would double every failure."""
    assert _records(tmp_path, f"{ISO} db-01 sshd[2210]: {message}") == []


def test_other_programs_are_ignored(tmp_path: Path) -> None:
    line = f"{ISO} web-01 CRON[1300]: pam_unix(cron:session): session opened for user root"
    assert _records(tmp_path, line) == []


def test_non_syslog_text_is_ignored_not_fatal(tmp_path: Path) -> None:
    assert _records(tmp_path, "this is not a log line", "", "   ") == []


def test_an_oversized_line_is_rejected_with_a_reason(tmp_path: Path) -> None:
    (record,) = _records(tmp_path, "x" * (MAX_LINE_LENGTH + 1))
    assert "longer than" in record["__parse_error__"]


# ---------------------------------------------------------------- timestamps


def test_iso_timestamps_are_converted_to_utc(tmp_path: Path) -> None:
    (record,) = _records(
        tmp_path, f"{ISO} db-01 sshd[1]: Failed password for a from 203.0.113.7 port 1 ssh2"
    )
    assert record["timestamp"] == "2026-03-02T06:14:01.100000Z"


def test_nanosecond_fractions_are_accepted(tmp_path: Path) -> None:
    (record,) = _records(
        tmp_path,
        "2026-03-02T09:14:01.123456789+0300 db-01 sshd[1]: "
        "Failed password for a from 203.0.113.7 port 1 ssh2",
    )
    assert record["timestamp"] == "2026-03-02T06:14:01.123456Z"


def test_rfc3164_without_year_or_zone_is_rejected_not_guessed(tmp_path: Path) -> None:
    (record,) = _records(
        tmp_path,
        "Mar  2 09:14:01 db-01 sshd[1]: Failed password for a from 203.0.113.7 port 1 ssh2",
    )
    assert "no year or time zone" in record["__parse_error__"]


def test_rfc3164_with_year_and_zone_is_converted(tmp_path: Path) -> None:
    (record,) = _records(
        tmp_path,
        "Mar  2 09:14:01 db-01 sshd[1]: Failed password for a from 203.0.113.7 port 1 ssh2",
        year=2026,
        tz="+03:00",
    )
    assert record["timestamp"] == "2026-03-02T06:14:01Z"


def test_year_rolls_over_inside_one_file(tmp_path: Path) -> None:
    records = _records(
        tmp_path,
        "Dec 31 23:59:40 vpn-01 sshd[1]: Failed password for r from 203.0.113.9 port 1 ssh2",
        "Jan  1 00:00:05 vpn-01 sshd[1]: Failed password for r from 203.0.113.9 port 1 ssh2",
        year=2025,
        tz="UTC",
    )
    assert [r["timestamp"][:10] for r in records] == ["2025-12-31", "2026-01-01"]


@pytest.mark.parametrize(("value", "hours"), [("UTC", 0), ("+03:00", 3), ("-0530", -5.5)])
def test_fixed_offsets_and_utc_parse(value: str, hours: float) -> None:
    from datetime import datetime

    offset = parse_timezone(value).utcoffset(datetime(2026, 1, 1))
    assert offset is not None
    assert offset.total_seconds() == hours * 3600


def test_iana_zone_names_parse_when_available() -> None:
    from datetime import datetime

    try:
        zone = parse_timezone("Europe/Istanbul")
    except ConfigurationError:
        pytest.skip("no IANA time zone database on this platform")
    offset = zone.utcoffset(datetime(2026, 6, 1))
    assert offset is not None and offset.total_seconds() == 3 * 3600


def test_unknown_zone_is_a_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="unknown time zone"):
        parse_timezone("Mars/Olympus_Mons")


# ------------------------------------------------------------------ identity


def test_event_ids_are_stable_across_reads(tmp_path: Path) -> None:
    line = f"{ISO} db-01 sshd[1]: Failed password for a from 203.0.113.7 port 1 ssh2"
    first = _records(tmp_path, line)
    second = _records(tmp_path, line)
    assert first[0]["event_id"] == second[0]["event_id"]


def test_identical_repeated_lines_are_distinct_events(tmp_path: Path) -> None:
    """Two identical failures in the same second are two failures, not a duplicate."""
    line = f"{ISO} db-01 sshd[1]: Failed password for a from 203.0.113.7 port 1 ssh2"
    records = _records(tmp_path, line, line)
    assert len({r["event_id"] for r in records}) == 2
    result = DataCollector().collect(source_for("sshd", tmp_path / "auth.log"))
    assert (result.valid_count, result.duplicate_count) == (2, 0)


def test_appending_lines_does_not_change_earlier_ids(tmp_path: Path) -> None:
    line = f"{ISO} db-01 sshd[1]: Failed password for a from 203.0.113.7 port 1 ssh2"
    later = f"{ISO} db-01 sshd[1]: Accepted password for a from 203.0.113.7 port 1 ssh2"
    before = _records(tmp_path, line)
    after = _records(tmp_path, line, later)
    assert after[0]["event_id"] == before[0]["event_id"]


# ----------------------------------------------------------------- end to end


def test_sample_auth_log_detects_the_planted_intrusion(
    settings: dict[str, Any], tmp_path: Path
) -> None:
    repository = SqliteAnalysisRepository(tmp_path / "a.db")
    repository.initialise()
    result = AnalysisEngine(repository).run(source_for("sshd", SAMPLES / "auth.log"), settings)

    assert result.ingest.valid_count == 19
    assert result.ingest.invalid_count == 0
    rules = {f.rule_id for f in result.findings}
    assert rules == {"P-1", "P-3", "P-4", "P-5"}
    top = result.findings[0]
    assert top.rule_id == "P-4"
    assert top.risk is not None and top.risk.level.value == "critical"
    assert all(f.details.get("actor") != "bob" for f in result.findings), (
        "one typo followed by a login and a routine sudo must stay quiet"
    )


def test_cli_infers_the_format_from_the_extension(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    from phantom_core.cli import main

    out = tmp_path / "r.json"
    code = main([
        "--config", "config/default.yaml", "--db", str(tmp_path / "c.db"),
        "analyze", str(SAMPLES / "auth_rfc3164.log"), "--year", "2025", "--tz", "+03:00",
        "--out", str(out),
    ])
    capsys.readouterr()
    assert code == 0
    summary = json.loads(out.read_text(encoding="utf-8"))["summary"]
    assert (summary["valid_events"], summary["findings"]) == (5, 1)
