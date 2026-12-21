"""Rules for analyst decisions that every entry point (API and CLI) shares."""

from __future__ import annotations

import unicodedata

from phantom_core.domain.models import Decision

MAX_NOTE_CHARS = 1000


def clean_note(note: str) -> str:
    """Trim a note and refuse control characters.

    Notes are printed to a terminal later; an escape sequence stored in one
    could rewrite what the next analyst sees there.
    """
    note = note.strip()
    if len(note) > MAX_NOTE_CHARS:
        raise ValueError(f"note is longer than {MAX_NOTE_CHARS} characters")
    if any(unicodedata.category(c) in ("Cc", "Cf") and c not in "\n\t" for c in note):
        raise ValueError("note contains control characters")
    return note


def decision_dict(decision: Decision) -> dict[str, str]:
    return {
        "verdict": decision.verdict.value,
        "note": decision.note,
        "decided_by": decision.decided_by,
        "decided_at": decision.decided_at.isoformat(),
        "run_id": decision.run_id,
    }
