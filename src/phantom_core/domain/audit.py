"""The chain that makes a changed audit log visible (ADR-20).

Every entry carries a digest of its own content and of the entry before it. A
changed, removed or inserted entry therefore no longer fits its neighbours.
What a chain alone cannot show is a log that was cut off at the end or written
anew from the start: for that, an earlier head has to be kept somewhere the
database's writer cannot reach, and handed back as an :class:`Anchor`.

Pure functions, no database: the same check runs on an exported file.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass

#: What the first entry names as its predecessor.
GENESIS = "0" * 64
MAX_TEXT = 300


@dataclass(frozen=True)
class AuditEntry:
    seq: int
    at: str
    actor: str
    action: str
    target: str
    detail: str  # a JSON object, stored and hashed as the exact text
    previous: str
    digest: str


@dataclass(frozen=True)
class Anchor:
    """An entry somebody wrote down earlier, as ``42:9f86d0...``."""

    seq: int
    digest: str

    @classmethod
    def parse(cls, text: str) -> Anchor:
        match = re.fullmatch(r"([1-9]\d{0,17}):([0-9a-f]{64})", text.strip())
        if match is None:
            raise ValueError("an anchor looks like 42:<64 hexadecimal digits>")
        return cls(int(match.group(1)), match.group(2))

    def __str__(self) -> str:
        return f"{self.seq}:{self.digest}"


@dataclass(frozen=True)
class ChainCheck:
    entries: int
    head: Anchor | None
    problem: str | None = None

    @property
    def intact(self) -> bool:
        return self.problem is None


def visible(text: str) -> str:
    """One line of at most ``MAX_TEXT`` characters without anything invisible.

    A refused request chooses its own path, and PostgreSQL refuses a NUL byte:
    without this, a path holding one would be refused and leave no trace.
    """
    shown = "".join(
        c if unicodedata.category(c) not in ("Cc", "Cf", "Cs")
        else c.encode("unicode_escape", "surrogatepass").decode("ascii")
        for c in text[:MAX_TEXT]
    )
    return shown[:MAX_TEXT]


def digest_of(
    seq: int, at: str, actor: str, action: str, target: str, detail: str, previous: str
) -> str:
    # A JSON list, not joined text: ("ab", "c") and ("a", "bc") must differ.
    content = json.dumps([seq, at, actor, action, target, detail, previous], ensure_ascii=True)
    return hashlib.sha256(content.encode("ascii")).hexdigest()


def next_entry(
    last: Anchor | None,
    *,
    at: str,
    actor: str,
    action: str,
    target: str,
    detail: Mapping[str, object],
) -> AuditEntry:
    seq = last.seq + 1 if last else 1
    previous = last.digest if last else GENESIS
    text = json.dumps(detail, ensure_ascii=True, sort_keys=True)
    who, what = visible(actor), visible(target)
    return AuditEntry(
        seq, at, who, action, what, text, previous,
        digest_of(seq, at, who, action, what, text, previous),
    )


def verify_chain(entries: Iterable[AuditEntry], anchor: Anchor | None = None) -> ChainCheck:
    """Entries in order of ``seq``. Stops at the first thing that does not fit."""
    count = 0
    head: Anchor | None = None
    anchored = anchor is None
    for entry in entries:
        expected_seq = head.seq + 1 if head else 1
        expected_previous = head.digest if head else GENESIS
        if entry.seq != expected_seq:
            return ChainCheck(
                count, head, f"entry {expected_seq} is missing; entry {entry.seq} follows"
            )
        if entry.previous != expected_previous:
            return ChainCheck(count, head, f"entry {entry.seq} does not follow the one before it")
        content = (entry.at, entry.actor, entry.action, entry.target, entry.detail)
        if entry.digest != digest_of(entry.seq, *content, entry.previous):
            return ChainCheck(count, head, f"entry {entry.seq} was changed")
        if anchor and entry.seq == anchor.seq:
            if entry.digest != anchor.digest:
                return ChainCheck(
                    count, head, f"entry {entry.seq} is not the one the anchor names: "
                    "the log was written anew"
                )
            anchored = True
        count += 1
        head = Anchor(entry.seq, entry.digest)
    if not anchored and anchor is not None:
        return ChainCheck(
            count, head, f"the log ends at entry {count}, before entry {anchor.seq} of the anchor"
        )
    return ChainCheck(count, head)


def to_line(entry: AuditEntry) -> str:
    """One line of an export."""
    return json.dumps(asdict(entry), ensure_ascii=True, sort_keys=True)


def from_line(line: str) -> AuditEntry:
    raw = json.loads(line)
    if not isinstance(raw, dict) or set(raw) != set(AuditEntry.__dataclass_fields__):
        raise ValueError("not an audit entry")
    if not isinstance(raw["seq"], int) or any(
        not isinstance(value, str) for key, value in raw.items() if key != "seq"
    ):
        raise ValueError("not an audit entry")
    return AuditEntry(**raw)
