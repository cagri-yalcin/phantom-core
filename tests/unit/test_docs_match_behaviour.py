"""Documentation claims, checked against what the code actually does.

The challenge guide asks to "compare the document with the real behaviour".
Doing that by hand once is a snapshot; doing it in CI means a stale number in a
document fails the build the moment the code moves away from it.

Each test parses a claim out of a Markdown file and recomputes it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from phantom_core.core.engine import AnalysisEngine
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text(encoding="utf-8")
ARCHITECTURE = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")

CONTRIBUTION_ROW = re.compile(r"^\| `([a-z_]+)` \| ([+−-]\d+\.\d+) \|", re.MULTILINE)


@pytest.fixture(scope="module")
def acceptance_result(tmp_path_factory: pytest.TempPathFactory) -> Any:
    import yaml

    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    repository = SqliteAnalysisRepository(tmp_path_factory.mktemp("docs") / "d.db")
    repository.initialise()
    return AnalysisEngine(repository).run(
        source_for("csv", ROOT / "data" / "samples" / "acceptance.csv"), settings
    )


def _published_contributions(document: str) -> dict[str, float]:
    return {
        name: float(value.replace("−", "-"))
        for name, value in CONTRIBUTION_ROW.findall(document)
    }


def _actual_contributions(result: Any) -> dict[str, float]:
    (finding,) = [f for f in result.findings if f.rule_id == "P-1"]
    return {c.name: round(c.value, 2) for c in finding.risk.contributions}


@pytest.mark.parametrize(
    "name,document",
    [("README", README), ("ARCHITECTURE", ARCHITECTURE)],
    ids=["README", "ARCHITECTURE"],
)
def test_published_worked_example_matches_the_engine(
    name: str, document: str, acceptance_result: Any
) -> None:
    published = _published_contributions(document)
    actual = _actual_contributions(acceptance_result)
    assert published, f"{name} has no contribution table to check"
    assert published == actual, f"{name} worked example has drifted from the engine"


def test_readme_quick_start_output_is_real(acceptance_result: Any) -> None:
    (finding,) = [f for f in acceptance_result.findings if f.rule_id == "P-1"]
    claimed = re.search(r"FINDING: (P-\d)\s+(\d+\.\d+)\s+(\w+)", README)
    assert claimed is not None
    assert claimed.group(1) == finding.rule_id
    assert float(claimed.group(2)) == finding.risk.score
    assert claimed.group(3) == finding.risk.level.value

    summary = re.search(r"SUMMARY: (\{.*?\})", README, flags=re.DOTALL)
    assert summary is not None
    published = json.loads(" ".join(summary.group(1).split()))
    assert published["valid_events"] == acceptance_result.ingest.valid_count
    assert published["duplicate_records"] == acceptance_result.ingest.duplicate_count
    assert published["invalid_records"] == acceptance_result.ingest.invalid_count
    assert published["findings"] == len(acceptance_result.findings)
    assert published["incidents"] == len(acceptance_result.incidents)


def test_every_documented_endpoint_exists(tmp_path: Path) -> None:
    import yaml

    from phantom_core.api.app import create_app

    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    app = create_app(settings, tmp_path / "d.db")
    routes = {getattr(r, "path", "") for r in app.routes}

    documented = set(re.findall(r"\| `(?:GET|POST)` \| `(/[^`]+)`", README))
    assert documented, "README lists no endpoints"
    missing = {path for path in documented if path not in routes}
    assert not missing, f"README documents endpoints that do not exist: {missing}"


def test_documented_rules_are_the_rules_that_exist() -> None:
    from phantom_core.correlate import graph
    from phantom_core.plugins.manager import discover_plugins

    implemented = {rule for plugin in discover_plugins().values() for rule in plugin.rule_ids}
    implemented |= {
        value for key, value in vars(graph).items()
        if key.startswith("RULE_") and isinstance(value, str)
    }
    documented = set(re.findall(r"^\| \*\*(P-\d+)\*\*", README, flags=re.MULTILINE))
    assert documented == implemented


def test_documented_settings_exist_in_the_shipped_config() -> None:
    """A `--set key=value` example that names a missing key silently does nothing."""
    import yaml

    config = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    for dotted in re.findall(r"--set ([a-z_.]+)=", README):
        node: Any = config
        for part in dotted.split("."):
            assert isinstance(node, dict) and part in node, f"README sets unknown key {dotted}"
            node = node[part]


def test_documented_rule_priors_match_the_config() -> None:
    import yaml

    config = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    priors = config["risk"]["rule_priors"]
    claimed = re.search(r"\*\*Decision\.\*\* A configured `rule_prior` contribution per rule "
                        r"\(0-25\):\s*(.+?)\.", ARCHITECTURE, flags=re.DOTALL)
    assert claimed is not None
    for rule, value in re.findall(r"(P-\d) (\d+)", claimed.group(1)):
        assert priors[rule] == int(value), f"ARCHITECTURE says {rule}={value}"


def test_architecture_config_excerpt_matches_the_real_config() -> None:
    """ARCHITECTURE section 12 quotes the config; every quoted value must be the real one."""
    import yaml

    block = re.search(
        r"## 12\. Configuration.*?```yaml\n(.*?)```", ARCHITECTURE, flags=re.DOTALL
    )
    assert block is not None, "ARCHITECTURE section 12 has no yaml block"
    quoted = yaml.safe_load(block.group(1))
    real = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))

    def assert_subset(sub: Any, full: Any, path: str) -> None:
        if isinstance(sub, dict):
            assert isinstance(full, dict), f"{path} is not a mapping in the config"
            for key, value in sub.items():
                assert key in full, f"ARCHITECTURE quotes {path}.{key}, which does not exist"
                assert_subset(value, full[key], f"{path}.{key}")
        else:
            assert sub == full, f"ARCHITECTURE quotes {path} = {sub!r}, config has {full!r}"

    assert_subset(quoted, real, "config")


def test_headline_precision_matches_the_benchmark_table() -> None:
    """The README headline quotes the scale benchmark, not only the scenario ceiling.

    The benchmark takes minutes for twenty seeds, so it is not re-run here; the
    headline is checked against the per-seed table in TEST_REPORT, which is the
    benchmark's recorded output.
    """
    report = (ROOT / "TEST_REPORT.md").read_text(encoding="utf-8")
    section = report.split("### 9.1", 1)[1].split("###", 1)[0]
    rows = re.findall(
        r"^\| (\d+) \| (\d+) \| (\d+) \| [^|]+ \| ([\d.]+) \|", section, re.MULTILINE
    )
    # Five seeds once gave 0.79 where twenty give 0.68 (AIL-034).
    assert [int(seed) for seed, *_ in rows] == list(range(1, 21))
    for _, right, wrong, precision in rows:
        found = int(right) + int(wrong)
        assert float(precision) == round(int(right) / found, 3)
    precisions = [float(p) for *_, p in rows]

    headline = re.search(r"^\| \*\*Detection quality\*\* \|(.+)\|$", README, re.MULTILINE)
    assert headline is not None
    text = headline.group(1)
    mean = re.search(r"mean precision (\d\.\d+) \((\d\.\d+)-(\d\.\d+)\)", text)
    assert mean is not None, "headline must quote the benchmark precision"
    assert float(mean.group(1)) == round(sum(precisions) / len(precisions), 2)
    assert float(mean.group(2)) == min(precisions)
    assert float(mean.group(3)) == max(precisions)
    assert "ceiling" in text, "the scenario F1 must be labelled as the library's ceiling"


def test_every_ai_log_entry_names_its_real_commit() -> None:
    """The guide asks for the related commit of each entry.

    An entry cannot know the commit that contains it, so the newest entries may
    say so; the next commit fills them in. For 18 entries nobody did (AIL-037).
    """
    log = (ROOT / "AI_USAGE_LOG.md").read_text(encoding="utf-8")
    parts = re.split(r"^## AIL-(\d+) ", log, flags=re.MULTILINE)
    entries = {int(n): body for n, body in zip(parts[1::2], parts[2::2], strict=True)}
    assert sorted(entries) == list(range(1, max(entries) + 1))
    named = {
        n for n, body in entries.items() if re.search(r"\*\*Commit\W.*`[0-9a-f]{7,}`", body)
    }
    waiting = set(entries) - named
    assert all(n > max(named) for n in waiting), sorted(waiting)
    assert len(waiting) <= 6, "fill in the commits of earlier entries"
    for n in range(19, max(entries) + 1):
        assert re.search(r"`pytest [^`]+` → \d+ passed", entries[n]), f"AIL-{n:03d}: no result"


def test_the_delivery_page_points_at_things_that_exist() -> None:
    text = (ROOT / "DELIVERY.md").read_text(encoding="utf-8")
    links = [link for link in re.findall(r"\]\(([^)]+)\)", text) if "://" not in link]
    assert len(links) > 30
    assert [link for link in links if not (ROOT / link).exists()] == []
    acceptance = (ROOT / "tests/e2e/test_acceptance.py").read_text(encoding="utf-8")
    named = re.findall(r"`(test_acceptance_\w+)`", text)
    assert len(named) == 6
    assert [name for name in named if f"def {name}(" not in acceptance] == []


def test_the_counts_of_tests_agree_everywhere() -> None:
    """README gives them twice and TEST_REPORT once more (AIL-045)."""
    report = (ROOT / "TEST_REPORT.md").read_text(encoding="utf-8")
    table = {
        name: int(number)
        for name, number in re.findall(
            r"^\| `(unit|integration|e2e|quality)` \| (\d+) \|", report, re.M
        )
    }
    total = re.search(r"\| \*\*Total\*\* \| \*\*(\d+)\*\*", report)
    ran = re.search(r"^(\d+) passed, (\d+) skipped", report, re.M)
    assert total and ran
    assert sum(table.values()) == int(total.group(1)) == int(ran.group(1))

    skipped = int(ran.group(2))
    headline = re.search(r"\*\*Tests\*\* \| (\d+) passing", README)
    everything = re.search(r"^pytest +# (\d+) tests", README, re.M)
    assert headline and everything
    assert int(headline.group(1)) == int(ran.group(1))
    assert int(everything.group(1)) == int(ran.group(1)) + skipped
    listed = dict(re.findall(r"^pytest -m (\w+)(?: -s)? +# (\d+)", README, re.M))
    table["integration"] += skipped
    assert {name: int(number) for name, number in listed.items()} == table
