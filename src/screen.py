"""Çekirdek (core) ve uydu (satellite) tarama filtreleri + skorlama.

Felsefe:
- Hard filtreler config.yaml'da DONDURULMUŞTUR; kod getirilere bakarak eşik
  değiştirmez (data snooping önlemi).
- Kara liste HARD EXCLUSION'dır; skor ne olursa olsun eler.
- Outlier/akım bayrakları ELEMEZ → "manuel inceleme kuyruğu" sütununa yazar.
- Her aşamada kaç fonun elendiği huni tablosuna kaydedilir (şeffaflık).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .classify import match_norm


def _minmax(s: pd.Series) -> pd.Series:
    s = s.astype(float)
    lo, hi = s.min(), s.max()
    if pd.isna(lo) or hi == lo:
        return pd.Series(0.5, index=s.index)
    return (s - lo) / (hi - lo)


def _blacklisted(founder: str, blacklist: list[str]) -> bool:
    """Kurucu, listedeki bir girdinin kök kelimesiyle TAM KELİME eşleşiyor mu?

    Substring eşleşmesi yanlış pozitif üretiyordu: "HEDEF" kökü "HEDEFİM
    PORTFÖY"ü karalıyor, "AK" kökü "OYAK PORTFÖY"e bonus veriyordu; ayrıca
    İ/I yazım farkı ("İNVEO" vs config "INVEO") kara listeyi deliyordu.
    match_norm iki tarafı da aynı forma getirir, kök tam kelime aranır.
    """
    tokens = set(match_norm(founder).split())
    roots = (match_norm(b).split() for b in blacklist)
    return any(r and r[0] in tokens for r in roots)


def _score(df: pd.DataFrame, w: dict) -> pd.Series:
    risk_adj = _minmax(df["sortino_usd"].clip(-2, 5))
    consistency = 0.5 * _minmax(df["r12_pct_positive"]) + 0.5 * _minmax(df["r12_p10_usd"])
    excess = _minmax(df["excess_vs_class"].clip(-0.5, 0.5))
    drawdown = _minmax(df["max_dd_usd"])  # daha az negatif → daha yüksek
    liquidity = 0.7 * _minmax(np.log10(df["aum_try"].clip(lower=1))) + \
                0.3 * _minmax(np.log10(df["investor_count"].clip(lower=1)))
    return (
        w["risk_adjusted"] * risk_adj
        + w["consistency"] * consistency
        + w["excess_vs_class"] * excess
        + w["drawdown"] * drawdown
        + w["liquidity"] * liquidity
    ).round(4)


SCORE_KEYS = ("risk_adjusted", "consistency", "excess_vs_class", "drawdown", "liquidity")


def _check_weights(cfg) -> None:
    """Skor ağırlıkları config'ten okunur ve toplamı 1.0 OLMALIDIR (#13).

    Bu bir eşik değişikliği değil, dondurulmuş metodolojinin korumasıdır:
    config elle bozulursa skor sessizce çarpık üretilmesin, açık hatayla dursun.
    """
    w = cfg.get("scoring") or {}
    missing = [k for k in SCORE_KEYS if k not in w]
    if missing:
        raise SystemExit(f"config.scoring eksik ağırlık(lar): {missing}")
    total = sum(float(w[k]) for k in SCORE_KEYS)
    if abs(total - 1.0) > 1e-6:
        raise SystemExit(
            f"config.scoring ağırlıkları 1.0 etmiyor (toplam {total:.4f}) — "
            "dondurulmuş skorlama sözleşmesi ihlali; config.yaml'ı düzeltin."
        )


def run_screens(metrics: pd.DataFrame, cfg) -> dict:
    _check_weights(cfg)
    funnel = []
    bl = cfg.get("blacklist_founders", [])
    wl = cfg.get("watchlist_founders", [])
    m = metrics.copy()
    # astype(bool) şart: 0 satırlı çerçevede apply() object dtype döndürür ve
    # pandas bunu boolean maske yerine kolon seçici sayar → tüm kolonlar düşer,
    # sonraki filtreler KeyError ile çöker (#15 boş küme dayanıklılığı).
    m["blacklisted"] = m["founder"].apply(lambda f: _blacklisted(f, bl)).astype(bool)
    m["watchlisted"] = m["founder"].apply(lambda f: _blacklisted(f, wl)).astype(bool)

    results = {}
    for side in ("core", "satellite"):
        c = cfg[side]
        df = m.copy()
        funnel.append((side, "evren", len(df)))

        df = df[df["fund_class"].isin(c["allowed_classes"])]
        funnel.append((side, "sınıf filtresi", len(df)))

        df = df[~df["blacklisted"]]
        funnel.append((side, "kara liste", len(df)))

        df = df[df["age_years"] >= float(c["min_age_years"])]
        funnel.append((side, f"yaş ≥ {c['min_age_years']}", len(df)))

        min_aum = float(c["min_aum_try"])
        df = df[df["aum_try"] >= min_aum]
        funnel.append((side, f"AUM ≥ {min_aum:.0e}", len(df)))

        df = df[df["n_windows"] >= int(cfg["metrics"]["min_window_count"])]
        funnel.append((side, "yeterli pencere", len(df)))

        if side == "core":
            df = df[df["max_dd_usd"] >= float(c["max_drawdown_usd"])]
            funnel.append((side, f"maksDD ≥ {c['max_drawdown_usd']}", len(df)))
            df = df[df["r12_pct_positive"] >= float(c["min_pct_positive_12m"])]
            funnel.append((side, "pozitif pencere oranı", len(df)))
            pref = c.get("preferred_founders", [])
            df["preferred_founder"] = df["founder"].apply(
                lambda f: _blacklisted(f, pref)
            ).astype(bool)

        # Bayraklar (uydu odaklı ama her iki tarafta raporlanır)
        z_th = float(cfg["satellite"]["outlier_zscore_flag"])
        a_th = float(cfg["satellite"]["aum_spike_flag"])
        df["flag_outlier"] = df["zscore_in_class"] > z_th
        df["flag_aum_spike"] = df["aum_spike_3m"] > a_th
        df["flag_watchlist"] = df["watchlisted"]
        df["manual_review"] = df[["flag_outlier", "flag_aum_spike", "flag_watchlist"]].any(axis=1)

        df["score"] = _score(df, cfg["scoring"]) if len(df) else pd.Series(dtype=float)
        if len(df) and side == "core" and "preferred_founder" in df:
            df["score"] = (df["score"] + df["preferred_founder"].astype(float) * 0.05).round(4)
        df = df.sort_values("score", ascending=False)
        results[side] = df.reset_index(drop=True)

    results["funnel"] = pd.DataFrame(funnel, columns=["side", "stage", "n_funds"])
    return results
