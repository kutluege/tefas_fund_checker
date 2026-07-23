"""TCMB EVDS'den USD/TRY kuru ve TÜFE endeksi çekimi.

Anahtar: evds2.tcmb.gov.tr üyeliğiyle ücretsiz alınır → config.yaml/evds.api_key.
`evds` paketi (fatihmete) tarihleri GG-AA-YYYY formatında bekler.
Hafta sonu/tatil günleri kur boş döner; metrik motoru forward-fill yapar.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from .db import upsert_df


def _ddmmyyyy(d: date) -> str:
    return d.strftime("%d-%m-%Y")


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
    fx = api.get_data([cfg["evds"]["usdtry_series"]], startdate=_ddmmyyyy(start), enddate=_ddmmyyyy(end))
    fx.columns = ["date_raw", "usdtry"]
    fx["date"] = pd.to_datetime(fx["date_raw"], dayfirst=True).dt.date
    fx["usdtry"] = pd.to_numeric(fx["usdtry"], errors="coerce")
    fx = fx.dropna(subset=["usdtry"])[["date", "usdtry"]]
    n = upsert_df(con, "fx", fx, ["date"])
    print(f"[evds] USD/TRY: {n} satır.")

    # --- TÜFE (aylık) ---
    cpi = api.get_data([cfg["evds"]["cpi_series"]], startdate=_ddmmyyyy(start), enddate=_ddmmyyyy(end))
    cpi.columns = ["date_raw", "tufe"]
    cpi["date"] = pd.to_datetime(cpi["date_raw"], dayfirst=True, errors="coerce").dt.date
    cpi["tufe"] = pd.to_numeric(cpi["tufe"], errors="coerce")
    cpi = cpi.dropna(subset=["date", "tufe"])[["date", "tufe"]]
    n = upsert_df(con, "cpi", cpi, ["date"])
    print(f"[evds] TÜFE: {n} satır.")
