# AI_GUIDELINES — Phantom Core

Bu dosya, projede yapay zekânın nasıl kullanılacağını ve **neyi kullanamayacağını**
tanımlar. Amaç hız değil, **doğrulanabilirlik**. Teknik sorumluluk AI'da değil,
proje sahibindedir.

---

## 1. Temel ilkeler

1. **Doğrulanmamış çıktı "bitti" sayılmaz.** Bir öneri, testi çalıştırılıp gerçek
   çıktısı görülmeden kabul edilmez. "Çalışması lazım" bir kanıt değildir.
2. **Küçük görev, küçük diff.** Tek seferde bir modül. İncelenemeyecek kadar büyük
   bir diff reddedilir ve bölünmesi istenir.
3. **Sözleşme dokunulmazdır.** Veri sözleşmesi (7 alan) ve modül arayüzleri, açık
   bir karar olmadan değiştirilemez. AI bir sorunu sözleşmeyi değiştirerek
   çözmeyi önerirse, önce sorun sorgulanır.
4. **Bağımlılık eklemek bir karardır.** Yeni paket, gerekçesi ve alternatifi
   yazılmadan eklenmez. Çekirdek analiz/korelasyon/risk mantığı standart
   kütüphane ile yazılır.
5. **Mimaride en az iki alternatif.** Her mimari karar için avantaj, risk ve
   maliyet karşılaştırması istenir; karar ve gerekçesi ARCHITECTURE.md'ye yazılır.
6. **Belgeler gerçek davranışla karşılaştırılır.** Dokümandaki her komut
   çalıştırılarak doğrulanır. Çalışmayan komut dokümanda kalamaz.
7. **Güvenlik önerisi kanıt ister.** "Bu güvenli" ifadesi yeterli değildir; hangi
   saldırıyı neden engellediği test ile gösterilir.

---

## 2. Proje bağlamı (prompt'lara verilecek sabit bağlam)

```
Proje: Phantom Core — modüler güvenlik olay analiz platformu (Python 3.10+)
Mimari: hexagonal (ports & adapters); domain çekirdeği altyapıyı tanımaz
Veri sözleşmesi: event_id, timestamp (ISO 8601 UTC), source, asset_id,
                 event_type, severity (0-4 int), actor
Kalıcılık: SQLite, repository arayüzü arkasında
API: FastAPI, /api/v1 altında
Test: pytest; birim + entegrasyon + e2e
Kısıt: çekirdek analiz/korelasyon/risk mantığı yalnızca standart kütüphane
Kısıt: puanlama saf fonksiyon; duvar saati ve rastgelelik yok
Kısıt: yalnızca yerel/sentetik veri; gerçek kayıt, kişisel veri, anahtar yok
```

Gereksiz bağlam prompt'a konmaz. İlgili dosya(lar), sözleşme, görev ve sınır —
bundan fazlası token israfı ve dikkat dağıtıcıdır.

---

## 3. Aşama bazlı çalışma biçimi

| Aşama | AI'dan istenen | İnsan kontrolü |
|---|---|---|
| Gereksinim | Belirsizlikleri soru olarak listele | Kabul ölçütünü proje sahibi yazar |
| Mimari | En az 2 alternatif + risk/maliyet | Kararı proje sahibi verir, gerekçeyi yazar |
| Kod | Plan → küçük diff → test | Diff satır satır incelenir |
| Refactoring | Davranışı değiştirmeyen değişiklik | Regresyon testi önce/sonra çalıştırılır |
| Debug | Kök neden hipotezi + hatayı yakalayan test | Test önce kırmızı, sonra yeşil doğrulanır |
| Güvenlik | Tehdit + engelleme kanıtı | Test ile gösterilir |
| Doküman | Taslak | Her komut çalıştırılarak doğrulanır |

---

## 4. Görev promptu şablonu

```
GÖREV: <tek cümlelik, sınırlı görev>
DEĞİŞTİRME: <dokunulmayacak sözleşme / arayüz / dosyalar>
ÖNCE: planı ve ele alınacak hata durumlarını listele
SONRA: küçük bir diff öner
TEST: <hangi senaryolar için pytest testi yazılacak>
KISIT: yeni bağımlılık ekleme
KISIT: sonuçları doğrulanmadan başarılı olarak işaretleme
```

---

## 5. Yasaklar

- Gerçek olay kaydı, kişisel veri, gizli anahtar veya kurum verisi AI servisine
  **verilmez**; GitHub'a **yüklenmez**.
- Üretilen kod lisansı bilinmeyen bir kaynaktan kopyalanmışsa kullanılmaz.
- AI'ın ürettiği test sonucu, çalıştırılmadan TEST_REPORT.md'ye yazılmaz.
- AI'ın ürettiği metrik (kapsam, F1, süre) gerçek çıktıdan alınmadan raporlanmaz.
- Gerçek hedef taraması, parola denemesi, saldırı otomasyonu veya canlı istismar
  kodu üretilmez/istenmez.

---

## 6. Kayıt zorunluluğu

Her anlamlı AI etkileşimi `AI_USAGE_LOG.md` içinde şu alanlarla kaydedilir:

`tarih/faz · görev · araç/model · prompt özeti · öneri · karar (kabul/değişiklik/ret)
· gerekçe · test komutu · gerçek sonuç · commit`

**En az bir reddedilen veya düzeltilen öneri somut örnekle açıklanır.** Böyle bir
durum yaşanmadıysa bu dürüstçe belirtilir.

---

## 7. Değerlendirme notu

Bu projede AI kullanımı gizlenmiyor, **yönetiliyor**. Değerlendirmede sorulacak
sorular mimari karar, risk algoritması, bir AI kararı ve bir test üzerinedir;
bu dosyanın amacı o soruların cevabını kayıt altında tutmaktır.
