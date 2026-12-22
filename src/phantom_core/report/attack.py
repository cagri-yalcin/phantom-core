"""MITRE ATT&CK labels for the detection rules.

A finding already says *what* was seen and *why* it scored as it did. This
table adds the shared vocabulary a SOC uses to talk about it, so a P-3 finding
can be filed and searched as T1110.003 Password Spraying like any other tool's.

The mapping is a label, not detection logic: it lives at the reporting edge,
never enters scoring, and a rule without an entry simply reports none. The
data carries logins and file/privilege events only, so each entry claims the
narrowest technique the rule's evidence actually supports.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class AttackTechnique:
    technique_id: str
    name: str
    tactic: str

    def as_dict(self) -> dict[str, str]:
        return {"technique_id": self.technique_id, "name": self.name, "tactic": self.tactic}

    @property
    def label(self) -> str:
        return f"{self.technique_id} {self.name}"


_GUESSING = AttackTechnique("T1110.001", "Brute Force: Password Guessing", "Credential Access")
_SPRAYING = AttackTechnique("T1110.003", "Brute Force: Password Spraying", "Credential Access")
_BRUTE_FORCE = AttackTechnique("T1110", "Brute Force", "Credential Access")
_VALID_ACCOUNTS = AttackTechnique("T1078", "Valid Accounts", "Initial Access")
_REMOTE_SERVICES = AttackTechnique("T1021", "Remote Services", "Lateral Movement")

ATTACK_BY_RULE: Mapping[str, tuple[AttackTechnique, ...]] = {
    # One actor, one asset, failures in minutes: repeated guesses at one account.
    "P-1": (_GUESSING,),
    # One actor logging in to assets it has rarely touched: credentials in use,
    # moving between machines.
    "P-2": (_REMOTE_SERVICES, _VALID_ACCOUNTS),
    # Many actors failing on one asset: one password tried across accounts.
    "P-3": (_SPRAYING,),
    # Failures, then a success, then post-access activity: guessed, then used.
    "P-4": (_BRUTE_FORCE, _VALID_ACCOUNTS),
    # Post-access activity with no preceding failures: an account already held.
    "P-5": (_VALID_ACCOUNTS,),
    # The same guessing as P-1, slowed down to stay under the burst threshold.
    "P-6": (_GUESSING,),
    # Spraying spread across the fleet rather than one asset.
    "P-7": (_SPRAYING,),
    # One account guessed at on machine after machine.
    "P-8": (_GUESSING,),
    # The same spraying as P-3, slowed down to stay under its window.
    "P-9": (_SPRAYING,),
}


def techniques_for(rule_id: str) -> tuple[AttackTechnique, ...]:
    return ATTACK_BY_RULE.get(rule_id, ())
