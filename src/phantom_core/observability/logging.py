"""Central structured logging.

Every record carries ``run_id`` when one is in scope, so a failed analysis can
be traced end to end from one grep. Output is JSON by default because these logs
are meant to be read by a machine first.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Mapping
from typing import Any

LOGGER_ROOT = "phantom_core"

_RESERVED = frozenset(
    {
        "args", "asctime", "created", "exc_info", "exc_text", "filename", "funcName",
        "levelname", "levelno", "lineno", "module", "msecs", "message", "msg", "name",
        "pathname", "process", "processName", "relativeCreated", "stack_info",
        "taskName", "thread", "threadName",
    }
)


class JsonFormatter(logging.Formatter):
    """Renders a record as a single JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def configure_logging(settings: Mapping[str, object] | None = None) -> None:
    """Install a single handler on the package logger. Idempotent."""
    config = settings or {}
    logging_cfg = config.get("logging", {}) if isinstance(config, Mapping) else {}
    level_name = "INFO"
    fmt = "json"
    if isinstance(logging_cfg, Mapping):
        level_name = str(logging_cfg.get("level", "INFO")).upper()
        fmt = str(logging_cfg.get("format", "json")).lower()

    logger = logging.getLogger(LOGGER_ROOT)
    logger.setLevel(getattr(logging, level_name, logging.INFO))
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)

    handler = logging.StreamHandler(stream=sys.stderr)
    if fmt == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s - %(message)s")
        )
    logger.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a logger under the package root."""
    if name.startswith(LOGGER_ROOT):
        return logging.getLogger(name)
    return logging.getLogger(f"{LOGGER_ROOT}.{name}")
