"""Kısa listedeki fonların TL fiyat + USD/TRY serilerini tek CSV'ye aktarır.

Metodolojiyi değiştirmeyen dışa aktarma aracı: `screen` adımının ürettiği
kısa liste CSV'lerini okur, DuckDB'den fiyat/kur serilerini çeker.
Korelasyon, ağırlık önerisi ve düşüş simülasyonu analiz ortağında yapılır.

Çalıştırma (repo kökünden, `screen` adımı sonrası):
    python tools/export_shortlist_prices.py
Çıktı: output/fiyatlar_kisa_liste.csv
"""
import duckdb, pandas as pd
codes = pd.concat([
    pd.read_csv("output/kisa_liste_cekirdek.csv"),
    pd.read_csv("output/kisa_liste_uydu.csv"),
])["fund_code"].unique().tolist()
con = duckdb.connect("data/fonradar.duckdb")
con.execute(f"""
COPY (SELECT i.fund_code, i.date, i.price, f.usdtry
      FROM funds_info i JOIN fx f USING(date)
      WHERE i.fund_code IN ({",".join("'"+c+"'" for c in codes)})
      ORDER BY i.fund_code, i.date)
TO 'output/fiyatlar_kisa_liste.csv' (HEADER)
""")
print(f"{len(codes)} fonun serisi yazıldı.")
