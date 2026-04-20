"""§4.1 Table-ready per-lake thermal-skill aggregator.

Given a calibrated v0.9.4+ GLM output.nc and the lake centroid,
produces a single-row CSV in the format the manuscript §4.1 Results
promises. Designed to be called in a loop over the five Tier A lakes
once all per-lake calibrated GLM runs exist.

Columns (manuscript-ready):
    lake, period, N_landsat, landsat_rmse_c, landsat_bias_c,
    landsat_r, landsat_nse, landsat_kge,
    N_modis, modis_rmse_c, modis_bias_c, modis_r, modis_nse, modis_kge

Usage:
    python -m src.analysis.thermal_skill_table soyang \\
        output/glm_runs/soyang_2024-06-01_2024-09-30/output.nc \\
        2024-06-01 2024-09-30 37.9493 127.8169
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger("cyanokr.analysis.thermal_skill_table")
REPO_ROOT = Path(__file__).resolve().parents[2]
TABLE_PATH = REPO_ROOT / "output" / "logs" / "thermal_skill_table.csv"

COLUMNS = [
    "lake", "period", "glm_version",
    "N_landsat", "landsat_rmse_c", "landsat_bias_c", "landsat_r", "landsat_nse", "landsat_kge",
    "N_modis",   "modis_rmse_c",   "modis_bias_c",   "modis_r",   "modis_nse",   "modis_kge",
]


def build_row(lake: str, glm_nc: Path, start: str, end: str, lat: float, lon: float,
              glm_version: str = "v0.9.4") -> dict:
    from src.analysis.thermal_validation import validate_thermal
    from src.io.gee_client import init as ee_init
    from src.io.gee_lst import fetch_modis_lst_timeseries, fetch_landsat_lst_timeseries

    ee_init()
    modis = fetch_modis_lst_timeseries(lat, lon, start, end)
    modis["date"] = pd.to_datetime(modis["date"])
    modis_daily = modis.groupby("date", as_index=False)["lst_c"].mean()
    landsat = fetch_landsat_lst_timeseries(lat, lon, start, end)
    landsat["date"] = pd.to_datetime(landsat["date"])
    landsat_daily = landsat.groupby("date", as_index=False)["lst_c"].mean()

    r_m = validate_thermal(lake, glm_nc, modis_daily)
    r_l = validate_thermal(lake, glm_nc, landsat_daily)

    return {
        "lake": lake,
        "period": f"{start}..{end}",
        "glm_version": glm_version,
        "N_landsat": r_l.n_matched,
        "landsat_rmse_c": round(r_l.rmse_c, 2),
        "landsat_bias_c": round(r_l.bias_c, 2),
        "landsat_r":      round(r_l.pearson_r, 3),
        "landsat_nse":    round(r_l.nse, 3),
        "landsat_kge":    round(r_l.kge, 3),
        "N_modis":        r_m.n_matched,
        "modis_rmse_c":   round(r_m.rmse_c, 2),
        "modis_bias_c":   round(r_m.bias_c, 2),
        "modis_r":        round(r_m.pearson_r, 3),
        "modis_nse":      round(r_m.nse, 3),
        "modis_kge":      round(r_m.kge, 3),
    }


def upsert(row: dict, table_path: Path = TABLE_PATH) -> Path:
    """Append or replace the row for this (lake, period) in the table."""
    table_path.parent.mkdir(parents=True, exist_ok=True)
    if table_path.exists():
        df = pd.read_csv(table_path)
    else:
        df = pd.DataFrame(columns=COLUMNS)
    mask = (df["lake"] == row["lake"]) & (df["period"] == row["period"])
    df = df[~mask]
    df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    df = df[COLUMNS]
    df.sort_values(["lake", "period"]).to_csv(table_path, index=False)
    return table_path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("lake")
    p.add_argument("glm_nc", type=Path)
    p.add_argument("start")
    p.add_argument("end")
    p.add_argument("lat", type=float)
    p.add_argument("lon", type=float)
    p.add_argument("--glm-version", default="v0.9.4")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
    row = build_row(args.lake, args.glm_nc, args.start, args.end, args.lat, args.lon, args.glm_version)
    print(row)
    out = upsert(row)
    print(f"upserted -> {out}")


if __name__ == "__main__":
    main()
