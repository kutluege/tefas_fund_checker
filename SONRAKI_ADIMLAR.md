# Bundan Sonra Ne Yapacağım? — Basit Kılavuz

Bu kılavuz, denetimi tamamlanmış sistemi ilk kez çalıştıracak kullanıcı içindir.
Adımları sırayla uygula; her komutu olduğu gibi kopyala-yapıştır.

## 1. EVDS anahtarı al (5 dakika, ücretsiz)

1. Tarayıcıda aç: **https://evds2.tcmb.gov.tr**
2. Üye ol ve giriş yap.
3. Profil sayfandaki **API anahtarını** kopyala.
4. `config.yaml` dosyasını aç, `evds:` bölümündeki `api_key: ""` alanına yapıştır:

```yaml
evds:
  api_key: "BURAYA_ANAHTARIN"
```

Not: Anahtar kişiseldir; bu dosyayı kimseyle paylaşma, internete yükleme.

## 2. Kurulum (bir kez)

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
```

Windows'ta ikinci parça: `.venv\Scripts\activate`

Kurulumun sağlıklı olduğunu görmek istersen (internet gerekmez):

```bash
python tests/smoke_test.py
```

Sonunda `TÜM TESTLER GEÇTİ ✓` yazmalı.

## 3. İlk tam veri çekimi

```bash
python run_pipeline.py all
```

- İlk çekim **1-2 saat** sürebilir (5 yıllık geçmiş, tüm fon evreni, nazik bekleme ile).
- Bilgisayar kapanır, internet kesilir, hata verirse: **aynı komutu tekrar çalıştır.**
  Kaldığı yerden devam eder (fiyatlar ve dağılımlar veri türü bazında ayrı ayrı sürer;
  hiçbir şey baştan çekilmez).

## 4. Çıktıları kontrol et

`output/` klasöründe `rapor_YYYYMM.md` dosyasını aç (ör. `rapor_202607.md`).

- **Huni tablosuna** bak: çekirdekte ve uyduda kaç fon kaldı?
- Sayılar 0 ise bir şeyler ters demektir (rapor yine üretilir, çökmez) — huninin hangi
  satırında sıfırlandığına bak.

## 5. Kısa liste fiyat serilerini dışa aktar

```bash
python tools/export_shortlist_prices.py
```

Bu, `output/fiyatlar_kisa_liste.csv` dosyasını üretir.

## 6. Dört dosyayı analiz ortağına yükle

Claude sohbetine şu 4 dosyayı yükle:

1. `output/rapor_YYYYMM.md`
2. `output/kisa_liste_cekirdek.csv`
3. `output/kisa_liste_uydu.csv`
4. `output/fiyatlar_kisa_liste.csv`

Korelasyon analizi, ağırlık önerisi ve düşüş simülasyonu orada yapılacak.

## 7. Alım ÖNCESİ Katman-2 kontrolü (atlanamaz)

Taslak portföy netleşince, **her aday fon için** almadan önce:

- KAP'ta aylık **portföy dağılım raporu** (ilk 10 pozisyon ne?)
- **Fon yöneticisi geçmişi** (kim, ne zamandır, önceki fonları?)
- Son **SPK bültenleri** (ceza/tedbir var mı?)
- **İzahname** (strateji beklediğin gibi mi?)

Kural: Raporda `manual_review=True` işaretli hiçbir fon bu kontrol yapılmadan ALINMAZ.
(Bu işaret fonu elemez; "önce insan baksın" demektir.)

## 8. Alım sonrası: portföyünü config'e işle

`config.yaml` → `portfolio.holdings` bölümünü doldur:

```yaml
portfolio:
  holdings:
    - {code: "ABC", weight: 0.40, buy_date: "2026-08-01"}
    - {code: "DEF", weight: 0.35, buy_date: "2026-08-01"}
    - {code: "GHI", weight: 0.25, buy_date: "2026-08-01"}
```

## 9. Aylık rutin (10 dakika)

Ayda bir:

```bash
python run_pipeline.py all
```

Sonra rapordaki **"Portföy tetikleyici kontrolü"** bölümünü oku.

Kurallar:
- Fon değişimi **yalnızca tetikleyicilerle** (yönetici değişimi, SPK olayı, düşüş eşiği,
  strateji sapması, bant ihlali). Getiri sıralaması tek başına satış nedeni DEĞİLDİR.
- **Çekimler daima çekirdekten** yapılır.
- Uydu toplam ağırlığı **%20-35 bandının** dışına çıkarsa rebalancing değerlendir
  (rapor uyarır).

## 10. Hatırlatma

Bu sistem **yatırım tavsiyesi değildir**; nicel bir ön eleme ve izleme aracıdır.
Nihai alım-satım kararı ve vergi/stopaj teyidi (fonun alış tarihine ve güncel mevzuata
göre) kullanıcıya aittir.
