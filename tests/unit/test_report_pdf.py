"""PDF report (EK-15): content, determinism, and markup from the input staying inert."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("reportlab")
pypdf = pytest.importorskip("pypdf")

from phantom_core.cli import main  # noqa: E402
from phantom_core.core.engine import AnalysisEngine  # noqa: E402
from phantom_core.ingest.readers import source_for  # noqa: E402
from phantom_core.persist.sqlite import SqliteAnalysisRepository  # noqa: E402
from phantom_core.report import pdf as pdf_module  # noqa: E402
from phantom_core.report.pdf import render_pdf, safe  # noqa: E402

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "data" / "samples"


def _run(tmp_path: Path, settings: dict[str, Any], path: Path, fmt: str = "csv") -> Any:
    repository = SqliteAnalysisRepository(tmp_path / "r.db")
    repository.initialise()
    return AnalysisEngine(repository).run(source_for(fmt, path), settings)


def _text(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(data)).pages)


def test_acceptance_report_carries_the_worked_example(
    tmp_path: Path, settings: dict[str, Any]
) -> None:
    data = render_pdf(_run(tmp_path, settings, SAMPLES / "acceptance.csv"))
    assert data.startswith(b"%PDF")
    text = _text(data)
    assert "55.46" in text
    assert "medium" in text
    # Bundled fonts: the PDF base fonts cannot draw these.
    assert "Age of the evidence" in text and "Asset criticality" in text
    assert "T1110.001" in text


def test_same_run_gives_the_same_bytes(tmp_path: Path, settings: dict[str, Any]) -> None:
    result = _run(tmp_path, settings, SAMPLES / "demo.json", "json")
    assert render_pdf(result) == render_pdf(result)


def test_a_run_without_findings_still_renders(tmp_path: Path, settings: dict[str, Any]) -> None:
    quiet = tmp_path / "quiet.csv"
    quiet.write_text(
        "event_id,timestamp,source,asset_id,event_type,severity,actor\n"
        "E1,2026-01-01T10:00:00Z,auth,LAB-01,login_success,1,u1\n",
        encoding="utf-8",
    )
    assert "This run has no findings." in _text(render_pdf(_run(tmp_path, settings, quiet)))


HOSTILE_ACTOR = (
    '<img src="/etc/hostname" width="400" height="400"/>'
    '<a href="javascript:alert(1)">x</a>'
)


def test_markup_in_the_input_is_printed_not_executed(
    tmp_path: Path, settings: dict[str, Any]
) -> None:
    """reportlab's <img> would read a local file into the PDF; <a> would make a live link."""
    rows = ["event_id,timestamp,source,asset_id,event_type,severity,actor"]
    quoted = '"' + HOSTILE_ACTOR.replace('"', '""') + '"'
    for minute in range(4):
        rows.append(f"E{minute},2026-01-01T10:0{minute}:00Z,auth,LAB-01,login_failed,2,{quoted}")
    hostile = tmp_path / "hostile.csv"
    hostile.write_text("\n".join(rows) + "\n", encoding="utf-8")
    result = _run(tmp_path, settings, hostile)
    assert result.findings, "the burst should still be detected"

    data = render_pdf(result)
    assert b"/Subtype /Image" not in data
    assert b"javascript" not in data.lower() or b"/URI" not in data
    assert b"/Annots" not in data
    assert "<img" in _text(data)


@pytest.mark.parametrize(
    "value,expected",
    [("<b>x</b>", "&lt;b&gt;x&lt;/b&gt;"), ("a & b", "a &amp; b"), ('"q"', "&quot;q&quot;")],
)
def test_safe_escapes_markup(value: str, expected: str) -> None:
    assert safe(value) == expected


def test_detail_pages_are_capped_with_a_note(
    tmp_path: Path, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pdf_module, "MAX_DETAILED_FINDINGS", 2)
    result = _run(tmp_path, settings, SAMPLES / "demo.json", "json")
    assert len(result.findings) > 2
    assert "the 2 highest-scoring findings" in _text(render_pdf(result))


def test_cli_writes_a_pdf_and_refuses_stdout(tmp_path: Path) -> None:
    out = tmp_path / "r.pdf"
    db = str(tmp_path / "c.db")
    config = str(ROOT / "config" / "default.yaml")
    args = ["--config", config, "--db", db, "analyze", str(SAMPLES / "acceptance.csv")]
    assert main([*args, "--report", "pdf", "--out", str(out)]) == 0
    assert out.read_bytes().startswith(b"%PDF")
    assert main([*args, "--report", "pdf"]) != 0
