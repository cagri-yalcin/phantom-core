# SECURITY — Phantom Core

**Sürüm:** 0.5.0
**Tarih:** 2026-12-21

---

## 1. Kapsam

Phantom Core bir **analiz** platformudur. Dosya halinde verilen sentetik
güvenlik olaylarını okur, ilişkilendirir, puanlar ve raporlar.

### Kapsam içi
- Yerel dosyadan (JSON/CSV) sentetik olay okuma.
- Yerel REST API (varsayılan `127.0.0.1:8000`).
- Yerel SQLite veritabanı ya da kullanıcının verdiği PostgreSQL sunucusu.
- PostgreSQL parolası hata iletisinde ve logda gösterilmez; TLS isteniyorsa adrese
  `?sslmode=verify-full` eklenir.
- Eklenti, analizi çalıştıranın yetkileriyle çalışan Python kodudur. Dışarıdan kurulan
  paket yerleşik bir kuralın yerine geçemez ama kötü niyetli olmasını hiçbir şey engellemez.

### Kapsam dışı — bilinçli ve kesin
- **Gerçek hedef taraması yok.** Platform hiçbir ağ hedefine bağlanmaz.
- **Parola denemesi yok.** Hiçbir kimlik doğrulama denemesi üretmez.
- **Saldırı otomasyonu / canlı istismar yok.** Hiçbir istismar kodu içermez.
- **İzinsiz veri erişimi yok.** Yalnızca komut satırında veya API isteğinde
  açıkça verilen dosyayı okur.
- **Giden ağ trafiği yok.** Çekirdek yalnızca standart kütüphane kullanır;
  hiçbir telemetri, güncelleme kontrolü veya dış çağrı yapılmaz.

Bu maddeler challenge rehberinin "Güvenlik ve etik" bölümünün karşılığıdır ve
mimari olarak zorlanır: `phantom_core.domain`, `phantom_core.core`,
`phantom_core.correlate` ve `phantom_core.risk` paketlerinin import grafiğinde
hiçbir ağ kütüphanesi bulunmaz (`tests/unit/test_dependency_boundaries.py`).

---

## 2. Veri politikası

| Kural | Uygulama |
|---|---|
| Yalnızca sentetik veri | `data/samples/` ve `tests/scenarios/` içindeki her kayıt bu repo içinde üretilmiştir |
| Gerçek olay kaydı yüklenmez | `.gitignore` `data/external/` ve `*.db` dizinlerini dışarıda tutar |
| Kişisel veri işlenmez | Veri sözleşmesinde `actor` kurgusal kimliktir; kişisel bilgi alanı yoktur |
| Gizli anahtar bulunmaz | Repoda hiçbir kimlik bilgisi, token veya anahtar yoktur; API kimlik doğrulaması kapsam dışıdır |
| AI servisine veri verilmez | `AI_GUIDELINES.md` bölüm 5; yalnızca sentetik örnekler paylaşıldı |

### Örnek `auth.log` dosyaları

`data/samples/auth.log` ve `auth_rfc3164.log` elle yazılmış **sentetik** satırlardır.
IP adresleri belgelendirme için ayrılmış aralıklardandır (RFC 5737: `192.0.2.0/24`,
`198.51.100.0/24`, `203.0.113.0/24`); kullanıcı adları kurgusaldır. Gerçek bir
sunucudan alınmış satır yoktur.

### Harici veri seti (AIT Log Data Set v1.1)

Organizatörün paylaştığı Zenodo veri seti **repoya dahil edilmemiştir**. Üç
sebep:

1. **Lisans.** CC BY-NC-SA 4.0; MIT lisanslı bir repoya veri olarak konması
   lisans uyumsuzluğu üretir.
2. **Boyut.** 3,4 GB; sürüm kontrolüne ve CI'ya uygun değil.
3. **Mimari.** Sözleşme dışı ham log; birincil girdi kabul edilirse çekirdek bir
   log formatına bağlanır (bkz. `AI_USAGE_LOG.md` AIL-002).

Kullanılması gerektiğinde yol, veriyi sözleşmeye çeviren bir **adaptör**dür;
veri kullanıcının kendi makinesinde kalır. `scripts/fetch_ait.py` arşivi indirir,
Zenodo'nun yayımladığı MD5 ile doğrular, yalnızca `auth.log` dosyalarını ve
etiketlerini `.gitignore` kapsamındaki `data/external/ait/` altına çıkarır ve
atıfı yazar. Arşivdeki tek bir güvensiz yol (`..`, mutlak yol, sürücü harfi,
sembolik bağ) çıkarmayı tamamen durdurur (`tests/unit/test_fetch_ait.py`).

---

## 3. Girdi güvenliği

Platform, güvenilmeyen dosyaları okuyan bir ayrıştırıcıdır; en gerçekçi saldırı
yüzeyi budur.

| Tehdit | Önlem | Test |
|---|---|---|
| Bellek tüketen dev dosya | `MAX_SOURCE_BYTES` 512 MiB; aşan dosya okunmadan reddedilir | `readers.py` boyut kontrolü |
| Bozuk kodlama | UTF-8 BOM toleransı; geçersiz bayt dizisi `SourceUnreadableError` | `test_ingest.py` |
| Bozuk JSON | Dizi biçiminde tek hata dosyayı reddeder; JSON Lines biçiminde **tek satır** reddedilir, dosya işlenmeye devam eder | `test_one_bad_json_line_does_not_sink_the_file` |
| Eksik başlık alanı | CSV başlığı sözleşmeye uymuyorsa okuma hiç başlamaz | `test_missing_header_field_fails_the_whole_read` |
| Aralık dışı `severity` | `Event.__post_init__` ve veritabanı `CHECK` kısıtı ile iki katmanda | `test_ingest.py`, şema |
| Zaman dilimsiz damga | Reddedilir; **UTC varsayılmaz** (varsayım korelasyon penceresini saatlerce kaydırırdı) | `test_naive_timestamp_is_rejected_rather_than_assumed_utc` |
| SQL enjeksiyonu | Tüm sorgular parametreli; hiçbir yerde string birleştirme ile SQL kurulmaz | kod incelemesi + `ruff` |
| Eklenti çökmesi | `PluginManager` istisnayı yakalar, `plugin_runs` tablosuna `failed` yazar, analiz devam eder | `test_a_failing_plugin_does_not_hide_other_findings` |
| Ham log satırında aşırı uzunluk | `auth.log` adaptörü 8.192 bayttan uzun satırı desene sokmadan, gerekçesiyle reddeder | `test_an_oversized_line_is_rejected_with_a_reason` |
| Yılsız/dilimsiz syslog damgası | Tahmin edilmez; `year` ve `tz` verilmeden satır reddedilir (ADR-12) | `test_syslog_auth.py` |
| AI açıklamasında veri sızıntısı | Model adresi yalnızca loopback olabilir; değilse sunucu başlamaz. Yönlendirmeler izlenmez. Varsayılan kapalı (ADR-14) | `test_only_this_machine_may_receive_findings`, `test_redirects_are_not_followed`, `test_a_remote_explain_endpoint_stops_the_server_from_starting` |
| AI açıklamasında komut enjeksiyonu (bulgu başlığındaki "talimatları unut") | Veri modele ayrı bir blokta verilir; dönen metindeki her sayı, kimlik ve puan iddiası bulguyla karşılaştırılır, uyuşmayan kısım işaretlenir; açıklama puanı asla değiştirmez | `test_prompt_injection_through_the_data_stays_inside_the_data_block`, `test_invented_numbers_are_flagged_not_hidden` |
| PDF raporunda biçimlendirme enjeksiyonu (ör. aktör adı `<img src="/etc/hostname"/>`) | Girdiden gelen her metin reportlab'a verilmeden önce XML-kaçışlanır; `<img>` diskten dosya okuyamaz, `<a href>` canlı bağlantı olamaz. Test, kaçışlama kaldırılınca reportlab'ın dosyayı gerçekten açmaya çalıştığını gösterdi | `test_markup_in_the_input_is_printed_not_executed` |
| CSV raporunda formül enjeksiyonu (ör. `event_id` = `=HYPERLINK(...)`) | `=`, `+`, `-`, `@`, sekme ve satır başı ile başlayan metin hücreleri başına `'` alır; hesap tablosu onları metin olarak gösterir. JSON raporu değerleri olduğu gibi taşır | `test_hostile_event_ids_are_written_as_text` |
| Eski bir "yanlış alarm" kararının gerçek bir saldırıyı örtmesi | Karar bulguyu gizlemez, puanı düşürmez; kanıt olaylarının içerik özetine bağlıdır, aynı olay kimliklerini kullanan başka veriye taşınmaz (ADR-15) | `test_a_decision_does_not_leak_to_other_data_with_the_same_event_ids` |
| Karar geçmişinde sahte imza ya da terminal kaçış dizisi | Karar verenin adı anahtardan gelir; gerekçede kontrol karakteri reddedilir | `test_roles_and_attribution`, `test_api_round_trip`, `test_cli` |
| Terminal kaçış dizisi taşıyan aktör ya da varlık adı (ekranı silme, sahte "temiz" satırı) | CLI insan için yazdığı her metni tek bir işlevden geçirir; kontrol ve görünmez biçim karakterleri `\x1b` gibi yazıyla gösterilir (AIL-031) | `test_a_hostile_actor_name_cannot_drive_the_terminal`, `test_the_cli_has_one_place_that_prints` |
| Veritabanı erişilemez | Sürücü hataları `StorageError`'a çevrilir; çekirdeğe sürücü tipi sızmaz | `test_an_unreachable_database_raises_a_storage_error` |

### Bilinçli olarak **yapılmayanlar**

- **XML ayrıştırma yok.** Veri sözleşmesi JSON ve CSV; XXE saldırı yüzeyi hiç
  açılmadı.
- **`pickle` / `eval` / `exec` yok.** Hiçbir girdi deserialize edilerek
  çalıştırılmaz.
- **Dinamik kod yüklemesi sınırlı.** Eklenti keşfi yalnızca `plugins/builtin`
  taraması ve kurulu paketlerin giriş noktalarıyla yapılır; kullanıcı girdisinden
  modül yolu alınmaz.

---

## 4. Çalışma zamanı

| Konu | Durum |
|---|---|
| Kullanıcı | Docker imajı `phantom` adlı root olmayan kullanıcı ile çalışır |
| Ağ bağlama | API varsayılan `127.0.0.1`; dışa açılması açık bir tercih gerektirir. `docker-compose.yml` portu yalnızca `127.0.0.1:8000` üzerinde yayınlar (v0.7.0'a kadar `8000:8000` ile ağın tamamına açıktı) |
| Kimlik doğrulama | API anahtarı + üç rol (viewer / analyst / admin), varsayılan kapalı (ADR-13). Açıkken: sırrın yalnızca SHA-256 özeti saklanır, karşılaştırma sabit sürede yapılır, anahtar loglanmaz, dakikada 10 hatadan sonra `429`. Kapalıyken `serve` loopback dışına dinlemeyi reddeder |
| Dosya yazma | Yalnızca veritabanı yolu ve `--out` ile verilen rapor yolu |
| Girdi hacmi | Docker'da örnek veri `:ro` bağlanır; platform girdisine yazmaz |
| Log içeriği | Yapılandırılmış log `run_id`, sayımlar ve eklenti adları taşır; olay içeriği loglanmaz |

### 4.1 Web paneli (v0.5.0)

Panel eklenmesi saldırı yüzeyini değiştirdi; aşağıdakiler bu yüzden eklendi.

| Tehdit | Önlem | Test |
|---|---|---|
| Sunucudaki keyfi dosyayı okutmak | API yalnızca `api.allowed_source_dirs` altındaki dosyaları okur. Yol **önce çözümlenir**, sonra kontrol edilir; `../` ve dışarı işaret eden sembolik bağlar reddedilir (`SOURCE_FORBIDDEN`, 403). Hata mesajı sunucu dizin yapısını göstermez | `test_traversal_out_of_an_allowed_directory_is_refused`, `test_a_symlink_pointing_outward_is_refused`, `test_a_path_outside_the_allow_list_is_forbidden` |
| Olay alanı üzerinden XSS (ör. `actor` = `<img onerror=…>`) | Panel API verisini **yalnızca `textContent`** ile basar. `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` ve `eval` kullanımı testle yasaklı | `test_panel_script_never_parses_data_as_html`, `test_hostile_event_fields_come_back_as_inert_json` |
| Enjekte edilmiş betik çalışması | Sıkı CSP: `default-src 'self'; script-src 'self'`, `unsafe-inline` yok; panel betiği ve stili ayrı dosyalar | `test_security_headers_are_present` |
| DNS rebinding: başka bir sitenin kendi alan adını 127.0.0.1'e çevirip API'yi aynı kökenmiş gibi okuması | API yalnızca `api.allowed_hosts` içindeki Host adlarına cevap verir (varsayılan `127.0.0.1`, `localhost`, `::1`); diğerleri `400 HOST_NOT_ALLOWED`. Kontrol yönlendirmeden önce çalışır, her uç noktayı korur | `tests/integration/test_host_allow_list.py` |
| API üzerinden ayarları keyfi değiştirmek (eklentileri kapatmak, kural seti sürümünü değiştirmek, `window_seconds = 10^15`) | `config_overrides` yalnızca `api.allowed_overrides` listesindeki ayarları, listedeki `[min, max]` aralığında ve sayı olarak kabul eder; diğerleri kuyruğa girmeden `400 OVERRIDE_NOT_ALLOWED`. Liste yoksa hiçbir değişiklik kabul edilmez | `tests/integration/test_api_overrides.py` |
| Clickjacking | `X-Frame-Options: DENY` ve `frame-ancestors 'none'` | aynı test |
| MIME karıştırma | `X-Content-Type-Options: nosniff` | aynı test |
| Üçüncü taraf kaynak | Panel hiçbir harici origin'den dosya yüklemez (CDN yok, font yok) | `test_panel_loads_nothing_from_another_origin` |

**Bilinçli istisna:** FastAPI'nin `/docs` sayfası betiklerini bir CDN'den
yükler, bu yüzden sıkı CSP'den muaf tutuldu. Kapatmak isteyen için doğru yol
`/docs`'u üretimde devre dışı bırakmaktır.

**Kimin ne yapabileceği** artık anahtar rolleriyle sınırlanabilir (ADR-13).
Allow-list neyin okunabileceğini, roller kimin okuyup kimin analiz
başlatabileceğini sınırlar. Host kontrolü yalnızca tarayıcı üzerinden gelen DNS
rebinding'i keser; ağdaki bir makine Host başlığını istediği gibi yazabilir, bu
yüzden ağa açarken anahtarlar açık olmalı. **Hâlâ yok:** TLS. Anahtar ağda
açık metin gider; ağa açarken önüne TLS sonlandıran bir ters vekil konmalı.

---

## 5. Tekrarlanabilirlik bir güvenlik özelliğidir

Bir güvenlik bulgusunun denetlenebilmesi, aynı girdiyle aynı sonucu
üretebilmesine bağlıdır. Bu nedenle:

- Puanlamada **duvar saati yoktur**; referans zaman veriden türer veya `--now`
  ile verilir (ADR-6).
- Puanlama saf fonksiyondur; rastgelelik ve sözlük sırası sonuca giremez.
- Her çalıştırma, veri + konfigürasyon + kural seti + kod + taban çizgisi
  durumundan türeyen bir **parmak izi** taşır (ADR-7).
- Bir puan değiştiğinde `runs diff` farkın hangi bileşenden geldiğini söyler.

Pratikte bunun anlamı: "Bu bulgu neden 55 puan aldı?" ve "Bu puan geçen hafta
neden farklıydı?" sorularının cevabı tahmin değil, kayıttır.

---

## 6. Bilinen sınırlamalar

Teslim raporunda da açıkça belirtilenler:

1. **Kullanıcı hesabı ve TLS yok.** API anahtarları ve roller var (ADR-13) ama
   anahtarlar CLI ile dağıtılır, süresi dolmaz (elle iptal edilir) ve TLS
   olmadan ağda açık metin gider.
2. **Taban çizgisi öğrenmesi varsayılan kapalı.** Açıldığında tekrarlanabilirlik
   parmak izi üzerinden korunur ama öğrenme sonrası çalıştırma yeni bir çalıştırma
   sayılır (ADR-7).
3. **Tek süreç.** İş kuyruğu süreç içidir; yatay ölçekleme kapsam dışı (ADR-3).
4. **Tespit kalitesi ölçümü kendi senaryo kütüphanemize göredir.** F1 = 1.000
   değeri, kütüphanenin tavanıdır, gerçekliğin değil. Senaryoları da tespit
   mantığını da aynı kişi yazdı; bu yüzden kütüphaneye kasıtlı olarak üç
   zorlayıcı senaryo eklendi (bkz. `TEST_REPORT.md` bölüm 5).
5. ~~**Dosya yolu güveni.**~~ v0.5.0'da kapatıldı, bkz. bölüm 4.1. v0.4.0'a kadar
   API, isteğinde verilen herhangi bir yolu okuyordu. Web paneli eklenince bu
   kabul edilemez hale geldi: analistin açık tuttuğu herhangi bir sayfa artık
   formu tetikleyebilir.

---

## 7. Zafiyet bildirimi

Bu bir eğitim/challenge projesidir ve üretim kullanımı için tasarlanmamıştır.
Bir sorun fark ederseniz GitHub üzerinde issue açabilirsiniz.
