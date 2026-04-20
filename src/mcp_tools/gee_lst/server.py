"""MCP server: MODIS + Landsat LST time series for lake polygon."""
from __future__ import annotations

import sys
from pathlib import Path

from fastmcp import FastMCP

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

from src.io.gee_lst import fetch_landsat_lst_timeseries, fetch_modis_lst_timeseries  # noqa: E402

mcp = FastMCP("cyanokr-gee-lst")


@mcp.tool()
def fetch_landsat_lst(
    lat: float,
    lon: float,
    start_date: str,
    end_date: str,
    radius_m: float = 1000.0,
) -> dict:
    """Landsat 8/9 surface temperature (°C) at a lake centroid."""
    df = fetch_landsat_lst_timeseries(lat=lat, lon=lon, start=start_date, end=end_date, radius_m=radius_m)
    if df.empty:
        return {"rows": [], "n": 0}
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return {"rows": df.to_dict(orient="records"), "n": len(df)}


@mcp.tool()
def fetch_modis_lst(
    lat: float,
    lon: float,
    start_date: str,
    end_date: str,
    radius_m: float = 2000.0,
) -> dict:
    """MODIS Terra+Aqua day LST (°C) at a lake centroid (daily cadence)."""
    df = fetch_modis_lst_timeseries(lat=lat, lon=lon, start=start_date, end=end_date, radius_m=radius_m)
    if df.empty:
        return {"rows": [], "n": 0}
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return {"rows": df.to_dict(orient="records"), "n": len(df)}


if __name__ == "__main__":
    mcp.run()
