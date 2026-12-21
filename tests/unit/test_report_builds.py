"""The technical report is generated from the code, so it must keep building."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")

pytestmark = pytest.mark.unit


@pytest.mark.skipif(not FONT.exists(), reason="DejaVu fonts are only on Linux runners")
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
