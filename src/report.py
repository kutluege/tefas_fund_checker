"""Aylık izleme raporu (Markdown).

İçerik:
- Huni tablosu (her filtre aşamasında kaç fon kaldı)
- Çekirdek ve uydu kısa listeleri (ilk 15, skor sıralı)
- Manuel inceleme kuyruğu (bayraklı fonlar)
- SPK eşleşmeleri
- Portföy tetikleyici kontrolü (config.portfolio.holdings doluysa):
  düşüş bütçesi ihlali, rebalancing bandı, elde tutulan fonlarda bayrak/SPK olayı

Kural hatırlatması: fon değişimi SADECE tetikleyicilerle yapılır; skor/getiri
sıralaması tek başına satış nedeni DEĞİLDİR (performance chasing önlemi).
"""
from __future__ import annotations

import pathlib
from datetime import date

import pandas as pd

SHOW_COLS = [
    "fund_code", "fund_name", "founder", "fund_class", "score",
    "last_12m_usd", "last_12m_usd_net", "r12_median_usd", "r12_p10_usd",
    "r12_pct_positive", "max_dd_usd", "sortino_usd", "aum_try",
    "manual_review",
]


def _fmt(df: pd.DataFrame, n: int = 15) -> str:
    if df is None or df.empty:
        return "_Filtreleri geçen fon yok._\n"
    d = df.head(n)[[c for c in SHOW_COLS if c in df.columns]].copy()
    for c in ("last_12m_usd", "last_12m_usd_net", "r12_median_usd",
              "r12_p10_usd", "r12_pct_positive", "max_dd_usd"):
        if c in d:
            d[c] = (d[c] * 100).round(1)
    if "aum_try" in d:
        d["aum_try"] = (d["aum_try"] / 1e9).round(2)  # milyar TL
    d = d.rename(columns={"aum_try": "aum_mlr_tl"})
    if "sortino_usd" in d:
        d["sortino_usd"] = d["sortino_usd"].round(2)
    return d.to_markdown(index=False) + "\n"


def build_report(con, cfg, screens: dict, out_dir: str) -> str:
    today = date.today()
    parts = [f"# Fon-Radar Aylık Rapor — {today}\n"]
    parts.append(
        "> Yüzde sütunları %, AUM milyar TL. Tüm getiri/risk metrikleri **dolar bazında**dır.\n"
        "> `manual_review=True` olan fonlar elenmemiştir; alım öncesi Katman-2 nitel "
        "inceleme (KAP portföy raporu, yönetici geçmişi, SPK bülten kontrolü) ZORUNLUDUR.\n"
    )

    parts.append("## Huni (filtre aşamaları)\n")
    parts.append(screens["funnel"].to_markdown(index=False) + "\n")

    parts.append("## Çekirdek (Core) kısa listesi\n")
    parts.append(_fmt(screens["core"]))
    parts.append("## Uydu (Satellite) kısa listesi\n")
    parts.append(_fmt(screens["satellite"]))

    flagged = pd.concat(
        [screens["core"], screens["satellite"]], ignore_index=True
    )
    flagged = flagged[flagged.get("manual_review", False) == True]  # noqa: E712
    parts.append("## Manuel inceleme kuyruğu (bayraklılar)\n")
    if len(flagged):
        cols = ["fund_code", "fund_name", "flag_outlier", "flag_aum_spike", "flag_watchlist"]
        parts.append(flagged[cols].drop_duplicates().to_markdown(index=False) + "\n")
    else:
        parts.append("_Bayraklı fon yok._\n")

    hits = con.execute(
        "SELECT bulletin, matched_name, keyword, context FROM spk_hits "
        "WHERE matched_name != '' ORDER BY bulletin DESC LIMIT 50"
    ).df()
    parts.append("## SPK bülten eşleşmeleri\n")
    parts.append(hits.to_markdown(index=False) + "\n" if len(hits) else "_Eşleşme yok._\n")

    # --- Portföy tetikleyicileri ---
    holdings = (cfg.get("portfolio") or {}).get("holdings") or []
    parts.append("## Portföy tetikleyici kontrolü\n")
    if not holdings:
        parts.append("_config.portfolio.holdings boş — alım yapınca doldurun._\n")
    else:
        allm = pd.concat([screens["core"], screens["satellite"]], ignore_index=True)
        lines = []
        sat_w = 0.0
        for h in holdings:
            row = allm[allm["fund_code"] == h["code"]]
            if row.empty:
                lines.append(f"- **{h['code']}**: ⚠️ metrik tablosunda yok — fon kapanmış/"
                             "filtre dışı kalmış olabilir, ELLE KONTROL ET.")
                continue
            r = row.iloc[0]
            if r["fund_class"] in cfg["satellite"]["allowed_classes"]:
                sat_w += float(h.get("weight", 0))
            trigs = []
            if r["max_dd_usd"] <= float(cfg["portfolio"]["dd_budget_usd"]):
                trigs.append(f"düşüş bütçesi ihlali (maksDD {r['max_dd_usd']:.0%})")
            if bool(r.get("manual_review")):
                trigs.append("bayrak (outlier/akım/izleme listesi)")
            lines.append(f"- **{h['code']}** ({r['fund_class']}, ağırlık {h.get('weight',0):.0%}): "
                         + ("; ".join(trigs) if trigs else "tetikleyici yok ✓"))
        lo, hi = cfg["portfolio"]["satellite_band"]
        band_msg = ("bant içinde ✓" if lo <= sat_w <= hi
                    else f"⚠️ BANT DIŞI — rebalancing değerlendir ({lo:.0%}-{hi:.0%})")
        lines.append(f"- **Uydu toplam ağırlığı:** {sat_w:.0%} → {band_msg}")
        parts.append("\n".join(lines) + "\n")

    parts.append(
        "\n---\n*Kural: fon değişimi yalnızca tetikleyicilerle (yönetici değişimi, SPK "
        "olayı, düşüş eşiği, strateji sapması, bant ihlali). Getiri sıralaması tek başına "
        "alım-satım nedeni değildir. Çekimler daima çekirdekten.*\n"
    )

    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"rapor_{today.strftime('%Y%m')}.md"
    path.write_text("".join(parts), encoding="utf-8")

    # CSV çıktıları
    screens["core"].to_csv(out / "kisa_liste_cekirdek.csv", index=False)
    screens["satellite"].to_csv(out / "kisa_liste_uydu.csv", index=False)
    screens["funnel"].to_csv(out / "huni.csv", index=False)
    print(f"[report] Rapor yazıldı: {path}")
    return str(path)
