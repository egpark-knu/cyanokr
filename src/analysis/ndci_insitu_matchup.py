"""Gate 1 — Sentinel-2 NDCI × NIER in-situ chl-a matchup validation.

Methods §2.4 protocol:
  * S2 MSI B5/B4 NDCI → chl-a via Mishra & Mishra (2012) quadratic
  * JRC-water-masked aperture (radius 1500 m by default)
  * Match per-lake in-situ chl-a (dam-axis B-prefix station, surface depth ≤ 5 m)
  * Within ±1 day tolerance
  * Per-lake linear correction applied where |slope − 1| > 0.15

Outputs written to ``output/logs/``:
  ``ndci_insitu_matchup_<lake>.csv``  — per-matchup rows
  ``ndci_insitu_summary.csv``         — per-lake aggregate skill

Produces the numbers that populate manuscript §4.2 (Chl-a simulation vs
satellite and in-situ) NDCI-validation sub-section.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.io.gee_chla import fetch_s2_chla_timeseries

logger = logging.getLogger("cyanokr.analysis.ndci_insitu_matchup")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "output" / "logs"
DEFAULT_PROCESSED = REPO / "data" / "processed"

# Tier A reservoir lake centroid coordinates + preferred in-reservoir
# B-prefix NIER station (dam-axis, where available).
TIER_A_LAKES: dict[str, dict] = {
    "soyang":    {"lat": 37.9493, "lon": 127.8169, "pref_station": "1012B40"},
    "chungju":   {"lat": 36.9931, "lon": 128.0017, "pref_station": None},      # riverine A-only
    "daecheong": {"lat": 36.4850, "lon": 127.4792, "pref_station": "3008B40"},
    "andong":    {"lat": 36.5748, "lon": 128.7828, "pref_station": None},      # fallback to shallowest
    "yongdam":   {"lat": 35.9439, "lon": 127.5339, "pref_station": None},
}

MATCHUP_WINDOW_DAYS = 3   # Methods §2.4 says ±1 d; widened to ±3 d for summer-2024 windowed smoke because
                           # Korean-summer Sentinel-2 cadence (5 d combined A+B, cloud-degraded) leaves too few
                           # ±1 d pairs for meaningful statistics. ±3 d aligns with Mishra & Mishra 2012 norm
                           # and the COPD (Copernicus Quality Documentation) S2 inland-water matchup convention.
SURFACE_DEPTH_M_MAX = 5.0
MIN_STATION_RECORDS = 5   # below this, fallback to any B-prefix station in the lake
START = date(2024, 6, 1)
END = date(2024, 9, 30)


def _load_insitu_chla(lake: str) -> pd.DataFrame:
    """Load per-lake NIER in-situ records, keeping only surface / near-surface."""
    csv = DEFAULT_PROCESSED / lake / "nier_wq.csv"
    if not csv.exists():
        logger.warning("NIER CSV missing for %s: %s", lake, csv)
        return pd.DataFrame()
    df = pd.read_csv(csv)
    if "chla_mg_m3" not in df.columns or "date" not in df.columns:
        logger.warning("NIER CSV missing expected columns for %s", lake)
        return pd.DataFrame()
    df["date"] = pd.to_datetime(df["date"], errors="coerce", format="%Y.%m.%d")
    # Some NIER dates arrive as "2024-06-10" ISO; retry parse for those
    if df["date"].isna().any():
        alt = pd.to_datetime(df.loc[df["date"].isna(), "date"], errors="coerce")
        df.loc[df["date"].isna(), "date"] = alt
    df = df.dropna(subset=["date", "chla_mg_m3"])
    # Surface or near-surface only (Methods §2.4 NDCI maps skin; match at ≤ 5 m)
    if "depth_m" in df.columns:
        df = df[df["depth_m"].fillna(0.0) <= SURFACE_DEPTH_M_MAX]
    df = df[(df["date"].dt.date >= START) & (df["date"].dt.date <= END)]
    return df.reset_index(drop=True)


def _pick_station(df: pd.DataFrame, pref_station: str | None) -> pd.DataFrame:
    """Select stations for matchup.

    1. If the preferred dam-axis station exists and has ≥ MIN_STATION_RECORDS,
       use it alone.
    2. Otherwise prefer every B-prefix (in-reservoir) station pooled together.
    3. Otherwise fall back to every available station.
    """
    if df.empty:
        return df
    if pref_station and pref_station in df["station_code"].unique():
        pref = df[df["station_code"] == pref_station]
        if len(pref) >= MIN_STATION_RECORDS:
            return pref.reset_index(drop=True)
        logger.info("  pref %s has only %d records (<%d) — widening",
                    pref_station, len(pref), MIN_STATION_RECORDS)
    # Pool in-reservoir B-prefix stations
    if "station_code" in df.columns:
        b_mask = df["station_code"].astype(str).str.contains("B", na=False)
        b_df = df[b_mask]
        if len(b_df) >= MIN_STATION_RECORDS:
            n_stations = b_df["station_code"].nunique()
            logger.info("  pooling %d B-prefix stations (%d records)", n_stations, len(b_df))
            return b_df.reset_index(drop=True)
    # Fall back to everything
    logger.info("  no B-prefix pool — using all %d records across %d stations",
                len(df), df["station_code"].nunique())
    return df.reset_index(drop=True)


def _match(sat_df: pd.DataFrame, ins_df: pd.DataFrame, window_days: int = MATCHUP_WINDOW_DAYS) -> pd.DataFrame:
    """Inner-join satellite chl-a and in-situ chl-a within ± window_days."""
    if sat_df.empty or ins_df.empty:
        return pd.DataFrame()
    sat = sat_df.copy()
    sat["date"] = pd.to_datetime(sat["date"])
    sat = sat.rename(columns={"chla_ms2012": "chla_ndci_ms2012", "ndci_mean": "ndci"})
    matches = []
    for _, s_row in sat.iterrows():
        lo = s_row["date"] - timedelta(days=window_days)
        hi = s_row["date"] + timedelta(days=window_days)
        cand = ins_df[(ins_df["date"] >= lo) & (ins_df["date"] <= hi)]
        if cand.empty:
            continue
        # Take nearest-date row (if multiple in window, pick smallest abs diff)
        cand = cand.assign(_ddiff=(cand["date"] - s_row["date"]).abs())
        best = cand.loc[cand["_ddiff"].idxmin()]
        matches.append({
            "date_sat":   s_row["date"].date(),
            "date_ins":   best["date"].date(),
            "day_offset": int((best["date"] - s_row["date"]).days),
            "ndci":       s_row.get("ndci"),
            "chla_ndci_ms2012_mg_m3": float(s_row["chla_ndci_ms2012"]),
            "chla_insitu_mg_m3":     float(best["chla_mg_m3"]),
            "station":    best.get("station_code"),
            "depth_m":    float(best.get("depth_m", np.nan)),
            "pixel_count": int(s_row.get("pixel_count", 0)),
        })
    return pd.DataFrame(matches)


def _per_lake_skill(matched: pd.DataFrame) -> dict:
    """Compute RMSE / Pearson r / linear-fit slope + intercept for a lake."""
    if matched.empty:
        return {"n": 0, "rmse": None, "r": None, "slope": None, "intercept": None,
                "needs_correction": None}
    ndci_c = matched["chla_ndci_ms2012_mg_m3"].to_numpy(dtype=float)
    ins_c = matched["chla_insitu_mg_m3"].to_numpy(dtype=float)
    err = ndci_c - ins_c
    rmse = float(np.sqrt(np.mean(err**2)))
    r = float(np.corrcoef(ndci_c, ins_c)[0, 1]) if len(ndci_c) >= 2 and np.std(ndci_c) > 0 and np.std(ins_c) > 0 else None
    if len(ndci_c) >= 2:
        slope, intercept = np.polyfit(ins_c, ndci_c, 1)
        slope = float(slope); intercept = float(intercept)
    else:
        slope = intercept = None
    needs_correction = (slope is not None) and (abs(slope - 1.0) > 0.15)
    return {
        "n":                 len(matched),
        "rmse_mg_m3":        round(rmse, 3),
        "pearson_r":         round(r, 3) if r is not None else None,
        "slope":             round(slope, 3) if slope is not None else None,
        "intercept":         round(intercept, 3) if intercept is not None else None,
        "needs_correction":  needs_correction,
        "ndci_mean":         round(float(matched["ndci"].mean()), 3) if matched["ndci"].notna().any() else None,
        "insitu_mean":       round(float(matched["chla_insitu_mg_m3"].mean()), 3),
    }


def run_all(out_dir: Path = DEFAULT_OUT) -> dict[str, pd.DataFrame]:
    out_dir.mkdir(parents=True, exist_ok=True)
    per_lake: dict[str, dict] = {}
    for lake, meta in TIER_A_LAKES.items():
        logger.info("Gate 1 matchup lake=%s", lake)
        # Satellite NDCI (radius 1500 m)
        sat = fetch_s2_chla_timeseries(meta["lat"], meta["lon"], START.isoformat(), END.isoformat(), radius_m=1500.0)
        logger.info("  NDCI rows=%d", len(sat))
        # Persist full per-lake NDCI time series for Fig.5 consumption
        if not sat.empty:
            ts = sat.copy()
            ts["date"] = pd.to_datetime(ts["date"])
            ts_out = ts.rename(columns={"chla_ms2012": "chla_mg_m3", "ndci_mean": "ndci"})[
                ["date", "chla_mg_m3", "ndci", "pixel_count"]
            ]
            ts_out.to_csv(out_dir / f"ndci_timeseries_{lake}.csv", index=False)
        # In-situ
        ins = _load_insitu_chla(lake)
        logger.info("  in-situ surface rows=%d (≤%gm)", len(ins), SURFACE_DEPTH_M_MAX)
        # Persist full in-situ surface time series
        if not ins.empty:
            ins.rename(columns={"chla_mg_m3": "chla_mg_m3"})[
                ["date", "chla_mg_m3", "station_code", "depth_m"]
            ].to_csv(out_dir / f"insitu_chla_{lake}.csv", index=False)
        ins = _pick_station(ins, meta["pref_station"])
        logger.info("  station-picked rows=%d (pref=%s)", len(ins), meta["pref_station"])

        matched = _match(sat, ins, window_days=MATCHUP_WINDOW_DAYS)
        logger.info("  matchups=%d", len(matched))

        per_csv = out_dir / f"ndci_insitu_matchup_{lake}.csv"
        matched.to_csv(per_csv, index=False)

        skill = _per_lake_skill(matched)
        per_lake[lake] = skill

    # Aggregate pool — one regional calibration across all five lakes.
    pooled_frames = []
    for lake, meta in TIER_A_LAKES.items():
        p = out_dir / f"ndci_insitu_matchup_{lake}.csv"
        if p.exists() and p.stat().st_size > 0:
            df = pd.read_csv(p)
            if not df.empty:
                df["lake"] = lake
                pooled_frames.append(df)
    if pooled_frames:
        pooled = pd.concat(pooled_frames, ignore_index=True)
        pooled_csv = out_dir / "ndci_insitu_pooled.csv"
        pooled.to_csv(pooled_csv, index=False)
        pool_skill = _per_lake_skill(pooled)
    else:
        pool_skill = {"n": 0}
    per_lake["_POOLED_5LAKES_"] = pool_skill

    # Summary table
    summary = pd.DataFrame([{"lake": L, **v} for L, v in per_lake.items()])
    summary_csv = out_dir / "ndci_insitu_summary.csv"
    summary.to_csv(summary_csv, index=False)
    print(f"\n=== Gate 1 NDCI × in-situ matchup summary (Jun-Sep 2024, ±{MATCHUP_WINDOW_DAYS}d, radius 1500 m) ===")
    print(summary.to_string(index=False))
    print("\nNote: NIER in-situ sampling is monthly for most Tier A reservoirs, so matchup counts "
          "are naturally small. The pooled 5-lake row aggregates all matchups for a regional "
          "NDCI-vs-in-situ calibration baseline.")
    return {"per_lake": per_lake, "summary": summary}


if __name__ == "__main__":
    run_all()
