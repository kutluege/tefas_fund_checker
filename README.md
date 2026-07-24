# Fon-Radar

Türkiye yatırım fonlarını **dolar bazında** tarayan, barbell (çekirdek-uydu)
stratejisi için kısa liste üreten ve aylık izleme raporu çıkaran kişisel
araştırma pipeline'ı.

> Bu araç yatırım tavsiyesi vermez; nicel bir ön eleme ve izleme sistemidir.
> Kısa listeye giren her fon için alım öncesi Katman-2 nitel inceleme
> (KAP portföy dağılım raporu, yönetici geçmişi, SPK bülten kontrolü,
> izahname) ZORUNLUDUR.

## Kurulum

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

1. **EVDS anahtarı al:** https://evds2.tcmb.gov.tr → üye ol → profil sayfasından
   API anahtarını kopyala → `config.yaml` → `evds.api_key` alanına yapıştır.
2. (Opsiyonel) `config.yaml` içindeki eşikleri gözden geçir — ama eşikler
   veri görülmeden dondurulmuştur; değiştireceksen gerekçesini not düş.

## Kullanım

```bash
python run_pipeline.py ingest    # İlk tam çekim ~1-2 saat (5 yıl, tüm evren).
                                 # Kesilirse tekrar çalıştır: kaldığı yerden devam eder.
python run_pipeline.py metrics   # Dolar bazlı metrikler (birkaç dakika)
python run_pipeline.py screen    # Filtre + skor + output/rapor_YYYYMM.md
python run_pipeline.py spk       # SPK bülten taraması (PDF indirir, önbellekler)
python run_pipeline.py all       # Hepsi sırayla
```

Aylık rutin: ayda bir `python run_pipeline.py all` → `output/rapor_YYYYMM.md` oku.

## Çıktılar

- `output/rapor_YYYYMM.md` — huni, kısa listeler, bayraklar, SPK eşleşmeleri,
  portföy tetikleyicileri
- `output/kisa_liste_cekirdek.csv`, `output/kisa_liste_uydu.csv`, `output/huni.csv`
- `output/fiyatlar_kisa_liste.csv` — `python tools/export_shortlist_prices.py` ile
  (kısa listedeki fonların TL fiyat + USD/TRY serileri; analiz ortağına yüklenir)
- `data/fonradar.duckdb` — tüm ham veri (tarih damgalı)

## Tasarım kararları (dondurulmuş — 23.07.2026)

| Karar | Değer |
|---|---|
| Ölçüm | Dolar bazlı, hareketli 12 aylık pencereler |
| Çekirdek sınıfları | serbest_doviz, eurobond, kiymetli_maden, yabanci_hisse |
| Uydu sınıfları | hisse_yogun, hisse, serbest_hisse (TEFAS'ta işlem şartı yapısal: evren TEFAS-only) |
| Uydu min. yaş | 3 yıl |
| Kara liste (hard exclusion) | Tera, Pardus, Hedef, Inveo, Beylerbeyi (SPK vakaları, 2024-2026) |
| Bayraklar | z-skor>3, AUM sıçraması, izleme listesi → elemez, manuel kuyruğa atar |
| Stopaj | %17,5 varsayılan; "HİSSE SENEDİ YOĞUN" unvanlı %0 |
| Portföy kuralı | Düşüş bütçesi -%25; uydu bandı %20-35; çekimler çekirdekten |

## Bilinen sınırlamalar (dürüstlük bölümü)

- **5 yıl geriye görüş:** TEFAS yeni API'sinin pratik sınırı. 5 yıldan eski
  rejimler (ör. 2018 kur şoku) analiz dışında — sonuçlar bu pencereyle sınırlı
  yorumlanmalı.
- **Survivorship bias:** Geçmişte kapanan fonlar API'de görünmeyebilir; tam
  geriye dönük düzeltme mümkün değil. `universe_snapshots` tablosu bugünden
  itibaren kapanış/birleşmeleri arşivleyerek İLERİYE dönük düzeltir.
- **Yoğunlaşma verisi sınıf bazında:** TEFAS dağılımı varlık sınıfı yüzdesi verir
  (hisse %, eurobond %...), tek hisse/ihraççı vermez. İlk-10 pozisyon yoğunlaşması
  için kısa listedeki fonların KAP aylık portföy dağılım raporlarına bakılmalı
  (manuel Katman-2 adımı).
- **Stopaj basitleştirmesi:** Oran unvandan çıkarılır; iktisap tarihine göre
  kademeli oranlar ve 27.03.2026 sonrası serbest fon istisna değişiklikleri
  fon bazında alım öncesi teyit edilmeli.
- **SPK tarayıcı kırılganlığı:** spk.gov.tr HTML yapısı değişirse `spk` adımı
  açık hata verir (sessizce geçmez); adresi elle kontrol edin.
- **KAP izleme manuel:** Yönetici değişikliği/izahname değişikliği bildirimleri
  için kap.org.tr/tr/bildirim-sorgu üzerinden kısa listedeki fonlar elle izlenmeli
  (resmi KAP API'si kurumsal sözleşme gerektiriyor).
- **Nezaket:** TEFAS/SPK'ya düşük hacimli, beklemeli istekler atılır; veri
  yalnızca kişisel analiz içindir, yeniden dağıtılmamalıdır.

## Dizin yapısı

```
fon-radar/
├── config.yaml          # Dondurulmuş eşikler, kara liste, portföy kuralları
├── run_pipeline.py      # CLI
├── requirements.txt
├── SONRAKI_ADIMLAR.md   # Teknik olmayan kullanıcı için sıralı kılavuz
├── VERIFICATION.md      # v1 doğrulama denetimi raporu (kontrol listesi + kanıtlar)
├── src/
│   ├── db.py            # DuckDB şema
│   ├── classify.py      # Fon türü + kurucu PYŞ + stopaj sınıflandırması
│   ├── ingest_tefas.py  # Fiyat, dağılım, evren fotoğrafı
│   ├── ingest_evds.py   # USD/TRY + TÜFE
│   ├── metrics.py       # Dolar bazlı metrik motoru
│   ├── screen.py        # Filtreler + skorlama + huni
│   ├── redflags.py      # SPK bülten tarayıcı
│   └── report.py        # Aylık Markdown rapor
├── tools/
│   └── export_shortlist_prices.py  # Kısa liste fiyat serilerini CSV'ye aktarır
├── tests/
│   ├── smoke_test.py    # Sentetik veriyle uçtan uca doğrulama (ağ gerektirmez)
│   └── test_*.py        # Birim testleri (pytest; tümü ağ gerektirmez)
├── data/                # DuckDB + SPK PDF önbelleği (git'e koyma)
└── output/              # Raporlar ve CSV'ler
```

Testleri çalıştırma: `python tests/smoke_test.py` ve `pytest tests/`
