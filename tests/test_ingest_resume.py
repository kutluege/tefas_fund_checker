"""Ingest devam (resume) mantığı testleri — ağ GEREKTİRMEZ (sahte Crawler).

ADIM 3 şüpheli bölge: `ingest_info` kaldığı yeri global max(date) ile
belirliyordu; YAT bitmiş ama BYF yarıda kalmışsa BYF'nin eksik geçmişi
atlanıyordu. Düzeltme: kind bazında devam (#19 kesintiye dayanıklılık).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import pytest

import src.ingest_tefas as it
from src import db


class FakeCrawler:
    """pytefas.Crawler yerine geçer; fetch çağrılarını kaydeder."""

    def __init__(self, empty_days: set[date] | None = None):
        self.calls: list[dict] = []
        self.empty_days = empty_days or set()

    def fetch(self, start, end=None, kind=None, columns="info"):
        self.calls.append({"start": start, "end": end, "kind": kind, "columns": columns})
        if columns == "info":
            days = [d.date() for d in pd.bdate_range(start, end)]
            if not days:
                return pd.DataFrame()
            code = f"F{kind}"
            return pd.DataFrame({
                "fund_code": code,
                "fund_name": f"{kind} TEST FONU",
                "date": days,
                "price": 1.0,
                "shares_outstanding": 1e6,
                "investor_count": 100.0,
                "portfolio_size": 1e9,
            })
        # columns == "breakdown": tek günlük çağrı (start = gün)
        if start in self.empty_days:
            return pd.DataFrame()
        return pd.DataFrame({
            "fund_code": [f"F{kind}"],
            "date": [start],
            "stock_pct": [55.0],
            "eurobond_pct": [0.0],
            "foreign_stock_pct": [0.0],
            "precious_metals_pct": [0.0],
            "derivative_pct": [0.0],
        })


@pytest.fixture()
def cfg(tmp_path):
    return {
        "db_path": str(tmp_path / "t.duckdb"),
        "ingest": {"lookback_years": 5, "fund_kinds": ["YAT", "BYF"],
                   "request_sleep_sec": 0.0},
    }


def _seed_info(con, kind: str, first: date, last: date) -> None:
    days = [d.date() for d in pd.bdate_range(first, last)]
    df = pd.DataFrame({
        "fund_code": f"F{kind}", "fund_name": f"{kind} TEST FONU", "date": days,
        "price": 1.0, "shares_outstanding": 1e6, "investor_count": 100.0,
        "portfolio_size": 1e9, "kind": kind, "pulled_at": datetime.now(),
    })
    db.upsert_df(con, "funds_info", df, ["fund_code", "date"])


def test_info_resume_kind_bazinda(cfg, monkeypatch):
    """YAT ileride, BYF geride kalmışken BYF kendi kaldığı yerden sürmeli."""
    con = db.connect(cfg["db_path"])
    _seed_info(con, "YAT", date(2026, 5, 1), date(2026, 7, 10))
    _seed_info(con, "BYF", date(2026, 5, 1), date(2026, 5, 29))

    fake = FakeCrawler()
    monkeypatch.setattr(it, "Crawler", lambda: fake)
    it.ingest_info(con, cfg, end=date(2026, 7, 20))

    yat = [c for c in fake.calls if c["kind"] == "YAT"]
    byf = [c for c in fake.calls if c["kind"] == "BYF"]
    assert yat and byf, "iki kind için de çekim yapılmalı"
    assert min(c["start"] for c in yat) == date(2026, 7, 11), \
        "YAT kendi son tarihinden (10 Tem) devam etmeli"
    assert min(c["start"] for c in byf) == date(2026, 5, 30), \
        "BYF, YAT'ın tarihinden değil KENDİ son tarihinden (29 May) devam etmeli"

    byf_max = con.execute(
        "SELECT max(date) FROM funds_info WHERE kind = 'BYF'"
    ).fetchone()[0]
    assert byf_max == date(2026, 7, 20), "BYF'nin eksik geçmişi tamamlanmalı"
    con.close()


def test_info_guncel_kind_atlanir(cfg, monkeypatch):
    """Her iki kind güncelse hiç istek atılmamalı (gereksiz yük yok)."""
    con = db.connect(cfg["db_path"])
    _seed_info(con, "YAT", date(2026, 7, 1), date(2026, 7, 20))
    _seed_info(con, "BYF", date(2026, 7, 1), date(2026, 7, 20))

    fake = FakeCrawler()
    monkeypatch.setattr(it, "Crawler", lambda: fake)
    it.ingest_info(con, cfg, end=date(2026, 7, 20))

    assert fake.calls == [], "güncel evren için yeni istek atılmamalı"
    con.close()


def test_breakdown_hafta_sonu_geri_gider(cfg, monkeypatch):
    """Ay sonu Pazar'a denk gelince (31.05.2026) geriye iş günü denenmeli."""
    con = db.connect(cfg["db_path"])
    # 30-31 Mayıs 2026 hafta sonu: API boş döner, Cuma 29'unda veri var
    fake = FakeCrawler(empty_days={date(2026, 5, 31), date(2026, 5, 30)})
    monkeypatch.setattr(it, "Crawler", lambda: fake)
    it.ingest_breakdown(con, cfg, start=date(2026, 5, 1), end=date(2026, 5, 31))

    tried = [c["start"] for c in fake.calls if c["kind"] == "YAT"]
    assert tried == [date(2026, 5, 31), date(2026, 5, 30), date(2026, 5, 29)], \
        "sırayla ay sonu → bir önceki günler denenmeli, veri bulununca durmalı"
    rows = con.execute("SELECT DISTINCT date FROM funds_breakdown").fetchall()
    assert [r[0] for r in rows] == [date(2026, 5, 29)], "veri iş günü tarihiyle yazılmalı"
    con.close()


def test_breakdown_hafta_sonu_ayini_yeniden_cekmez(cfg, monkeypatch):
    """Hafta sonuna denk gelen ay tamamlandıysa ikinci çalıştırma istek atmamalı.

    Eski kodda 'yapıldı' kontrolü ay sonunun kendisine bakıyordu; veri Cuma
    tarihiyle yazıldığından hafta sonu ay sonları her seferinde yeniden çekiliyordu.
    """
    con = db.connect(cfg["db_path"])
    fake1 = FakeCrawler(empty_days={date(2026, 5, 31), date(2026, 5, 30)})
    monkeypatch.setattr(it, "Crawler", lambda: fake1)
    it.ingest_breakdown(con, cfg, start=date(2026, 5, 1), end=date(2026, 5, 31))
    assert fake1.calls, "ilk çalıştırma veri çekmeli"

    fake2 = FakeCrawler(empty_days={date(2026, 5, 31), date(2026, 5, 30)})
    monkeypatch.setattr(it, "Crawler", lambda: fake2)
    it.ingest_breakdown(con, cfg, start=date(2026, 5, 1), end=date(2026, 5, 31))
    assert fake2.calls == [], "tamamlanmış ay için yeniden istek atılmamalı"
    con.close()


def test_info_parca_parca_yazar(cfg, monkeypatch):
    """90 günlük parçalar ayrı ayrı DB'ye yazılmalı (#19 dayanıklılık)."""
    con = db.connect(cfg["db_path"])
    fake = FakeCrawler()
    monkeypatch.setattr(it, "Crawler", lambda: fake)
    it.ingest_info(con, cfg, start=date(2026, 1, 1), end=date(2026, 7, 20))

    yat = [c for c in fake.calls if c["kind"] == "YAT"]
    assert len(yat) >= 2, "aralık 90 günlük parçalara bölünmeli"
    n = con.execute(
        "SELECT count(*) FROM funds_info WHERE kind = 'YAT'"
    ).fetchone()[0]
    assert n == len([d for d in pd.bdate_range("2026-01-01", "2026-07-20")])
    con.close()
