"""Adapter: OpenSSH / sudo entries from a Linux ``auth.log`` into the data contract.

The challenge's shared dataset link points at the AIT Log Data Set, whose hosts
write ordinary syslog ``auth.log`` files. Those are not in the seven-field
contract, so they cannot be analysed directly. Rather than teach the core a log
format (which ADR-1 forbids), this adapter turns lines into contract records and
hands them to the same validating collector as CSV and JSON. Nothing in the core
knows this module exists.

What maps to what:

==================================================  =================  ========
Line                                                event_type         severity
==================================================  =================  ========
``Failed password for <user> from <ip>``            login_failed       2
``Failed password for invalid user <user> ...``     login_failed       3
``Failed publickey for <user> ...``                 login_failed       2
``Accepted password|publickey|... for <user> ...``  login_success      1
``sudo: <user> : ... COMMAND=...``                  privilege_change   3
==================================================  =================  ========

Deliberately ignored, because each one duplicates a line above and counting both
would double every failure: ``Invalid user``, ``pam_unix(...): authentication
failure``, ``Disconnected from``, ``Connection closed by``, ``[preauth]`` notices.

Two timestamp formats:

* ISO 8601 with offset (rsyslog ``RSYSLOG_FileFormat``, journald export):
  converted to UTC directly.
* RFC 3164 (``Mar  1 09:15:02``): carries **neither year nor time zone**. The
  adapter refuses to guess either; it needs ``year`` and ``tz``. A guessed zone
  would shift every correlation window by hours, which is exactly the error the
  collector already refuses for naive ISO timestamps. A December-to-January
  rollover inside one file advances the year.

Known contract limit: the source IP is read but has no field to go into. The
actor is the account name, as the contract defines it. IP-based analysis would
need a contract extension, not a cleverer adapter.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path

from phantom_core.domain.errors import ConfigurationError
from phantom_core.ingest.readers import _read_text, lines_of
from phantom_core.ports import RawRecord

#: Lines longer than this are not syslog; refusing them bounds regex work.
MAX_LINE_LENGTH = 8_192

_ISO_PREFIX = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:?\d{2}))\s+"
    r"(?P<host>[A-Za-z0-9._-]{1,253})\s+(?P<prog>[A-Za-z0-9_./-]{1,64})(?:\[\d{1,10}\])?:\s"
    r"(?P<msg>.*)$"
)
_RFC3164_PREFIX = re.compile(
    r"^(?P<mon>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s{1,2}(?P<day>\d{1,2})\s"
    r"(?P<time>\d{2}:\d{2}:\d{2})\s+(?P<host>[A-Za-z0-9._-]{1,253})\s+"
    r"(?P<prog>[A-Za-z0-9_./-]{1,64})(?:\[\d{1,10}\])?:\s(?P<msg>.*)$"
)
_MONTHS = {m: i for i, m in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    start=1,
)}

_USER = r"(?P<user>[A-Za-z0-9._@$-]{1,64})"
_IP = r"(?P<ip>[0-9A-Fa-f:.]{2,45})"

_FAIL_METHOD = r"(?:password|publickey|keyboard-interactive/pam)"

_SSHD_RULES: tuple[tuple[re.Pattern[str], str, int], ...] = (
    (re.compile(rf"^Failed {_FAIL_METHOD} for invalid user {_USER} from {_IP}\b"),
     "login_failed", 3),
    (re.compile(rf"^Failed {_FAIL_METHOD} for {_USER} from {_IP}\b"),
     "login_failed", 2),
    (re.compile(rf"^Accepted (?:password|publickey|keyboard-interactive/pam|gssapi-with-mic) "
                rf"for {_USER} from {_IP}\b"),
     "login_success", 1),
)
_SUDO_RULE = re.compile(rf"^\s*{_USER} : .*?COMMAND=(?P<command>.+)$")


def parse_timezone(value: str) -> tzinfo:
    """Accept ``UTC``, a fixed offset such as ``+03:00``, or an IANA name."""
    text = value.strip()
    if text.upper() in {"UTC", "Z", "GMT"}:
        return timezone.utc
    offset = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", text)
    if offset:
        sign = 1 if offset.group(1) == "+" else -1
        return timezone(sign * timedelta(hours=int(offset.group(2)), minutes=int(offset.group(3))))
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        return ZoneInfo(text)
    except (ImportError, ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigurationError(
            f"unknown time zone '{value}'; use UTC, an offset like +03:00, or an IANA name"
        ) from exc


class SshdAuthLogSource:
    """Reads ``auth.log`` and yields contract records. Validation stays in the collector."""

    format_name = "sshd"

    def __init__(
        self,
        path: Path | str,
        *,
        year: int | None = None,
        tz: str | None = None,
    ) -> None:
        self._path = Path(path)
        self._year = year
        self._tz = parse_timezone(tz) if tz else None
        self._text: str | None = None
        self.matched_lines = 0
        self.ignored_lines = 0

    def _load(self) -> str:
        if self._text is None:
            self._text = _read_text(self._path)
        return self._text

    def content_digest(self) -> str:
        return hashlib.sha256(self._load().encode("utf-8")).hexdigest()[:32]

    def read(self) -> Iterator[tuple[int, RawRecord]]:
        seen: dict[str, int] = {}
        year = self._year
        last_month = 0

        for line_no, line in enumerate(lines_of(self._load()), start=1):
            if not line.strip():
                continue
            if len(line) > MAX_LINE_LENGTH:
                yield line_no, {"__parse_error__": f"line longer than {MAX_LINE_LENGTH} bytes"}
                continue

            header = _ISO_PREFIX.match(line)
            stamp: str
            if header is not None:
                try:
                    stamp = _iso_to_utc(header.group("ts"))
                except (ValueError, OverflowError):
                    yield line_no, {"__parse_error__": f"no such time: {header.group('ts')}"}
                    continue
            else:
                header = _RFC3164_PREFIX.match(line)
                if header is None:
                    self.ignored_lines += 1
                    continue
                month = _MONTHS[header.group("mon")]
                if year is not None and last_month and month < last_month - 6:
                    year += 1  # December -> January inside one file
                last_month = month
                if year is None or self._tz is None:
                    stamp = ""  # the collector rejects it, with the reason below
                else:
                    day = f"{year}-{month:02d}-{int(header.group('day')):02d}"
                    text = f"{day} {header.group('time')}"
                    try:
                        local = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
                        moment = local.replace(tzinfo=self._tz).astimezone(timezone.utc)
                    except (ValueError, OverflowError):
                        yield line_no, {"__parse_error__": f"no such time: {text}"}
                        continue
                    stamp = moment.isoformat().replace("+00:00", "Z")

            event = self._classify(header.group("prog"), header.group("msg"))
            if event is None:
                self.ignored_lines += 1
                continue
            event_type, severity, actor = event

            if not stamp:
                yield line_no, {
                    "__parse_error__": (
                        "RFC 3164 timestamp has no year or time zone; "
                        "pass year and tz (for example --year 2026 --tz +03:00)"
                    )
                }
                continue

            digest = hashlib.sha256(line.encode("utf-8")).hexdigest()[:12]
            occurrence = seen.get(digest, 0)
            seen[digest] = occurrence + 1
            host = header.group("host")
            self.matched_lines += 1
            yield line_no, {
                # Stable across re-runs and unaffected by lines appended later;
                # identical repeated lines still get distinct ids.
                "event_id": f"{host}-{digest}-{occurrence}",
                "timestamp": stamp,
                "source": "auth",
                "asset_id": host,
                "event_type": event_type,
                "severity": str(severity),
                "actor": actor,
            }

    @staticmethod
    def _classify(program: str, message: str) -> tuple[str, int, str] | None:
        name = program.rsplit("/", 1)[-1]
        if name in {"sshd", "sshd-session"}:
            for pattern, event_type, severity in _SSHD_RULES:
                found = pattern.match(message)
                if found:
                    return event_type, severity, found.group("user")
            return None
        if name == "sudo":
            found = _SUDO_RULE.match(message)
            if found:
                return "privilege_change", 3, found.group("user")
        return None


def _iso_to_utc(value: str) -> str:
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    if re.search(r"[+-]\d{4}$", text):
        text = f"{text[:-2]}:{text[-2:]}"
    if "." in text:  # fromisoformat before 3.11 accepts at most 6 fractional digits
        head, _, tail = text.partition(".")
        digits = re.match(r"\d+", tail)
        if digits:
            text = f"{head}.{digits.group(0)[:6].ljust(6, '0')}{tail[len(digits.group(0)):]}"
    return datetime.fromisoformat(text).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
