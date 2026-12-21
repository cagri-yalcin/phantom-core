"""The shareable benchmark generator must stay shareable and honest.

It is meant to be copied into other people's projects, so it may import only the
standard library, and its labels must name exactly the injected attack events.
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "generate_benchmark_data.py"
sys.path.insert(0, str(SCRIPT.parent))

from generate_benchmark_data import FIELDS, export, generate  # noqa: E402

pytestmark = pytest.mark.unit


def test_generator_imports_only_the_standard_library() -> None:
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    roots = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    roots |= {
        (node.module or "").split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.level == 0
    }
    assert roots <= set(sys.stdlib_module_names), roots - set(sys.stdlib_module_names)


def test_same_seed_gives_identical_data() -> None:
    assert generate(3_000, 11) == generate(3_000, 11)
    assert generate(3_000, 11)[0] != generate(3_000, 12)[0]


def test_labels_name_exactly_the_attack_events(tmp_path: Path) -> None:
    events, attacks = generate(3_000, 5)
    export(events, attacks, tmp_path, 5)
    labels = json.loads((tmp_path / "labels.json").read_text(encoding="utf-8"))
    attack_ids = {e["event_id"] for e in events if e["event_id"].startswith("A")}
    assert set(labels["attack_event_ids"]) == attack_ids
    assert len(attacks) == 4 and labels["events"] == len(events)
    header = (tmp_path / "events.csv").read_text(encoding="utf-8").splitlines()[0]
    assert tuple(header.split(",")) == FIELDS
    assert len(json.loads((tmp_path / "events.json").read_text(encoding="utf-8"))) == len(events)
