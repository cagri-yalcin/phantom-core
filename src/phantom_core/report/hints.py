"""Triage hints: what else the data says about a failed-login burst (ADR-17).

P-1 is the data contract's rule and fires on three failures in five minutes,
whatever happened between them. On ordinary traffic that is mostly somebody who
mistyped, got in, and mistyped again later. A password being guessed looks
different: the failures follow each other.

A hint says so beside the finding. It never removes the finding and never
touches its score, because "looks like typing mistakes" is a reading, not proof.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from phantom_core.domain.models import Finding

LOGIN_BETWEEN_FAILURES = "login_between_failures"
_RULE = "P-1"


@dataclass(frozen=True, slots=True)
class Hint:
    kind: str
    text: str

    def as_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "text": self.text}


def _int(details: Mapping[str, float | int | str], key: str) -> int | None:
    value = details.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def hints_for(findings: Iterable[Finding]) -> dict[str, Hint]:
    """Hints by finding id. Needs every finding of the run, not a filtered list.

    No hint is given when another rule fired in the same incident: then there is
    more to the story than a mistyped password. Findings stored by versions that
    did not record the failure run get no hint either.
    """
    items = tuple(findings)
    other_rules = {
        f.incident_id for f in items if f.rule_id != _RULE and f.incident_id is not None
    }
    hints: dict[str, Hint] = {}
    for f in items:
        if f.rule_id != _RULE or f.incident_id in other_rules:
            continue
        longest = _int(f.details, "longest_failure_run")
        logins = _int(f.details, "logins_between")
        threshold = _int(f.details, "threshold")
        if longest is None or logins is None or threshold is None or longest >= threshold:
            continue
        hints[f.finding_id] = Hint(
            LOGIN_BETWEEN_FAILURES,
            f"Possibly a typing mistake: {logins} successful login"
            f"{'' if logins == 1 else 's'} between the failures, never more than "
            f"{longest} in a row.",
        )
    return hints
