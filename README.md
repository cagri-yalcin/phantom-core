# Phantom Core

Modüler güvenlik olay analiz platformu: sentetik güvenlik olaylarını içe aktarır,
eklentilerle analiz eder, ilişkili bulguları birleştirir, **açıklanabilir ve
tekrarlanabilir** bir risk puanı üretir ve sonuçları REST API ile sunar.

> Operation Phantom / Challenge 002 — "AI writes the code. You engineer the system."

**Durum:** Faz 01 tamamlandı (gereksinimler ve plan). Geliştirme devam ediyor —
güncel durum için [ROADMAP.md](ROADMAP.md).

---

## Neden bu proje farklı

Bir risk puanı, gerekçesi okunamıyorsa ve tekrar üretilemiyorsa karar desteği
değil, gürültüdür. Phantom Core bu tez üzerine kurulu:

- **Katkı bazlı risk.** Her puan, adlandırılmış ve gerekçeli katkıların toplamıdır;
  tek bir sayı değildir.
- **Doygunluk, klipleme değil.** 10 ile 500 başarısız giriş aynı puana oturmaz;
  öncelik sırası korunur.
- **Grafik tabanlı korelasyon.** Olaylar aktör ve varlık üzerinden bağlanır;
  yatay hareket ve parola püskürtme tek boyutlu gruplamanın göremediği yerde yakalanır.
- **Çalıştırma parmak izi.** Her analiz; veri, konfigürasyon, kural seti ve kod
  sürümünden türeyen bir parmak izi taşır. İki çalıştırma karşılaştırılabilir ve
  farkın kaynağı söylenebilir.
- **Ölçülen tespit kalitesi.** Testin geçmesi yetmez; etiketli senaryolarda
  precision/recall/F1 ölçülür ve CI'da eşik olarak zorlanır.

---

## Veri sözleşmesi

| Alan | Tür |
|---|---|
| `event_id` | benzersiz metin kimliği |
| `timestamp` | ISO 8601, UTC |
| `source` | `auth`, `app`, `file` … |
| `asset_id` | varlık kimliği (örn. `LAB-01`) |
| `event_type` | `login_failed`, `login_success`, `file_changed` … |
| `severity` | tam sayı, 0-4 |
| `actor` | kullanıcı/işlem kimliği |

Yalnızca yerel/sentetik veri işlenir. Ayrıntı: [SECURITY.md](SECURITY.md).

---

## Kurulum

```bash
git clone https://github.com/cagri-yalcin/phantom-core.git
cd phantom-core
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Çalıştırma

> Not: CLI ve API Faz 03-04'te devreye girecek. Bu bölüm her fazda gerçek
> çıktıyla güncellenir; çalıştırılmamış komut bu dosyada tutulmaz.

## Testler

```bash
pytest
```

---

## Dokümanlar

| Dosya | İçerik |
|---|---|
| [REQUIREMENTS.md](REQUIREMENTS.md) | Kullanıcı senaryoları, FR/NFR, kabul ölçütleri, kapsam dışı |
| [ROADMAP.md](ROADMAP.md) | Fazlar, durum, özgün katkılar, bilinen eksikler |
| [AI_GUIDELINES.md](AI_GUIDELINES.md) | AI kuralları, proje bağlamı, kısıtlar |
| [AI_USAGE_LOG.md](AI_USAGE_LOG.md) | Promptlar, kararlar, reddedilen öneriler |
| ARCHITECTURE.md | Faz 02'de eklenecek |
| TEST_REPORT.md | Faz 05'te eklenecek |
| SECURITY.md | Faz 05'te eklenecek |
| [CHANGELOG.md](CHANGELOG.md) | Sürümler ve değişiklik geçmişi |

## Lisans

MIT — bkz. [LICENSE](LICENSE).
