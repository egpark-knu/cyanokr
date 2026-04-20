#!/usr/bin/env python
"""Supplementary S1: KMA ASOS vs ERA5 air-temperature cross-check.

For each Tier A reservoir, pull the nearest ASOS station's hourly record
over Jun-Sep 2024, resample to daily mean, and compare against the
per-lake ERA5 ``met.csv`` AirTemp column that drives the GLM forcing.

The paper's §3.2 claim is that meteorology is observation-anchored and
never tuned post-hoc; this script produces the primary-source audit
artifact (per-lake daily delta_c, five-panel figure) to back that claim.

Outputs
-------
output/logs/asos_vs_era5_<lake>.csv      per-lake daily comparison table
output/figs/figS1_asos_vs_era5.png       five-panel comparison figure
output/logs/asos_vs_era5_summary.csv     per-lake bias / RMSE / r summary

Run
---
$ .venv/bin/python scripts/05_asos_vs_era5_crosscheck.py
"""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.io.kma import TIER_A_ASOS_STATION, compare_asos_to_era5_met, fetch_asos_for_lake

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
logger = logging.getLogger("cyanokr.s1_asos_era5")

REPO = Path(__file__).resolve().parent.parent
START = date(2024, 6, 1)
END = date(2024, 9, 30)


def _month_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """Yield [(chunk_start, chunk_end), ...] calendar-month chunks.

    The KMA APIHub ``kma_sfctm3.php`` endpoint silently caps responses to
    approximately the most recent 30 days regardless of the requested
    ``tm1..tm2`` span. Monthly chunks stay inside that cap.
    """
    from datetime import timedelta
    chunks: list[tuple[date, date]] = []
    cur = start
    while cur <= end:
        # first day of next calendar month
        if cur.month == 12:
            next_first = date(cur.year + 1, 1, 1)
        else:
            next_first = date(cur.year, cur.month + 1, 1)
        chunk_end = min(next_first - timedelta(days=1), end)
        chunks.append((cur, chunk_end))
        cur = next_first
    return chunks


def fetch_asos_for_lake_chunked(lake: str, start: date, end: date) -> pd.DataFrame:
    """Monthly-chunked ASOS fetch; concatenates and de-duplicates."""
    parts: list[pd.DataFrame] = []
    for c_start, c_end in _month_chunks(start, end):
        logger.info("  chunk %s..%s", c_start, c_end)
        df = fetch_asos_for_lake(lake, c_start, c_end)
        if not df.empty:
            parts.append(df)
    if not parts:
        return pd.DataFrame()
    full = pd.concat(parts, ignore_index=True)
    full = full.drop_duplicates(subset=["time", "stn_id"]).sort_values("time").reset_index(drop=True)
    return full


def _summary_row(lake: str, merged: pd.DataFrame) -> dict:
    if merged.empty:
        return {"lake": lake, "n_days": 0, "bias_c": None, "rmse_c": None, "pearson_r": None}
    delta = merged["delta_c"].to_numpy(dtype=float)
    asos = merged["asos_temp_c_daily_mean"].to_numpy(dtype=float)
    era5 = merged["era5_temp_c_daily_mean"].to_numpy(dtype=float)
    n = len(delta)
    bias = float(np.mean(delta))
    rmse = float(np.sqrt(np.mean(delta**2)))
    if n >= 2 and np.std(asos) > 0 and np.std(era5) > 0:
        r = float(np.corrcoef(asos, era5)[0, 1])
    else:
        r = None
    return {
        "lake": lake,
        "stn_id": TIER_A_ASOS_STATION[lake],
        "n_days": n,
        "bias_c": round(bias, 3),
        "rmse_c": round(rmse, 3),
        "pearson_r": round(r, 3) if r is not None else None,
    }


def _plot_panel(ax, lake: str, merged: pd.DataFrame) -> None:
    import matplotlib.dates as mdates

    if merged.empty:
        ax.text(0.5, 0.5, f"{lake}: no overlap", ha="center", va="center", transform=ax.transAxes)
        ax.set_title(lake)
        return
    # Convert the python-date column back to Timestamps for plotting.
    merged = merged.copy()
    merged["ts"] = pd.to_datetime(merged["date"])
    ax.plot(merged["ts"], merged["asos_temp_c_daily_mean"], label="KMA ASOS",
            color="#0b6fa4", linewidth=1.2)
    ax.plot(merged["ts"], merged["era5_temp_c_daily_mean"], label="ERA5",
            color="#c94f3c", linewidth=1.2, linestyle="--")
    stn = TIER_A_ASOS_STATION[lake]
    bias = (merged["era5_temp_c_daily_mean"] - merged["asos_temp_c_daily_mean"]).mean()
    rmse = np.sqrt(((merged["era5_temp_c_daily_mean"] - merged["asos_temp_c_daily_mean"])**2).mean())
    ax.set_title(f"{lake} (ASOS {stn})  bias={bias:+.2f}°C  RMSE={rmse:.2f}°C", fontsize=10)
    ax.set_ylabel("Daily-mean T (°C)")
    ax.grid(alpha=0.3)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))


def main() -> None:
    log_dir = REPO / "output" / "logs"
    fig_dir = REPO / "output" / "figs"
    log_dir.mkdir(parents=True, exist_ok=True)
    fig_dir.mkdir(parents=True, exist_ok=True)

    lakes = list(TIER_A_ASOS_STATION)
    per_lake_dfs: dict[str, pd.DataFrame] = {}
    summary_rows: list[dict] = []

    for lake in lakes:
        logger.info("ASOS fetch lake=%s stn=%d %s..%s (monthly-chunked)",
                    lake, TIER_A_ASOS_STATION[lake], START, END)
        try:
            asos = fetch_asos_for_lake_chunked(lake, START, END)
        except Exception as e:  # noqa: BLE001
            logger.error("ASOS fetch failed for %s: %s", lake, e)
            continue
        logger.info("  ASOS rows=%d unique-days=%d", len(asos),
                    asos["time"].dt.date.nunique() if not asos.empty else 0)

        met_csv = REPO / "data" / "processed" / lake / "met.csv"
        if not met_csv.exists():
            logger.error("ERA5 met.csv missing for %s at %s", lake, met_csv)
            continue

        merged = compare_asos_to_era5_met(asos, met_csv)
        per_lake_dfs[lake] = merged
        out_csv = log_dir / f"asos_vs_era5_{lake}.csv"
        merged.to_csv(out_csv, index=False)
        logger.info("  wrote %s (%d days)", out_csv, len(merged))
        summary_rows.append(_summary_row(lake, merged))

    # Summary CSV
    summary = pd.DataFrame(summary_rows)
    summary_path = log_dir / "asos_vs_era5_summary.csv"
    summary.to_csv(summary_path, index=False)
    logger.info("summary -> %s", summary_path)
    print("\n=== ASOS vs ERA5 daily-mean summary (Jun-Sep 2024) ===")
    print(summary.to_string(index=False))

    # Figure S1: five-panel daily traces
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(5, 1, figsize=(9, 11), sharex=True)
    for ax, lake in zip(axes, lakes):
        _plot_panel(ax, lake, per_lake_dfs.get(lake, pd.DataFrame()))
    axes[0].legend(loc="upper left", fontsize=9)
    axes[-1].set_xlabel("Date")
    fig.suptitle("Fig. S1 — ERA5 vs KMA ASOS daily-mean air temperature (Jun-Sep 2024)", fontsize=12)
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    fig_path = fig_dir / "figS1_asos_vs_era5.png"
    fig.savefig(fig_path, dpi=150)
    logger.info("figure -> %s", fig_path)


if __name__ == "__main__":
    main()
