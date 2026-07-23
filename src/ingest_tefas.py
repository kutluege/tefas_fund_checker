"""TEFAS veri çekimi: günlük fiyat/AUM serileri, aylık portföy dağılımı,
aylık fon evreni fotoğrafı (survivorship-bias arşivi).

pytefas resmi TEFAS API'sini kullanır; 28 günlük parçalara otomatik böler
ve rate-limit'i kendi içinde yönetir. Biz yine de istekler arasına nezaket
beklemesi koyarız ve her şeyi DuckDB'de önbelleğe alırız — kesintide kaldığı
yerden devam eder.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta

import pandas as pd
from pytefas import Crawler

from .db import upsert_df

INFO_KEEP = [
    "fund_code", "fund_name", "date", "price",
    "shares_outstanding", "investor_count", "portfolio_size",
]
BD_KEY_COLS = [
    "stock_pct", "eurobond_pct", "foreign_stock_pct",
    "precious_metals_pct", "derivative_pct",
]


def _month_ends(start: date, end: date) -> list[date]:
    return [d.date() for d in pd.date_range(start, end, freq="ME")]


def ingest_info(con, cfg, start: date | None = None, end: date | None = None) -> None:
    """Tüm evrenin günlük fiyat/AUM verisini çeker (kind bazında, aralıkla)."""
    crawler = Crawler()
    end = end or date.today()
    default_start = start or (end - timedelta(days=int(cfg["ingest"]["lookback_years"] * 365.25)))
    sleep = float(cfg["ingest"].get("request_sleep_sec", 1.0))

    for kind in cfg["ingest"]["fund_kinds"]:
        # Kaldığı yerden devam — kind BAZINDA: global max(date) kullanılsaydı,
        # YAT bitmiş ama BYF yarıda kalmışken BYF'nin eksik geçmişi atlanırdı.
        last = con.execute(
            "SELECT max(date) FROM funds_info WHERE kind = ?", [kind]
        ).fetchone()[0]
        k_start = default_start
        if last is not None and last >= k_start:
            k_start = last + timedelta(days=1)
        if k_start > end:
            print(f"[info] {kind}: güncel — çekilecek yeni gün yok (son: {last}).")
            continue

        print(f"[info] {kind}: {k_start} → {end} çekiliyor...")
        # 90 günlük dış parçalara bölerek her parçayı hemen DB'ye yaz (dayanıklılık)
        cur = k_start
        while cur <= end:
            chunk_end = min(cur + timedelta(days=89), end)
            try:
                df = crawler.fetch(cur, chunk_end, kind=kind, columns="info")
            except Exception as e:  # noqa: BLE001 — ağ hatasında dur, durum kaybolmaz
                print(f"[info][HATA] {kind} {cur}–{chunk_end}: {e}. "
                      f"Tekrar çalıştırıldığında kaldığı yerden devam eder.")
                return
            if len(df):
                df = df[[c for c in INFO_KEEP if c in df.columns]].copy()
                df["kind"] = kind
                df["pulled_at"] = datetime.now()
                df["date"] = pd.to_datetime(df["date"]).dt.date
                n = upsert_df(con, "funds_info", df, ["fund_code", "date"])
                print(f"[info] {kind} {cur}–{chunk_end}: {n} satır yazıldı.")
            cur = chunk_end + timedelta(days=1)
            time.sleep(sleep)


def ingest_breakdown(con, cfg, start: date | None = None, end: date | None = None) -> None:
    """Portföy dağılımını ay sonu günleri için çeker (istek sayısını sınırlar).

    NOT: TEFAS dağılım verisi ihraççı bazında değil, varlık SINIFI bazındadır
    (hisse %, eurobond % vb.). Tek hisse yoğunlaşması için kısa listedeki
    fonların KAP aylık portföy dağılım raporlarına bakılmalıdır (manuel adım).
    """
    crawler = Crawler()
    end = end or date.today()
    start = start or (end - timedelta(days=int(cfg["ingest"]["lookback_years"] * 365.25)))
    sleep = float(cfg["ingest"].get("request_sleep_sec", 1.0))

    have = {r[0] for r in con.execute("SELECT DISTINCT date FROM funds_breakdown").fetchall()}
    # Hafta sonuna denk gelen ay sonu, DB'ye fiilen çekilebilen İŞ GÜNÜ tarihiyle
    # yazılır (ör. Pazar 31'i yerine Cuma 29'u). "Yapıldı" kontrolü bu yüzden ay
    # sonunun kendisiyle değil, denenen gün aralığıyla ([t-3, t]) yapılmalı —
    # yoksa hafta sonuna denk gelen aylar her çalıştırmada yeniden çekilir.
    targets = [t for t in _month_ends(start, end)
               if not any((t - timedelta(days=back)) in have for back in range(0, 4))]
    # Ay sonu hafta sonuna denk gelirse API boş dönebilir → bir önceki 3 günü dene
    for t in targets:
        got = False
        for back in range(0, 4):
            day = t - timedelta(days=back)
            try:
                for kind in cfg["ingest"]["fund_kinds"]:
                    df = crawler.fetch(day, columns="breakdown", kind=kind)
                    time.sleep(sleep)  # nezaket: her istekten sonra (başarılıda da)
                    if len(df):
                        got = True
                        keep = df[["fund_code", "date"]].copy()
                        keep["date"] = pd.to_datetime(keep["date"]).dt.date
                        keep["payload"] = [
                            json.dumps({k: (None if pd.isna(v) else v)
                                        for k, v in row.items() if k not in ("fund_code", "date")})
                            for row in df.drop(columns=["fund_code", "date"]).to_dict("records")
                        ]
                        for c in BD_KEY_COLS:
                            keep[c] = pd.to_numeric(df.get(c), errors="coerce")
                        keep["pulled_at"] = datetime.now()
                        upsert_df(con, "funds_breakdown", keep, ["fund_code", "date"])
            except Exception as e:  # noqa: BLE001
                print(f"[breakdown][HATA] {day}: {e}")
                return
            if got:
                print(f"[breakdown] {day}: yazıldı.")
                break


def snapshot_universe(con) -> None:
    """Bugünkü fon evreninin fotoğrafını arşivler (kapanış/birleşme takibi)."""
    today = date.today()
    df = con.execute(
        """
        SELECT ? AS snapshot_date, fund_code, any_value(fund_name) AS fund_name,
               any_value(kind) AS kind
        FROM funds_info
        WHERE date >= ?
        GROUP BY fund_code
        """,
        [today, today - timedelta(days=14)],
    ).df()
    if len(df):
        upsert_df(con, "universe_snapshots", df, ["snapshot_date", "fund_code"])
        print(f"[universe] {today}: {len(df)} fon arşivlendi.")
