"""TCMB EVDS'den USD/TRY kuru ve TÜFE endeksi çekimi.

Anahtar: evds2.tcmb.gov.tr üyeliğiyle ücretsiz alınır → config.yaml/evds.api_key.
`evds` paketi (fatihmete) tarihleri GG-AA-YYYY formatında bekler.
Hafta sonu/tatil günleri kur boş döner; metrik motoru forward-fill yapar.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from .db import upsert_df


def _ddmmyyyy(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def _col_key(c) -> str:
    return str(c).strip().upper().replace(".", "_").replace("-", "_")


def _pick_date_col(df: pd.DataFrame) -> str:
    """Tarih kolonunu ADIYLA bulur (kolon sırasına güvenilmez)."""
    for c in df.columns:
        if _col_key(c) in ("TARIH", "TARİH", "DATE"):
            return c
    raise SystemExit(f"EVDS dönüşünde tarih kolonu bulunamadı; gelen kolonlar: {list(df.columns)}")


def _pick_series_col(df: pd.DataFrame, series_code: str) -> str:
    """Seri kolonunu ADIYLA bulur: EVDS 'TP.DK.USD.A' kodunu 'TP_DK_USD_A'
    olarak döndürür; UNIXTIME gibi ek kolonlar da gelebilir. Pozisyonel
    yeniden adlandırma bu yüzden kırılgandı (yanlış kolon sessizce kur sanılırdı)."""
    want = _col_key(series_code)
    for c in df.columns:
        if _col_key(c) == want:
            return c
    raise SystemExit(f"EVDS dönüşünde '{series_code}' serisi bulunamadı; "
                     f"gelen kolonlar: {list(df.columns)}")


def _tidy(raw: pd.DataFrame, series_code: str, value_name: str) -> pd.DataFrame:
    """EVDS ham dönüşünü [date, <value_name>] tablosuna indirger (ada göre seçim)."""
    dcol, scol = _pick_date_col(raw), _pick_series_col(raw, series_code)
    out = pd.DataFrame({
        "date": pd.to_datetime(raw[dcol], dayfirst=True, errors="coerce").dt.date,
        value_name: pd.to_numeric(raw[scol], errors="coerce"),
    })
    out = out.dropna(subset=["date", value_name])
    out["pulled_at"] = datetime.now()  # ham çekim damgası (#18)
    return out


def ingest_fx_cpi(con, cfg, start: date | None = None) -> None:
    from evds import evdsAPI  # geç import: anahtar yoksa modül yine yüklenebilsin

    key = (cfg.get("evds") or {}).get("api_key", "")
    if not key:
        raise SystemExit(
            "EVDS API anahtarı boş. evds2.tcmb.gov.tr'den ücretsiz anahtar alıp "
            "config.yaml → evds.api_key alanına girin."
        )
    api = evdsAPI(key)
    end = date.today()
    start = start or (end - timedelta(days=int(cfg["ingest"]["lookback_years"] * 365.25) + 400))

    # --- USD/TRY (günlük) ---
    raw = api.get_data([cfg["evds"]["usdtry_series"]], startdate=_ddmmyyyy(start), enddate=_ddmmyyyy(end))
    fx = _tidy(raw, cfg["evds"]["usdtry_series"], "usdtry")
    n = upsert_df(con, "fx", fx, ["date"])
    print(f"[evds] USD/TRY: {n} satır.")

    # --- TÜFE (aylık) ---
    raw = api.get_data([cfg["evds"]["cpi_series"]], startdate=_ddmmyyyy(start), enddate=_ddmmyyyy(end))
    cpi = _tidy(raw, cfg["evds"]["cpi_series"], "tufe")
    n = upsert_df(con, "cpi", cpi, ["date"])
    print(f"[evds] TÜFE: {n} satır.")
