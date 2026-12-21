# CHANGELOG

Bu projenin tüm önemli değişiklikleri bu dosyada tutulur.
Biçim [Keep a Changelog](https://keepachangelog.com/) esas alınarak,
sürümleme [Semantic Versioning](https://semver.org/) ile yapılır.

## [Unreleased]

### Added
- Faz 01 çıktıları: `REQUIREMENTS.md`, `ROADMAP.md`, `AI_GUIDELINES.md`,
  `AI_USAGE_LOG.md`
- Repo iskeleti, MIT lisansı, paket yapılandırması (`pyproject.toml`)
- Veri sözleşmesine uygun kabul örneği: `data/samples/acceptance.csv` ve
  `acceptance.json` (rehberdeki 7 satırlık senaryo)

### Decided
- Harici veri seti (AIT Log Data Set v1.1) birincil girdi **değil**; adaptör
  üzerinden bağlanacak, repoya konmayacak (bkz. AI_USAGE_LOG AIL-002)
- Risk puanında klipleme yerine doygunluk sınırlaması (bkz. AIL-003)

### Added — Faz 02
- `ARCHITECTURE.md`: bileşen ve dizi diyagramları (mermaid), modül sorumluluk
  tablosu, domain tipleri, SQLite şeması (DDL), veri akışı, korelasyon ve risk
  algoritması, eklenti sözleşmesi, REST API taslağı ve hata sözleşmesi
- `config/default.yaml`: tüm eşikler yapılandırmadan; kodda sabit eşik yok
- `scripts/risk_scale_check.py`: risk ölçeğinin monotonluk, sınır ve
  doygunluk davranışını çalıştırılabilir biçimde doğrular

### Changed
- `risk.tau` 60.0 → 45.0. Gerekçe: τ=60 ile ulaşılabilir en yüksek puan 81.1
  çıkıyor ve `critical` eşiği (80) pratikte erişilemez kalıyordu (AIL-005)

### Fixed
- ARCHITECTURE 7.2'deki "doygunluk fonksiyonu hiçbir zaman 100'e ulaşmaz"
  iddiası düzeltildi: float64'te S ≈ 1685'ten itibaren puan tam olarak 100.0
  oluyor. Pratik sınır ve yeniden ayarlama koşulu dokümana yazıldı (AIL-005)
