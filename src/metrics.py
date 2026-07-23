"""Dolar bazlı metrik motoru.

Her fon için:
- TL fiyat serisi → USD seriye çevrilir (forward-fill'li USD/TRY ile)
- Hareketli 12 aylık USD getiri dağılımı (her ay sonunda örneklenir)
- Maksimum düşüş, düşüş ve toparlanma süreleri (USD)
- Yıllıklandırılmış volatilite, aşağı yönlü volatilite, Sortino (USD, net)
- Kategori medyanına göre fazla getiri ve kategori içi z-skor (outlier bayrağı)
- AUM sıçrama bayrağı: 3 aylık AUM büyümesi - fiyat büyümesi (akım vekili)
- Stopaj sonrası net son-12-ay getirisi
"""
from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pandas as pd

from .classify import classify_fund, extract_founder, tax_rate
from .db import upsert_df

TRADING_DAYS = 252


def _load_frames(con):
    px = con.execute(
        "SELECT fund_code, fund_name, date, price, portfolio_size, investor_count "
        "FROM funds_info ORDER BY fund_code, date"
    ).df()
    fx = con.execute("SELECT date, usdtry FROM fx ORDER BY date").df()
    bd = con.execute(
        "SELECT fund_code, date, stock_pct, eurobond_pct, foreign_stock_pct, "
        "precious_metals_pct, derivative_pct, payload FROM funds_breakdown"
    ).df()
    return px, fx, bd


def _usd_series(g: pd.DataFrame, fx: pd.Series) -> pd.Series:
    s = g.set_index("date")["price"].astype(float)
    s.index = pd.to_datetime(s.index)
    rate = fx.reindex(s.index.union(fx.index)).ffill().reindex(s.index)
    usd = (s / rate).dropna()
    return usd[usd > 0]


def _rolling_12m_returns(usd: pd.Series, window_days: int) -> pd.Series:
    """Her ay sonunda, geriye dönük ~365 günlük USD getirisi."""
    idx = pd.date_range(usd.index.min(), usd.index.max(), freq="ME")
    out = {}
    for t in idx:
        t0 = t - pd.Timedelta(days=window_days)
        past = usd.loc[:t0]
        now = usd.loc[:t]
        if len(past) and len(now) and (t0 - past.index[-1]).days <= 10:
            out[t] = now.iloc[-1] / past.iloc[-1] - 1.0
    return pd.Series(out, dtype=float)


def _max_drawdown(usd: pd.Series):
    cummax = usd.cummax()
    dd = usd / cummax - 1.0
    if dd.empty:
        return np.nan, None, None
    trough_t = dd.idxmin()
    max_dd = float(dd.min())
    peak_t = usd.loc[:trough_t].idxmax()
    rec = usd.loc[trough_t:]
    rec_t = rec[rec >= usd.loc[peak_t]].index.min() if len(rec) else None
    dd_days = int((trough_t - peak_t).days)
    rec_days = int((rec_t - trough_t).days) if rec_t is not None and not pd.isna(rec_t) else None
    return max_dd, dd_days, rec_days


def _sortino(usd: pd.Series, rf_annual: float) -> tuple[float, float, float]:
    r = usd.pct_change().dropna()
    if len(r) < 60:
        return np.nan, np.nan, np.nan
    ann_vol = float(r.std() * np.sqrt(TRADING_DAYS))
    rf_d = (1 + rf_annual) ** (1 / TRADING_DAYS) - 1
    downside = r[r < rf_d] - rf_d
    dvol = float(np.sqrt((downside**2).mean()) * np.sqrt(TRADING_DAYS)) if len(downside) else np.nan
    mean_ann = float((1 + r.mean()) ** TRADING_DAYS - 1)
    sortino = (mean_ann - rf_annual) / dvol if dvol and dvol > 0 else np.nan
    return ann_vol, dvol, sortino


def compute_metrics(con, cfg) -> pd.DataFrame:
    px, fx, bd = _load_frames(con)
    if px.empty or fx.empty:
        raise SystemExit("funds_info veya fx boş — önce ingest adımlarını çalıştırın.")
    fx_s = fx.set_index(pd.to_datetime(fx["date"]))["usdtry"].astype(float)
    win = int(cfg["metrics"]["rolling_window_days"])
    rf = float(cfg["metrics"]["usd_risk_free"])

    # Son dağılım satırı (sınıflandırma yardımcısı)
    last_bd = {}
    if len(bd):
        bd2 = bd.sort_values("date").groupby("fund_code").tail(1)
        for _, row in bd2.iterrows():
            d = {k: row.get(k) for k in ("stock_pct", "eurobond_pct",
                                         "foreign_stock_pct", "precious_metals_pct")}
            try:
                import json as _json
                d.update(_json.loads(row["payload"]) if row.get("payload") else {})
            except Exception:  # noqa: BLE001
                pass
            last_bd[row["fund_code"]] = d

    rows = []
    for code, g in px.groupby("fund_code"):
        name = g["fund_name"].iloc[-1]
        usd = _usd_series(g, fx_s)
        if len(usd) < 120:
            continue
        r12 = _rolling_12m_returns(usd, win)
        max_dd, dd_days, rec_days = _max_drawdown(usd)
        ann_vol, dvol, sortino = _sortino(usd, rf)
        t_rate = tax_rate(name, cfg["tax"])
        last12 = r12.iloc[-1] if len(r12) else np.nan
        last12_net = last12 * (1 - t_rate) if pd.notna(last12) and last12 > 0 else last12
        first_d, last_d = usd.index.min().date(), usd.index.max().date()
        rows.append({
            "run_date": date.today(),
            "fund_code": code,
            "fund_name": name,
            "fund_class": classify_fund(name, last_bd.get(code)),
            "founder": extract_founder(name),
            "tax_rate": t_rate,
            "first_date": first_d,
            "last_date": last_d,
            "age_years": round((last_d - first_d).days / 365.25, 2),
            "aum_try": float(g["portfolio_size"].iloc[-1] or np.nan),
            "investor_count": float(g["investor_count"].iloc[-1] or np.nan),
            "n_windows": int(len(r12)),
            "r12_median_usd": float(r12.median()) if len(r12) else np.nan,
            "r12_p10_usd": float(r12.quantile(0.10)) if len(r12) else np.nan,
            "r12_worst_usd": float(r12.min()) if len(r12) else np.nan,
            "r12_best_usd": float(r12.max()) if len(r12) else np.nan,
            "r12_pct_positive": float((r12 > 0).mean()) if len(r12) else np.nan,
            "last_12m_usd": float(last12) if pd.notna(last12) else np.nan,
            "last_12m_usd_net": float(last12_net) if pd.notna(last12_net) else np.nan,
            "ann_vol_usd": ann_vol,
            "downside_vol_usd": dvol,
            "sortino_usd": sortino,
            "max_dd_usd": max_dd,
            "dd_days": dd_days,
            "recovery_days": rec_days,
            # AUM sıçraması: son 3 ayda AUM büyümesi - fiyat büyümesi
            "aum_spike_3m": _aum_spike(g, usd),
        })

    df = pd.DataFrame(rows)
    if df.empty:
        raise SystemExit("Hiçbir fon için yeterli veri yok.")

    # Kategori kıyasları
    df["excess_vs_class"] = df["last_12m_usd"] - df.groupby("fund_class")["last_12m_usd"].transform("median")
    grp = df.groupby("fund_class")["last_12m_usd"]
    df["zscore_in_class"] = (df["last_12m_usd"] - grp.transform("mean")) / grp.transform("std")

    upsert_df(con, "metrics_summary", df, ["run_date", "fund_code"])
    print(f"[metrics] {len(df)} fon için metrikler hesaplandı ve yazıldı.")
    return df


def _aum_spike(g: pd.DataFrame, usd: pd.Series) -> float:
    """3 aylık (AUM büyümesi - fiyat büyümesi). >2.0 ise güçlü para girişi işareti."""
    gg = g.dropna(subset=["portfolio_size"]).copy()
    if len(gg) < 70:
        return np.nan
    gg["date"] = pd.to_datetime(gg["date"])
    gg = gg.set_index("date").sort_index()
    t1 = gg.index.max()
    t0 = t1 - pd.Timedelta(days=91)
    past = gg.loc[:t0]
    if past.empty:
        return np.nan
    aum_g = gg["portfolio_size"].iloc[-1] / past["portfolio_size"].iloc[-1] - 1
    px_g = gg["price"].iloc[-1] / past["price"].iloc[-1] - 1
    return float(aum_g - px_g)
