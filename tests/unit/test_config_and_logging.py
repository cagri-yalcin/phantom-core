"""Configuration loading, override semantics and structured logging."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from phantom_core.config import apply_overrides, load_config
from phantom_core.domain.errors import ConfigurationError
from phantom_core.observability.logging import JsonFormatter, configure_logging, get_logger

pytestmark = pytest.mark.unit


def test_load_config_reads_the_shipped_defaults() -> None:
    config = load_config(Path("config/default.yaml"))
    assert config["risk"]["tau"] == 45.0
    assert "failed_login_threshold" in config["plugins"]["enabled"]


def test_missing_file_is_a_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        load_config(tmp_path / "absent.yaml")


def test_invalid_yaml_is_a_configuration_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text("risk: [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="not valid YAML"):
        load_config(path)


def test_a_scalar_top_level_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "scalar.yaml"
    path.write_text("42\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="mapping"):
        load_config(path)


def test_overrides_use_dotted_paths() -> None:
    merged = apply_overrides({"risk": {"tau": 45.0}}, {"risk.tau": 10.0})
    assert merged["risk"]["tau"] == 10.0


def test_overrides_create_missing_branches() -> None:
    merged = apply_overrides({}, {"a.b.c": 1})
    assert merged == {"a": {"b": {"c": 1}}}


def test_overrides_do_not_mutate_the_original() -> None:
    original: dict[str, Any] = {"risk": {"tau": 45.0}}
    apply_overrides(original, {"risk.tau": 1.0})
    assert original["risk"]["tau"] == 45.0


def test_overrides_replace_a_scalar_standing_where_a_branch_is_needed() -> None:
    merged = apply_overrides({"risk": 1}, {"risk.tau": 2.0})
    assert merged["risk"] == {"tau": 2.0}


def test_no_overrides_is_a_faithful_copy() -> None:
    config = {"a": {"b": [1, 2]}}
    assert apply_overrides(config, None) == config


def test_json_formatter_emits_one_object_per_record() -> None:
    record = logging.LogRecord(
        name="phantom_core.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="hello %s",
        args=("world",),
        exc_info=None,
    )
    record.run_id = "run-123"
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == "hello world"
    assert payload["level"] == "INFO"
    assert payload["run_id"] == "run-123"


def test_json_formatter_includes_the_exception() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = logging.LogRecord(
            name="phantom_core.test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="failed",
            args=(),
            exc_info=sys.exc_info(),
        )
    payload = json.loads(JsonFormatter().format(record))
    assert "ValueError: boom" in payload["exception"]


def test_configure_logging_is_idempotent() -> None:
    configure_logging({"logging": {"level": "DEBUG", "format": "json"}})
    configure_logging({"logging": {"level": "DEBUG", "format": "json"}})
    logger = logging.getLogger("phantom_core")
    assert len(logger.handlers) == 1
    assert logger.level == logging.DEBUG


def test_plain_format_is_available_for_humans() -> None:
    configure_logging({"logging": {"level": "INFO", "format": "text"}})
    logger = logging.getLogger("phantom_core")
    assert not isinstance(logger.handlers[0].formatter, JsonFormatter)
    configure_logging({"logging": {"format": "json"}})


def test_get_logger_namespaces_under_the_package_root() -> None:
    assert get_logger("widget").name == "phantom_core.widget"
    assert get_logger("phantom_core.widget").name == "phantom_core.widget"


def test_package_version_matches_pyproject() -> None:
    """The fingerprint embeds CODE_VERSION, so drift here mislabels every run.

    It drifted once already: pyproject said 0.1.0, the package said 0.2.0 and the
    published release was v0.4.0.
    """
    import re

    from phantom_core import CODE_VERSION

    # tomllib only exists from Python 3.11; CI also runs 3.10.
    text = Path("pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
    assert match is not None
    assert match.group(1) == CODE_VERSION
