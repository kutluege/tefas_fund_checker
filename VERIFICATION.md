# Doğrulama Raporu — tefas_fund_checker v1 Denetimi

**Tarih:** 2026-07-24 · **Denetim kapsamı:** Tasarım sözleşmesine (21 madde) sadakat + 8 şüpheli bölge
**Yöntem:** Sentetik veri + birim testleri (52 test) + duman testi. **Hiçbir canlı TEFAS/SPK/EVDS isteği atılmadı.**

> **Dal notu:** Görev ADIM 5.1'de `audit/v1-verification` dalını istiyordu; bu oturumun
> sabit dal kuralı gereği tüm denetim **`claude/tefas-fund-checker-validation-cxvqh2`**
> dalına işlendi (her düzeltme ayrı commit, mesajlarda madde numaraları). İçerik ve
> commit disiplini dışında ADIM 5.1'e birebir uyulmuştur.

**Dokunulmayanlar (ADIM 4 sınırları):** `config.yaml` eşikleri, kara liste ve skor
ağırlıkları değiştirilmedi; mevcut test assert'leri gevşetilmedi; metodolojiye özellik
eklenmedi (tek istisna: görevle istenen `tools/export_shortlist_prices.py`); API anahtarı
commit'lenmedi (`evds.api_key` boş).

## ADIM 0 — Yapı kontrolü

Beklenen tüm dosyalar mevcut: `config.yaml`, `run_pipeline.py`, `requirements.txt`,
`README.md`, `src/{__init__,db,classify,ingest_tefas,ingest_evds,metrics,screen,redflags,report}.py`,
`tests/smoke_test.py`. ✓

## ADIM 1 — Duman testi

`python tests/smoke_test.py` kurulumdan hemen sonra, değişiklik yapılmadan GEÇTİ
(çıktı en altta). Denetim sırasında hiçbir assert gevşetilmedi; smoke test dosyasına dokunulmadı.

## ADIM 2 — Tasarım sözleşmesi kontrol listesi

Durum sözlüğü: **✓** = uyumlu bulundu · **✗→düzeltildi** = ihlal bulundu ve bu dalda düzeltildi.
Açık kalan ihlal yok. Satır numaraları düzeltme SONRASI koda aittir.

| No | Kontrol | Durum | Kanıt (dosya:satır) | Not |
|---|---|---|---|---|
| 1 | TL fiyat → USD (`TP.DK.USD.A`), kur hafta sonu ffill | ✓ | src/metrics.py:38-43 (ffill :41); config.yaml:21; src/ingest_evds.py:70-71 | Test: `test_metrics.py::test_usd_cevrimi_ve_hafta_sonu_ffill` |
| 2 | 12 aylık getiriler ay sonunda; pencere ~365 g; boşluk toleransı | ✓ | src/metrics.py:46-56 (`freq="ME"` :48, tolerans ≤10 g :54); config.yaml:35; src/metrics.py:92 | Testler: pencere sayısı, 17 günlük boşlukta pencere düşer, genç fon 0 pencere |
| 3 | Medyan, p10, en kötü, en iyi, pozitif pencere oranı | ✓ | src/metrics.py:135-139 | — |
| 4 | MaksDD DOLAR serisinde; düşüş/toparlanma süresi ayrı | ✓ | src/metrics.py:59-71 (USD çağrısı :116; dd_days :69; rec_days :70) | Toparlanmamış fonda `recovery_days=None` (testli) |
| 5 | Sortino: günlük USD; rf `(1+rf)^(1/252)-1`; yıllıklandırma 252 | ✓ | src/metrics.py:74-84 (rf_d :79; 252 :22,78,81); config.yaml:34 | Test naif `rf/252`'yi ayırt eden kurguyla doğruluyor |
| 6 | Stopaj %17,5 / "HİSSE SENEDİ YOĞUN" %0; net düzeltme sadece pozitif kazanca; basitleştirme README'de | ✓ | src/classify.py:111-113; src/metrics.py:120; config.yaml:25-30; README.md:69-71 | Kademeli iktisap oranları bilinçli basitleştirme — DOKUNULMADI |
| 7 | Sınıf medyanına göre fazla getiri + sınıf içi z-skor | ✓ | src/metrics.py:157-159 | Tek fonlu sınıfta z-skor NaN → bayrak düşmez (güvenli yön) |
| 8 | AUM sıçraması: 3 aylık (AUM büyümesi − fiyat büyümesi) | ✓ | src/metrics.py:166-180 (91 gün :174) | TL bazlı vekil; kur etkisi farkta yaklaşık sadeleşir |
| 9 | Çekirdek filtreleri + büyük-6 bonusu (+0.05, hard filtre değil) | ✗→düzeltildi | config.yaml:39-51; src/screen.py:94-118, :129-130 (bonus, filtre değil) | Substring eşleşmesi "OYAK PORTFÖY"e 'AK' bonusu veriyordu → tam kelime + İ/I katlama (`src/screen.py:26-36`) |
| 10 | Uydu filtreleri (sınıflar, yaş ≥3, AUM ≥3e8) | ✓ | config.yaml:54-57; src/screen.py:94-108 | Smoke: KCK (AUM) ve GNC (yaş) eleniyor |
| 11 | Kara liste HARD EXCLUSION her iki listede; izleme listesi elemez | ✗→düzeltildi | src/screen.py:26-36, :85-86, :97-98; config.yaml:64-71; src/screen.py:125 | **Kritik:** config `INVEO` (ASCII I) Türkçe `İNVEO` unvanını YAKALAMIYORDU (bypass); "HEDEF" kökü masum "HEDEFİM"i karalıyordu → düzeltildi, testli (`test_classify.py`, `test_screen_report.py::test_kara_liste_iki_listeden_de_eler`) |
| 12 | Bayraklar elemez; `manual_review=True` işaretler | ✓ | src/screen.py:121-126 (bayraklar filtre uygulamaz) | Smoke: OUT fonu en yüksek skorla listede + bayraklı; ek test: `test_bayrak_elemez_izleme_listesi` |
| 13 | Skor ağırlıkları config'ten; toplam 1.0 | ✗→düzeltildi | config.yaml:74-79 (toplam=1.0); src/screen.py:58-74 (yeni koruma); ağırlık kullanımı :44-56 | Toplam hiçbir yerde doğrulanmıyordu; config bozulursa skor sessizce çarpılırdı → açık hatayla durur (eşik DEĞİŞTİRİLMEDİ) |
| 14 | Her aşamada kalan fon sayısı huni tablosunda | ✓ | src/screen.py:92-114, :134; src/report.py:54-55, huni.csv :125 | — |
| 15 | Boş sonuç kümesinde çökme yok; kolonlar mevcut | ✗→düzeltildi | src/screen.py:82-86 (astype(bool)); testler: `test_screen_report.py::test_bos_sonuc_kumesi_cokertmez`, `::test_sifir_satirli_metrics_cokertmez` | 0 satırda `apply()` object dtype dönüyor; pandas 3 bunu maske değil kolon seçici sayıp kolonları düşürüyor → yaş filtresi KeyError ile çöküyordu |
| 16 | Rapor: huni, skor sıralı kısa listeler, manuel kuyruk, SPK, portföy tetikleyici | ✓ | src/report.py:54-82; sıralama src/screen.py:131 + src/report.py:32 | "(eşleşme yok)" iç kayıtları rapora sızmaz (report.py:75 `matched_name != ''`) |
| 17 | Düşüş bütçesi −%25; uydu bandı %20-35; bant ihlali uyarısı; dipnot kuralı | ✓ | src/report.py:99, :105-108, :111-115; config.yaml:82-85 | Test: `test_rapor_portfoy_tetikleyicileri` (BANT DIŞI + dipnot metni) |
| 18 | Tüm ham çekimler `pulled_at` damgalı; `universe_snapshots` arşivi | ✗→düzeltildi | src/db.py:23,36,43,49 (fx/cpi'ye eklendi), :107-110 (eski DB göçü); src/ingest_evds.py:52; src/ingest_tefas.py:71,112; universe: src/db.py:52-58 + src/ingest_tefas.py:125-141 | `fx`/`cpi` damgasızdı; şema + `ALTER TABLE ... IF NOT EXISTS` göçüyle veri kaybı olmadan tamamlandı (testli) |
| 19 | Ingest kesintiye dayanıklı; parça parça yazım | ✗→düzeltildi | src/ingest_tefas.py:43-56 (kind bazlı devam), :57-73 (90 günlük parça + anında yazım), :93-94 (ay-sonu 'yapıldı' kontrolü) | İki hata: (a) devam noktası GLOBAL `max(date)` idi → BYF'nin eksik geçmişi atlanıyordu; (b) hafta sonuna denk gelen ay sonları her çalıştırmada yeniden çekiliyordu. İkisi de testli |
| 20 | Nezaket beklemesi; hatada açık mesajla durma | ✗→düzeltildi | src/ingest_tefas.py:73, :103 (başarıda da bekleme — eskiden atlanıyordu); src/redflags.py:122; hata mesajları: src/ingest_tefas.py:60-64,116-119; src/ingest_evds.py:29,40,60-63; src/redflags.py:96-104 | Ek: SPK indeksi/PDF hatasında açık mesajla durur, sessiz geçmez |
| 21 | Config eşikleri kodda override edilmiyor | ✓ | Tüm eşik okumaları config'ten: src/screen.py:94-124; src/metrics.py:92-93; +0.05 bonusu (screen.py:130) sözleşme metninin kendisinde sabit | Koddaki diğer sabitler (min 120 gözlem, 60 getiri, 91 gün) uygulama detayı; hiçbir config eşiğini geçersiz kılmıyor. `_check_weights` artık config bozulmasını da yakalar |

## ADIM 3 — Şüpheli bölgeler: bulgular

| Bölge | Bulgu | Sonuç |
|---|---|---|
| `ingest_info` devam mantığı | **HATA DOĞRULANDI:** global `max(date)`, YAT bitmiş/BYF yarıda senaryosunda BYF'nin eksiğini atlıyordu | Kind bazına çevrildi (src/ingest_tefas.py:43-49); test eski kodda kırmızı, yeni kodda yeşil (`test_ingest_resume.py`) |
| `scan_bulletins` "(eşleşme yok)" | **HATA DOĞRULANDI:** kümülatif `new_hits` yüzünden eşleşmesiz bültenler işaretlenmiyor, her çalıştırmada yeniden taranıyordu | Bülten-başına sayaç (src/redflags.py:139-151); idempotens testli. Ek bulgular: `.lower()` Türkçe İ'de eşleşme kaçırıyordu; "tera" ⊂ "terapi" yanlış pozitifi → `_fold` + tam kelime (src/redflags.py:25-56) |
| `classify._norm` + kök eşleştirme | `_norm` Türkçe için DOĞRU (i→İ, ı→I; testli). **Kök eşleştirme HATALI:** "HEDEFİM" karalanıyor, "İNVEO" kaçıyor, "OYAK"a AK bonusu | `match_norm` + tam kelime eşleşmesi (src/classify.py:32-40, src/screen.py:26-36); sınır durumları testli |
| `extract_founder` | Tutarlı: "X PORTFÖY" kalıbı yakalanıyor; kalıba uymayanlarda ilk 2 kelime; None/boşta istisnasız "" | Hata yok; davranış test altına alındı (`test_classify.py`) |
| `_rolling_12m_returns` | Tolerans, genç fon pencere sayısı ve NaN yayılımı DOĞRU (atlanan pencere NaN sızdırmaz) | Hata yok; 5 birim testiyle belgelendi (`test_metrics.py`) |
| `ingest_evds` kolon sırası | **KIRILGANLIK DOĞRULANDI:** pozisyonel `fx.columns=[...]`, ek kolonda (UNIXTIME) patlar/yanlış kolonu kur sanabilir | Ada göre seçim + açık hata (src/ingest_evds.py:24-52); karışık sıra/ek kolon/eksik kolon testli |
| `db.upsert_df` | Çağrılar arası REPLACE doğru; tarih tipleri (str/date/Timestamp) tek DATE anahtarında birleşiyor. **Parti-İÇİ çift anahtarda hangi satırın kalacağı tanımsızdı** (denemede ilk satır kalıyordu) ve `key_cols` hiç kullanılmıyordu | `drop_duplicates(key_cols, keep="last")` ile deterministik "son kazanır" (src/db.py:118-124); 7 testle belgelendi (`test_db.py`) |
| `ingest_breakdown` ay sonu fallback | Geriye gitme sırası doğru (t → t-3, bulunca durur) ANCAK hafta sonu ay sonları 'yapıldı' sayılmayıp her çalıştırmada yeniden çekiliyordu; başarı yolunda nezaket beklemesi atlanıyordu | Her ikisi düzeltildi (src/ingest_tefas.py:88-124); Pazar ay sonu senaryosu testli |

## ADIM 5.4 — Final test çıktıları

`python tests/smoke_test.py` (dokunulmamış duman testi):

```
[metrics] 12 fon için metrikler hesaplandı ve yazıldı.
[report] Rapor yazıldı: /tmp/.../out/rapor_202607.md

=== HUNİ ===
     side                 stage  n_funds
     core                 evren       12
     core        sınıf filtresi        5
     core            kara liste        5
     core               yaş ≥ 3        5
     core           AUM ≥ 1e+09        5
     core       yeterli pencere        5
     core        maksDD ≥ -0.15        4
     core pozitif pencere oranı        4
satellite                 evren       12
satellite        sınıf filtresi        7
satellite            kara liste        6
satellite               yaş ≥ 3        5
satellite           AUM ≥ 3e+08        4
satellite       yeterli pencere        4

=== ÇEKİRDEK ===
fund_code         founder     fund_class  score
      YHS  ZİRAAT PORTFÖY  yabanci_hisse 0.8403
      EUB      AK PORTFÖY       eurobond 0.6405
      CDF GARANTİ PORTFÖY  serbest_doviz 0.6040
      ALT      İŞ PORTFÖY kiymetli_maden 0.3549

=== UYDU ===
fund_code                 founder    fund_class  score  manual_review
      OUT               X PORTFÖY   hisse_yogun 0.9550           True
      HY2 MARMARA CAPITAL PORTFÖY   hisse_yogun 0.3983          False
      HY1              AK PORTFÖY   hisse_yogun 0.1824          False
      SRB        İSTANBUL PORTFÖY serbest_hisse 0.0039          False

TÜM TESTLER GEÇTİ ✓
```

`pytest tests/ --ignore=tests/smoke_test.py` (denetimde eklenen 52 birim testi):

```
....................................................                     [100%]
52 passed in 3.02s
```

## Kalan riskler (düzeltilmeyen / bilinçli basitleştirmeler)

1. **Stopaj basitleştirmesi (bilinçli, dokunulmadı):** Oran unvandan çıkarılır; iktisap
   tarihine göre kademeli oranlar ve 27.03.2026 sonrası serbest fon istisna değişiklikleri
   modellenmez. README "Bilinen sınırlamalar"da belgeli; alım öncesi fon bazında teyit şart.
2. **Sortino payda konvansiyonu:** Aşağı yönlü sapma yalnızca aşağı-gün gözlemlerinin
   ortalamasıyla hesaplanıyor (src/metrics.py:80-81); "tam örneklem paydalı" alternatif
   konvansiyon da yaygındır. Tutarlı uygulanıyor; fonlar arası SIRALAMAYI pratikte etkilemez,
   metodoloji kararı olduğundan değiştirilmedi. Ayrıca config yorumundaki "Sortino (net)"
   ifadesine karşın Sortino brüt USD getirilerden hesaplanır (net düzeltme yalnızca
   son-12-ay getirisine uygulanır, src/metrics.py:120) — sözleşme #5 yalnız rf indirgeme +
   252'yi şart koştuğundan davranış korundu, fark burada belgelendi.
3. **Portföy düşüş tetikleyicisi tüm geçmişe bakar:** `max_dd_usd` fonun 5 yıllık
   geçmişindeki en kötü düşüştür; `holdings.buy_date` alanı okunmaz (alımdan-bu-yana düşüş
   hesaplanmaz). Tetikleyici bu haliyle muhafazakâr yönde hatalıdır (erken uyarır);
   alım-sonrası hassas takip v2 konusudur.
4. **Survivorship + 5 yıl pencere (bilinçli):** Kapanmış fonlar API'de görünmeyebilir;
   `universe_snapshots` yalnızca İLERİYE dönük arşivler. README'de belgeli.
5. **SPK tarayıcı gürültüsü:** "HEDEF" gibi kökler doğal Türkçe kelimelerle çakışır; tam
   kelime eşleşmesine rağmen isim-dışı "hedef" geçişleri eşleşme üretir (geri çağırma
   öncelikli tasarım — eşleşmeler manuel süzülür). PDF çıkarımı ayrışık (NFD) karakter
   döndürürse nadir kaçırma olabilir.
6. **Skorlar çalıştırmalar arası karşılaştırılamaz:** `_score` min-max normalizasyonu o
   günkü evrene bağıldır; skor mutlak kalite değil, gün-içi sıralamadır (tasarım gereği).
7. **`tools/export_shortlist_prices.py` boş kısa listede SQL hatası verir:** Görev "birebir
   bu mantık" dediği için korunmuştur; boş kısa listeyle dışa aktarım zaten anlamsızdır.
8. **Bağımlılık sürümleri sabitlenmemiş:** pandas 3.0 davranış değişikliği #15 çökmesini
   fiilen tetikledi (düzeltildi). Sürüm sabitleme/CI v2 önerisidir; metodolojiye dokunmadığı
   için bu denetimde requirements'a yalnızca `pytest` eklendi.

## v2 önerileri (yalnızca öneri — implementasyon YOK)

1. **KAP kısa-liste izleme modülü (görev notu):** Kısa listeye giren fonlar için
   kap.org.tr bildirim sorgusundan aylık portföy dağılım raporu (ilk-10 pozisyon),
   yönetici değişikliği ve izahname değişikliği bildirimlerini düşük hacimle çekip rapora
   "Katman-2 ön dolgu" bölümü eklemek; `manual_review` kuyruğuyla birleştirmek.
2. **Sürüm sabitleme + CI:** `requirements.txt`'e sürüm pinleri; GitHub Actions ile her
   push'ta `smoke_test` + `pytest` (ağ gerektirmedikleri için CI'da güvenle koşar).
3. **Alımdan-bu-yana düşüş tetikleyicisi:** `holdings.buy_date` kullanılarak portföy
   düşüş bütçesinin alım tarihinden itibaren USD bazında izlenmesi.
4. **`universe_snapshots` fark raporu:** Aylık raporda "evrenden çıkan/katılan fonlar"
   bölümü (kapanma/birleşme sinyali).
5. **Ağ dayanıklılığı:** TEFAS/EVDS çekimlerinde üstel geri çekilmeli sınırlı yeniden
   deneme (mevcut "açık mesajla dur + kaldığı yerden devam" davranışını koruyarak).
6. **Sortino konvansiyonunun config'te belgelenmesi** (payda seçimi + brüt/net notu).
