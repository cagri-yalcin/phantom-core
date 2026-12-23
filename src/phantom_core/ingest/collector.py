"""Validation, normalisation and duplicate handling.

This is the only place that decides whether a raw record becomes an
:class:`~phantom_core.domain.models.Event`. It reports *every* reason a record
failed rather than the first one, because an analyst fixing a feed wants the
whole list, not one error per re-run.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone

from phantom_core.domain.models import (
    KNOWN_EVENT_TYPES,
    SEVERITY_MAX,
    SEVERITY_MIN,
    UNKNOWN_EVENT_TYPE,
    DuplicateRecord,
    Event,
    IngestResult,
    RejectedRecord,
)
from phantom_core.ports import EventSource, RawRecord

REQUIRED_FIELDS = (
    "event_id",
    "timestamp",
    "source",
    "asset_id",
    "event_type",
    "severity",
    "actor",
)

#: Years a timestamp may lie in.
FIRST_YEAR, LAST_YEAR = 1970, 2999


def storable(text: str) -> str:
    """Characters that no database or UTF-8 file can hold, written out (``\\x00``).

    The event stays: rejecting it would hide it, and failing on it would hide all
    the others. That was the case, on PostgreSQL for a NUL character and everywhere
    for half a surrogate pair, which JSON can carry as ``\\ud800`` (AIL-047).
    """
    if "\x00" in text:
        text = text.replace("\x00", "\\x00")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        text = text.encode("utf-8", "backslashreplace").decode("utf-8")
    return text


def _parse_timestamp(value: str) -> datetime:
    """Parse an ISO 8601 timestamp and return it in UTC.

    A naive timestamp is rejected rather than assumed to be UTC: silently
    guessing a timezone would make correlation windows wrong by hours.
    """
    text = value.strip()
    if not text:
        raise ValueError("timestamp is empty")
    normalised = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(normalised)
    except ValueError as exc:
        raise ValueError(f"timestamp '{value}' is not ISO 8601") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp '{value}' has no timezone; UTC offset required")
    try:
        moment = parsed.astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError(f"timestamp '{value}' is outside the calendar") from exc
    # Windows are computed by adding and subtracting time; at the edges of the
    # calendar that fails, and one such record would have ended the whole run.
    if not FIRST_YEAR <= moment.year <= LAST_YEAR:
        raise ValueError(f"timestamp '{value}' is outside {FIRST_YEAR}-{LAST_YEAR}")
    return moment


def _parse_severity(value: str) -> int:
    text = value.strip()
    if not text:
        raise ValueError("severity is empty")
    try:
        number = int(text)
    except ValueError as exc:
        raise ValueError(f"severity '{value}' is not an integer") from exc
    if not SEVERITY_MIN <= number <= SEVERITY_MAX:
        raise ValueError(
            f"severity {number} outside the contract range {SEVERITY_MIN}-{SEVERITY_MAX}"
        )
    return number


class DataCollector:
    """Turns raw records into validated, normalised, de-duplicated events."""

    def __init__(self, *, reject_unknown_event_type: bool = False) -> None:
        self._reject_unknown = reject_unknown_event_type

    def collect(self, source: EventSource) -> IngestResult:
        events: list[Event] = []
        duplicates: list[DuplicateRecord] = []
        rejected: list[RejectedRecord] = []
        seen: dict[str, tuple[str, ...]] = {}
        total = 0

        for line_no, raw in source.read():
            total += 1
            record = {storable(str(k)): storable(str(v)) for k, v in raw.items()}
            reasons = self._validate(record)
            if reasons:
                rejected.append(
                    RejectedRecord(line_no=line_no, raw=dict(record), reasons=tuple(reasons))
                )
                continue

            event = self._build(record)
            signature = self._signature(event)
            previous = seen.get(event.event_id)
            if previous is not None:
                duplicates.append(
                    DuplicateRecord(
                        line_no=line_no,
                        event_id=event.event_id,
                        identical=previous == signature,
                    )
                )
                continue

            seen[event.event_id] = signature
            events.append(event)

        events.sort(key=lambda e: e.sort_key)
        return IngestResult(
            events=tuple(events),
            duplicates=tuple(duplicates),
            rejected=tuple(rejected),
            total_records=total,
        )

    def _validate(self, record: RawRecord) -> list[str]:
        """Collect every contract violation in this record."""
        if "__parse_error__" in record:
            return [f"record could not be parsed: {record['__parse_error__']}"]

        reasons: list[str] = []
        for field_name in REQUIRED_FIELDS:
            if field_name not in record:
                reasons.append(f"missing required field '{field_name}'")
            elif not str(record[field_name]).strip():
                reasons.append(f"field '{field_name}' is empty")

        if "timestamp" in record and str(record["timestamp"]).strip():
            try:
                _parse_timestamp(str(record["timestamp"]))
            except ValueError as exc:
                reasons.append(str(exc))

        if "severity" in record and str(record["severity"]).strip():
            try:
                _parse_severity(str(record["severity"]))
            except ValueError as exc:
                reasons.append(str(exc))

        if self._reject_unknown:
            event_type = str(record.get("event_type", "")).strip()
            if event_type and event_type not in KNOWN_EVENT_TYPES:
                reasons.append(f"event_type '{event_type}' is outside the known vocabulary")

        return reasons

    def _build(self, record: RawRecord) -> Event:
        event_type = str(record["event_type"]).strip()
        if event_type not in KNOWN_EVENT_TYPES:
            event_type = UNKNOWN_EVENT_TYPE
        return Event(
            event_id=str(record["event_id"]).strip(),
            timestamp=_parse_timestamp(str(record["timestamp"])),
            source=str(record["source"]).strip().lower(),
            asset_id=str(record["asset_id"]).strip(),
            event_type=event_type,
            severity=_parse_severity(str(record["severity"])),
            actor=str(record["actor"]).strip(),
        )

    @staticmethod
    def _signature(event: Event) -> tuple[str, ...]:
        return (
            event.timestamp.isoformat(),
            event.source,
            event.asset_id,
            event.event_type,
            str(event.severity),
            event.actor,
        )


def canonical_data_hash(events: Sequence[Event]) -> str:
    """Digest of an event set, independent of file name and record order.

    Two files holding the same events in a different order hash the same, which
    is what makes "the same data" a formal statement rather than a claim
    (ARCHITECTURE section 11).
    """
    lines = sorted(
        "\x1f".join(
            (
                e.event_id,
                e.timestamp.isoformat(),
                e.source,
                e.asset_id,
                e.event_type,
                str(e.severity),
                e.actor,
            )
        )
        for e in events
    )
    return hashlib.sha256("\x1e".join(lines).encode("utf-8")).hexdigest()[:32]


#: Top-level config sections about how the service runs, not what an analysis
#: produces. They stay out of the fingerprint: turning on API keys or debug
#: logging is not a different analysis (AIL-027). Every other key counts,
#: including unknown ones, so a new analysis section cannot be left out by
#: accident.
OPERATIONAL_SECTIONS = frozenset({"api", "logging", "storage", "explain"})


def config_hash(config: Mapping[str, object]) -> str:
    """Digest of the analysis configuration, stable across dict ordering."""
    config = {k: v for k, v in config.items() if k not in OPERATIONAL_SECTIONS}

    def canon(node: object) -> str:
        if isinstance(node, Mapping):
            inner = ",".join(f"{k}:{canon(node[k])}" for k in sorted(node, key=str))
            return "{" + inner + "}"
        if isinstance(node, (list, tuple)):
            return "[" + ",".join(canon(v) for v in node) + "]"
        if isinstance(node, bool):
            return "true" if node else "false"
        if isinstance(node, float):
            return repr(round(node, 10))
        return str(node)

    return hashlib.sha256(canon(config).encode("utf-8")).hexdigest()[:32]
