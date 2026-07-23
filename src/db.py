"""DuckDB şema ve bağlantı yönetimi.

Tüm ham veri çekim tarihi damgasıyla (pulled_at) saklanır; böylece
"gelecekte açıklanmış bilginin geçmişe sızması" (look-ahead) denetlenebilir
ve fon evreninin aylık fotoğrafları survivorship-bias arşivi oluşturur.
"""
from __future__ import annotations

import pathlib

import duckdb

SCHEMA = """
CREATE TABLE IF NOT EXISTS funds_info (
    fund_code VARCHAR,
    fund_name VARCHAR,
    date DATE,
    price DOUBLE,
    shares_outstanding DOUBLE,
    investor_count DOUBLE,
    portfolio_size DOUBLE,
    kind VARCHAR,
    pulled_at TIMESTAMP,
    PRIMARY KEY (fund_code, date)
);

CREATE TABLE IF NOT EXISTS funds_breakdown (
    fund_code VARCHAR,
    date DATE,
    payload JSON,          -- 50+ yüzde sütunu ham JSON olarak (şema esnekliği)
    stock_pct DOUBLE,
    eurobond_pct DOUBLE,
    foreign_stock_pct DOUBLE,
    precious_metals_pct DOUBLE,
    derivative_pct DOUBLE,
    pulled_at TIMESTAMP,
    PRIMARY KEY (fund_code, date)
);

CREATE TABLE IF NOT EXISTS fx (
    date DATE PRIMARY KEY,
    usdtry DOUBLE,
    pulled_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS cpi (
    date DATE PRIMARY KEY,
    tufe DOUBLE,
    pulled_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS universe_snapshots (
    snapshot_date DATE,
    fund_code VARCHAR,
    fund_name VARCHAR,
    kind VARCHAR,
    PRIMARY KEY (snapshot_date, fund_code)
);

CREATE TABLE IF NOT EXISTS spk_hits (
    bulletin VARCHAR,
    matched_name VARCHAR,
    keyword VARCHAR,
    context VARCHAR,
    found_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS metrics_summary (
    run_date DATE,
    fund_code VARCHAR,
    fund_name VARCHAR,
    fund_class VARCHAR,
    founder VARCHAR,
    tax_rate DOUBLE,
    first_date DATE,
    last_date DATE,
    age_years DOUBLE,
    aum_try DOUBLE,
    investor_count DOUBLE,
    n_windows INTEGER,
    r12_median_usd DOUBLE,
    r12_p10_usd DOUBLE,
    r12_worst_usd DOUBLE,
    r12_best_usd DOUBLE,
    r12_pct_positive DOUBLE,
    last_12m_usd DOUBLE,
    last_12m_usd_net DOUBLE,
    ann_vol_usd DOUBLE,
    downside_vol_usd DOUBLE,
    sortino_usd DOUBLE,
    max_dd_usd DOUBLE,
    dd_days INTEGER,
    recovery_days INTEGER,
    excess_vs_class DOUBLE,
    zscore_in_class DOUBLE,
    aum_spike_3m DOUBLE,
    PRIMARY KEY (run_date, fund_code)
);
"""


def connect(db_path: str) -> duckdb.DuckDBPyConnection:
    """Veritabanına bağlanır, şemayı garanti eder."""
    pathlib.Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(db_path)
    con.execute(SCHEMA)
    # Göç: pulled_at damgası sonradan eklendi (#18 "tüm ham çekimler damgalı");
    # CREATE TABLE IF NOT EXISTS mevcut veritabanlarına kolon eklemez.
    con.execute("ALTER TABLE fx ADD COLUMN IF NOT EXISTS pulled_at TIMESTAMP")
    con.execute("ALTER TABLE cpi ADD COLUMN IF NOT EXISTS pulled_at TIMESTAMP")
    return con


def upsert_df(con, table: str, df, key_cols: list[str]) -> int:
    """DataFrame'i PK çakışmalarını güncelleyerek tabloya yazar.

    Parti İÇİNDE tekrar eden anahtarlarda DuckDB'nin hangi satırı tutacağı
    tanımsızdır (denemede İLK satır kalıyordu) — "güncelle" semantiğiyle
    tutarlı olsun diye önce key_cols üzerinden ayıklanır: SON satır kazanır.
    """
    if df is None or len(df) == 0:
        return 0
    if key_cols:
        df = df.drop_duplicates(subset=key_cols, keep="last")
    con.register("_tmp_df", df)
    cols = ", ".join(df.columns)
    con.execute(
        f"INSERT OR REPLACE INTO {table} ({cols}) SELECT {cols} FROM _tmp_df"
    )
    con.unregister("_tmp_df")
    return len(df)
