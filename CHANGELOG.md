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
