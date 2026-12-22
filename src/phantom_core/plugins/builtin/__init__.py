"""Built-in analysis plugins."""

from phantom_core.plugins.builtin.account_pressure import AccountPressurePlugin
from phantom_core.plugins.builtin.failed_login_threshold import FailedLoginThresholdPlugin
from phantom_core.plugins.builtin.post_access_activity import PostAccessActivityPlugin
from phantom_core.plugins.builtin.slow_spray import SlowSprayPlugin
from phantom_core.plugins.builtin.sustained_pressure import SustainedPressurePlugin

__all__ = [
    "AccountPressurePlugin",
    "FailedLoginThresholdPlugin",
    "PostAccessActivityPlugin",
    "SlowSprayPlugin",
    "SustainedPressurePlugin",
]
