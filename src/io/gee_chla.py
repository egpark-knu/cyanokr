"""Chlorophyll-a proxy extraction for a lake polygon via GEE.

GEE does not host Sentinel-3 OLCI L2 chl-a, so we use Sentinel-2 MSI NDCI
(705 nm red-edge index) as the primary bloom proxy, with an option for
Sentinel-3 OLCI L1-derived NDCI-like index.

Sentinel-2 NDCI = (B5 − B4) / (B5 + B4)
  B4 (665 nm), B5 (705 nm).
  Validated for inland chl-a (Mishra & Mishra 2012, RSE).
  Resolution: 10–20 m; revisit 5 days (A+B).

Reference (chl-a calibration from NDCI):
  chl_a [mg/m³] ≈ 14.039 + 86.115 * NDCI + 194.325 * NDCI² (Mishra & Mishra, 2012)
"""
from __future__ import annotations

from datetime import date
from typing import Optional

import ee
import pandas as pd

from .gee_client import init, lake_circle, load_jrc_water_mask


def _s2_cloud_mask(img: "ee.Image") -> "ee.Image":
    """Mask clouds using QA60 + SCL."""
    scl = img.select("SCL")
    # SCL 3 cloud shadows, 8 medium cloud, 9 high cloud, 10 cirrus
    bad = scl.eq(3).Or(scl.eq(8)).Or(scl.eq(9)).Or(scl.eq(10))
    return img.updateMask(bad.Not())


def _s2_add_ndci_and_chla(img: "ee.Image") -> "ee.Image":
    ndci = img.normalizedDifference(["B5", "B4"]).rename("ndci")
    # Mishra & Mishra (2012) quadratic chl-a retrieval
    chla = (
        ndci.multiply(ndci).multiply(194.325)
        .add(ndci.multiply(86.115))
        .add(14.039)
        .rename("chla_ms2012")
    )
    return img.addBands([ndci, chla])


def fetch_s2_chla_timeseries(
    lat: float,
    lon: float,
    start: str,
    end: str,
    radius_m: float = 1500.0,
    use_water_mask: bool = True,
    scale_m: int = 20,
    max_cloud_pct: float = 30.0,
) -> pd.DataFrame:
    """Sentinel-2 SR HARMONIZED NDCI + Mishra-Mishra (2012) chl-a estimate.

    Returns DataFrame with columns ``date, ndci_mean, chla_ms2012, pixel_count``.
    """
    init()
    geom = lake_circle(lat, lon, radius_m)
    col = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterDate(start, end)
        .filterBounds(geom)
        .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", max_cloud_pct))
        .map(_s2_cloud_mask)
        .map(_s2_add_ndci_and_chla)
        .select(["ndci", "chla_ms2012"])
    )
    if use_water_mask:
        mask = load_jrc_water_mask(50)
        col = col.map(lambda img: img.updateMask(mask))

    def _reduce(img):
        stats = img.reduceRegion(
            reducer=ee.Reducer.mean().combine(ee.Reducer.count(), "", True),
            geometry=geom,
            scale=scale_m,
            maxPixels=1e9,
            bestEffort=True,
        )
        return ee.Feature(
            None,
            {
                "date": img.date().format("YYYY-MM-dd"),
                "ndci_mean": stats.get("ndci_mean"),
                "chla_ms2012": stats.get("chla_ms2012_mean"),
                "pixel_count": stats.get("ndci_count"),
            },
        )

    fc = col.map(_reduce).filter(ee.Filter.notNull(["ndci_mean"]))
    rows = [f["properties"] for f in fc.getInfo().get("features", [])]
    df = pd.DataFrame(rows)
    if not df.empty:
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values("date").reset_index(drop=True)
    return df


# Keep the legacy S3 function name for backward compatibility within this project
def fetch_chla_timeseries(*args, **kwargs) -> pd.DataFrame:
    """Default chl-a fetch = Sentinel-2 NDCI → chl-a (Mishra 2012)."""
    return fetch_s2_chla_timeseries(*args, **kwargs)
