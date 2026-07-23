"""Sentetik veriyle uçtan uca duman testi — ağ bağlantısı GEREKTİRMEZ.

Sahte fon evreni + kur serisi üretir, metrics → screen → report zincirini
çalıştırır ve temel beklentileri doğrular:
- Kara listedeki kurucu (TERA) uydu listesinde YOK
- Çekirdek maksDD filtresi çalışıyor
- Outlier fon bayraklanıyor ama elenmiyor
- Rapor dosyası üretiliyor
Çalıştırma:  python tests/smoke_test.py
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from datetime import datetime

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src import db  # noqa: E402
from src.metrics import compute_metrics  # noqa: E402
from src.report import build_report  # noqa: E402
from src.screen import run_screens  # noqa: E402

rng = np.random.default_rng(42)


def make_nav(days, mu_d, sig_d, start=10.0):
    r = rng.normal(mu_d, sig_d, days)
    return start * np.cumprod(1 + r)


def main():
    tmp = pathlib.Path(tempfile.mkdtemp())
    cfg = yaml.safe_load(open(pathlib.Path(__file__).parents[1] / "config.yaml", encoding="utf-8"))
    cfg["db_path"] = str(tmp / "test.duckdb")
    cfg["output_dir"] = str(tmp / "out")
    con = db.connect(cfg["db_path"])

    dates = pd.bdate_range("2021-08-01", "2026-07-20")
    n = len(dates)
    # TL %30/yıl değer kaybeden kur
    usdtry = 9.0 * np.cumprod(1 + rng.normal(0.30 / 252, 0.004, n))
    db.upsert_df(con, "fx", pd.DataFrame({"date": dates.date, "usdtry": usdtry}), ["date"])

    funds = [
        # (kod, ad, günlük mu, sigma, AUM) — USD_LINKED setindekiler dolar bazında üretilir
        ("CDF", "GARANTİ PORTFÖY BİRİNCİ SERBEST (DÖVİZ) FON", 0.06/252, 0.0012, 5e9),
        ("EUB", "AK PORTFÖY EUROBOND BORÇLANMA ARAÇLARI FONU", 0.07/252, 0.0020, 3e9),
        ("ALT", "İŞ PORTFÖY ALTIN FONU", 0.12/252, 0.0060, 8e9),
        ("YHS", "ZİRAAT PORTFÖY YABANCI HİSSE SENEDİ FONU", 0.10/252, 0.0055, 2e9),
        ("HY1", "AK PORTFÖY HİSSE SENEDİ FONU (HİSSE SENEDİ YOĞUN FON)", 0.55/252, 0.022, 4e9),
        ("HY2", "MARMARA CAPITAL PORTFÖY HİSSE SENEDİ FONU (HİSSE SENEDİ YOĞUN FON)", 0.50/252, 0.025, 1e9),
        ("SRB", "İSTANBUL PORTFÖY HİSSE SENEDİ SERBEST FON", 0.60/252, 0.028, 6e8),
        ("TRX", "TERA PORTFÖY BİRİNCİ HİSSE SENEDİ SERBEST FON", 1.80/252, 0.030, 9e8),  # kara liste
        ("OUT", "X PORTFÖY UÇUK HİSSE SENEDİ FONU (HİSSE SENEDİ YOĞUN FON)", 2.30/252, 0.018, 5e8),  # outlier
        ("KCK", "Y PORTFÖY MİNİK HİSSE SENEDİ FONU (HİSSE SENEDİ YOĞUN FON)", 0.55/252, 0.022, 1e6),  # AUM altı
        ("GNC", "Z PORTFÖY YENİ HİSSE SENEDİ FONU (HİSSE SENEDİ YOĞUN FON)", 0.55/252, 0.022, 9e8),  # 1.5 yaş
        ("VOL", "W PORTFÖY ÇOK OYNAK EUROBOND FONU", 0.30/252, 0.030, 2e9),  # çekirdek DD ihlali
    ]
    USD_LINKED = {"CDF", "EUB", "ALT", "YHS"}
    rows = []
    now = datetime.now()
    for code, name, mu, sig, aum in funds:
        d = dates if code != "GNC" else dates[-380:]
        nav = make_nav(len(d), mu, sig)
        if code in USD_LINKED:  # dolar bazlı seyir x kur = TL fiyat
            nav = nav * usdtry[-len(d):] / usdtry[-len(d)]
        aum_series = aum * nav / nav[0]
        if code == "OUT":  # performans sonrası ani para girişi simülasyonu
            aum_series[-60:] *= 4
        rows.append(pd.DataFrame({
            "fund_code": code, "fund_name": name, "date": d.date, "price": nav,
            "shares_outstanding": 1e6, "investor_count": max(200, aum/1e6),
            "portfolio_size": aum_series, "kind": "YAT", "pulled_at": now,
        }))
    db.upsert_df(con, "funds_info", pd.concat(rows), ["fund_code", "date"])

    m = compute_metrics(con, cfg)
    s = run_screens(m, cfg)
    path = build_report(con, cfg, s, cfg["output_dir"])

    core, sat = s["core"], s["satellite"]
    assert "TRX" not in set(sat["fund_code"]), "KARA LİSTE ÇALIŞMADI!"
    assert "KCK" not in set(sat["fund_code"]), "AUM filtresi çalışmadı!"
    assert "GNC" not in set(sat["fund_code"]), "Yaş filtresi çalışmadı!"
    assert "VOL" not in set(core["fund_code"]), "Çekirdek maksDD filtresi çalışmadı!"
    out_row = sat[sat["fund_code"] == "OUT"]
    assert len(out_row) == 1 and bool(out_row["manual_review"].iloc[0]), \
        "Outlier bayraklanmalıydı (ama elenmemeli)!"
    assert pathlib.Path(path).exists(), "Rapor üretilmedi!"

    print("\n=== HUNİ ===");    print(s["funnel"].to_string(index=False))
    print("\n=== ÇEKİRDEK ==="); print(core[["fund_code", "founder", "fund_class", "score"]].to_string(index=False))
    print("\n=== UYDU ===");     print(sat[["fund_code", "founder", "fund_class", "score", "manual_review"]].to_string(index=False))
    print(f"\nTÜM TESTLER GEÇTİ ✓  Rapor: {path}")


if __name__ == "__main__":
    main()
