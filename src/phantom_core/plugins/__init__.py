"""Plugin interface, manager and built-in rules."""

from phantom_core.plugins.manager import PluginManager, discover_plugins

__all__ = ["PluginManager", "discover_plugins"]
