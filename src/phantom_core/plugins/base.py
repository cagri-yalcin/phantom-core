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

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        raise NotImplementedError
