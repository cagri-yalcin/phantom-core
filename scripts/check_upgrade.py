"""Does today's program still understand the databases of every earlier version?

For each version in the history of this repository (its last commit), the program
of that time is taken out of git and makes a database with an analysis, and a key
and a decision if it knew those. Then today's program opens it. Nothing that was stored may
change by being opened, and everything that can be done with a new database has
to work with the old one.

    python scripts/check_upgrade.py            # needs the whole git history

The old programs run with today's libraries. That is the situation of somebody
who updates, and it says nothing about running an old version from scratch.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = "import sys; from phantom_core.cli import main; sys.exit(main())"
SAMPLE = "data/samples/acceptance.csv"


def git(*arguments: str) -> bytes:
    command = ["git", "-C", str(ROOT), *arguments]
    return subprocess.run(command, check=True, capture_output=True).stdout


def versions() -> dict[str, str]:
    """Version -> its last commit, oldest first."""
    found: dict[str, str] = {}
    for commit in git("log", "--reverse", "--format=%H").decode().split():
        shown = subprocess.run(
            ["git", "-C", str(ROOT), "show", f"{commit}:src/phantom_core/__init__.py"],
            capture_output=True, text=True, check=False,
        ).stdout
        if match := re.search(r'__version__ = "([^"]+)"', shown):
            found.pop(match[1], None)
            found[match[1]] = commit
    today = re.search(
        r'__version__ = "([^"]+)"',
        (ROOT / "src/phantom_core/__init__.py").read_text(encoding="utf-8"),
    )
    assert today is not None
    found.pop(today[1], None)  # only the earlier ones
    return found


def cli(source: Path, database: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", RUN, "--db", str(database), *arguments],
        cwd=source, env={**os.environ, "PYTHONPATH": str(source / "src")},
        capture_output=True, text=True, check=False,
    )


def content(database: Path) -> dict[str, list[tuple[object, ...]]]:
    with sqlite3.connect(database) as connection:
        tables = [
            r[0] for r in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {t: sorted(connection.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}


def try_version(version: str, commit: str, folder: Path) -> list[str]:
    old = folder / "old"
    with tarfile.open(fileobj=BytesIO(git("archive", commit))) as archive:
        archive.extractall(old, filter="data")
    database, report = folder / "old.db", str(folder / "report.json")

    def expect(name: str, result: subprocess.CompletedProcess[str]) -> list[str]:
        if result.returncode == 0:
            return []
        return [f"{name}: exit code {result.returncode}: {result.stderr.strip()[-300:]}"]

    if problems := expect("old analyze", cli(old, database, "analyze", SAMPLE, "--out", report)):
        return problems
    before = content(database)
    run_id = str(before["runs"][0][0])
    finding = str(before["findings"][0][1])
    numbers = tuple(int(n) for n in version.split("."))
    if numbers >= (0, 8, 0):
        problems += expect("old key", cli(old, database, "keys", "create", "--name", "k",
                                          "--role", "viewer"))  # fmt: skip
    if numbers >= (0, 11, 0):
        problems += expect("old decision", cli(old, database, "triage", "set", run_id, finding,
                                               "confirmed", "--note", "seen"))  # fmt: skip
    before = content(database)

    problems += expect("runs", cli(ROOT, database, "runs"))
    problems += expect("db check", cli(ROOT, database, "db", "check"))
    after = content(database)
    problems += [f"opening changed the table {t}" for t in before if before[t] != after.get(t)]
    for name, *arguments in (
        ("evidence", "evidence", run_id, finding),
        ("explain", "explain", run_id, finding),
        ("triage list", "triage", "list", run_id),
        ("triage history", "triage", "history", run_id, finding),
        ("new decision", "triage", "set", run_id, finding, "false_positive"),
        ("keys", "keys", "list"),
        ("analyze", "analyze", SAMPLE, "--out", report),
        ("audit verify", "audit", "verify"),
        ("db backup", "db", "backup", str(folder / "copy.db")),
        ("runs delete", "runs", "delete", run_id),
        ("db check at the end", "db", "check"),
    ):
        problems += expect(name, cli(ROOT, database, *arguments))
    return problems


def main() -> int:
    history = versions()
    failed = 0
    for version, commit in history.items():
        folder = Path(tempfile.mkdtemp(prefix="upgrade-"))
        try:
            problems = try_version(version, commit, folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        failed += bool(problems)
        print(f"v{version:8} {commit[:7]}  {'ok' if not problems else 'FAILED'}")
        for problem in problems:
            print(f"    {problem}")
    print(f"{len(history)} versions, {failed} failed")
    # A shallow clone would find one version and prove nothing.
    if len(history) < 19:
        print("the git history is not complete (git fetch --unshallow)")
        return 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
