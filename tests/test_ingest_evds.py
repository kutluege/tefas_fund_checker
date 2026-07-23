"""EVDS ingest testleri — ağ GEREKTİRMEZ (sahte evdsAPI).

ADIM 3 şüpheli bölge 6: dönüş DataFrame'inde kolon SIRASINA güvenilerek
yeniden adlandırma yapılıyordu (fx.columns = [...]). EVDS ek kolon
(UNIXTIME vb.) döndürdüğünde ya patlar ya da yanlış kolon sessizce kur
sanılırdı. Düzeltme: ada göre seçim + açık hata mesajı.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

import evds as evds_pkg

from src import db
from src.ingest_evds import _tidy, ingest_fx_cpi


class FakeEvdsAPI:
    """evds.evdsAPI yerine geçer; kolonları karışık sırada ve fazladan döndürür."""

    def __init__(self, key):
        self.key = key

    def get_data(self, series, startdate=None, enddate=None, **kw):
        if series == ["TP.DK.USD.A"]:
            return pd.DataFrame({
                "UNIXTIME": [1_780_000_000, 1_780_086_400],
                "TP_DK_USD_A": ["41.20", "41.55"],       # string gelebilir
                "Tarih": ["01-07-2026", "02-07-2026"],
            })
        if series == ["TP.FG.J0"]:
            return pd.DataFrame({
                "Tarih": ["2026-6", "2026-7"],
                "TP_FG_J0": [3050.4, 3121.9],
                "UNIXTIME": [1, 2],
            })
        raise AssertionError(f"beklenmeyen seri: {series}")


CFG = {
    "evds": {"api_key": "TESTKEY", "usdtry_series": "TP.DK.USD.A",
             "cpi_series": "TP.FG.J0"},
    "ingest": {"lookback_years": 5},
}


def test_kolon_adiyla_secim(tmp_path, monkeypatch):
    """Karışık sıra + UNIXTIME ek kolonu varken doğru kolonlar seçilmeli."""
    monkeypatch.setattr(evds_pkg, "evdsAPI", FakeEvdsAPI)
    con = db.connect(str(tmp_path / "t.duckdb"))
    ingest_fx_cpi(con, CFG)

    fx = dict(con.execute("SELECT date, usdtry FROM fx ORDER BY date").fetchall())
    assert fx == {date(2026, 7, 1): 41.20, date(2026, 7, 2): 41.55}
    cpi = con.execute("SELECT date, tufe FROM cpi ORDER BY date").fetchall()
    assert [r[1] for r in cpi] == [3050.4, 3121.9]
    stamps = con.execute(
        "SELECT count(*) FROM fx WHERE pulled_at IS NULL"
    ).fetchone()[0]
    assert stamps == 0, "ham çekimler pulled_at damgalı olmalı (#18)"
    con.close()


def test_seri_kolonu_yoksa_acik_hata():
    raw = pd.DataFrame({"Tarih": ["01-07-2026"], "BASKA_SERI": [1.0]})
    with pytest.raises(SystemExit, match="TP.DK.USD.A"):
        _tidy(raw, "TP.DK.USD.A", "usdtry")


def test_tarih_kolonu_yoksa_acik_hata():
    raw = pd.DataFrame({"TP_DK_USD_A": [1.0]})
    with pytest.raises(SystemExit, match="tarih kolonu"):
        _tidy(raw, "TP.DK.USD.A", "usdtry")


def test_bozuk_degerler_ayiklanir():
    raw = pd.DataFrame({
        "Tarih": ["01-07-2026", "02-07-2026", "kötü"],
        "TP_DK_USD_A": ["41.2", None, "41.9"],
    })
    out = _tidy(raw, "TP.DK.USD.A", "usdtry")
    assert len(out) == 1 and out.iloc[0]["usdtry"] == 41.2


def test_anahtar_yoksa_sistemden_cikis(tmp_path):
    con = db.connect(str(tmp_path / "t.duckdb"))
    with pytest.raises(SystemExit, match="api_key"):
        ingest_fx_cpi(con, {"evds": {"api_key": ""}, "ingest": {"lookback_years": 5}})
    con.close()
