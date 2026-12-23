"""Build the 2-3 page technical report (docs/TECHNICAL_REPORT.pdf).

The figures that can be recomputed are recomputed here, not typed in: the worked
example's contributions and score come from running the engine on the
acceptance sample, the version from the package, the commit from git. Regenerate
before each release so the PDF never disagrees with the code it describes.

    python scripts/build_report.py
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

import yaml
from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from phantom_core import __version__
from phantom_core.core.engine import AnalysisEngine
from phantom_core.ingest.readers import source_for
from phantom_core.persist.sqlite import SqliteAnalysisRepository

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "TECHNICAL_REPORT.pdf"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")

INK = colors.HexColor("#1f2933")
MUTED = colors.HexColor("#5b6670")
ACCENT = colors.HexColor("#2f5d8a")
RULE = colors.HexColor("#d5dbe1")
SHADE = colors.HexColor("#f2f5f8")


def _fonts() -> None:
    pdfmetrics.registerFont(TTFont("Sans", str(FONT_DIR / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("Sans-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("Sans-Oblique", str(FONT_DIR / "DejaVuSans-Oblique.ttf")))
    pdfmetrics.registerFont(TTFont("Mono", str(FONT_DIR / "DejaVuSansMono.ttf")))
    pdfmetrics.registerFontFamily(
        "Sans", normal="Sans", bold="Sans-Bold", italic="Sans-Oblique", boldItalic="Sans-Bold"
    )


def _commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _counts() -> dict[str, int]:
    """Test numbers from TEST_REPORT, so that the PDF cannot disagree with it."""
    report = (ROOT / "TEST_REPORT.md").read_text(encoding="utf-8")
    counts = {
        kind: int(re.search(rf"^\| `{kind}` \| (\d+) \|", report, re.MULTILINE)[1])  # type: ignore[index]
        for kind in ("unit", "integration", "e2e", "quality")
    }
    counts["total"] = sum(counts.values())
    counts["coverage"] = int(re.search(r"Line coverage is \*\*(\d+)%", report)[1])  # type: ignore[index]
    log = (ROOT / "AI_USAGE_LOG.md").read_text(encoding="utf-8")
    counts["ai"] = len(re.findall(r"^## AIL-\d+", log, re.MULTILINE))
    return counts


def _worked_example() -> tuple[list[tuple[str, float, str]], float, str, float]:
    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        repository = SqliteAnalysisRepository(Path(tmp) / "r.db")
        repository.initialise()
        result = AnalysisEngine(repository).run(
            source_for("csv", ROOT / "data" / "samples" / "acceptance.csv"), settings
        )
    (finding,) = [f for f in result.findings if f.rule_id == "P-1"]
    rows = [(c.name, c.value, c.reason) for c in finding.risk.contributions]
    total = sum(c.value for c in finding.risk.contributions)
    return rows, finding.risk.score, finding.risk.level.value, total


def _styles() -> dict[str, ParagraphStyle]:
    base = ParagraphStyle(
        "body", fontName="Sans", fontSize=8.6, leading=11.6, textColor=INK, alignment=TA_LEFT
    )
    return {
        "body": base,
        "small": ParagraphStyle("small", parent=base, fontSize=7.6, leading=9.8, textColor=MUTED),
        "cell": ParagraphStyle("cell", parent=base, fontSize=7.6, leading=9.6),
        "title": ParagraphStyle(
            "title", parent=base, fontName="Sans-Bold", fontSize=17, leading=21, textColor=INK
        ),
        "sub": ParagraphStyle("sub", parent=base, fontSize=9, leading=12, textColor=MUTED),
        "h1": ParagraphStyle(
            "h1",
            parent=base,
            fontName="Sans-Bold",
            fontSize=10.6,
            leading=14,
            textColor=ACCENT,
            spaceBefore=7,
            spaceAfter=3,
        ),
        "quote": ParagraphStyle(
            "quote",
            parent=base,
            fontName="Sans-Oblique",
            fontSize=9,
            leading=12,
            leftIndent=8,
            textColor=INK,
        ),
    }


def _table(
    rows: list[list[object]], widths: list[float], *, numeric_cols: tuple[int, ...] = ()
) -> Table:
    head = ParagraphStyle("head", fontName="Sans-Bold", fontSize=7.6, leading=9.6, textColor=INK)
    cell = ParagraphStyle("cellw", fontName="Sans", fontSize=7.6, leading=9.6, textColor=INK)
    wrapped: list[list[object]] = []
    for r, row in enumerate(rows):
        out: list[object] = []
        for c, value in enumerate(row):
            if isinstance(value, str) and c not in numeric_cols:
                out.append(Paragraph(value, head if r == 0 else cell))
            else:
                out.append(value)
        wrapped.append(out)
    table = Table(wrapped, colWidths=widths, repeatRows=1, hAlign="LEFT")
    style = [
        ("FONT", (0, 0), (-1, 0), "Sans-Bold", 7.6),
        ("FONT", (0, 1), (-1, -1), "Sans", 7.6),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("BACKGROUND", (0, 0), (-1, 0), SHADE),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, ACCENT),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
    for col in numeric_cols:
        style.append(("ALIGN", (col, 0), (col, -1), "RIGHT"))
    table.setStyle(TableStyle(style))
    return table


def _box(d: Drawing, x: float, y: float, w: float, h: float, label: str, sub: str, fill: object) -> None:
    d.add(Rect(x, y, w, h, rx=3, ry=3, fillColor=fill, strokeColor=ACCENT, strokeWidth=0.7))
    d.add(String(x + w / 2, y + h - 11, label, fontName="Sans-Bold", fontSize=7.4, textAnchor="middle", fillColor=INK))
    d.add(String(x + w / 2, y + 5, sub, fontName="Sans", fontSize=6.2, textAnchor="middle", fillColor=MUTED))


def _arrow(d: Drawing, x1: float, y: float, x2: float) -> None:
    d.add(Line(x1, y, x2 - 3, y, strokeColor=MUTED, strokeWidth=0.8))
    d.add(Polygon([x2, y, x2 - 4, y + 2.2, x2 - 4, y - 2.2], fillColor=MUTED, strokeColor=MUTED))


def _diagram(width: float) -> Drawing:
    """Hexagonal view: adapters left and right, the core in the middle."""
    d = Drawing(width, 92)
    white = colors.white
    core_fill = colors.HexColor("#e8eff6")
    d.add(Rect(92, 4, width - 184, 84, rx=5, ry=5, fillColor=colors.HexColor("#f7f9fb"), strokeColor=RULE))
    d.add(String(width / 2, 78, "core: depends only on domain and ports", fontName="Sans-Oblique", fontSize=6.4, textAnchor="middle", fillColor=MUTED))

    side = 80
    _box(d, 0, 52, side, 26, "CSV / JSON", "readers", white)
    _box(d, 0, 18, side, 26, "auth.log", "sshd adapter", white)
    inner_w = (width - 184 - 8 - 3 * 7) / 4
    xs = [96 + i * (inner_w + 7) for i in range(4)]
    _box(d, xs[0], 30, inner_w, 34, "Collector", "validate · UTC", core_fill)
    _box(d, xs[1], 30, inner_w, 34, "Plugins", "P-1/5/6/8/9", core_fill)
    _box(d, xs[2], 30, inner_w, 34, "Correlator", "graph · P-2/3/4/7", core_fill)
    _box(d, xs[3], 30, inner_w, 34, "Risk model", "8 contributions", core_fill)
    _box(d, width - side, 52, side, 26, "SQLite / PG", "repository port", white)
    _box(d, width - side, 18, side, 26, "API · panel · CLI", "FastAPI", white)

    _arrow(d, side, 65, xs[0])
    _arrow(d, side, 31, xs[0])
    for a, b in zip(xs, xs[1:], strict=False):
        _arrow(d, a + inner_w, 47, b)
    _arrow(d, xs[3] + inner_w, 47, width - side)
    return d


def _panel_image(width: float) -> Image:
    path = ROOT / "docs" / "assets" / "panel.png"
    from reportlab.lib.utils import ImageReader

    w, h = ImageReader(str(path)).getSize()
    shown = width * 0.92
    return Image(str(path), width=shown, height=shown * h / w)


def build() -> Path:
    _fonts()
    s = _styles()
    rows, score, level, total = _worked_example()
    commit = _commit()
    counts = _counts()

    doc = SimpleDocTemplate(
        str(OUT),
        pagesize=A4,
        leftMargin=17 * mm,
        rightMargin=17 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="Phantom Core — Technical Report",
        author="İbrahim Çağrı Yalçın",
        subject="Operation Phantom / Challenge 002",
    )
    width = doc.width
    story: list[object] = []
    para = Paragraph

    story += [
        para("Phantom Core — Technical Report", s["title"]),
        para(
            f"Operation Phantom / Challenge 002 · İbrahim Çağrı Yalçın · version {__version__} · "
            f"commit <font name='Mono'>{commit}</font> · "
            "<font name='Mono'>github.com/cagri-yalcin/phantom-core</font>",
            s["sub"],
        ),
        Spacer(1, 5),
        para(
            "<b>The idea.</b> A risk score whose reason cannot be read, or that cannot be produced "
            "again, is not decision support but noise. Phantom Core imports synthetic security "
            "events, analyses them with plugins and an event graph, gives every finding a score that "
            "can be taken apart into its contributions, and gives the same result for the same input "
            "every time, with a fingerprint as evidence.",
            s["body"],
        ),
        Spacer(1, 4),
        _table(
            [
                ["Measure", "Result", "Evidence"],
                ["Acceptance scenarios AC-1 … AC-6", "6 of 6 pass", "tests/e2e, and through the CLI in CI"],
                ["Tests", f"{counts['total']} pass, {counts['coverage']}% line coverage", "CI: Ubuntu + Windows × Python 3.10 / 3.13"],
                ["100,000 events (NFR-3, limit 60 s)", "mean 6.6 s, worst 7.3 s", "scripts/benchmark.py, 5 seeds"],
                ["Detection at scale", "4 of 4 attacks with all 20 seeds; mean 3.2 false alarms (0-9)", "TEST_REPORT §9"],
                ["Static checks", "mypy --strict and ruff clean", "CI job 'types and lint'"],
            ],
            [width * 0.32, width * 0.32, width * 0.36],
        ),
    ]

    # 1. Architecture
    story += [
        para("1. Architecture", s["h1"]),
        para(
            "Three alternatives were compared in writing: layered, event-driven (message queue) and "
            "hexagonal. <b>Hexagonal was chosen (ADR-1)</b>, because the guide asks that a plugin is "
            "added without changing the core; that has to be a guarantee of the structure, not good "
            "will. The core depends only on the packages <font name='Mono'>domain</font> and "
            "<font name='Mono'>ports</font>; FastAPI, the databases and the file formats are adapters "
            "at the edge. A test that scans the imports enforces it: an import of FastAPI in the core "
            "breaks CI.",
            s["body"],
        ),
        Spacer(1, 3),
        _diagram(width),
        Spacer(1, 3),
        para(
            "Data: an <font name='Mono'>Event</font> is an immutable value; if its time stamp has no "
            "zone, <b>UTC is not assumed, the record is rejected</b>. Rejected and duplicate records "
            "are stored with their reason, and evidence and contributions of a finding have their own "
            "tables. A second run with the same fingerprint adds no rows. The job queue is asyncio "
            "inside the process (ADR-3: Redis/Celery would break the installation requirement). "
            "<font name='Mono'>/metrics</font>, six tested alerts and a Grafana dashboard tell the "
            "operator how the service is doing; no value from an event file becomes a label (ADR-19). "
            "An audit log records who did what as a chain of digests (ADR-20), and simple rules are written in the configuration without Python (ADR-21). A finished result survives a program that is killed at any SQL statement, and databases of all earlier versions open (ADR-22). All decisions are in ARCHITECTURE.md with the option that was rejected.",
            s["body"],
        ),
    ]

    # 2. Algorithms
    story += [
        para("2. Algorithms", s["h1"]),
        para(
            "<b>Correlation (ADR-5).</b> Events are the nodes of a graph. Events of the same actor are "
            "linked; events that share an asset are linked only if both are failed logins (ADR-9). "
            "Union-find gives the components, and each component is an incident. Grouping by one field "
            "cannot see lateral movement and password spraying, because both extend over several assets "
            "or actors.",
            s["body"],
        ),
        Spacer(1, 3),
        _table(
            [
                ["Rule", "Where", "Definition (all thresholds are in config/default.yaml)"],
                ["P-1", "plugin", "Same actor + asset, ≥3 failed logins in 5 min: the minimum rule of the contract"],
                ["P-2", "correlator", "Lateral movement: ≥3 assets that are rare for the actor in 10 min (ADR-10)"],
                ["P-3", "correlator", "Spraying: ≥5 actors fail on one asset; shared terminals are suppressed"],
                ["P-4", "correlator", "Compromise chain: failed → successful → activity after access"],
                ["P-5 / P-6", "plugin", "Cluster of activity after access / ≥15 failed logins in 2 hours"],
                ["P-7", "correlator", "Spray across the fleet: ≥8 actors, ≥2 assets"],
                ["P-8 / P-9", "plugin", "Total of one account over all assets / a spray spread over hours"],
            ],
            [width * 0.1, width * 0.13, width * 0.77],
        ),
        Spacer(1, 4),
        para(
            "<b>Risk (EK-2).</b> The score is a saturating function of S, the sum of named contributions: "
            "<font name='Mono'>score = 100 · (1 − e<super>−S/45</super>)</font>. Clipping "
            "(<font name='Mono'>min(S, 100)</font>) was rejected (ADR-2): two findings that hit the "
            "ceiling look equal and the order of priority is lost. Negative contributions (age of the "
            "evidence, low criticality) visibly lower the score. Scoring never looks at the wall clock; "
            "the reference time comes from the data (ADR-6). The table below was computed for the 7-row "
            "example of the guide <b>by running the engine while this report was written</b>:",
            s["body"],
        ),
        Spacer(1, 3),
    ]
    contrib_rows: list[list[object]] = [["Contribution", "Value", "Reason (output of the engine, as it is)"]]
    for name, value, explanation in rows:
        contrib_rows.append(
            [
                para(f"<font name='Mono'>{name}</font>", s["cell"]),
                f"{value:+.2f}".replace("-", "−"),
                para(explanation, s["cell"]),
            ]
        )
    contrib_rows.append(
        [para("<b>Score</b>", s["cell"]), f"{score:.2f}", para(f"S = {total:.2f} → level <b>{level}</b>", s["cell"])]
    )
    story.append(_table(contrib_rows, [width * 0.22, width * 0.1, width * 0.68], numeric_cols=(1,)))
    story += [
        Spacer(1, 4),
        para(
            "<b>Repeatability (EK-3).</b> Every run carries a fingerprint of five parts: digest of the "
            "data (independent of file name and row order), digest of the configuration, version of the "
            "rule set, version of the code, state of the baseline. <font name='Mono'>runs diff</font> "
            "answers why two runs differ by naming the part that changed. Learning a baseline is off by "
            "default (ADR-7): the first design changed scores silently, and the AC-6 test caught it.",
            s["body"],
        ),
    ]

    # 3. Tests
    story += [
        para("3. Tests", s["h1"]),
        _table(
            [
                ["Kind", "Count", "What it shows"],
                ["unit", str(counts["unit"]), "Window semantics, risk, correlation, adapter, dependency boundaries, Hypothesis properties, documents = behaviour"],
                ["integration", str(counts["integration"]), "SQLite and PostgreSQL, REST API, CLI, panel, allow-lists for hosts and sources, API keys and roles, metrics"],
                ["e2e", str(counts["e2e"]), "The acceptance criteria AC-1 … AC-6 of the guide"],
                ["quality", str(counts["quality"]), "F1 = 1.000 on 18 labelled scenarios; 4 attacks and a limit on false alarms in 30 thousand events; the measured place of 12 thresholds (docs/THRESHOLDS.md)"],
            ],
            [width * 0.13, width * 0.07, width * 0.8],
            numeric_cols=(1,),
        ),
        Spacer(1, 4),
        para(
            "<b>The most valuable finding came from scale, not from small tests.</b> A realistic day of "
            "100 thousand events (800 users, 60 servers, users who correct a mistyped password within "
            "seconds) showed three mistakes in the first design that no other test had shown: one "
            "incident of 91,415 events (→ ADR-9), 598 false alarms of the rule for lateral movement (→ "
            "ADR-10, now 0), and the real attacker at the very end of the list (→ ADR-11, a prior per "
            "rule). Precision was 0.01 at the start and is 0.68 on average over 20 seeds now. That "
            "assumes that 90% of those who mistype get in afterwards; with half of them it is 0.12.",
            s["body"],
        ),
        Spacer(1, 3),
        para(
            "<b>Testing the tests.</b> A test that passes proves little until it is shown to catch the "
            "mistake it is there for. An old bug in merging windows was put back on purpose, and the "
            "first property test <i>passed</i>: the test was weak. It was rewritten from the definition, "
            "and Hypothesis shrank the counterexample to two events. The tests for the documents were "
            "tried the same way (a number, a path and a prior were broken; all three were caught).",
            s["body"],
        ),
    ]

    # 4. AI
    story += [
        para("4. Use of AI", s["h1"]),
        para(
            "The AI worked as an <b>agent</b>, not as an assistant: it wrote the requirements, the "
            "alternatives for the architecture, the code, the tests, the CI and the documents, and made "
            "the decisions. The owner set the goal and the limits, brought in feedback from outside and "
            "approved the steps that cannot be undone. So control did not rest on a person reading every "
            "line but on <b>no claim being accepted without being run</b>, and the gates that enforce it "
            "are in the repository.",
            s["body"],
        ),
        Spacer(1, 3),
        _table(
            [
                ["Entry", "Suggestion of the AI", "What caught it", "Result"],
                ["AIL-003", "Clip the score at 100", "Analysis of the order", "Saturation (ADR-2)"],
                ["AIL-007", "Update the baseline in every run", "AC-6: same data, different score", "Off by default (ADR-7)"],
                ["AIL-016", "Link every event that shares an asset; then \"add a window\"", "Benchmark: 598, then 1,461 false alarms", "ADR-9, ADR-10"],
                ["AIL-018", "A guessed e-mail address as commit author", "The owner; no gate did", "History corrected"],
                ["AIL-041", "A scripted model is enough to test explanations", "Three real models", "Check, limit and timeout fixed"],
            ],
            [width * 0.1, width * 0.35, width * 0.32, width * 0.23],
        ),
        Spacer(1, 3),
        para(
            f"The log has {counts['ai']} entries: 5 accepted, {counts['ai'] - 5} rejected or corrected. Most of the "
            "corrections were found only by running something, and one (AIL-018) only by a human eye. That "
            "one shows the limit of the method: automatic gates catch only the questions they are asked. No "
            "real record, personal information or secret was given to an AI service; all sample data is "
            "synthetic.",
            s["body"],
        ),
    ]

    # 5. Limits
    story += [
        para("5. Limits, and what was not done", s["h1"]),
        _table(
            [
                ["Item", "State and reason"],
                ["Authentication", "API key + three roles (ADR-13), off by default; without keys, opening to a network is refused. No user accounts and no TLS: put a reverse proxy with TLS in front."],
                ["AI explanation", "Off by default (ADR-14): local model only, numbers and ids in the output are compared with the finding, the score never changes. Tried with three real models; the check sees numbers, not whether a sentence is true."],
                ["F1 = 1.000", "The ceiling of our own library of 18 scenarios, not of reality; the same side wrote scenarios and rules."],
                ["False alarms at scale", "Most come from P-1, the rule of the contract, which was not changed. With 4 of 20 seeds a false alarm is above an attack; we did not tune to our own generator (AIL-017). An analyst can mark a finding as a false alarm; that does not change the score (ADR-15)."],
                ["auth.log adapter", "sshd and sudo only. The source IP is read, but the contract has no field for it. Tested with synthetic lines in the format of the AIT files, not with the real ones."],
                ["Scaling", "SQLite by default, PostgreSQL as an option (ADR-18); the job queue lives in one process (ADR-3)."],
            ],
            [width * 0.24, width * 0.76],
        ),
        para("6. What the user sees: the panel", s["h1"]),
        para(
            "The panel shows a score as the eight contributions it is made of; negative ones stand left of "
            "zero. Content is written only with <font name='Mono'>textContent</font>, the CSP allows no "
            "inline script, and the files that can be analysed are limited by resolved path and allow-list "
            "(ADR-8).",
            s["body"],
        ),
        Spacer(1, 3),
        _panel_image(width),
        Spacer(1, 5),
        para("<b>From nothing</b>", s["body"]),
        para(
            "<font name='Mono'>git clone https://github.com/cagri-yalcin/phantom-core &amp;&amp; cd phantom-core<br/>"
            "python -m pip install -e \".[dev]\" &amp;&amp; pytest<br/>"
            "phantom-core --db p.db analyze data/samples/acceptance.csv<br/>"
            "python scripts/benchmark.py --events 100000 --seed 7<br/>"
            "docker compose up --build   # panel: http://127.0.0.1:8000/dashboard</font>",
            s["small"],
        ),
    ]

    def footer(canvas: object, _doc: object) -> None:
        canvas.saveState()  # type: ignore[attr-defined]
        canvas.setFont("Sans", 6.8)  # type: ignore[attr-defined]
        canvas.setFillColor(MUTED)  # type: ignore[attr-defined]
        canvas.drawString(17 * mm, 8 * mm, f"Phantom Core {__version__} · technical report")  # type: ignore[attr-defined]
        canvas.drawRightString(A4[0] - 17 * mm, 8 * mm, f"{canvas.getPageNumber()}")  # type: ignore[attr-defined]
        canvas.restoreState()  # type: ignore[attr-defined]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return OUT


if __name__ == "__main__":
    path = build()
    print(path)
