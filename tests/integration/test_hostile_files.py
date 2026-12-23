"""Whoever can write to a log must not be able to stop or to forge the analysis (AIL-047).

Runs on both databases: a character one of them cannot hold is the classic example.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest

from phantom_core.core.engine import AnalysisEngine
from phantom_core.domain.errors import PhantomCoreError, SourceUnreadableError
from phantom_core.domain.models import AnalysisResult
from phantom_core.ingest.readers import source_for
from phantom_core.report.writers import writer_for
from tests.conftest import SAMPLES

pytestmark = pytest.mark.integration


def record(number: int, **changes: Any) -> dict[str, Any]:
    return {
        "event_id": f"E{number}", "timestamp": f"2026-01-01T10:0{number}:00Z", "source": "auth",
        "asset_id": "LAB-01", "event_type": "login_failed", "severity": 2, "actor": "u1", **changes,
    }


@pytest.fixture
def analyse(repository: Any, settings: dict[str, Any], tmp_path: Path) -> Any:
    def run(name: str, data: str | bytes, **options: Any) -> AnalysisResult:
        path = tmp_path / name
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        kind = {"json": "json", "csv": "csv", "log": "sshd"}[path.suffix[1:]]
        result = AnalysisEngine(repository).run(source_for(kind, path, **options), settings)
        for writer in ("json", "csv", "attack-layer"):
            str(writer_for(writer).write(result)).encode("utf-8")
        assert len(repository.get_findings(result.run.run_id)) == len(result.findings)
        return result

    return run


ATTACK = [record(i) for i in range(4)]


@pytest.mark.parametrize("actor", ["\x00", "a\x00b", "\ud800", "x\udfff", "\u202e", "\x1b[2J"])
def test_a_strange_name_neither_stops_the_analysis_nor_hides_its_event(
    analyse: Any, actor: str
) -> None:
    result = analyse("e.json", json.dumps([*ATTACK, record(5, actor=actor)]))
    assert result.ingest.valid_count == 5 and result.ingest.invalid_count == 0
    assert "P-1" in {f.rule_id for f in result.findings}


def test_the_burst_of_an_account_with_such_a_name_is_found(analyse: Any) -> None:
    result = analyse("e.json", json.dumps([record(i, actor="evil\x00") for i in range(4)]))
    assert [f.details["actor"] for f in result.findings if f.rule_id == "P-1"] == ["evil\\x00"]


@pytest.mark.parametrize(
    "stamp",
    ["0001-01-01T00:00:00Z", "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59Z",
     "9999-12-31T23:59:59-14:00", "1969-12-31T23:59:59Z"],
)
def test_a_time_at_the_edge_of_the_calendar_costs_one_record(analyse: Any, stamp: str) -> None:
    result = analyse("e.json", json.dumps([*ATTACK, record(5, timestamp=stamp)]))
    assert (result.ingest.valid_count, result.ingest.invalid_count) == (4, 1)
    assert "outside" in result.ingest.rejected[0].reasons[0]


def test_a_csv_row_with_more_columns_or_a_huge_field(analyse: Any) -> None:
    text = (SAMPLES / "acceptance.csv").read_text(encoding="utf-8")
    last = text.strip().splitlines()[-1]
    more = analyse("a.csv", text + last.replace("E", "X", 1) + ",a,b\n")
    assert more.ingest.total_records == 8
    huge = analyse("b.csv", text + "X9,2026-01-01T10:09:00Z,auth,LAB-01,error,1," + "x" * 200_000)
    assert huge.ingest.valid_count == 6


@pytest.mark.parametrize("line", ['{"a":' * 5000, "[" * 5000, '{"severity": ' + "9" * 5000 + "}"])
def test_a_json_line_no_parser_likes_costs_one_record(analyse: Any, line: str) -> None:
    text = "\n".join(json.dumps(r) for r in ATTACK) + "\n" + line + "\n"
    result = analyse("e.json", text)
    assert (result.ingest.valid_count, result.ingest.invalid_count) == (4, 1)


LOG = "2026-01-01T10:0{}:00Z web sshd[1]: Failed password for {} from 192.0.2.1 port 22 ssh2\n"


@pytest.mark.parametrize("ending", ["\u2028", "\u2029", "\x85", "\x0b", "\x0c", "\x1c", "\r"])
def test_a_name_cannot_forge_a_line(analyse: Any, ending: str) -> None:
    """Python's splitlines sees a line end in each of these; a log does not."""
    forged = f"x{ending}2026-01-01T10:05:00Z web sshd[1]: Accepted password for root"
    text = "".join(LOG.format(i, "bob") for i in range(4)) + LOG.format(4, forged)
    result = analyse("auth.log", text)
    assert "login_success" not in {e.event_type for e in result.ingest.events}
    assert "P-1" in {f.rule_id for f in result.findings}


def test_the_same_character_inside_json_lines_hides_nothing(analyse: Any) -> None:
    rows = [record(i, actor="u\u20281") for i in range(4)]
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
    assert analyse("e.json", text).ingest.valid_count == 4


def test_a_byte_that_is_no_utf8_costs_nothing(analyse: Any) -> None:
    text = "".join(LOG.format(i, "bob") for i in range(4)).encode() + b"\xff\xfe\x80\n"
    assert "P-1" in {f.rule_id for f in analyse("auth.log", text).findings}


def test_impossible_times_in_a_log(analyse: Any) -> None:
    text = "".join(LOG.format(i, "bob") for i in range(4))
    bad = "2026-02-30T10:00:00Z web sshd[1]: Failed password for x from 192.0.2.1 port 22 ssh2\n"
    assert analyse("auth.log", text + bad).ingest.invalid_count == 1
    old = "Feb 30 25:61:61 web sshd[1]: Failed password for x from 192.0.2.1 port 22 ssh2\n"
    assert analyse("b.log", text + old, year=2026, tz="UTC").ingest.invalid_count == 1


def test_utf16_is_named(analyse: Any) -> None:
    with pytest.raises(SourceUnreadableError, match="UTF-16"):
        analyse("a.csv", "event_id".encode("utf-16"))


def test_damaged_files_end_in_a_result_or_a_reason(analyse: Any) -> None:
    rng = random.Random(2026)
    files = {
        "a.csv": (SAMPLES / "acceptance.csv").read_bytes(),
        "b.json": (SAMPLES / "acceptance.json").read_bytes(),
        "c.log": (SAMPLES / "auth.log").read_bytes(),
    }
    junk = [b"\x00", b'"', b",", b"\n", b"\r", b"\xff", b"\\ud800", b"\\u0000", b"{", b"["]
    junk.append(b"9" * 5000)
    ended = 0
    for number in range(250):
        name = rng.choice(list(files))
        data = bytearray(files[name])
        for _ in range(rng.randint(1, 4)):
            at = rng.randrange(len(data))
            piece = rng.choice([*junk, bytes([rng.randrange(256)])])
            data[at : at + rng.choice([0, 1, 20])] = piece
        try:
            analyse(f"{number}{name}", bytes(data))
            ended += 1
        except PhantomCoreError:
            continue
    assert ended > 100
