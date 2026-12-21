"""API config_overrides: only listed settings, only inside their range.

Before the allow-list any caller could switch plugins off, rename the rule set
or send ``correlation.window_seconds = 10**15`` and get ``202``. The check runs
before the job is queued, so a refused request leaves no run behind.
"""

from __future__ import annotations

import fnmatch
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from phantom_core.api.app import create_app
from phantom_core.api.overrides import OverrideNotAllowedError, OverridePolicy
from phantom_core.domain.errors import ConfigurationError

pytestmark = pytest.mark.integration


@pytest.fixture
def client(settings: dict[str, Any], database: Path) -> Any:
    from tests.conftest import SAMPLES

    app = create_app(settings, database, allowed_source_dirs=[SAMPLES])
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def _submit(client: Any, path: Path, overrides: dict[str, Any]) -> Any:
    return client.post(
        "/api/v1/analyses",
        json={"source": {"type": "csv", "path": str(path)}, "config_overrides": overrides},
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"correlation.window_seconds": 600},
        {"risk.tau": 30.5, "risk.rate_reference_per_min": 5},
        {"risk.rule_priors.P-1": 10},
        {"assets.criticality.NEW-01": 0.9},
        {},
    ],
)
def test_listed_settings_in_range_are_accepted(
    client: Any, acceptance_csv: Path, overrides: dict[str, Any]
) -> None:
    assert _submit(client, acceptance_csv, overrides).status_code == 202


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"plugins.enabled": []}, "cannot be overridden"),
        ({"ruleset_version": "9.9.9"}, "cannot be overridden"),
        ({"api.allowed_source_dirs": ["/"]}, "cannot be overridden"),
        ({"correlation.window_seconds": 10**15}, "between 10 and 86400"),
        ({"correlation.window_seconds": 1}, "between 10 and 86400"),
        ({"correlation.window_seconds": 30.5}, "whole number"),
        ({"correlation.window_seconds": True}, "must be a number"),
        ({"correlation.window_seconds": "600"}, "must be a number"),
        ({"risk.rule_priors.P-1": 99}, "between 0 and 25"),
        ({"risk.weights.*": 1}, "cannot be overridden"),
        ({"correlation": {"window_seconds": 600}}, "cannot be overridden"),
    ],
)
def test_other_overrides_are_refused_before_queueing(
    client: Any, acceptance_csv: Path, overrides: dict[str, Any], fragment: str
) -> None:
    response = _submit(client, acceptance_csv, overrides)
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["error_code"] == "OVERRIDE_NOT_ALLOWED"
    assert fragment in body["message"]
    time.sleep(0.05)
    assert client.get("/api/v1/runs").json()["runs"] == []


def test_without_an_allow_list_no_override_is_accepted(
    settings: dict[str, Any], database: Path, acceptance_csv: Path
) -> None:
    from tests.conftest import SAMPLES

    del settings["api"]["allowed_overrides"]
    app = create_app(settings, database, allowed_source_dirs=[SAMPLES])
    with TestClient(app, base_url="http://127.0.0.1") as local:
        refused = _submit(local, acceptance_csv, {"correlation.window_seconds": 600})
        assert refused.status_code == 400
        assert _submit(local, acceptance_csv, {}).status_code == 202


@pytest.mark.parametrize("bounds", [[1], [5, 1], ["a", 2], 3])
def test_a_malformed_allow_list_is_a_configuration_error(bounds: Any) -> None:
    with pytest.raises(ConfigurationError):
        OverridePolicy({"risk.tau": bounds}, {})


def test_nan_is_refused() -> None:
    policy = OverridePolicy({"risk.tau": [1, 1000]}, {"risk": {"tau": 45.0}})
    with pytest.raises(OverrideNotAllowedError):
        policy.check({"risk.tau": float("nan")})


def test_every_shipped_value_sits_inside_its_allowed_range(settings: dict[str, Any]) -> None:
    """A default outside its own range would make "set it back" impossible."""
    allowed = settings["api"]["allowed_overrides"]

    def leaves(node: Any, prefix: str = "") -> list[tuple[str, Any]]:
        if isinstance(node, dict):
            return [kv for k, v in node.items() for kv in leaves(v, f"{prefix}{k}.")]
        return [(prefix[:-1], node)]

    checked = 0
    for key, value in leaves(settings):
        for pattern, (low, high) in allowed.items():
            if len(pattern.split(".")) == len(key.split(".")) and fnmatch.fnmatchcase(key, pattern):
                assert low <= value <= high, f"{key}={value} outside {pattern} [{low}, {high}]"
                checked += 1
    assert checked >= 20
