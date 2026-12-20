# AI_USAGE_LOG — Phantom Core

Bu günlük, projede yapay zekânın nasıl kullanıldığını, hangi önerilerin kabul
edildiğini ve **hangilerinin reddedildiğini** kayıt altına alır. Kurallar
`AI_GUIDELINES.md` içindedir.

Kullanılan araç: Claude (Anthropic) — Opus 5 / Opus 5.5.
Kod üretimi için AI kullanılmıştır; mimari kararlar, kabul ölçütleri ve
doğrulama proje sahibine aittir.

Kayıt alanları: tarih/faz · görev · prompt özeti · öneri · karar · gerekçe ·
test komutu ve gerçek sonuç · commit.

---

## AIL-001 · 2026-12-21 · Faz 01 · Rehberin asgarisi ile puan tablosunun farkı

**Görev.** Challenge 002 rehberini puan tablosuyla karşılaştır; rehberi birebir
uygulamanın kaç puanı karşılamadığını çıkar.

**Prompt özeti.** Rehber PDF'i + puanlama tablosu verildi. "Rehberdeki zorunlu
maddeleri eksiksiz yapan bir proje, 150 puanın hangi kalemlerinde eksik kalır?"

**Öneri.** AI, zorunlu maddelerin Yazılım mimarisi / Teknik işlevsellik / Kod
kalitesi / Test kalemlerini büyük ölçüde karşıladığını, buna karşılık
Özgünlük (10), Teknik derinleşme (10), Ürünleşme (10), Gelişime açıklık (10) ve
Algoritma geliştirme (20) kalemlerinin asgari uygulamayla tam puan vermeyeceğini
çıkardı.

**Karar.** Kabul.

**Gerekçe.** Challenge 001'de alınan geri bildirim ("PDF'de yazan yapılmış ama
üstüne bir şey konmamış") bu çıkarımla birebir örtüşüyor. Rehber taban kabul
edildi; EK-1 … EK-6 özgün katkıları ROADMAP'e eklendi.

**Doğrulama.** Puan tablosu kalem kalem REQUIREMENTS ve ROADMAP maddeleriyle
eşlendi; eşleşmeyen kalem bırakılmadı.

**Commit.** `faz01: gereksinimler, yol haritası ve AI kuralları`

---

## AIL-002 · 2026-12-21 · Faz 01 · Harici veri setinin konumu

**Görev.** Organizatörün paylaştığı Zenodo bağlantısının (AIT Log Data Set v1.1)
projede nasıl kullanılacağına karar ver.

**Prompt özeti.** Bağlantı + rehberdeki "ortak JSON ve CSV dosyaları" maddesi
verildi. "Bu veri seti ortak değerlendirme paketi yerine geçer mi?"

**Öneri.** AI'ın ilk önerisi, veri setini projenin birincil girdisi olarak almak
ve ingest katmanını doğrudan onun formatına göre tasarlamaktı.

**Karar.** **Reddedildi / düzeltildi.**

**Gerekçe.** Üç somut sebep:
1. **Veri sözleşmesi uyuşmuyor.** Rehberin sözleşmesi 7 alanlı, tekil olay
   tabanlı. AIT seti ham log satırları (Apache access, auth.log, audit.log,
   Suricata, mail). Birincil girdi kabul edilirse çekirdek, sözleşme yerine bir
   log formatına bağlanır — rehberin "domain mantığı arayüzden ayrılmış" şartının
   tersi.
2. **Lisans.** Veri seti CC BY-NC-SA 4.0. MIT lisanslı bir repoya veri olarak
   konması lisans uyumsuzluğu üretir.
3. **Boyut.** 3,4 GB; CI'da indirilemez, repoya konamaz.

**Düzeltilmiş karar.** Sözleşme birincil girdi olarak kalır. Harici kaynak,
çekirdeği değiştirmeden sözleşmeye çeviren bir **adaptör** üzerinden bağlanır
(EK-6). Veri repoya konmaz; indirme betiği ve atıf verilir. Bu karar aynı zamanda
"çekirdeği değiştirmeden genişletilebilirlik" iddiasını ikinci kez kanıtlar.

**Doğrulama.** Zenodo kaydının lisansı ve dosya boyutları kaynağından okundu
(CC BY-NC-SA 4.0; AIT-LDS-v1_1.zip 3,4 GB).

**Commit.** `faz01: gereksinimler, yol haritası ve AI kuralları`

---

## AIL-003 · 2026-12-21 · Faz 01 · Risk puanında sınırlama yöntemi

**Görev.** 0-100 aralığının nasıl korunacağına karar ver.

**Prompt özeti.** "Katkılar toplandığında 100'ü aşabiliyor. Aralığı nasıl
koruyalım?"

**Öneri.** AI'ın ilk önerisi `min(total, 100)` ile klipleme idi.

**Karar.** **Reddedildi.**

**Gerekçe.** Klipleme bilgi yok eder: 10 başarısız giriş ile 500 başarısız giriş
aynı anda 100 puana oturur ve analist için öncelik sırası kaybolur. Bu, projenin
tasarım tezine ("puan karar desteğidir") doğrudan aykırı.

**Düzeltilmiş karar.** Doygunluk (saturation) fonksiyonu: puan, katkı toplamının
monoton artan ve 100'e asimptotik yaklaşan bir dönüşümüdür. Sıralama her zaman
korunur; hiçbir iki farklı katkı toplamı aynı puana oturmaz.

**Doğrulama.** Faz 03'te monotonluk ve sınır (0 ≤ puan ≤ 100) özellikleri
birim testi ile doğrulanacak: `pytest tests/unit/test_risk_bounds.py`.

**Commit.** Faz 03'te bağlanacak.

---

## AIL-004 · 2026-12-21 · Faz 01 · Mimari alternatifler

**Görev.** Mimari için en az iki alternatif ve karşılaştırma iste.

**Prompt özeti.** Gereksinimler verildi. "Klasik katmanlı mimari ile hexagonal
(ports & adapters) arasında, 'çekirdeği değiştirmeden eklenti ekleme' ve 'iki
içe aktarım biçimi + iki veritabanı seçeneği' gereksinimleri açısından
avantaj/risk/maliyet karşılaştırması yap."

**Öneri.** İki alternatif ve karşılaştırma üretildi.

**Karar.** Karşılaştırma kabul edildi; nihai karar Faz 02'de ARCHITECTURE.md
içinde ADR-1 olarak yazılacak.

**Gerekçe.** Mimari kararın gereksinim dokümanı tamamlanmadan sabitlenmesi
erken bağlanma olurdu.

**Doğrulama.** Faz 02 çıkışında, seçilen mimarinin "eklenti eklerken çekirdek
dosyaları değişmiyor" iddiası git diff ile gösterilecek.

**Commit.** Faz 02'de bağlanacak.

---

> Sonraki kayıtlar fazlar ilerledikçe eklenecektir. Testi çalıştırılmamış hiçbir
> sonuç bu dosyaya yazılmaz.
