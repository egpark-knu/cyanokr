"""DEM-derived bathymetric hypsograph for Korean reservoirs.

Generates an H-A-V (elevation-area-volume) curve by slicing the Copernicus
30 m DEM at depth intervals around the dam centroid, within a buffer scaled
to the reservoir's surface area. This replaces the simple parabolic
synthetic hypsograph with one that reflects actual valley topography.

Scientific note (per Codex review W1):
  Korean multi-purpose dams are valley-carved; a parabolic A(h) ∝ (h/hmax)²
  distorts stratification depth and residence time. DEM-derived A(h) uses
  the pre-impoundment surface as a proxy for submerged basin shape, which
  follows established practice in lake / reservoir bathymetry modelling
  when high-resolution underwater surveys are unavailable (see Li et al.
  2021 Journal of Hydrology for a comparable DEM+constraint method on the
  Tibetan Plateau; GLOBathy dataset documentation).

Output: (depth_m, area_m2) tuples, plus derived volume.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Sequence

import numpy as np

logger = logging.getLogger("cyanokr.glm_runner.bathymetry")


DEM_DIR = Path("/Users/eungyupark/Dropbox/GeoAI/07_geodata/dem_30m_copernicus")


def _find_dem_tile(lat: float, lon: float) -> Path | None:
    """Locate the Copernicus DEM tile containing (lat, lon).

    Copernicus DSM tiles are organized by 1° bounding boxes with file
    name pattern Copernicus_DSM_COG_10_N{lat}_00_E{lon}_00_DEM.tif.
    """
    north = int(np.floor(lat))
    east = int(np.floor(lon))
    tile = DEM_DIR / f"Copernicus_DSM_COG_10_N{north:02d}_00_E{east:03d}_00_DEM.tif"
    return tile if tile.exists() else None


def dem_derived_hypsograph(
    lat: float,
    lon: float,
    max_depth_m: float,
    surface_area_km2: float,
    n_layers: int = 31,
) -> dict:
    """Compute a DEM-derived hypsograph for a reservoir.

    Algorithm:
      1. Open DEM tile containing (lat, lon).
      2. Buffer point by ``sqrt(surface_area_km2) * 1500 m`` (loose envelope).
      3. For each depth level h = 0 .. max_depth_m:
         - Count pixels with elevation ≤ (dam_crest - h)
         - Area(h) = pixel_count × pixel_area_m²
      4. Compute cumulative volume via trapezoidal rule.

    Returns dict compatible with GLM ``morphometry`` block:
      base_elev, crest_elev, bsn_vals, h, a, bsn_len, bsn_wid

    Raises FileNotFoundError if DEM tile is not on disk (fallback to synthetic
    parabola at caller).
    """
    try:
        import rasterio
        from rasterio.windows import Window
    except ImportError as e:
        raise RuntimeError("rasterio not installed — `uv pip install rasterio`") from e

    tile = _find_dem_tile(lat, lon)
    if tile is None:
        raise FileNotFoundError(
            f"No Copernicus DEM tile at {DEM_DIR} covering ({lat}, {lon})"
        )

    with rasterio.open(tile) as src:
        # Find pixel containing the centroid
        row, col = src.index(lon, lat)
        # Envelope in pixels: sqrt(A_km2) × factor
        buffer_m = (surface_area_km2 ** 0.5) * 1500.0
        # DEM pixel is ~30 m
        pixel_m = abs(src.res[0]) * 111_111  # deg → m approx at mid-lat
        # Actually Copernicus COG 30m is in geographic coord. Use approx 30 m
        pixel_m = 30.0
        half_w = int(buffer_m / pixel_m)
        win = Window(
            col_off=max(0, col - half_w),
            row_off=max(0, row - half_w),
            width=min(src.width, 2 * half_w),
            height=min(src.height, 2 * half_w),
        )
        dem = src.read(1, window=win).astype("float32")

    dem = np.where((dem < -1000) | (dem > 9000), np.nan, dem)

    # Estimate reservoir surface elevation: use the minimum elevation within a
    # tight core buffer (≤ 500 m from centroid). In a flooded valley the
    # centroid sits near the water surface, so local minimum ≈ waterline.
    # This avoids hills biasing the median upward.
    ny, nx = dem.shape
    cy, cx = ny // 2, nx // 2
    core = 16  # ~480 m radius at 30 m pixel
    y0, y1 = max(0, cy - core), min(ny, cy + core)
    x0, x1 = max(0, cx - core), min(nx, cx + core)
    core_vals = dem[y0:y1, x0:x1]
    core_vals = core_vals[~np.isnan(core_vals)]
    if len(core_vals) == 0:
        crest_elev = float(np.nanmin(dem[~np.isnan(dem)]))
    else:
        crest_elev = float(np.nanpercentile(core_vals, 10))  # 10th percentile ≈ waterline proxy
    # The reservoir impounds water UP TO crest_elev. Volume = cells below crest
    # minus cells below (crest - max_depth).
    base_elev = crest_elev - max_depth_m

    # Depth grid 0 .. max_depth
    h_m = np.linspace(0.0, max_depth_m, n_layers)
    # Elevation grid (submerged surface at each depth h from basin bottom)
    elev_levels = base_elev + h_m  # (base + h)
    pixel_area_m2 = pixel_m * pixel_m

    areas = []
    for e in elev_levels:
        # Area submerged = cells with elevation <= e (below waterline)
        # but clamped to ≥ base_elev (basin)
        submerged = (dem <= e) & (dem >= base_elev) & ~np.isnan(dem)
        areas.append(float(submerged.sum()) * pixel_area_m2)

    areas = np.asarray(areas)

    # Normalize top area to match published surface_area_km2
    target_surface_m2 = surface_area_km2 * 1_000_000.0
    if areas[-1] > 0:
        scale = target_surface_m2 / areas[-1]
    else:
        # DEM probably didn't see the reservoir footprint (dam built after DEM epoch).
        # Fall back to parabolic scaled to target surface.
        logger.warning(
            f"DEM hypsograph gave zero top-area; falling back to synthetic parabola "
            f"scaled to {surface_area_km2:.2f} km²"
        )
        areas = (h_m / max_depth_m) ** 2 * target_surface_m2
        scale = 1.0
    areas = areas * scale

    # Ensure monotonic non-decreasing (GLM requires)
    areas = np.maximum.accumulate(areas)

    # Floor bottom area at 0.1 % of surface so GLM can create a layer with non-zero volume
    min_bottom = 0.001 * target_surface_m2
    for i in range(len(areas)):
        if areas[i] < min_bottom:
            areas[i] = min_bottom
        else:
            break
    areas = np.maximum.accumulate(areas)

    # bsn_len, bsn_wid: use sqrt(top_area) as rough square envelope
    side_m = float(target_surface_m2 ** 0.5)

    return {
        "base_elev": float(base_elev),
        "crest_elev": float(crest_elev),
        "bsn_vals": int(n_layers),
        "h": (base_elev + h_m).tolist(),  # absolute elevation values
        "a": areas.tolist(),
        "bsn_len": side_m,
        "bsn_wid": side_m,
        "source": "dem_derived_copernicus_30m",
        "dem_tile": str(tile),
    }
