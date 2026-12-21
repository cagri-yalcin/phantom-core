"""Base class for analysis plugins.

Subclassing is optional: the engine accepts anything matching the
:class:`~phantom_core.ports.AnalysisPlugin` protocol. This class only removes
the boilerplate of holding settings.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from phantom_core.domain.models import Event, Finding
from phantom_core.ports import AnalysisContext


class BasePlugin:
    """Convenience base. Imports only ``domain`` and ``ports``, per the contract."""

    plugin_id: str = "base"
    rule_ids: tuple[str, ...] = ()
    version: str = "0.0.0"

    def __init__(self) -> None:
        self._settings: Mapping[str, object] = {}

    def configure(self, settings: Mapping[str, object]) -> None:
        self._settings = settings

    def setting(self, key: str, default: object = None) -> object:
        node: object = self._settings
        for part in key.split("."):
            if not isinstance(node, Mapping) or part not in node:
                return default
            node = node[part]
        return node

    def int_setting(self, key: str, default: int) -> int:
        """Read an integer setting, falling back when it is missing or unusable.

        Configuration is untyped by nature, so coercion happens once here rather
        than at every call site. A malformed value falls back to the default and
        does not take the analysis down with it.
        """
        value = self.setting(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return default
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def str_set_setting(self, key: str, default: frozenset[str]) -> frozenset[str]:
        """Read a list-of-strings setting as a set."""
        value = self.setting(key)
        if isinstance(value, (list, tuple, set, frozenset)):
            return frozenset(str(item) for item in value)
        return default

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        raise NotImplementedError
