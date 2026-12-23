"""Rules written in the configuration instead of in Python (ADR-21).

An analyst describes which events count, what they are grouped by and how many
have to come together; every such rule then runs as a plugin of its own, under
the same contract and the same isolation as a built-in one. The rules are part
of the configuration, so they are part of the run fingerprint as well.

The reader is strict on purpose. A misspelt field that is quietly ignored gives
a rule that matches everything or nothing, and nobody notices which.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from fnmatch import fnmatchcase

from phantom_core.domain.errors import ConfigurationError
from phantom_core.domain.models import (
    KNOWN_EVENT_TYPES,
    SEVERITY_MAX,
    SEVERITY_MIN,
    UNKNOWN_EVENT_TYPE,
    Event,
    Finding,
)
from phantom_core.domain.windows import distinct_value_windows, sliding_window_hits
from phantom_core.plugins.base import BasePlugin
from phantom_core.ports import AnalysisContext

SETTING = "custom_rules"
MAX_RULES = 100
FIELDS = ("event_type", "actor", "asset_id", "source")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_RULE_KEYS = (
    "id", "title", "where", "except", "group_by", "at_least", "distinct", "within_seconds",
)
_WHERE_KEYS = (*FIELDS, "min_severity", "hours", "days", "utc_offset")


@dataclass(frozen=True, slots=True)
class Condition:
    """All parts have to hold; within one field, one of the patterns."""

    patterns: tuple[tuple[str, tuple[str, ...]], ...] = ()
    min_severity: int = SEVERITY_MIN
    hours: tuple[time, time] | None = None
    days: frozenset[int] | None = None
    offset: timedelta = timedelta()

    def matches(self, event: Event) -> bool:
        if event.severity < self.min_severity:
            return False
        for field, patterns in self.patterns:
            value = getattr(event, field)
            if not any(fnmatchcase(value, pattern) for pattern in patterns):
                return False
        if self.hours is None and self.days is None:
            return True
        local = event.timestamp + self.offset
        if self.days is not None and local.weekday() not in self.days:
            return False
        return self.hours is None or _inside(local, *self.hours)


def _inside(moment: datetime, start: time, end: time) -> bool:
    now = moment.time()
    # 22:00-06:00 goes over midnight. The end itself is outside.
    return start <= now < end if start < end else now >= start or now < end


@dataclass(frozen=True, slots=True)
class DeclaredRule:
    rule_id: str
    title: str
    where: Condition
    unless: Condition | None
    group_by: tuple[str, ...]
    threshold: int
    distinct: str | None
    window: timedelta
    digest: str

    def counts(self, event: Event) -> bool:
        return self.where.matches(event) and not (self.unless and self.unless.matches(event))


class DeclaredPlugin(BasePlugin):
    """One rule from the configuration, as a plugin."""

    def __init__(self, rule: DeclaredRule) -> None:
        super().__init__()
        self.rule = rule
        self.plugin_id = f"{SETTING}:{rule.rule_id}"
        self.rule_ids = (rule.rule_id,)
        # The content is the version: editing the rule makes another run of it.
        self.version = rule.digest

    def analyze(
        self, events: Sequence[Event], ctx: AnalysisContext  # noqa: ARG002 - the contract
    ) -> Sequence[Finding]:
        rule = self.rule
        groups: dict[tuple[str, ...], list[Event]] = {}
        for event in sorted(events, key=lambda e: e.sort_key):
            if rule.counts(event):
                key = tuple(getattr(event, field) for field in rule.group_by)
                groups.setdefault(key, []).append(event)

        findings: list[Finding] = []
        for key in sorted(groups):
            if rule.distinct:
                clusters = distinct_value_windows(
                    groups[key], rule.threshold, rule.window, _reader(rule.distinct)
                )
            else:
                clusters = sliding_window_hits(groups[key], rule.threshold, rule.window)
            findings.extend(self._finding(key, cluster) for cluster in clusters)
        findings.sort(key=lambda f: f.finding_id)
        return tuple(findings)

    def _finding(self, key: tuple[str, ...], cluster: Sequence[Event]) -> Finding:
        rule = self.rule
        evidence = tuple(e.event_id for e in cluster)
        span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
        details: dict[str, float | int | str] = dict(zip(rule.group_by, key, strict=True))
        details |= {"count": len(cluster), "threshold": rule.threshold, "span_seconds": span}
        amount = f"{len(cluster)} event{'s' if len(cluster) > 1 else ''}"
        if rule.distinct:
            different = len({getattr(e, rule.distinct) for e in cluster})
            details[f"distinct_{rule.distinct}"] = different
            amount += f", {different} different {rule.distinct}"
        who = ", ".join(f"{f} '{v}'" for f, v in zip(rule.group_by, key, strict=True))
        return Finding(
            finding_id=Finding.make_id(rule.rule_id, evidence),
            rule_id=rule.rule_id,
            plugin=self.plugin_id,
            title=f"{rule.title}: {amount} within {int(span)}s" + (f" ({who})" if who else ""),
            evidence=evidence,
            details=details,
        )


def _reader(field: str) -> Callable[[Event], str]:
    return lambda event: str(getattr(event, field))


def declared_plugins(settings: Mapping[str, object]) -> tuple[DeclaredPlugin, ...]:
    for key in settings:
        if key != SETTING and difflib.get_close_matches(str(key), (SETTING,), 1, 0.8):
            raise ConfigurationError(f"unknown setting {key}; did you mean {SETTING}?")
    return tuple(DeclaredPlugin(rule) for rule in read_rules(settings.get(SETTING)))


# ---- reading ---------------------------------------------------------------


def read_rules(raw: object) -> tuple[DeclaredRule, ...]:
    """Every problem of every rule at once, so nobody has to fix them one run at a time."""
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)):
        raise ConfigurationError(f"{SETTING} must be a list of rules")
    if len(raw) > MAX_RULES:
        raise ConfigurationError(f"{SETTING} holds {len(raw)} rules; at most {MAX_RULES}")
    problems: list[str] = []
    rules: list[DeclaredRule] = []
    for number, item in enumerate(raw, 1):
        reader = _Reader(problems, f"rule {number}")
        rule = reader.rule(item)
        if rule is None:
            continue
        if any(rule.rule_id == other.rule_id for other in rules):
            problems.append(f"{rule.rule_id}: the id is used twice")
        rules.append(rule)
    if problems:
        raise ConfigurationError(f"{SETTING}: " + "; ".join(problems))
    return tuple(rules)


class _Reader:
    """Collects problems and goes on, so that one message names all of them."""

    def __init__(self, problems: list[str], name: str) -> None:
        self.problems = problems
        self.name = name

    def bad(self, text: str) -> None:
        self.problems.append(f"{self.name}: {text}")

    def rule(self, raw: object) -> DeclaredRule | None:
        before = len(self.problems)
        if not isinstance(raw, Mapping):
            self.bad("must be a mapping with id, title and where")
            return None
        rule_id = raw.get("id")
        if isinstance(rule_id, str) and re.fullmatch(r"C-[A-Za-z0-9_-]{1,24}", rule_id):
            self.name = rule_id
        else:
            self.bad("id must look like C-1; P- belongs to the built-in rules")
        self.known(raw, _RULE_KEYS, "")
        title = raw.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > 100:
            self.bad("title must be a text of 1 to 100 characters")
        elif not title.isprintable():
            self.bad("title holds characters that cannot be printed")
        where = self.condition(raw.get("where"), "where")
        unless = self.condition(raw["except"], "except") if "except" in raw else None
        group_by = self.group_by(raw.get("group_by", ["actor", "asset_id"]))
        threshold, distinct = self.threshold(raw, group_by)
        window = self.number(raw.get("within_seconds", 3600), "within_seconds", 1, 604_800)
        if len(self.problems) > before:
            return None
        assert where is not None
        content = json.dumps(raw, sort_keys=True, default=str, ensure_ascii=True)
        return DeclaredRule(
            rule_id=str(rule_id), title=str(title).strip(), where=where, unless=unless,
            group_by=group_by, threshold=threshold, distinct=distinct,
            window=timedelta(seconds=window),
            digest=hashlib.sha256(content.encode("ascii")).hexdigest()[:12],
        )

    def known(self, raw: Mapping[object, object], allowed: Iterable[str], where: str) -> None:
        allowed = tuple(allowed)
        for key in raw:
            if key not in allowed:
                close = difflib.get_close_matches(str(key), allowed, 1)
                hint = f"did you mean {close[0]}?" if close else f"known are {', '.join(allowed)}"
                self.bad(f"unknown key {where}{key}; {hint}")

    def number(self, raw: object, name: str, low: int, high: int) -> int:
        if isinstance(raw, bool) or not isinstance(raw, int) or not low <= raw <= high:
            self.bad(f"{name} must be a whole number from {low} to {high}")
            return low
        return raw

    def group_by(self, raw: object) -> tuple[str, ...]:
        if not isinstance(raw, (list, tuple)) or not all(f in FIELDS for f in raw):
            self.bad(f"group_by must be a list of {', '.join(FIELDS)}")
            return ()
        return tuple(dict.fromkeys(str(f) for f in raw))

    def threshold(
        self, raw: Mapping[object, object], group_by: Sequence[str]
    ) -> tuple[int, str | None]:
        if "distinct" not in raw:
            return self.number(raw.get("at_least", 1), "at_least", 1, 1_000_000), None
        distinct = raw["distinct"]
        if "at_least" in raw:
            self.bad("at_least and distinct cannot be used together")
        if not isinstance(distinct, Mapping) or len(distinct) != 1:
            self.bad("distinct must name one field and a number, as {asset_id: 5}")
            return 1, None
        ((field, amount),) = distinct.items()
        if field not in FIELDS:
            self.bad(f"distinct must be one of {', '.join(FIELDS)}")
        elif field in group_by:
            self.bad(f"distinct {field} is always 1, because group_by holds {field} too")
        return self.number(amount, f"distinct {field}", 2, 1_000_000), str(field)

    def condition(self, raw: object, name: str) -> Condition | None:
        if not isinstance(raw, Mapping) or not raw:
            self.bad(f"{name} must name at least one of {', '.join(_WHERE_KEYS)}")
            return None
        self.known(raw, _WHERE_KEYS, f"{name}.")
        patterns = tuple(
            (field, self.patterns(raw[field], f"{name}.{field}", field))
            for field in FIELDS if field in raw
        )
        severity = self.number(
            raw.get("min_severity", SEVERITY_MIN), f"{name}.min_severity",
            SEVERITY_MIN, SEVERITY_MAX,
        )
        timed = "hours" in raw or "days" in raw
        if timed != ("utc_offset" in raw):
            # Events are UTC. Whose night it is must be said, not guessed (ADR-12).
            self.bad(
                f"{name}: hours and days need utc_offset, as \"+03:00\"" if timed
                else f"{name}.utc_offset does nothing without hours or days"
            )
        return Condition(
            patterns, severity,
            self.hours(raw["hours"], name) if "hours" in raw else None,
            self.days(raw["days"], name) if "days" in raw else None,
            self.offset(raw["utc_offset"], name) if "utc_offset" in raw else timedelta(),
        )

    def patterns(self, raw: object, name: str, field: str) -> tuple[str, ...]:
        items = raw if isinstance(raw, (list, tuple)) else [raw]
        values = tuple(v for v in items if isinstance(v, str) and v)
        if not values or len(values) != len(items):
            self.bad(f"{name} must be a text or a list of texts; put numbers in quotes")
            return ()
        if field == "event_type":
            possible = (*sorted(KNOWN_EVENT_TYPES), UNKNOWN_EVENT_TYPE)
            for value in values:
                if not any(fnmatchcase(kind, value) for kind in possible):
                    self.bad(f"{name} {value!r} can never match; known are {', '.join(possible)}")
        return values

    def hours(self, raw: object, name: str) -> tuple[time, time] | None:
        match = re.fullmatch(r"(\d\d):(\d\d)-(\d\d):(\d\d)", raw) if isinstance(raw, str) else None
        try:
            if match is None:
                raise ValueError
            a, b, c, d = (int(part) for part in match.groups())
            start, end = time(a, b), time(c, d)
            if start == end:
                raise ValueError
        except ValueError:
            self.bad(f"{name}.hours must look like \"22:00-06:00\"")
            return None
        return start, end

    def days(self, raw: object, name: str) -> frozenset[int] | None:
        if not isinstance(raw, (list, tuple)) or not raw or not all(d in DAYS for d in raw):
            self.bad(f"{name}.days must be a list of {', '.join(DAYS)}")
            return None
        return frozenset(DAYS.index(d) for d in raw)

    def offset(self, raw: object, name: str) -> timedelta:
        match = re.fullmatch(r"([+-])(\d\d):(\d\d)", raw) if isinstance(raw, str) else None
        if match is None or int(match.group(2)) > 14 or int(match.group(3)) > 59:
            self.bad(f"{name}.utc_offset must look like \"+03:00\", in quotes")
            return timedelta()
        size = timedelta(hours=int(match.group(2)), minutes=int(match.group(3)))
        return size if match.group(1) == "+" else -size
