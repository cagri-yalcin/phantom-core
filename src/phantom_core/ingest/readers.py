"""Event source adapters: CSV and JSON.

Readers do no validation. They turn a medium into ``(line_no, record)`` pairs and
report a digest of what they read. Deciding whether a record is acceptable is a
domain concern and lives in :mod:`phantom_core.ingest.collector`.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Callable, Iterator
from pathlib import Path

from phantom_core.domain.errors import SourceUnreadableError, UnsupportedFormatError
from phantom_core.ports import EventSource, RawRecord

#: Guard against a pathological input exhausting memory. 512 MiB.
MAX_SOURCE_BYTES = 512 * 1024 * 1024

# One long field must not end the reading of all the others; the file is limited anyway.
csv.field_size_limit(MAX_SOURCE_BYTES)

#: Name for values beyond the last column of the header.
EXTRA_COLUMNS = "(more columns than the header)"

CONTRACT_FIELDS = (
    "event_id",
    "timestamp",
    "source",
    "asset_id",
    "event_type",
    "severity",
    "actor",
)


def _read_text(path: Path) -> str:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise SourceUnreadableError(f"cannot stat {path}: {exc}") from exc
    if size > MAX_SOURCE_BYTES:
        raise SourceUnreadableError(
            f"{path} is {size} bytes, above the {MAX_SOURCE_BYTES} byte limit"
        )
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SourceUnreadableError(f"cannot read {path}: {exc}") from exc
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise SourceUnreadableError(f"{path} is UTF-16; save it as UTF-8")
    # A byte that is no UTF-8 becomes visible text (\\xff) in its own record. Giving
    # up the file would let whoever can write one byte to a log switch the analysis off.
    return data.decode("utf-8-sig", errors="backslashreplace")


def lines_of(text: str) -> list[str]:
    """Lines end at a line feed and nowhere else.

    ``str.splitlines`` also splits at U+2028, form feeds and others. A log keeps such
    a character inside a line, so a user name holding one could have forged an event.
    """
    lines = text.split("\n")
    if lines and not lines[-1]:
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


class CsvEventSource:
    """Reads the contract as CSV with a header row."""

    format_name = "csv"

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._text: str | None = None

    def _load(self) -> str:
        if self._text is None:
            self._text = _read_text(self._path)
        return self._text

    def read(self) -> Iterator[tuple[int, RawRecord]]:
        text = self._load()
        # Python 3.10 refuses a NUL character; the collector would write it this way.
        reader = csv.DictReader(
            io.StringIO(text.replace("\x00", "\\x00"), newline=""), restkey=EXTRA_COLUMNS
        )
        if reader.fieldnames is None:
            raise SourceUnreadableError(f"{self._path} has no header row")
        missing = [f for f in CONTRACT_FIELDS if f not in reader.fieldnames]
        if missing:
            raise SourceUnreadableError(
                f"{self._path} header is missing contract fields: {', '.join(missing)}"
            )
        # DictReader starts at the row after the header, so line 2 is the first record.
        try:
            for offset, row in enumerate(reader, start=2):
                yield offset, {k: ("" if v is None else str(v)) for k, v in row.items()}
        except csv.Error as exc:
            raise SourceUnreadableError(f"{self._path} is not valid CSV: {exc}") from exc

    def content_digest(self) -> str:
        return hashlib.sha256(self._load().encode("utf-8")).hexdigest()[:32]


class JsonEventSource:
    """Reads the contract as a JSON array of objects, or as JSON Lines."""

    format_name = "json"

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._text: str | None = None

    def _load(self) -> str:
        if self._text is None:
            self._text = _read_text(self._path)
        return self._text

    def read(self) -> Iterator[tuple[int, RawRecord]]:
        text = self._load().strip()
        if not text:
            raise SourceUnreadableError(f"{self._path} is empty")

        if text[0] == "[":
            try:
                payload = json.loads(text)
            except (ValueError, RecursionError) as exc:
                raise SourceUnreadableError(f"{self._path} is not valid JSON: {exc}") from exc
            if not isinstance(payload, list):
                raise SourceUnreadableError(f"{self._path} must hold a JSON array")
            for offset, item in enumerate(payload, start=1):
                yield offset, _stringify(item, self._path, offset)
            return

        # JSON Lines: one object per line, so a single bad line is recoverable.
        for offset, line in enumerate(lines_of(text), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                item = json.loads(stripped)
            except (ValueError, RecursionError):  # also a number too long, or nested too deep
                # Surfaced as a rejected record, not a fatal read error.
                yield offset, {"__parse_error__": stripped[:200]}
                continue
            yield offset, _stringify(item, self._path, offset)

    def content_digest(self) -> str:
        return hashlib.sha256(self._load().encode("utf-8")).hexdigest()[:32]


def _stringify(item: object, path: Path, offset: int) -> RawRecord:
    if not isinstance(item, dict):
        return {"__parse_error__": f"record {offset} in {path.name} is not an object"}
    out: dict[str, str] = {}
    for key, value in item.items():
        if value is None:
            out[str(key)] = ""
        elif isinstance(value, bool):
            out[str(key)] = "true" if value else "false"
        else:
            out[str(key)] = str(value)
    return out


def _sshd_source(path: Path | str, **options: object) -> EventSource:
    # Imported lazily: the adapter imports this module for _read_text.
    from phantom_core.ingest.syslog_auth import SshdAuthLogSource

    year = options.get("year")
    tz = options.get("tz")
    return SshdAuthLogSource(
        path,
        year=int(year) if isinstance(year, (int, str)) and str(year) else None,
        tz=str(tz) if tz else None,
    )


def _plain(factory: Callable[[Path | str], EventSource]) -> Callable[..., EventSource]:
    def build(path: Path | str, **_options: object) -> EventSource:
        return factory(path)

    return build


_READERS: dict[str, Callable[..., EventSource]] = {
    "csv": _plain(CsvEventSource),
    "json": _plain(JsonEventSource),
    "sshd": _sshd_source,
}


def source_for(format_name: str, path: Path | str, **options: object) -> EventSource:
    """Return the reader registered for ``format_name``.

    Adding a format means adding an entry here; nothing in the core changes.
    ``options`` carries format-specific settings (``year`` and ``tz`` for sshd).
    """
    try:
        factory = _READERS[format_name.lower()]
    except KeyError:
        supported = ", ".join(sorted(_READERS))
        raise UnsupportedFormatError(
            f"no reader for format '{format_name}'; supported: {supported}"
        ) from None
    return factory(path, **options)
