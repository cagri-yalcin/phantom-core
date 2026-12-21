"""The AIT fetch script: verify before trusting, extract only what is needed.

No network here: the download is exercised through an injected opener, and the
archive is a small synthetic zip with the data set's layout.
"""

from __future__ import annotations

import ast
import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "fetch_ait.py"
sys.path.insert(0, str(SCRIPT.parent))

import fetch_ait  # noqa: E402

pytestmark = pytest.mark.unit

AUTH_LINE = b"Mar  4 19:18:43 mail sshd[1]: Failed password for root from 192.0.2.1 port 1 ssh2\n"


def _archive(path: Path, extra: dict[str, bytes] | None = None) -> Path:
    members = {
        "data/mail.cup.com/auth/auth.log": AUTH_LINE,
        "data/mail.cup.com/auth/auth.log.1": AUTH_LINE,
        "labels/mail.cup.com/auth/auth.log": b'{"line": 1}\n',
        "data/mail.cup.com/apache2/access.log": b"GET / HTTP/1.1\n",
        "data/user-4/attackLog.txt": b"nmap\n",
        **(extra or {}),
    }
    with zipfile.ZipFile(path, "w") as bundle:
        for name, body in members.items():
            bundle.writestr(name, body)
    return path


def _md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()


def test_only_auth_logs_and_their_labels_are_extracted(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "a.zip")
    written = fetch_ait.extract(archive, tmp_path / "out")
    relative = sorted(p.relative_to((tmp_path / "out").resolve()).as_posix() for p in written)
    assert relative == [
        "data/mail.cup.com/auth/auth.log",
        "data/mail.cup.com/auth/auth.log.1",
        "labels/mail.cup.com/auth/auth.log",
    ]


@pytest.mark.parametrize(
    "member",
    ["data/../../escape/auth.log", "/data/abs/auth.log", "data\\..\\auth.log", "data/C:/auth.log"],
)
def test_an_unsafe_member_path_stops_the_extraction(tmp_path: Path, member: str) -> None:
    archive = _archive(tmp_path / "a.zip", {member: AUTH_LINE})
    with pytest.raises(fetch_ait.FetchError, match="unsafe|outside"):
        fetch_ait.extract(archive, tmp_path / "out")
    assert not (tmp_path / "escape").exists()


def test_a_symbolic_link_member_is_refused(tmp_path: Path) -> None:
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        link = zipfile.ZipInfo("data/mail.cup.com/auth/auth.log")
        link.external_attr = (0o120777 << 16)
        bundle.writestr(link, "/etc/passwd")
    with pytest.raises(fetch_ait.FetchError, match="symbolic link"):
        fetch_ait.extract(archive, tmp_path / "out")


def test_an_archive_without_auth_logs_is_an_error(tmp_path: Path) -> None:
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("data/readme.txt", "x")
    with pytest.raises(fetch_ait.FetchError, match="no auth.log"):
        fetch_ait.extract(archive, tmp_path / "out")


def test_verify_refuses_a_wrong_checksum(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "a.zip")
    fetch_ait.verify(archive, _md5(archive))
    with pytest.raises(fetch_ait.FetchError, match="does not match"):
        fetch_ait.verify(archive, "0" * 32)


def test_download_writes_through_a_part_file(tmp_path: Path) -> None:
    payload = b"x" * (3 * fetch_ait.CHUNK + 5)
    target = fetch_ait.download(tmp_path / "d" / "a.zip", "unused", lambda _: io.BytesIO(payload))
    assert target.read_bytes() == payload
    assert not (tmp_path / "d" / "a.zip.part").exists()


def test_main_refuses_a_zip_that_is_not_the_published_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    archive = _archive(tmp_path / "a.zip")
    assert fetch_ait.main(["--zip", str(archive), "--out", str(tmp_path / "out")]) == 1
    assert "does not match" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_main_extracts_a_verified_zip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    archive = _archive(tmp_path / "a.zip")
    monkeypatch.setattr(fetch_ait, "ARCHIVE_MD5", _md5(archive))
    monkeypatch.setattr(fetch_ait.verify, "__defaults__", (_md5(archive),))
    assert fetch_ait.main(["--zip", str(archive), "--out", str(tmp_path / "out")]) == 0
    assert archive.exists(), "a zip the user supplied is never deleted"
    assert "CC BY-NC-SA" in capsys.readouterr().err


def test_extracted_lines_are_readable_by_the_sshd_adapter(tmp_path: Path) -> None:
    from phantom_core.ingest.readers import source_for

    (auth, *_) = fetch_ait.extract(_archive(tmp_path / "a.zip"), tmp_path / "out")
    records = list(source_for("sshd", auth, year=2020, tz="UTC").read())
    assert records


def test_script_imports_only_the_standard_library() -> None:
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    roots = {
        a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    }
    roots |= {
        (n.module or "").split(".")[0]
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.level == 0
    }
    assert roots <= set(sys.stdlib_module_names), roots - set(sys.stdlib_module_names)


def test_the_extraction_target_is_ignored_by_git() -> None:
    assert "data/external/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
