"""Configuration loading and override handling."""

from __future__ import annotations

import copy
from collections.abc import Mapping, MutableMapping
from pathlib import Path
from typing import Any

import yaml

from phantom_core.domain.errors import ConfigurationError

#: Used when it is there, so that a clone and the container can be changed in place.
DEFAULT_CONFIG_PATH = Path("config/default.yaml")
#: The same file inside the package, for every other folder. A test compares the two.
SHIPPED_CONFIG_PATH = Path(__file__).with_name("default.yaml")


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    """Load the effective configuration from YAML."""
    if path:
        resolved = Path(path)
    else:
        resolved = DEFAULT_CONFIG_PATH if DEFAULT_CONFIG_PATH.exists() else SHIPPED_CONFIG_PATH
    if not resolved.exists():
        raise ConfigurationError(f"configuration file not found: {resolved}")
    try:
        loaded = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"{resolved} is not valid YAML: {exc}") from exc
    if not isinstance(loaded, dict):
        raise ConfigurationError(f"{resolved} must hold a mapping at the top level")
    if not path and "ruleset_version" not in loaded:
        # Many projects have a config/default.yaml. Taking a stranger's file for
        # ours would analyse with no thresholds at all.
        raise ConfigurationError(
            f"{resolved} in this folder is not a configuration of phantom-core; "
            "work in another folder, or name yours with --config"
        )
    return loaded


def apply_overrides(
    config: Mapping[str, Any], overrides: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Apply dotted-path overrides, returning a new mapping.

    Overrides change ``config_hash`` and therefore the run fingerprint, which is
    what makes "the score changed because a setting changed" an answerable
    question rather than a guess.
    """
    merged: dict[str, Any] = copy.deepcopy(dict(config))
    for dotted, value in (overrides or {}).items():
        parts = str(dotted).split(".")
        node: MutableMapping[str, Any] = merged
        for part in parts[:-1]:
            child = node.get(part)
            if not isinstance(child, MutableMapping):
                child = {}
                node[part] = child
            node = child
        node[parts[-1]] = value
    return merged
