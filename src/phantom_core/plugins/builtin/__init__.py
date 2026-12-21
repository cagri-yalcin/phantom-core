"""Built-in analysis plugins."""

from phantom_core.plugins.builtin.failed_login_threshold import FailedLoginThresholdPlugin
from phantom_core.plugins.builtin.post_access_activity import PostAccessActivityPlugin

__all__ = ["FailedLoginThresholdPlugin", "PostAccessActivityPlugin"]
