"""What only shows when the program is used outside its repository (AIL-049)."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from phantom_core import config
from phantom_core.cli import main
from phantom_core.domain.errors import ConfigurationError
from tests.conftest import REPO_ROOT, SAMPLES

pytestmark = pytest.mark.unit


def test_the_configuration_in_the_package_is_the_documented_one() -> None:
    documented = (REPO_ROOT / "config/default.yaml").read_text(encoding="utf-8")
    assert config.SHIPPED_CONFIG_PATH.read_text(encoding="utf-8") == documented


def test_it_works_in_an_empty_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    here = config.load_config()
    monkeypatch.chdir(tmp_path)
    assert config.load_config() == here
    assert main(["--db", "x.db", "analyze", str(SAMPLES / "acceptance.csv")]) == 0
    assert "1 finding(s)" in capsys.readouterr().err


def test_config_prints_a_file_that_can_be_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["config"]) == 0
    (tmp_path / "my.yaml").write_text(capsys.readouterr().out, encoding="utf-8")
    assert config.load_config("my.yaml") == config.load_config()


def test_the_configuration_of_another_project_is_not_taken_for_ours(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "config/default.yaml").write_text("database: {adapter: mysql}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ConfigurationError, match="not a configuration of phantom-core"):
        config.load_config()
    # Named by hand, a short file is allowed, as before.
    assert config.load_config("config/default.yaml") == {"database": {"adapter": "mysql"}}


def test_a_run_that_is_not_found_names_the_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--db", str(tmp_path / "other.db"), "evidence", "run-1"]) == 2
    error = capsys.readouterr().err
    assert "other.db" in error and "--db names another" in error


def test_python_dash_m() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "phantom_core", "--version"], capture_output=True, text=True,
        check=True, cwd=REPO_ROOT,
    )
    assert done.stdout.startswith("phantom-core ")


def test_nobody_is_sent_to_the_package_of_a_stranger() -> None:
    """``phantom-core`` on PyPI belongs to somebody else and has the same import name."""
    files = [*(REPO_ROOT / "src").rglob("*.py"), *REPO_ROOT.glob("*.md"),
             REPO_ROOT / "Dockerfile"]  # fmt: skip
    advice = re.compile(r"pip3? install[^\n`&]*[\s\"']phantom[-_]core\b(?!\.git)")
    for path in files:
        if path.name in ("AI_USAGE_LOG.md", "CHANGELOG.md"):
            continue  # they tell the story
        for line in path.read_text(encoding="utf-8").splitlines():
            assert not advice.search(line) or "Do not run" in line, f"{path.name}: {line}"
