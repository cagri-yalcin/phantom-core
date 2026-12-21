"""Which settings an API caller may change for one analysis, and how far.

``config_overrides`` lets a caller re-run an analysis with a different window
or threshold, and the change shows up in the run fingerprint (US-08). Without a
limit it also let any caller switch plugins off, rename the rule set, or send
``correlation.window_seconds = 10**15`` and have it accepted with ``202``.

The allow-list lives in ``api.allowed_overrides``: a dotted key, or a key with
``*`` standing for exactly one path segment, mapped to ``[min, max]``. Only
finite numbers are accepted; where the shipped setting is an integer, the
override must be one too. The CLI's ``--set`` is a local operator's choice and
is not limited here.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

from phantom_core.domain.errors import ConfigurationError, PhantomCoreError

_SEGMENT = re.compile(r"^[A-Za-z0-9_-]+$")


class OverrideNotAllowedError(PhantomCoreError):
    """A requested configuration override is not on the allow-list or out of range."""

    error_code = "OVERRIDE_NOT_ALLOWED"


class OverridePolicy:
    def __init__(self, allowed: Any, base: Mapping[str, Any]) -> None:
        if allowed is None:
            allowed = {}
        if not isinstance(allowed, Mapping):
            raise ConfigurationError("api.allowed_overrides must be a mapping of key to [min, max]")
        self._rules: list[tuple[tuple[str, ...], float, float]] = []
        for pattern, bounds in allowed.items():
            if (
                not isinstance(bounds, (list, tuple))
                or len(bounds) != 2
                or not all(_is_number(b) for b in bounds)
                or bounds[0] > bounds[1]
            ):
                raise ConfigurationError(
                    f"api.allowed_overrides.{pattern} must be [min, max] with min <= max"
                )
            self._rules.append((tuple(str(pattern).split(".")), float(bounds[0]), float(bounds[1])))
        self._base = base

    def check(self, overrides: Mapping[str, Any]) -> None:
        """Raise on the first override that is not allowed; accept the rest silently."""
        for key in sorted(overrides):
            value = overrides[key]
            parts = tuple(str(key).split("."))
            bounds = self._bounds_for(parts)
            if bounds is None:
                raise OverrideNotAllowedError(
                    f"'{key}' cannot be overridden through the API; "
                    "see api.allowed_overrides for the settings that can"
                )
            if not _is_number(value):
                raise OverrideNotAllowedError(f"'{key}' must be a number")
            if _is_int(_lookup(self._base, parts)) and not _is_int(value):
                raise OverrideNotAllowedError(f"'{key}' must be a whole number")
            low, high = bounds
            if not low <= float(value) <= high:
                raise OverrideNotAllowedError(
                    f"'{key}' must be between {_fmt(low)} and {_fmt(high)}"
                )

    def _bounds_for(self, parts: tuple[str, ...]) -> tuple[float, float] | None:
        if not all(_SEGMENT.match(p) for p in parts):
            return None
        for pattern, low, high in self._rules:
            if len(pattern) == len(parts) and all(
                p == "*" or p == q for p, q in zip(pattern, parts, strict=True)
            ):
                return low, high
        return None


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _lookup(config: Mapping[str, Any], parts: tuple[str, ...]) -> Any:
    node: Any = config
    for part in parts:
        if not isinstance(node, Mapping) or part not in node:
            return None
        node = node[part]
    return node


def _fmt(number: float) -> str:
    return str(int(number)) if number.is_integer() else str(number)
