"""Metrik motoru birim testleri (ADIM 3 şüpheli bölge 5) — ağ GEREKTİRMEZ.

_rolling_12m_returns: ay sonu örnekleme, ~365 günlük pencere, başlangıç
noktasında 10 günlük veri-boşluğu toleransı, genç fonda pencere sayısı.
_usd_series: kur hafta sonu forward-fill, NaN/sıfır fiyat ayıklama (#1).
_max_drawdown: USD serisi üzerinde, düşüş ve toparlanma süreleri ayrı (#4).
_sortino: yıllık USD risksiz getirinin günlüğe indirgenmesi, 252 (#5).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.metrics import _max_drawdown, _rolling_12m_returns, _sortino, _usd_series


def _bdays(start, end):
    return pd.bdate_range(start, end)


# --- _usd_series ---------------------------------------------------------------

def test_usd_cevrimi_ve_hafta_sonu_ffill():
    """Cumartesi fiyatı, Cuma kuruna bölünmeli (kur hafta sonu forward-fill)."""
    g = pd.DataFrame({
        "date": [pd.Timestamp("2026-07-03"), pd.Timestamp("2026-07-04")],  # Cum, Cmt
        "price": [82.0, 84.0],
    })
    fx = pd.Series([41.0], index=pd.to_datetime(["2026-07-03"]))  # sadece Cuma kuru
    usd = _usd_series(g, fx)
    assert usd.loc["2026-07-03"] == pytest.approx(2.0)
    assert usd.loc["2026-07-04"] == pytest.approx(84.0 / 41.0), \
        "hafta sonu için son iş günü kuru kullanılmalı"


def test_usd_serisi_nan_ve_sifir_ayiklanir():
    g = pd.DataFrame({
        "date": pd.to_datetime(["2026-07-01", "2026-07-02", "2026-07-03", "2026-06-30"]),
        "price": [10.0, np.nan, 0.0, 5.0],
    })
    fx = pd.Series([40.0, 40.0, 40.0, 40.0],
                   index=pd.to_datetime(["2026-06-30", "2026-07-01", "2026-07-02", "2026-07-03"]))
    usd = _usd_series(g.sort_values("date"), fx)
    assert list(usd.index) == list(pd.to_datetime(["2026-06-30", "2026-07-01"])), \
        "NaN ve pozitif olmayan fiyatlar seriden çıkarılmalı"


# --- _rolling_12m_returns --------------------------------------------------------

def test_pencere_sayisi_iki_yillik_fon():
    """2023-01-02..2024-12-31 iş günü verisi → tam 12 ay-sonu penceresi (2024)."""
    idx = _bdays("2023-01-02", "2024-12-31")
    usd = pd.Series(100.0, index=idx)
    r12 = _rolling_12m_returns(usd, 365)
    assert len(r12) == 12, "ilk pencere ancak ~365 gün veri birikince açılmalı"
    assert r12.index.min() == pd.Timestamp("2024-01-31")
    assert r12.index.max() == pd.Timestamp("2024-12-31")
    assert (r12 == 0.0).all(), "sabit seride tüm 12 aylık getiriler 0 olmalı"


def test_pencere_degeri_ay_sonunda_orneklenir():
    """Fiyat 2024-06-30'dan sonra 1.0→2.0: 2024-07-31 penceresi +%100 olmalı."""
    idx = _bdays("2023-01-02", "2024-12-31")
    usd = pd.Series([1.0 if d <= pd.Timestamp("2024-06-30") else 2.0 for d in idx],
                    index=idx, dtype=float)
    r12 = _rolling_12m_returns(usd, 365)
    assert r12.loc["2024-07-31"] == pytest.approx(1.0)
    assert r12.loc["2024-05-31"] == pytest.approx(0.0)


def test_bosluk_toleransi_10_gun():
    """Pencere başlangıcındaki >10 günlük veri boşluğu o pencereyi düşürmeli,
    komşu pencereler etkilenmemeli (NaN yayılmamalı)."""
    idx = _bdays("2023-01-02", "2024-12-31")
    hole = (idx >= "2023-04-15") & (idx <= "2023-05-10")   # 26 günlük boşluk
    usd = pd.Series(100.0, index=idx[~hole])
    r12 = _rolling_12m_returns(usd, 365)
    # t = 2024-04-30 → t0 = 2023-05-01; boşluk nedeniyle son veri 2023-04-14 (17 gün) → atla
    assert pd.Timestamp("2024-04-30") not in r12.index, \
        "başlangıç noktasında 17 günlük boşluk toleransı (10 gün) aşmalı"
    assert pd.Timestamp("2024-05-31") in r12.index, "boşluk sonrası pencereler geri gelmeli"
    assert len(r12) == 11
    assert not r12.isna().any(), "atlanan pencere NaN olarak sızmamalı"


def test_genc_fon_pencere_uretmez():
    """~8 aylık fonda hiç 12 aylık pencere olmamalı (n_windows=0)."""
    idx = _bdays("2024-05-01", "2024-12-31")
    r12 = _rolling_12m_returns(pd.Series(100.0, index=idx), 365)
    assert len(r12) == 0


# --- _max_drawdown ----------------------------------------------------------------

def test_max_dd_sure_ve_toparlanma():
    idx = _bdays("2024-01-01", "2024-03-29")
    vals = np.concatenate([
        np.linspace(91, 100, 10),   # tepe: 100
        np.linspace(97, 70, 10),    # dip: 70 (-%30)
        np.linspace(75, 101, 20),   # toparlanma: 101 ≥ 100
        np.full(len(idx) - 40, 101.0),
    ])
    usd = pd.Series(vals, index=idx)
    max_dd, dd_days, rec_days = _max_drawdown(usd)
    assert max_dd == pytest.approx(-0.30)
    peak_t, trough_t = idx[9], idx[19]
    assert dd_days == (trough_t - peak_t).days, "düşüş süresi tepe→dip"
    rec_t = usd.loc[trough_t:][usd.loc[trough_t:] >= 100.0].index.min()
    assert rec_days == (rec_t - trough_t).days, "toparlanma süresi dip→eski tepe"


def test_max_dd_toparlanmamis_fon():
    idx = _bdays("2024-01-01", "2024-02-16")
    usd = pd.Series(np.linspace(100, 60, len(idx)), index=idx)
    max_dd, dd_days, rec_days = _max_drawdown(usd)
    assert max_dd == pytest.approx(-0.40)
    assert rec_days is None, "toparlanmamış düşüşte recovery_days None kalmalı"


# --- _sortino ------------------------------------------------------------------------

def test_sortino_rf_gunluge_indirgenir():
    """rf günlüğe (1+rf)^(1/252)-1 ile indirgenmeli — naif rf/252 DEĞİL.

    Sabit günlük getiri, iki eşik arasına yerleştirilir:
    doğru eşik (1.045^(1/252)-1 ≈ 1.7469e-4) < c < naif eşik (0.045/252 ≈ 1.7857e-4).
    Doğru indirgemede hiç 'aşağı yön' günü kalmaz (dvol/sortino NaN);
    naif indirgemede TÜM günler aşağı sayılırdı.
    """
    rf = 0.045
    rf_d = (1 + rf) ** (1 / 252) - 1
    c = (rf_d + rf / 252) / 2
    assert rf_d < c < rf / 252
    idx = _bdays("2023-01-02", "2024-06-28")
    usd = pd.Series((1 + c) ** np.arange(len(idx)), index=idx)
    ann_vol, dvol, sortino = _sortino(usd, rf)
    assert np.isnan(dvol) and np.isnan(sortino), \
        "rf_d üstündeki sabit getiri aşağı yönlü sapma üretmemeli (rf günlüğe doğru indirgenmiş)"


def test_sortino_yonu_rf_ile_degisir():
    rng = np.random.default_rng(7)
    idx = _bdays("2023-01-02", "2024-06-28")
    r = rng.normal(0.0008, 0.004, len(idx))          # ~%22/yıl ort.
    usd = pd.Series(np.cumprod(1 + r) * 10, index=idx)
    _, dvol_low, s_low = _sortino(usd, 0.045)
    _, _, s_high = _sortino(usd, 0.50)               # rf ortalamanın üstünde
    assert s_low > 0 and dvol_low > 0
    assert s_high < 0, "rf ortalama getirinin üstündeyse Sortino negatif olmalı"


def test_sortino_kisa_seri_nan():
    idx = _bdays("2024-01-01", "2024-02-16")
    usd = pd.Series(100.0, index=idx)
    assert all(np.isnan(v) for v in _sortino(usd, 0.045)), \
        "60 günlük getiriden az veriyle NaN dönmeli (çökme değil)"
