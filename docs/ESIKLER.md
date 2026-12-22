# Eşikler neden bu değerlerde?

*Bu dosyayı `python scripts/threshold_report.py` yazar; elle düzenlenmez.*

Her tabloda tek bir ayar değişiyor, diğerleri varsayılanda kalıyor. Kalın ve oklu
satır bugünkü değer. İki ayrı ölçüm var:

- **F1:** 18 etiketli senaryo. Senaryoları da kuralları da aynı taraf yazdı; bu
  sütun gerçek dünyadaki başarı değil, "eşik uçurumun kenarında mı" ölçüsüdür.
- **60 bin olay:** sıradan ofis trafiği içine gömülü saldırılar
  (2 tohum × 30 bin olay).

Kendi verinizde aynı soruyu etiketsiz sormak için:
`phantom-core sensitivity dosyanız.json`

## Özet

F1'in en iyi olduğu, denenen değerler arasındaki kesintisiz aralık:

| Ayar | Bugün | Aynı F1 | Bugünkü değerin yeri |
|---|---|---|---|
| `failed_login_threshold` | 3 | 3 – 5 | bir küçüğü kötüleştiriyor |
| `window_seconds` | 300 | 200 – 300 | bir büyüğü kötüleştiriyor |
| `spray_distinct_actors` | 5 | 5 – 8 | bir küçüğü kötüleştiriyor |
| `spray_fleet_distinct_actors` | 8 | 4 – 10 | ortada |
| `spray_fleet_distinct_assets` | 2 | 2 – 3 | ortada |
| `spray_benign_success_ratio` | 0.6 | 0.5 – 0.8 | ortada |
| `lateral_distinct_assets` | 3 | 2 – 3 | bir büyüğü kötüleştiriyor |
| `lateral_window_seconds` | 600 | 300 – 1800 | ortada |
| `lateral_rare_max_accesses` | 2 | 2 – 3 | bir küçüğü kötüleştiriyor |
| `sustained_window_seconds` | 7200 | 5400 – 14400 | ortada |
| `sustained_threshold` | 15 | 15 – 18 | bir küçüğü kötüleştiriyor |
| `slow_spray_distinct_actors` | 12 | 5 – 14 | ortada |

## `correlation.failed_login_threshold`

Aynı kişi + aynı varlıkta kaç başarısız giriş P-1 sayılır. **3 bizim seçimimiz değil, sözleşmenin değeri.** Ölçüm 4'ün gürültüde biraz daha iyi olduğunu söylüyor; kabul ölçütü 3 istediği için 3'te duruyoruz.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 2 | 0.722 | 10 | 0 | 34 | — |
| **3** ← | 1.000 | 0 | 0 | 1 | — |
| 4 | 1.000 | 0 | 0 | 0 | — |
| 5 | 1.000 | 0 | 0 | 0 | — |
| 6 | 0.917 | 0 | 2 | 0 | 2 eksik |
| 8 | 0.917 | 0 | 2 | 0 | 2 eksik |

## `correlation.window_seconds`

Olayların birlikte sayıldığı pencere; bu da sözleşmenin değeri.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 60 | 0.818 | 0 | 4 | 1 | 1 eksik |
| 120 | 0.880 | 1 | 2 | 1 | — |
| 200 | 1.000 | 0 | 0 | 1 | — |
| **300** ← | 1.000 | 0 | 0 | 1 | — |
| 450 | 0.923 | 1 | 1 | 1 | — |
| 600 | 0.923 | 1 | 1 | 2 | — |
| 900 | 0.889 | 2 | 1 | 2 | — |

## `correlation.spray_distinct_actors`

Bir varlıkta kaç farklı hesap başarısız olursa parola püskürtme (P-3) sayılır.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 3 | 0.828 | 4 | 1 | 2 | — |
| 4 | 0.889 | 2 | 1 | 1 | — |
| **5** ← | 1.000 | 0 | 0 | 1 | — |
| 6 | 1.000 | 0 | 0 | 1 | — |
| 8 | 1.000 | 0 | 0 | 1 | — |
| 10 | 0.960 | 0 | 1 | 1 | 1 eksik |

## `correlation.spray_fleet_distinct_actors`

Birden çok varlığa yayılmış püskürtme (P-7) için hesap sayısı. Senaryolar 4'te de temiz; fark ölçekte: 8'in altında yanlış alarm artıyor.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 4 | 1.000 | 0 | 0 | 3 | — |
| 5 | 1.000 | 0 | 0 | 3 | — |
| 6 | 1.000 | 0 | 0 | 3 | — |
| 7 | 1.000 | 0 | 0 | 2 | — |
| **8** ← | 1.000 | 0 | 0 | 1 | — |
| 9 | 1.000 | 0 | 0 | 1 | — |
| 10 | 1.000 | 0 | 0 | 1 | — |
| 12 | 0.960 | 0 | 1 | 1 | — |

## `correlation.spray_fleet_distinct_assets`

P-7'nin yayılması gereken en az varlık.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| **2** ← | 1.000 | 0 | 0 | 1 | — |
| 3 | 1.000 | 0 | 0 | 1 | — |
| 4 | 0.960 | 0 | 1 | 1 | — |

## `correlation.spray_benign_success_ratio`

Başarısız olan hesapların bu kadarı sonra girebildiyse ortak terminal sayılır, püskürtme değil.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 0.1 | 0.960 | 0 | 1 | 1 | — |
| 0.3 | 0.960 | 0 | 1 | 1 | — |
| 0.5 | 1.000 | 0 | 0 | 1 | — |
| **0.6** ← | 1.000 | 0 | 0 | 1 | — |
| 0.7 | 1.000 | 0 | 0 | 1 | — |
| 0.8 | 1.000 | 0 | 0 | 2 | — |
| 0.9 | 0.963 | 1 | 0 | 10 | — |
| 1 | 0.963 | 1 | 0 | 19 | — |

## `correlation.lateral_distinct_assets`

Yanal hareket (P-2) için kaç yeni makine. Bizim verimizde 2 de temiz kalıyor; 3'te durmamızın dayanağı ölçüm değil, iki makine kullanmanın olağan olması.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 2 | 1.000 | 0 | 0 | 1 | — |
| **3** ← | 1.000 | 0 | 0 | 1 | — |
| 4 | 0.917 | 0 | 2 | 1 | — |
| 5 | 0.917 | 0 | 2 | 1 | 2 eksik |

## `correlation.lateral_window_seconds`

P-2'nin baktığı pencere.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 120 | 0.917 | 0 | 2 | 1 | — |
| 300 | 1.000 | 0 | 0 | 1 | — |
| **600** ← | 1.000 | 0 | 0 | 1 | — |
| 900 | 1.000 | 0 | 0 | 1 | — |
| 1800 | 1.000 | 0 | 0 | 1 | — |

## `correlation.lateral_rare_max_accesses`

Bir makine bu kişi için kaç erişime kadar 'alışılmadık' sayılır.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 1 | 0.960 | 0 | 1 | 1 | — |
| **2** ← | 1.000 | 0 | 0 | 1 | — |
| 3 | 1.000 | 0 | 0 | 1 | — |
| 4 | 0.867 | 4 | 0 | 1 | — |
| 5 | 0.867 | 4 | 0 | 3 | — |

## `correlation.sustained_window_seconds`

Yavaş kaba kuvvetin (P-6) arandığı uzun pencere.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 1800 | 0.960 | 0 | 1 | 1 | — |
| 3600 | 0.960 | 0 | 1 | 1 | — |
| 5400 | 1.000 | 0 | 0 | 1 | — |
| **7200** ← | 1.000 | 0 | 0 | 1 | — |
| 10800 | 1.000 | 0 | 0 | 1 | — |
| 14400 | 1.000 | 0 | 0 | 1 | — |

## `correlation.sustained_threshold`

Uzun pencerede kaç başarısız giriş P-6 (tek makine) ya da P-8 (birçok makine) sayılır.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 8 | 0.929 | 2 | 0 | 1 | — |
| 10 | 0.929 | 2 | 0 | 1 | — |
| 12 | 0.963 | 1 | 0 | 1 | — |
| **15** ← | 1.000 | 0 | 0 | 1 | — |
| 18 | 1.000 | 0 | 0 | 1 | — |
| 20 | 0.960 | 0 | 1 | 1 | — |
| 25 | 0.917 | 0 | 2 | 1 | — |

## `correlation.slow_spray_distinct_actors`

Bir makinede uzun pencerede yanılıp sonra da giremeyen kaç hesap P-9 sayılır.

| Değer | F1 | Senaryoda yanlış alarm | Senaryoda kaçan | 60 bin olayda yanlış alarm | 60 bin olayda kaçan |
|---|---|---|---|---|---|
| 5 | 1.000 | 0 | 0 | 2 | — |
| 7 | 1.000 | 0 | 0 | 1 | — |
| 8 | 1.000 | 0 | 0 | 1 | — |
| 10 | 1.000 | 0 | 0 | 1 | — |
| **12** ← | 1.000 | 0 | 0 | 1 | — |
| 14 | 1.000 | 0 | 0 | 1 | — |
| 16 | 0.960 | 0 | 1 | 1 | — |
| 20 | 0.960 | 0 | 1 | 1 | — |
