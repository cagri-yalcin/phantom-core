"""PDF report for one run (EK-15).

What an analyst hands to someone who will not open the panel: the summary, the
findings ranked by score, and for each finding the contributions that make up
its score, drawn as bars around zero. Same run, same bytes: the document is
built with reportlab's invariant mode, so no timestamp or random id is embedded
and the fingerprint of a run identifies its PDF too.

Every string that comes from the input file (titles carry actor and asset
names, evidence carries event ids) is escaped before it reaches reportlab.
reportlab's paragraph markup is not inert: ``<img src="...">`` reads a file
from disk into the document and ``<a href>`` writes a live link. Unescaped, an
event file could make the report embed a file from the analyst's machine.

reportlab is an optional dependency: ``pip install "phantom-core[pdf]"``. The
fonts are bundled (DejaVu, see ``fonts/LICENSE-DejaVu.txt``) because the PDF
base fonts cannot draw ğ, ş, ı or İ.
"""

from __future__ import annotations

import io
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from phantom_core import CODE_VERSION
from phantom_core.domain.errors import UnsupportedFormatError
from phantom_core.domain.models import AnalysisResult, Contribution, Finding, RiskLevel
from phantom_core.report.attack import techniques_for
from phantom_core.report.hints import hints_for

FONT_DIR = Path(__file__).resolve().parent / "fonts"

#: Detail pages are written for the highest-scoring findings only; the ranked
#: table still lists every finding. A 100k-event run can produce thousands of
#: findings and nobody reads a 2,000-page PDF.
MAX_DETAILED_FINDINGS = 25
MAX_TABLE_ROWS = 500
MAX_EVIDENCE_SHOWN = 12

CONTRIBUTION_LABELS = {
    "severity_base": "Temel şiddet",
    "rule_prior": "Örüntü önceliği",
    "volume": "Hacim",
    "velocity": "Hız",
    "asset_criticality": "Varlık kritikliği",
    "chain_depth": "Zincir derinliği",
    "baseline_deviation": "Taban çizgisinden sapma",
    "recency_decay": "Tazelik azalması",
}
LEVEL_LABELS = {
    RiskLevel.INFO: "bilgi",
    RiskLevel.LOW: "düşük",
    RiskLevel.MEDIUM: "orta",
    RiskLevel.HIGH: "yüksek",
    RiskLevel.CRITICAL: "kritik",
}
LEVEL_COLOURS = {
    RiskLevel.INFO: "#6b7785",
    RiskLevel.LOW: "#3b8b5a",
    RiskLevel.MEDIUM: "#b7811f",
    RiskLevel.HIGH: "#c4561f",
    RiskLevel.CRITICAL: "#b42318",
}


def safe(value: object) -> str:
    """Untrusted text -> inert reportlab paragraph text."""
    return escape(str(value), {'"': "&quot;"})


def _require_reportlab() -> None:
    try:
        import reportlab  # noqa: F401
    except ImportError:  # pragma: no cover - exercised only without the extra
        raise UnsupportedFormatError(
            "the pdf report needs reportlab: pip install \"phantom-core[pdf]\""
        ) from None


def render_pdf(result: AnalysisResult) -> bytes:
    _require_reportlab()
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        KeepTogether,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    for name, file in (
        ("PCSans", "DejaVuSans.ttf"),
        ("PCSans-Bold", "DejaVuSans-Bold.ttf"),
        ("PCMono", "DejaVuSansMono.ttf"),
    ):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file)))
    pdfmetrics.registerFontFamily(
        "PCSans", normal="PCSans", bold="PCSans-Bold", italic="PCSans", boldItalic="PCSans-Bold"
    )

    ink = colors.HexColor("#1f2933")
    muted = colors.HexColor("#5b6670")
    accent = colors.HexColor("#2f5d8a")
    rule = colors.HexColor("#d5dbe1")
    shade = colors.HexColor("#f2f5f8")
    positive = colors.HexColor("#d9643a")
    negative = colors.HexColor("#3b7ea1")

    body = ParagraphStyle("b", fontName="PCSans", fontSize=8.6, leading=11.4, textColor=ink)
    small = ParagraphStyle("s", parent=body, fontSize=7.4, leading=9.4, textColor=muted)
    cell = ParagraphStyle("c", parent=body, fontSize=7.6, leading=9.6)
    mono = ParagraphStyle("m", parent=cell, fontName="PCMono", fontSize=7.2)
    title = ParagraphStyle("t", parent=body, fontName="PCSans-Bold", fontSize=16, leading=20)
    h1 = ParagraphStyle(
        "h1", parent=body, fontName="PCSans-Bold", fontSize=10.6, leading=14,
        textColor=accent, spaceBefore=8, spaceAfter=4,
    )  # fmt: skip
    h2 = ParagraphStyle("h2", parent=body, fontName="PCSans-Bold", fontSize=9.4, leading=12)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=f"Phantom Core rapor {result.run.run_id}",
        author="Phantom Core",
        subject=f"fingerprint {result.run.fingerprint.value}",
        creator=f"Phantom Core {CODE_VERSION}",
        invariant=1,
    )
    width = doc.width
    p = Paragraph

    def table(
        rows: list[list[Any]], widths: Sequence[float], right: tuple[int, ...] = ()
    ) -> Table:
        wrapped = [
            [
                p(c, cell if r else ParagraphStyle("hd", parent=cell, fontName="PCSans-Bold"))
                if isinstance(c, str)
                else c
                for c in row
            ]
            for r, row in enumerate(rows)
        ]
        t = Table(wrapped, colWidths=list(widths), repeatRows=1, hAlign="LEFT")
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), shade),
            ("LINEBELOW", (0, 0), (-1, 0), 0.6, accent),
            ("LINEBELOW", (0, 1), (-1, -1), 0.3, rule),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]
        style += [("ALIGN", (c, 0), (c, -1), "RIGHT") for c in right]
        t.setStyle(TableStyle(style))
        return t

    def level_tag(finding: Finding) -> str:
        if finding.risk is None:
            return "-"
        lvl = finding.risk.level
        return f"<font color='{LEVEL_COLOURS[lvl]}'><b>{LEVEL_LABELS[lvl]}</b></font>"

    def bars(contributions: Sequence[Contribution]) -> Drawing:
        """One bar per contribution, left of zero when it lowers the score."""
        row_h = 13.0
        label_w = 118.0
        value_w = 40.0
        plot_w = width - label_w - value_w - 6
        span = max((abs(c.value) for c in contributions), default=1.0) or 1.0
        zero_x = label_w + plot_w * (0.25 if any(c.value < 0 for c in contributions) else 0.0)
        scale = (label_w + plot_w - zero_x) / span
        height = row_h * len(contributions) + 4
        d = Drawing(width, height)
        for i, c in enumerate(contributions):
            y = height - (i + 1) * row_h
            label = CONTRIBUTION_LABELS.get(c.name, c.name)
            d.add(String(0, y + 3, label, fontName="PCSans", fontSize=7.4, fillColor=ink))
            d.add(Rect(label_w, y + 2, plot_w, 7, fillColor=shade, strokeColor=None))
            length = abs(c.value) * scale
            x = zero_x if c.value >= 0 else zero_x - length
            colour = positive if c.value >= 0 else negative
            d.add(Rect(x, y + 2, length, 7, fillColor=colour, strokeColor=None))
            d.add(
                String(
                    width, y + 3, f"{c.value:+.2f}", fontName="PCMono", fontSize=7.4,
                    fillColor=ink, textAnchor="end",
                )
            )  # fmt: skip
        d.add(Line(zero_x, 0, zero_x, height, strokeColor=muted, strokeWidth=0.5))
        return d

    run = result.run
    fp = run.fingerprint
    findings = sorted(
        result.findings,
        key=lambda f: (-(f.risk.score if f.risk else 0.0), f.finding_id),
    )
    levels = Counter(f.risk.level for f in findings if f.risk)
    story: list[Any] = [
        p("Phantom Core — Analiz raporu", title),
        p(
            f"Çalıştırma <font name='PCMono'>{safe(run.run_id)}</font> · "
            f"{run.created_at.isoformat(timespec='seconds')} · referans zaman "
            f"{run.reference_time.isoformat(timespec='seconds') if run.reference_time else '-'}",
            small,
        ),
        Spacer(1, 6),
    ]

    ingest = result.ingest
    tiles = [
        ("Toplam kayıt", ingest.total_records),
        ("Geçerli", ingest.valid_count),
        ("Tekrar", ingest.duplicate_count),
        ("Hatalı", ingest.invalid_count),
        ("Olay zinciri", len(result.incidents)),
        ("Bulgu", len(findings)),
    ]
    tile_style = ParagraphStyle(
        "tile", parent=body, fontName="PCSans-Bold", fontSize=14, leading=17
    )
    tile_table = Table(
        [[p(str(v), tile_style) for _, v in tiles], [p(k, small) for k, _ in tiles]],
        colWidths=[width / len(tiles)] * len(tiles),
    )
    tile_table.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.4, rule),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, rule),
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story += [tile_table, Spacer(1, 4)]
    level_text = " · ".join(
        f"<font color='{LEVEL_COLOURS[lvl]}'>{LEVEL_LABELS[lvl]} {levels[lvl]}</font>"
        for lvl in reversed(RiskLevel)
        if levels[lvl]
    )
    story.append(p(f"Seviye dağılımı: {level_text or 'bulgu yok'}", body))

    story += [
        p("Tekrar üretilebilirlik", h1),
        p(
            "Aynı veri, aynı konfigürasyon ve aynı kod sürümü aynı bulguları ve aynı puanları "
            "verir. Bu rapor, aşağıdaki parmak izine sahip çalıştırmanın çıktısıdır.",
            body,
        ),
        Spacer(1, 3),
        table(
            [
                ["Parça", "Değer"],
                ["Parmak izi", p(safe(fp.value), mono)],
                ["Veri özeti", p(safe(fp.data_hash), mono)],
                ["Konfigürasyon özeti", p(safe(fp.config_hash), mono)],
                ["Kural seti", p(safe(fp.ruleset_version), mono)],
                ["Kod sürümü", p(safe(fp.code_version), mono)],
                ["Taban çizgisi", p(safe(fp.baseline_state), mono)],
            ],
            [width * 0.22, width * 0.78],
        ),
    ]

    story.append(p("Bulgular (puana göre)", h1))
    if not findings:
        story.append(p("Bu çalıştırmada bulgu yok.", body))
    else:
        rows: list[list[Any]] = [["#", "Puan", "Seviye", "Kural", "Başlık", "ATT&amp;CK"]]
        for i, f in enumerate(findings[:MAX_TABLE_ROWS], start=1):
            rows.append(
                [
                    str(i),
                    f"{f.risk.score:.2f}" if f.risk else "-",
                    level_tag(f),
                    safe(f.rule_id),
                    safe(f.title),
                    safe(", ".join(t.technique_id for t in techniques_for(f.rule_id)) or "-"),
                ]
            )
        story.append(
            table(
                rows,
                [width * w for w in (0.05, 0.08, 0.09, 0.07, 0.56, 0.15)],
                right=(0, 1),
            )
        )
        if len(findings) > MAX_TABLE_ROWS:
            story.append(
                p(
                    f"İlk {MAX_TABLE_ROWS} bulgu gösterildi; tamamı ({len(findings)}) JSON ve "
                    "CSV raporlarında.",
                    small,
                )
            )

    detailed = findings[:MAX_DETAILED_FINDINGS]
    if detailed:
        story += [PageBreak(), p("Puanın gerekçesi", h1)]
        story.append(
            p(
                "Her puan isimli katkıların toplamı S'nin doygunluk fonksiyonudur: "
                "<font name='PCMono'>puan = 100 · (1 − e<super>−S/τ</super>)</font>. "
                "Sıfırın sağındaki çubuklar puanı artırır, solundakiler düşürür.",
                body,
            )
        )
        incidents = {i.incident_id: i for i in result.incidents}
        hints = hints_for(findings)
        for rank, f in enumerate(detailed, start=1):
            block: list[Any] = [Spacer(1, 6)]
            score = f"{f.risk.score:.2f}" if f.risk else "-"
            block.append(
                p(f"{rank}. {safe(f.title)} — <b>{score}</b> {level_tag(f)}", h2)
            )
            meta = [f"kural {safe(f.rule_id)}", f"eklenti {safe(f.plugin)}"]
            tech = techniques_for(f.rule_id)
            if tech:
                meta.append(
                    "ATT&amp;CK "
                    + ", ".join(f"{safe(t.technique_id)} {safe(t.name)}" for t in tech)
                )
            block.append(p(" · ".join(meta), small))
            if f.finding_id in hints:
                block.append(p(f"Ön değerlendirme: {safe(hints[f.finding_id].text)}", small))
            if f.risk:
                block.append(Spacer(1, 3))
                block.append(bars(f.risk.contributions))
                block.append(
                    p(
                        f"S = {f.risk.raw:.2f}",
                        ParagraphStyle("sv", parent=small, fontName="PCMono"),
                    )
                )
                reasons = [
                    [CONTRIBUTION_LABELS.get(c.name, c.name), safe(c.reason)]
                    for c in f.risk.contributions
                ]
                block.append(table([["Katkı", "Gerekçe"], *reasons], [width * 0.22, width * 0.78]))
            evidence = list(f.evidence)
            shown = ", ".join(safe(e) for e in evidence[:MAX_EVIDENCE_SHOWN])
            more = (
                f" ve {len(evidence) - MAX_EVIDENCE_SHOWN} tane daha"
                if len(evidence) > MAX_EVIDENCE_SHOWN
                else ""
            )
            block.append(p(f"Kanıt olayları ({len(evidence)}): {shown}{more}", small))
            incident = incidents.get(f.incident_id or "")
            if incident:
                block.append(
                    p(
                        f"Olay zinciri {safe(incident.incident_id)}: "
                        f"{incident.started_at.isoformat(timespec='seconds')} → "
                        f"{incident.ended_at.isoformat(timespec='seconds')}, "
                        f"aktörler {safe(', '.join(sorted(incident.actors))[:200])}, "
                        f"varlıklar {safe(', '.join(sorted(incident.assets))[:200])}",
                        small,
                    )
                )
            story.append(KeepTogether(block))
        if len(findings) > MAX_DETAILED_FINDINGS:
            story.append(
                p(
                    f"Gerekçesi yazılan: en yüksek puanlı {MAX_DETAILED_FINDINGS} bulgu. "
                    "Diğerlerinin gerekçesi JSON raporunda ve panelde.",
                    small,
                )
            )

    if result.plugin_runs:
        story.append(p("Eklentiler", h1))
        story.append(
            table(
                [["Eklenti", "Durum", "Süre (ms)", "Bulgu", "Hata"]]
                + [
                    [
                        safe(r.plugin),
                        safe(r.status.value),
                        str(r.duration_ms),
                        str(r.finding_count),
                        safe(r.error or "-"),
                    ]
                    for r in result.plugin_runs
                ],
                [width * w for w in (0.3, 0.12, 0.12, 0.1, 0.36)],
                right=(2, 3),
            )
        )

    def footer(canvas: Any, _doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("PCSans", 6.8)
        canvas.setFillColor(muted)
        canvas.drawString(
            16 * mm, 9 * mm, f"Phantom Core {CODE_VERSION} · parmak izi {fp.value[:16]}"
        )
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, str(canvas.getPageNumber()))
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
