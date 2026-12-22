"""``phantom-core plugins new``: a rule in its own installable package."""

from __future__ import annotations

import re
from pathlib import Path

from phantom_core.domain.errors import ConfigurationError

_NAME = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")

_PYPROJECT = '''[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"

[project]
name = "phantom-plugin-{dashed}"
version = "0.1.0"
description = "Phantom Core rule: {plugin_id}"
requires-python = ">=3.10"
# phantom-core itself is not on PyPI; install it from its repository first.
dependencies = []

# This line is what makes the rule appear in `phantom-core plugins`.
[project.entry-points."phantom_core.plugins"]
{plugin_id} = "{package}:{class_name}"

[tool.setuptools]
py-modules = ["{package}"]
'''

_MODULE = '''"""Rule {rule_id}: replace this with one sentence saying what it finds.

As generated it reports an asset with many errors in a short time.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from phantom_core.domain.models import Event, Finding
from phantom_core.domain.windows import sliding_window_hits
from phantom_core.plugins.base import BasePlugin
from phantom_core.ports import AnalysisContext

RULE_ID = "{rule_id}"


class {class_name}(BasePlugin):
    plugin_id = "{plugin_id}"
    rule_ids = (RULE_ID,)
    version = "0.1.0"  # part of the run fingerprint: raise it when results change

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        threshold = self.int_setting("{plugin_id}.threshold", 10)
        window = timedelta(seconds=self.int_setting("{plugin_id}.window_seconds", 300))

        by_asset: dict[str, list[Event]] = {{}}
        for event in sorted(events, key=lambda e: e.sort_key):
            if event.event_type == "error":
                by_asset.setdefault(event.asset_id, []).append(event)

        findings = []
        for asset in sorted(by_asset):
            for cluster in sliding_window_hits(by_asset[asset], threshold, window):
                evidence = tuple(e.event_id for e in cluster)
                findings.append(
                    Finding(
                        finding_id=Finding.make_id(RULE_ID, evidence),
                        rule_id=RULE_ID,
                        plugin=self.plugin_id,
                        title=f"{{len(cluster)}} errors on {{asset}}",
                        evidence=evidence,
                        details={{
                            "asset_id": asset,
                            "count": len(cluster),
                            "threshold": threshold,
                        }},
                    )
                )
        return tuple(findings)
'''

_TEST = '''from phantom_core.plugins.conformance import check_plugin, sample_events
from phantom_core.ports import AnalysisContext

from {package} import {class_name}


def test_it_keeps_the_plugin_contract():
    assert check_plugin({class_name}, {{}}) == ()


def test_it_finds_something_in_the_sample():
    events = sample_events()
    context = AnalysisContext("test", events[0].timestamp, {{}})
    assert {class_name}().analyze(events, context)
'''

_README = '''# phantom-plugin-{dashed}

```bash
pip install -e .
phantom-core plugins                      # {plugin_id} is listed
phantom-core plugins check {plugin_id}
pytest
```

Turn it on by adding `{plugin_id}` to `plugins.enabled` in the Phantom Core config.
A plugin is Python code that runs with your rights: install only ones you trust.
'''


def create_plugin_package(name: str, parent: Path) -> Path:
    """Write the package into a new folder; an existing folder is never touched."""
    if not _NAME.fullmatch(name) or len(name) > 40:
        raise ConfigurationError(
            f"'{name}' is not usable: small letters, digits and single underscores, "
            "starting with a letter, at most 40"
        )
    values = {
        "plugin_id": name,
        "dashed": name.replace("_", "-"),
        "package": f"phantom_plugin_{name}",
        "class_name": "".join(part.capitalize() for part in name.split("_")) + "Plugin",
        "rule_id": "X-" + name.upper().replace("_", "-"),
    }
    folder = parent / f"phantom-plugin-{values['dashed']}"
    files = {
        "pyproject.toml": _PYPROJECT,
        f"{values['package']}.py": _MODULE,
        f"tests/test_{name}.py": _TEST,
        "README.md": _README,
    }
    try:
        (folder / "tests").mkdir(parents=True)
    except FileExistsError:
        raise ConfigurationError(f"{folder} already exists; nothing was written") from None
    except OSError as exc:
        raise ConfigurationError(f"cannot create {folder}: {exc}") from None
    for relative, template in files.items():
        (folder / relative).write_text(template.format(**values), encoding="utf-8")
    return folder
