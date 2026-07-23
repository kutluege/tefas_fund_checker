#!/usr/bin/env python3
"""Fon-Radar CLI.

Kullanım:
    python run_pipeline.py ingest        # TEFAS (fiyat+dağılım) + EVDS çek
    python run_pipeline.py metrics       # Dolar bazlı metrikleri hesapla
    python run_pipeline.py screen        # Filtreler + skor + rapor
    python run_pipeline.py spk           # SPK bültenlerini tara
    python run_pipeline.py all           # Hepsi sırayla
İlk tam çekim ~1-2 saat sürebilir (5 yıl x tüm evren, nezaket beklemeli).
Kesintide tekrar çalıştırın — kaldığı yerden devam eder.
"""
from __future__ import annotations

import argparse
import sys

import yaml

from src import db
from src.ingest_evds import ingest_fx_cpi
from src.ingest_tefas import ingest_breakdown, ingest_info, snapshot_universe
from src.metrics import compute_metrics
from src.redflags import scan_bulletins
from src.report import build_report
from src.screen import run_screens


def main() -> None:
    ap = argparse.ArgumentParser(description="Fon-Radar pipeline")
    ap.add_argument("step", choices=["ingest", "metrics", "screen", "spk", "all"])
    ap.add_argument("--config", default="config.yaml")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, encoding="utf-8"))
    con = db.connect(cfg["db_path"])

    if args.step in ("ingest", "all"):
        ingest_fx_cpi(con, cfg)
        ingest_info(con, cfg)
        ingest_breakdown(con, cfg)
        snapshot_universe(con)

    metrics_df = None
    if args.step in ("metrics", "all"):
        metrics_df = compute_metrics(con, cfg)

    if args.step in ("screen", "all"):
        if metrics_df is None:
            metrics_df = con.execute(
                "SELECT * FROM metrics_summary WHERE run_date = "
                "(SELECT max(run_date) FROM metrics_summary)"
            ).df()
            if metrics_df.empty:
                sys.exit("metrics_summary boş — önce 'metrics' adımını çalıştırın.")
        screens = run_screens(metrics_df, cfg)
        build_report(con, cfg, screens, cfg["output_dir"])

    if args.step in ("spk", "all"):
        extra = []
        try:
            extra = con.execute(
                "SELECT DISTINCT founder FROM metrics_summary"
            ).df()["founder"].dropna().tolist()[:100]
        except Exception:  # noqa: BLE001
            pass
        scan_bulletins(con, cfg, extra_names=extra)

    con.close()


if __name__ == "__main__":
    main()
