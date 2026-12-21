"""Domain-level errors.

These describe what went wrong in the problem space, not in a library.
Adapters translate infrastructure failures into these before they cross
inward, so the core never handles an ``sqlite3.OperationalError`` directly.
"""

from __future__ import annotations


class PhantomCoreError(Exception):
    """Base class for every error raised by this package."""

    error_code = "INTERNAL_ERROR"


class ValidationError(PhantomCoreError):
    """A record did not satisfy the data contract."""

    error_code = "VALIDATION_ERROR"


class SourceUnreadableError(PhantomCoreError):
    """An event source could not be opened or parsed at all."""

    error_code = "SOURCE_UNREADABLE"


class SourceForbiddenError(PhantomCoreError):
    """A requested source lies outside the directories the server may read."""

    error_code = "SOURCE_FORBIDDEN"


class UnsupportedFormatError(PhantomCoreError):
    """The requested source format has no registered reader."""

    error_code = "UNSUPPORTED_FORMAT"


class StorageError(PhantomCoreError):
    """The persistence layer is unavailable or rejected a write."""

    error_code = "STORAGE_ERROR"


class PluginError(PhantomCoreError):
    """A plugin misbehaved. Never fatal to the run."""

    error_code = "PLUGIN_ERROR"


class RunNotFoundError(PhantomCoreError):
    """No run exists for the given identifier."""

    error_code = "RUN_NOT_FOUND"


class ConfigurationError(PhantomCoreError):
    """Effective configuration is missing a key or holds an invalid value."""

    error_code = "CONFIGURATION_ERROR"


class RoleForbiddenError(PhantomCoreError):
    """The API key is valid but its role does not allow this request."""

    error_code = "ROLE_FORBIDDEN"
