"""MCP server: Sentinel-2 NDCI chl-a time series for lake polygon."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from fastmcp import FastMCP

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

from src.io.gee_chla import fetch_s2_chla_timeseries  # noqa: E402

mcp = FastMCP("cyanokr-gee-chla")


@mcp.tool()
def fetch_chla(
    lat: float,
    lon: float,
    start_date: str,
    end_date: str,
    radius_m: float = 1500.0,
    max_cloud_pct: float = 30.0,
) -> dict:
    """Fetch Sentinel-2 NDCI chl-a time series over a lake centroid.

    Uses JRC Global Surface Water mask to sample only persistent open-water.

    Args:
        lat, lon: Lake centroid (dam-side).
        start_date, end_date: ISO YYYY-MM-DD.
        radius_m: Buffer radius in meters.
        max_cloud_pct: Max scene cloud % to accept.

    Returns:
        {"rows": [{"date": "...", "ndci_mean": ..., "chla_ms2012": ..., "pixel_count": ...}, ...],
         "n": <int>}
    """
    df = fetch_s2_chla_timeseries(
        lat=lat, lon=lon,
        start=start_date, end=end_date,
        radius_m=radius_m,
        max_cloud_pct=max_cloud_pct,
    )
    if df.empty:
        return {"rows": [], "n": 0}
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return {"rows": df.to_dict(orient="records"), "n": len(df)}


if __name__ == "__main__":
    mcp.run()
