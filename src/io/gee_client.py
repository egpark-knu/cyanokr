"""Earth Engine client — lightweight wrapper around ee.Initialize + geometry loaders."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import ee

# Default project from user's GEE account. Override via EE_PROJECT env var.
DEFAULT_EE_PROJECT = os.environ.get("EE_PROJECT", "mas-gmail-agent")


@lru_cache(maxsize=1)
def init(project: str | None = None) -> str:
    """Initialize EE once. Returns the project used."""
    proj = project or DEFAULT_EE_PROJECT
    try:
        ee.Initialize(project=proj)
    except Exception:
        # Fallback: try auth first
        ee.Authenticate()
        ee.Initialize(project=proj)
    return proj


def lake_point(lat: float, lon: float) -> "ee.Geometry":
    return ee.Geometry.Point([lon, lat])


def lake_circle(lat: float, lon: float, radius_m: float) -> "ee.Geometry":
    return lake_point(lat, lon).buffer(radius_m)


def load_jrc_water_mask(threshold_pct: int = 50) -> "ee.Image":
    """JRC Global Surface Water occurrence ≥ threshold_pct as a water mask."""
    gsw = ee.Image("JRC/GSW1_4/GlobalSurfaceWater")
    return gsw.select("occurrence").gte(threshold_pct)
