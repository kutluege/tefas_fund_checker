"""db.upsert_df davranış testleri (ADIM 3 şüpheli bölge 7).

INSERT OR REPLACE'in PK çakışmalarında beklenen 'güncelle' davranışı ve
str/date/Timestamp tarih tiplerinin tek DATE anahtarında birleşmesi.
"""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd

from src import db


def _con(tmp_path):
    return db.connect(str(tmp_path / "t.duckdb"))


def _fx_row(d, v):
    return pd.DataFrame({"date": [d], "usdtry": [v]})


def test_cagrilar_arasi_pk_cakismasi_gunceller(tmp_path):
    con = _con(tmp_path)
    db.upsert_df(con, "fx", _fx_row(date(2026, 7, 1), 41.0), ["date"])
    db.upsert_df(con, "fx", _fx_row(date(2026, 7, 1), 42.5), ["date"])
    rows = con.execute("SELECT * FROM fx").fetchall()
    assert len(rows) == 1 and rows[0][1] == 42.5, "aynı PK'de son yazım kazanmalı"
    con.close()


def test_parti_ici_cift_anahtar_deterministik_son_kazanir(tmp_path):
    """Aynı partide çift anahtar: tanımsız davranış yerine SON satır kalmalı."""
    con = _con(tmp_path)
    df = pd.DataFrame({"date": [date(2026, 7, 1)] * 3, "usdtry": [1.0, 2.0, 3.0]})
    n = db.upsert_df(con, "fx", df, ["date"])
    assert n == 1, "ayıklama sonrası yazılan satır sayısı dönmeli"
    rows = con.execute("SELECT * FROM fx").fetchall()
    assert len(rows) == 1 and rows[0][1] == 3.0
    con.close()


def test_tarih_tipleri_tek_anahtarda_birlesir(tmp_path):
    """str / datetime.date / pd.Timestamp aynı günü temsil ediyorsa tek satır olmalı."""
    con = _con(tmp_path)
    for d in ("2026-07-01", date(2026, 7, 1), pd.Timestamp("2026-07-01")):
        db.upsert_df(con, "fx", _fx_row(d, 41.0), ["date"])
    rows = con.execute("SELECT date, typeof(date) FROM fx").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == date(2026, 7, 1) and rows[0][1] == "DATE"
    con.close()


def test_karisik_tipli_tarih_kolonu(tmp_path):
    """Aynı partide date + str karışımı (object dtype) sorunsuz yazılmalı."""
    con = _con(tmp_path)
    df = pd.DataFrame({"date": [date(2026, 7, 1), "2026-07-02"], "usdtry": [1.0, 2.0]})
    db.upsert_df(con, "fx", df, ["date"])
    assert con.execute("SELECT count(*) FROM fx").fetchone()[0] == 2
    con.close()


def test_eski_semadaki_fx_cpi_goc_eder(tmp_path):
    """pulled_at'siz eski veritabanı connect() ile açılınca kolon eklenmeli (#18)."""
    import duckdb

    path = str(tmp_path / "old.duckdb")
    old = duckdb.connect(path)
    old.execute("CREATE TABLE fx (date DATE PRIMARY KEY, usdtry DOUBLE)")
    old.execute("CREATE TABLE cpi (date DATE PRIMARY KEY, tufe DOUBLE)")
    old.execute("INSERT INTO fx VALUES (DATE '2026-07-01', 41.0)")
    old.close()

    con = db.connect(path)
    cols = {r[0] for r in con.execute("DESCRIBE fx").fetchall()}
    assert "pulled_at" in cols, "mevcut DB'ye pulled_at göçü uygulanmalı"
    assert con.execute("SELECT count(*) FROM fx").fetchone()[0] == 1, "veri korunmalı"
    con.close()


def test_bos_ve_none_df(tmp_path):
    con = _con(tmp_path)
    assert db.upsert_df(con, "fx", None, ["date"]) == 0
    assert db.upsert_df(con, "fx", pd.DataFrame({"date": [], "usdtry": []}), ["date"]) == 0
    con.close()


def test_kompozit_anahtar_funds_info(tmp_path):
    """(fund_code, date) kompozit PK: farklı fon aynı gün çakışmaz, aynı fon güncellenir."""
    con = _con(tmp_path)

    def row(code, d, price):
        return pd.DataFrame({
            "fund_code": [code], "fund_name": ["X"], "date": [d], "price": [price],
            "shares_outstanding": [1.0], "investor_count": [1.0],
            "portfolio_size": [1.0], "kind": ["YAT"], "pulled_at": [datetime.now()],
        })

    db.upsert_df(con, "funds_info", row("AAA", date(2026, 7, 1), 10.0), ["fund_code", "date"])
    db.upsert_df(con, "funds_info", row("BBB", date(2026, 7, 1), 20.0), ["fund_code", "date"])
    db.upsert_df(con, "funds_info", row("AAA", date(2026, 7, 1), 11.0), ["fund_code", "date"])
    rows = dict(con.execute("SELECT fund_code, price FROM funds_info").fetchall())
    assert rows == {"AAA": 11.0, "BBB": 20.0}
    con.close()
