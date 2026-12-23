"""The chain of the audit log (ADR-20): every kind of tampering, tried."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from phantom_core.api.auth import RefusalBudget
from phantom_core.domain.audit import (
    Anchor,
    AuditEntry,
    digest_of,
    from_line,
    next_entry,
    to_line,
    verify_chain,
    visible,
)

pytestmark = pytest.mark.unit


def chain(length: int, first_actor: str = "ayla") -> list[AuditEntry]:
    entries: list[AuditEntry] = []
    head = None
    for i in range(length):
        entry = next_entry(
            head, at=f"2026-01-01T10:{i:02d}:00", actor=first_actor if i == 0 else "bora",
            action="finding.decided", target=f"F-{i}", detail={"verdict": "confirmed"},
        )
        entries.append(entry)
        head = Anchor(entry.seq, entry.digest)
    return entries


def resealed(entry: AuditEntry, **changes: object) -> AuditEntry:
    """What a careful forger does: change the entry and compute its digest again."""
    e = replace(entry, **changes)  # type: ignore[arg-type]
    return replace(
        e, digest=digest_of(e.seq, e.at, e.actor, e.action, e.target, e.detail, e.previous)
    )


def test_an_untouched_chain_is_intact() -> None:
    entries = chain(5)
    check = verify_chain(entries)
    assert (check.intact, check.entries) == (True, 5)
    assert check.head == Anchor(5, entries[-1].digest)
    assert verify_chain([]).intact


@pytest.mark.parametrize("field", ["at", "actor", "action", "target", "detail"])
def test_changing_any_field_shows(field: str) -> None:
    entries = chain(5)
    entries[2] = replace(entries[2], **{field: "something else"})
    check = verify_chain(entries)
    assert check.problem == "entry 3 was changed"
    assert check.entries == 2


def test_a_changed_entry_with_a_new_digest_breaks_the_next_one() -> None:
    entries = chain(5)
    entries[2] = resealed(entries[2], actor="somebody else")
    assert verify_chain(entries).problem == "entry 4 does not follow the one before it"


def test_removing_inserting_and_swapping_show() -> None:
    entries = chain(5)
    assert verify_chain(entries[:2] + entries[3:]).problem == "entry 3 is missing; entry 4 follows"
    assert verify_chain(entries[1:]).problem == "entry 1 is missing; entry 2 follows"
    assert not verify_chain([*entries[:2], entries[1], *entries[2:]]).intact
    assert not verify_chain([entries[0], entries[2], entries[1], *entries[3:]]).intact


def test_a_cut_end_and_a_new_chain_need_the_anchor() -> None:
    """The documented limit: without an anchor these two look fine."""
    entries = chain(5)
    anchor = Anchor(5, entries[-1].digest)
    cut, rewritten = entries[:3], chain(5, first_actor="somebody else")
    assert verify_chain(cut).intact
    assert verify_chain(rewritten).intact

    assert "ends at entry 3, before entry 5" in (verify_chain(cut, anchor).problem or "")
    assert "written anew" in (verify_chain(rewritten, anchor).problem or "")
    assert "ends at entry 0" in (verify_chain([], anchor).problem or "")


def test_an_old_anchor_still_fits_a_log_that_grew() -> None:
    entries = chain(9)
    assert verify_chain(entries, Anchor(4, entries[3].digest)).intact


@pytest.mark.parametrize(
    "text", ["", "5", "0:" + "a" * 64, "5:abc", "x:" + "a" * 64, "5:" + "A" * 64]
)
def test_a_malformed_anchor_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="an anchor looks like"):
        Anchor.parse(text)


def test_an_anchor_survives_being_written_down() -> None:
    anchor = Anchor(5, chain(5)[-1].digest)
    assert Anchor.parse(f"  {anchor}\n") == anchor


def test_the_border_between_two_fields_is_part_of_the_digest() -> None:
    left = digest_of(1, "t", "ab", "c", "", "{}", "0")
    right = digest_of(1, "t", "a", "bc", "", "{}", "0")
    assert left != right


@given(
    st.lists(st.tuples(st.text(), st.text(), st.dictionaries(st.text(), st.text())), max_size=6),
    st.data(),
)
def test_any_text_survives_an_export_and_any_loss_shows(rows: list, data: st.DataObject) -> None:
    entries: list[AuditEntry] = []
    head = None
    for actor, target, detail in rows:
        entry = next_entry(head, at="t", actor=actor, action="a", target=target, detail=detail)
        head = Anchor(entry.seq, entry.digest)
        entries.append(entry)
    assert [from_line(to_line(e)) for e in entries] == entries
    assert verify_chain(entries, head).intact
    if entries:
        gone = data.draw(st.integers(0, len(entries) - 1))
        assert not verify_chain(entries[:gone] + entries[gone + 1 :], head).intact


@pytest.mark.parametrize("line", ["[]", "{}", '{"seq": 1}', "not json"])
def test_a_line_that_is_no_entry_is_refused(line: str) -> None:
    with pytest.raises(ValueError):
        from_line(line)


def test_invisible_characters_become_visible() -> None:
    assert visible("a\x00b\x1b[2J\u202ec\ud800") == "a\\x00b\\x1b[2J\\u202ec\\ud800"
    assert len(visible("\x00" * 5000)) <= 300


def test_the_budget_counts_what_it_leaves_out() -> None:
    budget = RefusalBudget(per_minute=2)
    assert [budget.take(now=t) for t in (0, 1, 2, 3)] == [0, 0, None, None]
    assert budget.take(now=61.5) == 2
    assert budget.take(now=62.5) == 0
