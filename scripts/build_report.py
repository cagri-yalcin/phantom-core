"""Build the 2-3 page technical report (docs/TEKNIK_RAPOR.pdf).

The figures that can be recomputed are recomputed here, not typed in: the worked
example's contributions and score come from running the engine on the
acceptance sample, the version from the package, the commit from git. Regenerate
before each release so the PDF never disagrees with the code it describes.

    python scripts/build_report.py
"""

from __future__ import annotations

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
OUT = ROOT / "docs" / "TEKNIK_RAPOR.pdf"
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
        return "bilinmiyor"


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
    d.add(String(width / 2, 78, "çekirdek — yalnızca domain ve ports'a bağımlı", fontName="Sans-Oblique", fontSize=6.4, textAnchor="middle", fillColor=MUTED))

    side = 80
    _box(d, 0, 52, side, 26, "CSV / JSON", "readers", white)
    _box(d, 0, 18, side, 26, "auth.log", "sshd adaptörü", white)
    inner_w = (width - 184 - 8 - 3 * 7) / 4
    xs = [96 + i * (inner_w + 7) for i in range(4)]
    _box(d, xs[0], 30, inner_w, 34, "Toplayıcı", "doğrula · UTC", core_fill)
    _box(d, xs[1], 30, inner_w, 34, "Eklentiler", "P-1/5/6/8/9", core_fill)
    _box(d, xs[2], 30, inner_w, 34, "Korelatör", "graf · P-2/3/4/7", core_fill)
    _box(d, xs[3], 30, inner_w, 34, "Risk modeli", "8 katkı", core_fill)
    _box(d, width - side, 52, side, 26, "SQLite / PG", "repository portu", white)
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

    doc = SimpleDocTemplate(
        str(OUT),
        pagesize=A4,
        leftMargin=17 * mm,
        rightMargin=17 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="Phantom Core — Teknik Rapor",
        author="İbrahim Çağrı Yalçın",
        subject="Operation Phantom / Challenge 002",
    )
    width = doc.width
    story: list[object] = []
    para = Paragraph

    story += [
        para("Phantom Core — Teknik Rapor", s["title"]),
        para(
            f"Operation Phantom / Challenge 002 · İbrahim Çağrı Yalçın · sürüm {__version__} · "
            f"commit <font name='Mono'>{commit}</font> · "
            "<font name='Mono'>github.com/cagri-yalcin/phantom-core</font>",
            s["sub"],
        ),
        Spacer(1, 5),
        para(
            "<b>Tez.</b> Bir risk puanı, gerekçesi okunamıyorsa ve tekrar üretilemiyorsa karar "
            "desteği değil gürültüdür. Phantom Core sentetik güvenlik olaylarını içe aktarır, "
            "eklentilerle ve bir olay grafiğiyle analiz eder, her bulgu için katkılarına "
            "ayrılabilen bir puan üretir ve aynı girdiye her seferinde aynı sonucu verir; "
            "verdiğini de bir parmak iziyle kanıtlar.",
            s["body"],
        ),
        Spacer(1, 4),
        _table(
            [
                ["Ölçüt", "Sonuç", "Kanıt"],
                ["Kabul senaryoları AC-1 … AC-6", "6/6 geçiyor", "tests/e2e, CI'da CLI üzerinden ayrıca"],
                ["Testler", "590 geçiyor, satır kapsamı %93", "CI: Ubuntu + Windows × Python 3.10 / 3.13"],
                ["100.000 olay (NFR-3, sınır 60 sn)", "ort. 6,6 sn, en kötü 7,3 sn", "scripts/benchmark.py, 5 tohum"],
                ["Ölçekte tespit", "4/4 saldırı, 20 tohumun 20'sinde; ort. 3,2 yanlış alarm (0-9)", "TEST_REPORT §9"],
                ["Statik denetim", "mypy --strict ve ruff temiz", "CI 'types and lint' işi"],
            ],
            [width * 0.32, width * 0.32, width * 0.36],
        ),
    ]

    # 1. Mimari
    story += [
        para("1. Mimari", s["h1"]),
        para(
            "Üç alternatif yazılı olarak karşılaştırıldı: katmanlı, olay güdümlü (mesaj kuyruğu) "
            "ve hexagonal. <b>Hexagonal seçildi (ADR-1)</b>, çünkü rehber çekirdeği değiştirmeden "
            "eklenti eklenmesini istiyor; bu bir yapı garantisidir, iyi niyet değil. Çekirdek "
            "yalnızca <font name='Mono'>domain</font> ve <font name='Mono'>ports</font> paketlerine "
            "bağımlıdır; FastAPI, SQLite ve dosya biçimleri kenardaki adaptörlerdedir. Kural, "
            "içe aktarımları tarayan bir testle zorlanır: çekirdeğe bir FastAPI importu eklenirse "
            "CI kırılır.",
            s["body"],
        ),
        Spacer(1, 3),
        _diagram(width),
        Spacer(1, 3),
        para(
            "Veri: <font name='Mono'>Event</font> değişmez bir değer nesnesidir; damga zaman "
            "dilimsizse <b>UTC varsayılmaz, kayıt reddedilir</b>. SQLite şemasında 12 tablo var; "
            "reddedilen ve tekrarlanan kayıtlar da gerekçesiyle saklanır, her bulgunun kanıt "
            "olayları ve puan katkıları ayrı tablolardadır. Aynı parmak izli tekrar çalıştırma "
            "yeni satır üretmez, takma adla aynı çalıştırmaya bağlanır. "
            "İş kuyruğu süreç içi asyncio'dur (ADR-3: Redis/Celery kurulum şartını bozardı). "
            "On sekiz kararın hepsi reddedilen seçeneği ve gerekçesiyle ARCHITECTURE.md'de.",
            s["body"],
        ),
    ]

    # 2. Algoritma
    story += [
        para("2. Algoritmalar", s["h1"]),
        para(
            "<b>Korelasyon (ADR-5).</b> Olaylar bir grafiğin düğümleridir. Aynı aktörün olayları "
            "birbirine bağlanır; aynı varlığı paylaşan olaylar ise yalnızca ikisi de başarısız "
            "girişse bağlanır (ADR-9). Bileşenler union-find ile bulunur; her bileşen bir "
            "incident'tır. Tek boyutlu gruplama yatay hareketi ve parola püskürtmeyi göremez, "
            "çünkü ikisi de birden çok varlık ya da aktör boyunca uzanır.",
            s["body"],
        ),
        Spacer(1, 3),
        _table(
            [
                ["Kural", "Yer", "Tanım (tüm eşikler config/default.yaml içinde)"],
                ["P-1", "eklenti", "Aynı aktör+varlık, 5 dk'da ≥3 başarısız giriş — sözleşmenin asgari kuralı"],
                ["P-2", "korelatör", "Yatay hareket: 10 dk'da aktör için nadir ≥3 varlık (ADR-10)"],
                ["P-3", "korelatör", "Püskürtme: bir varlıkta ≥5 aktör başarısız; ortak terminal bastırması"],
                ["P-4", "korelatör", "Ele geçirme zinciri: başarısız → başarılı → erişim sonrası etkinlik"],
                ["P-5 / P-6", "eklenti", "Erişim sonrası yığılma / 2 saatte ≥15 başarısız giriş"],
                ["P-7", "korelatör", "Filo çapında püskürtme: ≥8 aktör, ≥2 varlık"],
                ["P-8 / P-9", "eklenti", "Hesabın bütün varlıklardaki toplamı / saatlere yayılmış püskürtme"],
            ],
            [width * 0.1, width * 0.13, width * 0.77],
        ),
        Spacer(1, 4),
        para(
            "<b>Risk (EK-2).</b> Puan, isimli katkıların toplamı S'nin doygunluk fonksiyonudur: "
            "<font name='Mono'>puan = 100 · (1 − e<super>−S/45</super>)</font>. Klipleme "
            "(<font name='Mono'>min(S, 100)</font>) reddedildi (ADR-2): tavana çarpan iki bulgu "
            "eşit görünür ve öncelik sırası kaybolur. Doygunluk sırayı korur. Negatif katkılar "
            "(tazelik azalması, düşük kritiklik) puanı görünür biçimde düşürür. Puanlama duvar "
            "saatine bakmaz; referans zaman veriden türer (ADR-6). Aşağıdaki tablo rehberin "
            "7 satırlık örneği için <b>bu rapor üretilirken motor çalıştırılarak</b> hesaplandı:",
            s["body"],
        ),
        Spacer(1, 3),
    ]
    contrib_rows: list[list[object]] = [["Katkı", "Değer", "Gerekçe (motorun çıktısı, olduğu gibi)"]]
    for name, value, explanation in rows:
        contrib_rows.append(
            [
                para(f"<font name='Mono'>{name}</font>", s["cell"]),
                f"{value:+.2f}".replace("-", "−"),
                para(explanation, s["cell"]),
            ]
        )
    contrib_rows.append(
        [para("<b>Puan</b>", s["cell"]), f"{score:.2f}", para(f"S = {total:.2f} → seviye <b>{level}</b>", s["cell"])]
    )
    story.append(_table(contrib_rows, [width * 0.22, width * 0.1, width * 0.68], numeric_cols=(1,)))
    story += [
        Spacer(1, 4),
        para(
            "<b>Tekrarlanabilirlik (EK-3).</b> Her çalıştırma beş parçalı bir parmak izi taşır: "
            "veri özeti (dosya adı ve satır sırasından bağımsız), konfig özeti, kural seti sürümü, "
            "kod sürümü, taban çizgisi durumu. <font name='Mono'>runs diff</font> iki çalıştırma "
            "neden farklı sonuç verdi sorusunu bu beş parçadan hangisinin değiştiğiyle yanıtlar. "
            "Taban çizgisi öğrenmesi varsayılan kapalıdır (ADR-7): ilk tasarımda puanı sessizce "
            "değiştiriyordu ve bunu AC-6 testi yakaladı.",
            s["body"],
        ),
    ]

    # 3. Test
    story += [
        para("3. Test özeti", s["h1"]),
        _table(
            [
                ["Tür", "Sayı", "Ne kanıtlıyor"],
                ["unit", "375", "Pencere semantiği, risk, korelasyon, adaptör, bağımlılık sınırı, Hypothesis özellikleri, doküman = davranış"],
                ["integration", "184", "SQLite ve PostgreSQL, REST API, CLI, panel, Host ve kaynak izin listeleri, API anahtarları ve roller"],
                ["e2e", "7", "Rehberin AC-1 … AC-6 kabul ölçütleri"],
                ["quality", "24", "Etiketli 18 senaryoda F1 = 1.000; 30 bin olayda 4 saldırı ve yanlış alarm sınırı; 12 eşiğin her birinin ölçülmüş yeri (docs/ESIKLER.md)"],
            ],
            [width * 0.13, width * 0.07, width * 0.8],
            numeric_cols=(1,),
        ),
        Spacer(1, 4),
        para(
            "<b>En değerli bulgu küçük testlerden değil ölçekten geldi.</b> 100 bin olaylık "
            "gerçekçi bir gün (800 kullanıcı, 60 sunucu, yanlış parolayı saniyeler içinde "
            "düzelten kullanıcılar) ilk tasarımda üç hatayı gösterdi; hiçbiri diğer testlerde "
            "görünmüyordu: tek bir 91.415 olaylık incident (→ ADR-9, en büyük incident artık "
            "&lt;100), yatay hareket kuralında 598 yanlış alarm (→ ADR-10, şimdi 0) ve gerçek "
            "saldırganın listenin en sonunda çıkması (→ ADR-11, kural başına örüntü önceliği). "
            "Başlangıçta precision 0,01 idi, şimdi 20 tohumda ortalama 0,68. Bu, yanılanların %90'ının sonra girdiği varsayımıyla; yarısı giremezse 0,12.",
            s["body"],
        ),
        Spacer(1, 3),
        para(
            "<b>Testlerin testi.</b> Geçen bir test, yakalaması gereken hatayı yakaladığı "
            "gösterilmedikçe az şey kanıtlar. Eski bir pencere birleştirme hatası koda bilerek "
            "geri kondu: ilk özellik testi <i>geçti</i>, yani test zayıftı. Tanımın kendisiyle "
            "yeniden yazıldı; Hypothesis karşı örneği iki olaya kadar küçülttü. Doküman testleri "
            "de aynı yolla denendi (README'de bir sayı, bir uç nokta, konfigde bir öncelik "
            "bozuldu; üçü de yakalandı).",
            s["body"],
        ),
    ]

    # 4. AI
    story += [
        para("4. AI kullanımı", s["h1"]),
        para(
            "AI asistan olarak değil <b>ajan</b> olarak çalıştı: gereksinimleri, mimari "
            "alternatifleri, kodu, testleri, CI'ı ve dokümanları o yazdı, kararları o verdi. "
            "Proje sahibi hedefi ve sınırları koydu, dışarıdan gelen geri bildirimi taşıdı ve "
            "geri dönüşü olmayan adımları onayladı. Bu yüzden kontrol \"insan her satırı okur\" "
            "varsayımına değil, <b>hiçbir iddianın çalıştırılmadan kabul edilmemesine</b> "
            "dayandı ve bunu zorlayan kapılar repoda duruyor.",
            s["body"],
        ),
        Spacer(1, 3),
        _table(
            [
                ["Kayıt", "AI'ın önerisi", "Ne yakaladı", "Sonuç"],
                ["AIL-003", "Puanı 100'de kliple", "Sıralama analizi", "Doygunluk (ADR-2)"],
                ["AIL-007", "Taban çizgisini her çalıştırmada güncelle", "AC-6: aynı veri, farklı puan", "Varsayılan kapalı (ADR-7)"],
                ["AIL-016", "Varlığı paylaşan her olayı bağla; sonra \"pencere ekle\"", "Benchmark: 598, sonra 1.461 yanlış alarm", "ADR-9, ADR-10"],
                ["AIL-018", "Commit yazarı olarak tahmin edilen e-posta", "Proje sahibi; hiçbir kapı değil", "Geçmiş düzeltildi"],
                ["AIL-019", "\"Kararları proje sahibi verdi\" anlatımı", "Rehberle karşılaştırma", "Anlatım düzeltildi"],
            ],
            [width * 0.1, width * 0.35, width * 0.32, width * 0.23],
        ),
        Spacer(1, 3),
        para(
            "Günlükte 41 kayıt var: 5 kabul, 36 ret veya düzeltme. Düzeltmelerin 26'sı yalnızca "
            "bir şey çalıştırılarak bulundu, biri (AIL-018) yalnızca insan gözüyle. Bu ikincisi "
            "yöntemin sınırını gösteriyor: otomatik kapılar yalnızca sorulan soruları yakalar. "
            "Gerçek kayıt, kişisel bilgi veya gizli anahtar hiçbir AI servisine verilmedi; "
            "tüm örnek veri sentetiktir.",
            s["body"],
        ),
    ]

    # 5. Limits
    story += [
        para("5. Sınırlamalar ve yapılmayanlar", s["h1"]),
        _table(
            [
                ["Madde", "Durum ve gerekçe"],
                ["Kimlik doğrulama", "API anahtarı + üç rol var (ADR-13), varsayılan kapalı; kapalıyken ağa açılma reddedilir. Kullanıcı hesabı ve TLS yok: ağa açarken önüne TLS'li ters vekil konmalı."],
                ["AI destekli açıklama", "Var (ADR-14), varsayılan kapalı: yalnızca yerel model, çıktıdaki sayılar ve kimlikler bulguyla doğrulanıyor, puanı değiştirmiyor. Üç gerçek modelle denendi; denetim sayıyı görür, cümlenin doğruluğunu görmez."],
                ["PDF raporlama", "Var (EK-15): çalıştırma başına deterministik PDF. Girdiden gelen metin kaçışlanıyor, çünkü reportlab'ın &lt;img&gt; etiketi diskten dosya okur."],
                ["F1 = 1.000", "Kendi 18 senaryoluk kütüphanemizin tavanı, gerçekliğin değil; senaryoyu da kuralı da aynı taraf yazdı."],
                ["Ölçekte yanlış alarm", "Çoğu sözleşme kuralı P-1'den; kural değiştirilmedi. 20 tohumun 4'ünde bir yanlış alarm bir saldırının üstünde; ölçen üretece göre ince ayar yapılmadı (AIL-017). Analist bulguyu yanlış alarm olarak işaretleyebilir; karar puanı değiştirmez (ADR-15)."],
                ["auth.log adaptörü", "Yalnızca sshd ve sudo. Kaynak IP okunur ama sözleşmede alanı yok. Gerçek AIT dosyalarıyla değil, o biçimdeki sentetik satırlarla test edildi."],
                ["Ölçek", "SQLite varsayılan, PostgreSQL seçenek (ADR-18); iş kuyruğu tek süreçte (ADR-3)."],
            ],
            [width * 0.24, width * 0.76],
        ),
        para("6. Ürün yüzü: panel", s["h1"]),
        para(
            "Panel puanı tek sayı olarak değil, onu oluşturan sekiz katkı olarak gösterir; "
            "negatif katkılar sıfır ekseninin solunda kalır. İçerik yalnızca "
            "<font name='Mono'>textContent</font> ile yazılır, CSP satır içi betiğe izin vermez, "
            "analiz edilecek dosyalar çözümlenmiş yol ve izin listesiyle sınırlıdır (ADR-8).",
            s["body"],
        ),
        Spacer(1, 3),
        _panel_image(width),
        Spacer(1, 5),
        para("<b>Sıfırdan yeniden üretim</b>", s["body"]),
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
        canvas.drawString(17 * mm, 8 * mm, f"Phantom Core {__version__} · teknik rapor")  # type: ignore[attr-defined]
        canvas.drawRightString(A4[0] - 17 * mm, 8 * mm, f"{canvas.getPageNumber()}")  # type: ignore[attr-defined]
        canvas.restoreState()  # type: ignore[attr-defined]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return OUT


if __name__ == "__main__":
    path = build()
    print(path)
