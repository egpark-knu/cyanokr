"""MODIS + Landsat LST extraction for a lake polygon.

Priority: Landsat ST (30-100 m thermal) → MODIS MOD11A1/MYD11A1 (1 km, daily).
For surface T validation against GLM surface-layer T.
"""
from __future__ import annotations

import ee
import pandas as pd

from .gee_client import init, lake_circle, load_jrc_water_mask


_LANDSAT_COEFF = 0.00341802
_LANDSAT_OFFSET = 149.0


def _landsat_to_kelvin(img: "ee.Image") -> "ee.Image":
    """Landsat 8/9 ST_B10 raw DN → Kelvin, mask poor QA."""
    k = img.select("ST_B10").multiply(_LANDSAT_COEFF).add(_LANDSAT_OFFSET)
    # QA_PIXEL: keep only clear-surface + clear-over-water
    qa = img.select("QA_PIXEL")
    clear = qa.bitwiseAnd(1 << 6).neq(0)  # clear
    water = qa.bitwiseAnd(1 << 7).neq(0)
    return k.updateMask(clear.Or(water)).rename("lst_k").copyProperties(img, ["system:time_start"])


def fetch_landsat_lst_timeseries(
    lat: float,
    lon: float,
    start: str,
    end: str,
    radius_m: float = 1000.0,
    use_water_mask: bool = True,
) -> pd.DataFrame:
    """Mean Landsat 8/9 surface temperature (Kelvin) over a lake AOI."""
    init()
    geom = lake_circle(lat, lon, radius_m)
    l8 = ee.ImageCollection("LANDSAT/LC08/C02/T1_L2").filterDate(start, end).filterBounds(geom)
    l9 = ee.ImageCollection("LANDSAT/LC09/C02/T1_L2").filterDate(start, end).filterBounds(geom)
    col = l8.merge(l9).map(_landsat_to_kelvin)
    if use_water_mask:
        mask = load_jrc_water_mask(50)
        col = col.map(lambda img: img.updateMask(mask))

    def _reduce(img):
        stats = img.reduceRegion(
            reducer=ee.Reducer.mean().combine(ee.Reducer.count(), "", True),
            geometry=geom,
            scale=100,
            maxPixels=1e9,
            bestEffort=True,
        )
        return ee.Feature(
            None,
            {
                "date": img.date().format("YYYY-MM-dd"),
                "lst_k": stats.get("lst_k_mean"),
                "pixel_count": stats.get("lst_k_count"),
                "sensor": "Landsat",
            },
        )

    fc = col.map(_reduce).filter(ee.Filter.notNull(["lst_k"]))
    rows = [f["properties"] for f in fc.getInfo().get("features", [])]
    df = pd.DataFrame(rows)
    if not df.empty:
        df["date"] = pd.to_datetime(df["date"])
        df["lst_c"] = df["lst_k"] - 273.15
        df = df.sort_values("date").reset_index(drop=True)
    return df


def fetch_modis_lst_timeseries(
    lat: float,
    lon: float,
    start: str,
    end: str,
    radius_m: float = 2000.0,
    use_water_mask: bool = True,
) -> pd.DataFrame:
    """Mean MODIS Terra+Aqua LST (day) over a lake AOI. Daily cadence."""
    init()
    geom = lake_circle(lat, lon, radius_m)

    def _prep(col_id, band):
        col = (
            ee.ImageCollection(col_id)
            .filterDate(start, end)
            .filterBounds(geom)
            .select(band)
        )
        return col.map(lambda img: img.multiply(0.02).rename("lst_k").copyProperties(img, ["system:time_start"]))

    terra = _prep("MODIS/061/MOD11A1", "LST_Day_1km")
    aqua = _prep("MODIS/061/MYD11A1", "LST_Day_1km")
    col = terra.merge(aqua)
    if use_water_mask:
        mask = load_jrc_water_mask(50)
        col = col.map(lambda img: img.updateMask(mask))

    def _reduce(img):
        stats = img.reduceRegion(
            reducer=ee.Reducer.mean().combine(ee.Reducer.count(), "", True),
            geometry=geom,
            scale=1000,
            maxPixels=1e9,
            bestEffort=True,
        )
        return ee.Feature(
            None,
            {
                "date": img.date().format("YYYY-MM-dd"),
                "lst_k": stats.get("lst_k_mean"),
                "pixel_count": stats.get("lst_k_count"),
                "sensor": "MODIS",
            },
        )

    fc = col.map(_reduce).filter(ee.Filter.notNull(["lst_k"]))
    rows = [f["properties"] for f in fc.getInfo().get("features", [])]
    df = pd.DataFrame(rows)
    if not df.empty:
        df["date"] = pd.to_datetime(df["date"])
        df["lst_c"] = df["lst_k"] - 273.15
        df = df.sort_values("date").reset_index(drop=True)
    return df
