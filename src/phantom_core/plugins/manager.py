"""Plugin discovery, selection and isolated execution.

Adding a rule means dropping a module into ``plugins/builtin`` (or shipping one
through the ``phantom_core.plugins`` entry-point group) and naming it in
``plugins.enabled``. Nothing in ``core``, ``domain`` or ``api`` changes, which is
the claim US-06 makes and ``tests/unit/test_dependency_boundaries.py`` checks.

A plugin that raises is recorded as ``failed`` and the run continues. One broken
rule must not hide the findings of every other rule.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import time
from collections.abc import Mapping, Sequence

from phantom_core.domain.errors import ConfigurationError
from phantom_core.domain.models import Event, Finding, PluginRun, PluginStatus
from phantom_core.observability.logging import get_logger
from phantom_core.plugins.declared import declared_plugins
from phantom_core.ports import AnalysisContext, AnalysisPlugin

ENTRY_POINT_GROUP = "phantom_core.plugins"
BUILTIN_PACKAGE = "phantom_core.plugins.builtin"

_logger = get_logger(__name__)


def _is_plugin_class(obj: object) -> bool:
    return (
        inspect.isclass(obj)
        and not inspect.isabstract(obj)
        and getattr(obj, "plugin_id", "base") not in ("base", "")
        and hasattr(obj, "analyze")
        and hasattr(obj, "configure")
    )


def discover_plugins() -> dict[str, type[AnalysisPlugin]]:
    """Return every known plugin class, keyed by ``plugin_id``."""
    found: dict[str, type[AnalysisPlugin]] = {}

    package = importlib.import_module(BUILTIN_PACKAGE)
    for module_info in pkgutil.iter_modules(package.__path__):
        module = importlib.import_module(f"{BUILTIN_PACKAGE}.{module_info.name}")
        for _, obj in inspect.getmembers(module, _is_plugin_class):
            found[str(obj.plugin_id)] = obj
    builtin = frozenset(found)

    try:  # third-party plugins, installed separately
        from importlib.metadata import entry_points

        for entry in sorted(entry_points(group=ENTRY_POINT_GROUP), key=lambda e: (e.name, e.value)):
            try:
                obj = entry.load()
            except Exception as exc:  # noqa: BLE001 - a bad plugin must not break discovery
                _logger.warning("plugin entry point %s failed to load: %s", entry.name, exc)
                continue
            if not _is_plugin_class(obj):
                _logger.warning("plugin entry point %s is not a plugin class", entry.name)
                continue
            plugin_id = str(obj.plugin_id)
            if plugin_id in found:
                # First come, first kept. An installed package must not be able
                # to replace a built-in rule, P-1 above all, by using its name.
                _logger.warning(
                    "plugin entry point %s ignored: the id %s is taken by %s",
                    entry.name,
                    plugin_id,
                    "a built-in rule" if plugin_id in builtin else "another package",
                )
                continue
            found[plugin_id] = obj
    except Exception as exc:  # noqa: BLE001
        _logger.debug("entry point discovery unavailable: %s", exc)

    return found


class PluginManager:
    """Selects enabled plugins from configuration and runs them in isolation."""

    def __init__(self, registry: Mapping[str, type[AnalysisPlugin]] | None = None) -> None:
        self._registry = dict(registry) if registry is not None else discover_plugins()

    @property
    def available(self) -> tuple[str, ...]:
        return tuple(sorted(self._registry))

    def select(self, settings: Mapping[str, object]) -> tuple[AnalysisPlugin, ...]:
        """Instantiate and configure the plugins named in ``plugins.enabled``."""
        plugins_cfg = settings.get("plugins", {})
        enabled_raw = (
            plugins_cfg.get("enabled", []) if isinstance(plugins_cfg, Mapping) else []
        )
        if not isinstance(enabled_raw, (list, tuple)) or not enabled_raw:
            raise ConfigurationError("plugins.enabled must list at least one plugin id")

        selected: list[AnalysisPlugin] = []
        unknown: list[str] = []
        for plugin_id in enabled_raw:
            factory = self._registry.get(str(plugin_id))
            if factory is None:
                unknown.append(str(plugin_id))
                continue
            instance = factory()
            instance.configure(settings)
            selected.append(instance)
        if unknown:
            raise ConfigurationError(
                f"unknown plugin id(s): {', '.join(sorted(unknown))}; "
                f"available: {', '.join(self.available)}"
            )
        # Rules written in the configuration need no second switch: a rule that
        # is written down and silently not used would be the worse surprise.
        for declared in declared_plugins(settings):
            declared.configure(settings)
            selected.append(declared)
        return tuple(selected)

    def run_all(
        self,
        plugins: Sequence[AnalysisPlugin],
        events: Sequence[Event],
        ctx: AnalysisContext,
    ) -> tuple[tuple[Finding, ...], tuple[PluginRun, ...]]:
        """Run each plugin, isolating failures. Order of output is deterministic."""
        findings: list[Finding] = []
        outcomes: list[PluginRun] = []

        for plugin in sorted(plugins, key=lambda p: p.plugin_id):
            started = time.perf_counter()
            try:
                produced = tuple(plugin.analyze(events, ctx))
            except Exception as exc:  # noqa: BLE001 - deliberate isolation boundary
                elapsed = int((time.perf_counter() - started) * 1000)
                _logger.error(
                    "plugin failed",
                    extra={
                        "run_id": ctx.run_id,
                        "plugin": plugin.plugin_id,
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                )
                outcomes.append(
                    PluginRun(
                        plugin=plugin.plugin_id,
                        status=PluginStatus.FAILED,
                        duration_ms=elapsed,
                        finding_count=0,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )
                continue

            elapsed = int((time.perf_counter() - started) * 1000)
            findings.extend(produced)
            outcomes.append(
                PluginRun(
                    plugin=plugin.plugin_id,
                    status=PluginStatus.OK,
                    duration_ms=elapsed,
                    finding_count=len(produced),
                )
            )

        findings.sort(key=lambda f: (f.rule_id, f.finding_id))
        return tuple(findings), tuple(outcomes)
