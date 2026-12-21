"""The technical report is generated from the code, so it must keep building."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
# Every face scripts/build_report.py registers. Checking one file is not enough:
# on Ubuntu 24.04 fonts-dejavu-core has no DejaVuSans-Oblique.ttf (it ships in
# fonts-dejavu-extra), and the build stops at the first face it cannot open.
FONTS = ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSansMono.ttf")
MISSING = [name for name in FONTS if not (FONT_DIR / name).exists()]

pytestmark = pytest.mark.unit


@pytest.mark.skipif(bool(MISSING), reason=f"DejaVu fonts missing: {', '.join(MISSING)}")
def test_report_builds_and_stays_within_three_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_report

    monkeypatch.setattr(build_report, "OUT", tmp_path / "rapor.pdf")
    path = build_report.build()
    pages = pypdf.PdfReader(str(path)).pages
    assert 2 <= len(pages) <= 3, "the guide asks for a 2-3 page report"
    text = "".join(page.extract_text() for page in pages)
    assert "55.46" in text and "medium" in text
