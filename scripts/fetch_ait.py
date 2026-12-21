"""Fetch the AIT Log Data Set v1.1 and keep only its auth.log files.

The organiser shared this data set, but it cannot live in the repository: it is
CC BY-NC-SA 4.0 (the repository is MIT) and the archive is 3.4 GB (SECURITY.md,
AI_USAGE_LOG AIL-002). This script fetches it onto your own machine, checks the
archive against the MD5 that Zenodo publishes, and extracts only the files the
``sshd`` adapter reads, with their label files, under ``data/external/ait/``,
which ``.gitignore`` keeps out of git.

    python scripts/fetch_ait.py                       # download, verify, extract
    python scripts/fetch_ait.py --zip AIT-LDS-v1_1.zip  # use a zip you downloaded

Then, per web server (the archive's own timestamps carry neither a year nor a
time zone, and the adapter refuses to guess them, ADR-12):

    phantom-core --db ait.db analyze <a data/... auth.log path the script printed> \\
        --year 2020 --tz <the servers' zone, from the data set's documentation>

Standard library only. Nothing is uploaded anywhere; the data stays where it
is extracted. Real logs must not be shared with an AI service (challenge
guide, AI_GUIDELINES.md section 5).

Attribution: Landauer, M., Skopik, F., Wurzenberger, M., Hotwagner, W., Rauber,
A. "AIT Log Data Set V1.1", Zenodo, 2020, https://doi.org/10.5281/zenodo.4264796.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import urllib.request
import zipfile
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import BinaryIO

RECORD_URL = "https://zenodo.org/records/4264796"
ARCHIVE = "AIT-LDS-v1_1.zip"
DOWNLOAD_URL = f"{RECORD_URL}/files/{ARCHIVE}?download=1"
#: As published on the Zenodo record, read 2026-12-21.
ARCHIVE_MD5 = "4573b78ca4909c259632a49a3a34211e"
CHUNK = 1 << 20

Opener = Callable[[str], BinaryIO]


class FetchError(Exception):
    """The archive could not be fetched, verified or safely extracted."""


def md5_of(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(path: Path, expected: str = ARCHIVE_MD5) -> None:
    actual = md5_of(path)
    if actual != expected:
        raise FetchError(
            f"{path.name}: MD5 {actual} does not match the published {expected}; "
            "the download is incomplete or not the expected file"
        )


def download(target: Path, url: str = DOWNLOAD_URL, opener: Opener | None = None) -> Path:
    """Stream ``url`` to ``target`` through a ``.part`` file, so a broken
    download never sits there looking finished."""
    opener = opener or (lambda u: urllib.request.urlopen(u, timeout=60))  # noqa: S310
    partial = target.with_suffix(target.suffix + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    received = 0
    with opener(url) as response, partial.open("wb") as out:
        for block in iter(lambda: response.read(CHUNK), b""):
            out.write(block)
            received += len(block)
            if received % (256 * CHUNK) < len(block):
                print(f"  {received / CHUNK:,.0f} MiB", file=sys.stderr)
    partial.replace(target)
    return target


def wanted(member: str) -> bool:
    """auth.log files (and rotations) under the archive's data/ or labels/ tree."""
    parts = PurePosixPath(member).parts
    return bool(parts) and parts[0] in {"data", "labels"} and parts[-1].startswith("auth.log")


def safe_destination(root: Path, member: str) -> Path:
    """Where ``member`` may be written, or FetchError for a path that escapes."""
    pure = PurePosixPath(member)
    drive = any(len(part) == 2 and part[1] == ":" for part in pure.parts)
    if pure.is_absolute() or ".." in pure.parts or "\\" in member or drive:
        raise FetchError(f"refusing archive member with an unsafe path: {member!r}")
    destination = (root / Path(*pure.parts)).resolve()
    if not destination.is_relative_to(root.resolve()):
        raise FetchError(f"refusing archive member outside the target: {member!r}")
    return destination


def extract(archive: Path, root: Path) -> list[Path]:
    """Extract only the wanted members, refusing any unsafe path or link."""
    written: list[Path] = []
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            # Every member is checked, wanted or not: one unsafe path means the
            # archive is not the published one, so nothing of it is trusted.
            destination = safe_destination(root, info.filename)
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise FetchError(f"refusing symbolic link in archive: {info.filename!r}")
            if info.is_dir() or not wanted(info.filename):
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as source, destination.open("wb") as out:
                shutil.copyfileobj(source, out, CHUNK)
            written.append(destination)
    if not written:
        raise FetchError(f"{archive.name} holds no auth.log files under data/ or labels/")
    return sorted(written)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=Path("data/external/ait"))
    parser.add_argument("--zip", type=Path, default=None, help="use an archive already on disk")
    parser.add_argument("--keep-zip", action="store_true", help="keep the archive afterwards")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        archive = args.zip
        if archive is None:
            archive = args.out / ARCHIVE
            if not archive.exists():
                print(f"downloading {ARCHIVE} (3.4 GB) from {RECORD_URL}", file=sys.stderr)
                download(archive)
        print(f"verifying {archive.name} against the published MD5", file=sys.stderr)
        verify(archive)
        files = extract(archive, args.out)
    except (FetchError, OSError, zipfile.BadZipFile) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.zip is None and not args.keep_zip:
        archive.unlink()
    for path in files:
        print(path)
    print(
        f"{len(files)} files under {args.out}. Licence CC BY-NC-SA 4.0; "
        "do not commit or redistribute them.",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
