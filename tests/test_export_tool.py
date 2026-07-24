"""tools/export_shortlist_prices.py — repo yollarıyla sentetik veri üzerinde
uçtan uca çalıştığını doğrular (ADIM 5.5). Ağ GEREKTİRMEZ.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys
from datetime import date, datetime, timedelta

import pandas as pd

from src import db

REPO = pathlib.Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "export_shortlist_prices.py"


def test_kisa_liste_fiyat_aktarimi(tmp_path):
    # Repo yerleşimini tmp altında kur: data/fonradar.duckdb + output/*.csv
    (tmp_path / "output").mkdir()
    con = db.connect(str(tmp_path / "data" / "fonradar.duckdb"))

    days = [date(2026, 7, 1) + timedelta(days=i) for i in range(3)]
    info = pd.concat([
        pd.DataFrame({
            "fund_code": code, "fund_name": f"{code} FONU", "date": days,
            "price": [10.0 + i for i in range(3)], "shares_outstanding": 1.0,
            "investor_count": 1.0, "portfolio_size": 1.0, "kind": "YAT",
            "pulled_at": datetime.now(),
        })
        for code in ("AAA", "BBB", "CCC")   # CCC kısa listede DEĞİL
    ])
    db.upsert_df(con, "funds_info", info, ["fund_code", "date"])
    db.upsert_df(con, "fx", pd.DataFrame({"date": days, "usdtry": [41.0, 41.1, 41.2]}),
                 ["date"])
    con.close()

    pd.DataFrame({"fund_code": ["AAA"], "score": [0.9]}).to_csv(
        tmp_path / "output" / "kisa_liste_cekirdek.csv", index=False)
    pd.DataFrame({"fund_code": ["BBB"], "score": [0.8]}).to_csv(
        tmp_path / "output" / "kisa_liste_uydu.csv", index=False)

    proc = subprocess.run([sys.executable, str(TOOL)], cwd=tmp_path,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    assert "2 fonun serisi yazıldı" in proc.stdout

    out = pd.read_csv(tmp_path / "output" / "fiyatlar_kisa_liste.csv")
    assert list(out.columns) == ["fund_code", "date", "price", "usdtry"]
    assert set(out["fund_code"]) == {"AAA", "BBB"}, "kısa liste dışındaki fon (CCC) yazılmamalı"
    assert len(out) == 6, "fon başına 3 gün, kur ile birleşik"
    assert sorted(out["usdtry"].unique()) == [41.0, 41.1, 41.2]
