"""Which files the API is allowed to read.

Before the web panel existed, the API read whatever path a request named. That
was tolerable for a local, unauthenticated service driven from the command line,
and SECURITY.md said so. A browser panel changes the exposure: any page the
analyst has open can now drive the form. So the server reads only from an
explicit allow-list of directories, and every path is resolved before the
check, so ``data/../../etc/passwd`` and symlinks pointing outward are refused
rather than followed.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

from phantom_core.domain.errors import SourceForbiddenError, SourceUnreadableError

SUPPORTED_SUFFIXES = {".csv": "csv", ".json": "json", ".jsonl": "json", ".log": "sshd"}
MAX_LISTED_SOURCES = 500


class SourcePolicy:
    """Resolves requested paths and refuses anything outside the allow-list."""

    def __init__(self, allowed_dirs: Iterable[Path | str]) -> None:
        roots = []
        for entry in allowed_dirs:
            root = Path(entry).expanduser().resolve()
            if root.is_dir():
                roots.append(root)
        self._roots: tuple[Path, ...] = tuple(roots)

    @property
    def roots(self) -> Sequence[Path]:
        return self._roots

    def resolve(self, requested: str) -> Path:
        """Return the canonical path, or raise if it is outside every root."""
        if "\x00" in requested:  # what a path does with one depends on the system
            raise SourceUnreadableError("the source path holds a NUL character")
        candidate = Path(requested).expanduser()
        try:
            resolved = candidate.resolve(strict=False)
        except (OSError, RuntimeError, ValueError) as exc:
            raise SourceUnreadableError(f"cannot resolve source path: {exc}") from exc

        if not any(resolved == root or resolved.is_relative_to(root) for root in self._roots):
            # The message names the rule, not the server's directory layout.
            raise SourceForbiddenError(
                "source path is outside the directories this server may read"
            )
        if not resolved.is_file():
            raise SourceUnreadableError(f"source file not found: {requested}")
        return resolved

    def list_sources(self) -> list[dict[str, str | int]]:
        """Every readable event file under the allowed roots, for the panel's picker."""
        found: list[dict[str, str | int]] = []
        cwd = Path.cwd().resolve()
        for root in self._roots:
            for path in sorted(root.rglob("*")):
                fmt = SUPPORTED_SUFFIXES.get(path.suffix.lower())
                if fmt is None or not path.is_file():
                    continue
                resolved = path.resolve()
                if not resolved.is_relative_to(root):
                    continue  # a symlink pointing outward
                shown = resolved.relative_to(cwd) if resolved.is_relative_to(cwd) else resolved
                found.append(
                    {"path": str(shown), "format": fmt, "bytes": resolved.stat().st_size}
                )
                if len(found) >= MAX_LISTED_SOURCES:
                    return found
        return found
