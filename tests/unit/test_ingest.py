"""Validation, normalisation and duplicate handling."""

from __future__ import annotations

from pathlib import Path

import pytest

from phantom_core.domain.errors import SourceUnreadableError, UnsupportedFormatError
from phantom_core.ingest.collector import DataCollector, canonical_data_hash, config_hash
from phantom_core.ingest.readers import source_for

pytestmark = pytest.mark.unit


def test_contract_sample_splits_into_valid_duplicate_and_invalid(acceptance_csv: Path) -> None:
    result = DataCollector().collect(source_for("csv", acceptance_csv))
    assert (result.total_records, result.valid_count, result.duplicate_count,
            result.invalid_count) == (7, 5, 1, 1)


def test_invalid_record_reports_every_reason_not_just_the_first(acceptance_csv: Path) -> None:
    """E06 breaks two rules at once; an analyst fixing a feed wants both."""
    result = DataCollector().collect(source_for("csv", acceptance_csv))
    (rejected,) = result.rejected
    assert rejected.raw["event_id"] == "E06"
    assert len(rejected.reasons) == 2
    assert any("ISO 8601" in reason for reason in rejected.reasons)
    assert any("severity" in reason for reason in rejected.reasons)


def test_duplicate_is_flagged_as_identical(acceptance_csv: Path) -> None:
    result = DataCollector().collect(source_for("csv", acceptance_csv))
    (duplicate,) = result.duplicates
    assert duplicate.event_id == "E05"
    assert duplicate.identical is True


def test_csv_and_json_of_the_same_data_agree(acceptance_csv: Path, acceptance_json: Path) -> None:
    collector = DataCollector()
    from_csv = collector.collect(source_for("csv", acceptance_csv))
    from_json = collector.collect(source_for("json", acceptance_json))
    assert [e.event_id for e in from_csv.events] == [e.event_id for e in from_json.events]
    assert canonical_data_hash(from_csv.events) == canonical_data_hash(from_json.events)


def test_data_hash_ignores_record_order(acceptance_csv: Path) -> None:
    result = DataCollector().collect(source_for("csv", acceptance_csv))
    shuffled = list(reversed(result.events))
    assert canonical_data_hash(result.events) == canonical_data_hash(shuffled)


def test_naive_timestamp_is_rejected_rather_than_assumed_utc(tmp_path: Path) -> None:
    """Guessing a timezone would shift correlation windows by hours."""
    path = tmp_path / "naive.csv"
    path.write_text(
        "event_id,timestamp,source,asset_id,event_type,severity,actor\n"
        "E1,2026-01-01T10:00:00,auth,LAB-01,login_failed,2,u1\n",
        encoding="utf-8",
    )
    result = DataCollector().collect(source_for("csv", path))
    assert result.valid_count == 0
    assert "no timezone" in result.rejected[0].reasons[0]


def test_unknown_event_type_is_kept_by_default(tmp_path: Path) -> None:
    path = tmp_path / "unknown.csv"
    path.write_text(
        "event_id,timestamp,source,asset_id,event_type,severity,actor\n"
        "E1,2026-01-01T10:00:00Z,app,LAB-01,quantum_tunnelling,2,u1\n",
        encoding="utf-8",
    )
    result = DataCollector().collect(source_for("csv", path))
    assert result.valid_count == 1
    assert result.events[0].event_type == "unknown"


def test_unknown_event_type_can_be_rejected_by_configuration(tmp_path: Path) -> None:
    path = tmp_path / "unknown.csv"
    path.write_text(
        "event_id,timestamp,source,asset_id,event_type,severity,actor\n"
        "E1,2026-01-01T10:00:00Z,app,LAB-01,quantum_tunnelling,2,u1\n",
        encoding="utf-8",
    )
    result = DataCollector(reject_unknown_event_type=True).collect(source_for("csv", path))
    assert result.invalid_count == 1


def test_missing_header_field_fails_the_whole_read(tmp_path: Path) -> None:
    path = tmp_path / "bad_header.csv"
    path.write_text("event_id,timestamp\nE1,2026-01-01T10:00:00Z\n", encoding="utf-8")
    with pytest.raises(SourceUnreadableError, match="missing contract fields"):
        list(source_for("csv", path).read())


def test_empty_json_file_is_reported_not_silently_empty(tmp_path: Path) -> None:
    path = tmp_path / "empty.json"
    path.write_text("", encoding="utf-8")
    with pytest.raises(SourceUnreadableError):
        list(source_for("json", path).read())


def test_one_bad_json_line_does_not_sink_the_file(tmp_path: Path) -> None:
    path = tmp_path / "lines.json"
    path.write_text(
        '{"event_id":"E1","timestamp":"2026-01-01T10:00:00Z","source":"auth",'
        '"asset_id":"LAB-01","event_type":"login_failed","severity":2,"actor":"u1"}\n'
        "{not json\n",
        encoding="utf-8",
    )
    result = DataCollector().collect(source_for("json", path))
    assert result.valid_count == 1
    assert result.invalid_count == 1


def test_unsupported_format_names_what_is_supported() -> None:
    with pytest.raises(UnsupportedFormatError, match="csv, json"):
        source_for("parquet", "x.parquet")


def test_config_hash_is_stable_across_key_order() -> None:
    assert config_hash({"a": 1, "b": {"c": 2, "d": 3}}) == config_hash(
        {"b": {"d": 3, "c": 2}, "a": 1}
    )


def test_config_hash_changes_when_a_value_changes() -> None:
    assert config_hash({"risk": {"tau": 45.0}}) != config_hash({"risk": {"tau": 46.0}})


@pytest.mark.parametrize("section", ["api", "logging", "storage", "explain"])
def test_operational_settings_do_not_change_the_fingerprint(section: str) -> None:
    """AIL-027: enabling API keys or debug logging is not a different analysis."""
    base = {"risk": {"tau": 45.0}, section: {"enabled": False}}
    changed = {"risk": {"tau": 45.0}, section: {"enabled": True, "level": "DEBUG"}}
    assert config_hash(base) == config_hash(changed)


def test_an_unknown_section_still_counts() -> None:
    """A new analysis section must not be left out of the fingerprint by accident."""
    assert config_hash({"new_rules": {"x": 1}}) != config_hash({"new_rules": {"x": 2}})
