"""Filtre/skor/rapor davranış testleri: boş küme (#15), bayrak-elemez (#12),
ağırlık koruması (#13), portföy tetikleyici bölümü (#17).
"""
from __future__ import annotations

import copy
import pathlib

import numpy as np
import pandas as pd
import pytest
import yaml

from src import db
from src.report import build_report
from src.screen import run_screens

CFG_PATH = pathlib.Path(__file__).resolve().parents[1] / "config.yaml"


@pytest.fixture()
def cfg(tmp_path):
    c = yaml.safe_load(open(CFG_PATH, encoding="utf-8"))
    c["db_path"] = str(tmp_path / "t.duckdb")
    c["output_dir"] = str(tmp_path / "out")
    return c


def _metrics_row(**over):
    base = {
        "run_date": pd.Timestamp("2026-07-23").date(),
        "fund_code": "AAA", "fund_name": "A PORTFÖY FONU", "fund_class": "hisse_yogun",
        "founder": "A PORTFÖY", "tax_rate": 0.0,
        "first_date": pd.Timestamp("2021-01-01").date(),
        "last_date": pd.Timestamp("2026-07-20").date(),
        "age_years": 5.5, "aum_try": 2e9, "investor_count": 5000.0, "n_windows": 40,
        "r12_median_usd": 0.10, "r12_p10_usd": -0.05, "r12_worst_usd": -0.20,
        "r12_best_usd": 0.60, "r12_pct_positive": 0.70, "last_12m_usd": 0.15,
        "last_12m_usd_net": 0.15, "ann_vol_usd": 0.25, "downside_vol_usd": 0.15,
        "sortino_usd": 1.2, "max_dd_usd": -0.30, "dd_days": 90, "recovery_days": 60,
        "excess_vs_class": 0.02, "zscore_in_class": 0.5, "aum_spike_3m": 0.1,
    }
    base.update(over)
    return base


def test_agirlik_toplami_korunuyor(cfg):
    """Config'teki ağırlıklar bozulursa skor sessizce üretilmemeli (#13)."""
    bad = copy.deepcopy(cfg)
    bad["scoring"]["risk_adjusted"] = 0.50  # toplam artık 1.20
    m = pd.DataFrame([_metrics_row()])
    with pytest.raises(SystemExit, match="1.0"):
        run_screens(m, bad)


def test_agirlik_eksikse_acik_hata(cfg):
    bad = copy.deepcopy(cfg)
    del bad["scoring"]["liquidity"]
    with pytest.raises(SystemExit, match="liquidity"):
        run_screens(pd.DataFrame([_metrics_row()]), bad)


def test_bos_sonuc_kumesi_cokertmez(cfg):
    """Hiçbir fon filtre geçemese de kolonlar mevcut olmalı, rapor üretilmeli (#15)."""
    m = pd.DataFrame([
        _metrics_row(fund_code="AAA", fund_class="para_piyasasi"),
        _metrics_row(fund_code="BBB", fund_class="borclanma"),
    ])
    s = run_screens(m, cfg)
    for side in ("core", "satellite"):
        assert len(s[side]) == 0
        for col in ("score", "manual_review", "flag_outlier", "flag_aum_spike",
                    "flag_watchlist", "fund_code"):
            assert col in s[side].columns, f"{side}.{col} boş kümede de var olmalı"
    assert len(s["funnel"]) > 0

    con = db.connect(cfg["db_path"])
    path = build_report(con, cfg, s, cfg["output_dir"])
    text = pathlib.Path(path).read_text(encoding="utf-8")
    assert "Filtreleri geçen fon yok" in text
    assert (pathlib.Path(cfg["output_dir"]) / "kisa_liste_cekirdek.csv").exists()
    assert (pathlib.Path(cfg["output_dir"]) / "kisa_liste_uydu.csv").exists()
    con.close()


def test_sifir_satirli_metrics_cokertmez(cfg):
    """0 satırlı (ama kolonlu) metrics ile de zincir çalışmalı (#15)."""
    m = pd.DataFrame([_metrics_row()]).iloc[0:0]
    s = run_screens(m, cfg)
    assert len(s["core"]) == 0 and len(s["satellite"]) == 0
    con = db.connect(cfg["db_path"])
    path = build_report(con, cfg, s, cfg["output_dir"])
    assert pathlib.Path(path).exists()
    con.close()


def test_bayrak_elemez_izleme_listesi(cfg):
    """İzleme listesi (Bulls) ve z-skor bayrağı ELEMEZ; manuel kuyruğa işaretler (#11/#12)."""
    m = pd.DataFrame([
        _metrics_row(fund_code="BUL", founder="BULLS PORTFÖY", zscore_in_class=0.1),
        _metrics_row(fund_code="ZSC", founder="B PORTFÖY", zscore_in_class=4.2),
        _metrics_row(fund_code="AUM", founder="C PORTFÖY", aum_spike_3m=3.5),
        _metrics_row(fund_code="TEM", founder="D PORTFÖY"),
    ])
    s = run_screens(m, cfg)
    sat = s["satellite"].set_index("fund_code")
    assert set(sat.index) == {"BUL", "ZSC", "AUM", "TEM"}, "bayraklar fon ELEMEMELİ"
    assert bool(sat.loc["BUL", "flag_watchlist"]) and bool(sat.loc["BUL", "manual_review"])
    assert bool(sat.loc["ZSC", "flag_outlier"]) and bool(sat.loc["ZSC", "manual_review"])
    assert bool(sat.loc["AUM", "flag_aum_spike"]) and bool(sat.loc["AUM", "manual_review"])
    assert not bool(sat.loc["TEM", "manual_review"])


def test_kara_liste_iki_listeden_de_eler(cfg):
    """Kara liste hard exclusion: skor ne olursa olsun çekirdek + uydu dışı (#11)."""
    m = pd.DataFrame([
        _metrics_row(fund_code="TRX", founder="TERA PORTFÖY", fund_class="hisse_yogun",
                     sortino_usd=9.9, r12_pct_positive=0.99),
        _metrics_row(fund_code="TRC", founder="TERA PORTFÖY", fund_class="eurobond",
                     max_dd_usd=-0.05, sortino_usd=9.9, r12_pct_positive=0.99),
    ])
    s = run_screens(m, cfg)
    assert "TRX" not in set(s["satellite"]["fund_code"])
    assert "TRC" not in set(s["core"]["fund_code"])


def test_rapor_portfoy_tetikleyicileri(cfg):
    """Holdings dolu iken: kayıp fon uyarısı + bant dışı uyarısı yazılmalı (#17)."""
    c2 = copy.deepcopy(cfg)
    c2["portfolio"]["holdings"] = [{"code": "ZZZ", "weight": 0.50, "buy_date": "2026-08-01"}]
    m = pd.DataFrame([_metrics_row()])
    s = run_screens(m, c2)
    con = db.connect(c2["db_path"])
    path = build_report(con, c2, s, c2["output_dir"])
    text = pathlib.Path(path).read_text(encoding="utf-8")
    assert "ELLE KONTROL ET" in text, "metrikte olmayan holding uyarı almalı"
    assert "BANT DIŞI" in text, "uydu ağırlığı %20-35 bandı dışında uyarı vermeli"
    assert "Çekimler daima çekirdekten" in text, "dipnot kuralı raporda olmalı"
    con.close()
