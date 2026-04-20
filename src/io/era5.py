"""ERA5 hourly reanalysis fetcher for lake centroids (via CDS API).

Produces daily-aggregated met forcing compatible with GLM's ``met.csv``:
  - ShortWave (W/m²)
  - LongWave (W/m²)
  - AirTemp (°C)
  - RelHum (%)
  - WindSpeed (m/s at 10 m)
  - Rain (m/day)  — GLM expects meters per day
  - Snow (m/day)  — 0 for our Korean reservoirs

ERA5 variables used (hourly single-level):
  - 2m_temperature (K) → AirTemp
  - 2m_dewpoint_temperature (K) → RelHum via Magnus formula
  - 10m_u_component_of_wind, 10m_v_component_of_wind → WindSpeed
  - surface_solar_radiation_downwards (J/m²) → ShortWave (W/m²)
  - surface_thermal_radiation_downwards (J/m²) → LongWave (W/m²)
  - total_precipitation (m) → Rain (m/day)

Requires CDS API credentials at ~/.cdsapirc. If missing, ``check_credentials``
returns False and callers can skip / flag.
"""
from __future__ import annotations

import logging
import os
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger("cyanokr.io.era5")


def check_credentials() -> bool:
    """True if ~/.cdsapirc exists AND contains a key line."""
    path = Path.home() / ".cdsapirc"
    if not path.exists():
        return False
    try:
        contents = path.read_text()
        return "key" in contents and "url" in contents
    except Exception:
        return False


def credentials_setup_instructions() -> str:
    return (
        "ERA5 access via CDS API requires credentials:\n"
        "  1. Register at https://cds.climate.copernicus.eu\n"
        "  2. Accept the ERA5 license at the dataset page\n"
        "  3. Copy your API key from the user profile to ~/.cdsapirc:\n"
        "     url: https://cds.climate.copernicus.eu/api\n"
        "     key: <your-uid>:<your-api-key>\n"
    )


def _dewpoint_to_rh(t2m_k: np.ndarray, td2m_k: np.ndarray) -> np.ndarray:
    """Compute relative humidity (%) from 2m T and dewpoint (Kelvin) using Magnus."""
    a, b = 17.625, 243.04
    t_c = t2m_k - 273.15
    td_c = td2m_k - 273.15
    num = np.exp(a * td_c / (b + td_c))
    den = np.exp(a * t_c / (b + t_c))
    return np.clip(100.0 * num / den, 0.0, 100.0)


def fetch_era5_hourly(
    lat: float,
    lon: float,
    start: date,
    end: date,
    out_nc: Path,
    dataset: str = "reanalysis-era5-single-levels",
) -> Path:
    """Download ERA5 hourly data for a single grid cell (nearest to lat/lon).

    Uses a 0.25° box around the point to guarantee a grid-cell hit.

    Returns the path to the downloaded NetCDF.
    """
    if not check_credentials():
        raise RuntimeError(credentials_setup_instructions())

    import cdsapi
    from datetime import timedelta

    c = cdsapi.Client()
    area = [lat + 0.2, lon - 0.2, lat - 0.2, lon + 0.2]  # N, W, S, E

    # Build the ACTUAL (year, month, day) set covered by [start, end] rather
    # than a full cross-product of all possible values. The CDS cost limit
    # (approx 120k items per request) will reject a full-cross-product
    # request for even a single year; building only the real days keeps the
    # per-request cost bounded.
    years_set: set[str] = set()
    months_set: set[str] = set()
    days_set: set[str] = set()
    d = start
    while d <= end:
        years_set.add(f"{d.year:04d}")
        months_set.add(f"{d.month:02d}")
        days_set.add(f"{d.day:02d}")
        d += timedelta(days=1)
    years = sorted(years_set)
    months = sorted(months_set)
    days = sorted(days_set)
    times = [f"{h:02d}:00" for h in range(24)]

    request = {
        "product_type": ["reanalysis"],
        "format": "netcdf",
        "download_format": "unarchived",
        "variable": [
            "2m_temperature",
            "2m_dewpoint_temperature",
            "10m_u_component_of_wind",
            "10m_v_component_of_wind",
            "surface_solar_radiation_downwards",
            "surface_thermal_radiation_downwards",
            "total_precipitation",
            "surface_pressure",
        ],
        "year": years,
        "month": months,
        "day": days,
        "time": times,
        "area": area,
    }
    out_nc.parent.mkdir(parents=True, exist_ok=True)
    logger.info(f"ERA5 request: {out_nc.name}, area={area}, years={years}")
    c.retrieve(dataset, request, str(out_nc))
    return out_nc


def fetch_era5_range(
    lat: float,
    lon: float,
    start: date,
    end: date,
    out_nc: Path,
    dataset: str = "reanalysis-era5-single-levels",
    chunk_strategy: str = "monthly",
) -> Path:
    """Fetch a long date range by chunking to stay under CDS cost limits.

    CDS rejects requests larger than approx 120,000 items per call. A full
    2018-2024 fetch for one grid cell with 8 variables * 24 hours would be
    well over that if issued as a single request. This helper issues one
    CDS request per chunk, downloads each as ``<out_nc>.chunkN.nc``, and
    concatenates the results into ``out_nc``.

    ``chunk_strategy`` options:
      * ``"yearly"``  -- one request per calendar year (smaller multi-year ranges)
      * ``"monthly"`` -- one request per (year, month) pair (safest)
    """
    import xarray as xr

    out_nc.parent.mkdir(parents=True, exist_ok=True)
    chunks: list[tuple[date, date]] = []

    if chunk_strategy == "yearly":
        cur = start
        while cur <= end:
            year_end = date(cur.year, 12, 31)
            chunks.append((cur, min(year_end, end)))
            cur = date(cur.year + 1, 1, 1)
    else:  # monthly
        cur = start
        while cur <= end:
            if cur.month == 12:
                month_end = date(cur.year, 12, 31)
                nxt = date(cur.year + 1, 1, 1)
            else:
                month_end = date(cur.year, cur.month + 1, 1) - _one_day()
                nxt = date(cur.year, cur.month + 1, 1)
            chunks.append((cur, min(month_end, end)))
            cur = nxt

    chunk_paths: list[Path] = []
    for i, (s, e) in enumerate(chunks):
        chunk_nc = out_nc.with_suffix(f".chunk{i:03d}.nc")
        if not chunk_nc.exists():
            logger.info(f"ERA5 chunk {i + 1}/{len(chunks)}: {s} -- {e}")
            fetch_era5_hourly(lat, lon, s, e, chunk_nc, dataset=dataset)
        chunk_paths.append(chunk_nc)

    logger.info(f"Concatenating {len(chunk_paths)} chunk(s) -> {out_nc}")
    # Use _open_era5_dataset so each chunk's CDS-ZIP wrapper is transparently
    # handled (modern CADS delivers ERA5 as ZIP containing 2 NCs split by
    # step type). open_mfdataset does NOT do that.
    datasets = [_open_era5_dataset(p) for p in chunk_paths]
    ds = xr.concat(datasets, dim="valid_time")
    ds.to_netcdf(out_nc)
    return out_nc


def _one_day():
    from datetime import timedelta
    return timedelta(days=1)


def _open_era5_dataset(nc_path: Path):
    """Open an ERA5 download, transparently handling the CDS ZIP wrapper.

    The modern CDS/CADS API delivers ERA5 requests as a ZIP archive
    containing two NetCDFs split by step type:
      * ``data_stream-oper_stepType-instant.nc`` -- instantaneous fields
        (t2m, d2m, u10, v10, surface pressure)
      * ``data_stream-oper_stepType-accum.nc``   -- accumulated fields
        (ssrd, strd, tp)
    We unzip into a sibling cache directory and merge both on the shared
    (time, latitude, longitude) coordinates so the caller sees a single
    dataset with all required variables.
    """
    import zipfile
    import xarray as xr

    if not zipfile.is_zipfile(nc_path):
        return xr.open_dataset(nc_path)

    cache_dir = nc_path.with_suffix(".unzipped")
    cache_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(nc_path) as zf:
        zf.extractall(cache_dir)
    nc_files = sorted(cache_dir.glob("*.nc"))
    if not nc_files:
        raise RuntimeError(f"CDS ZIP at {nc_path} contained no .nc files")
    datasets = [xr.open_dataset(p) for p in nc_files]
    merged = xr.merge(datasets, compat="override", join="inner")
    return merged


def era5_nc_to_glm_met(
    nc_path: Path,
    lat: float,
    lon: float,
    out_csv: Path,
) -> Path:
    """Convert ERA5 hourly NetCDF → daily GLM met CSV.

    GLM met.csv columns (GLM 3.x expected):
        time, ShortWave, LongWave, AirTemp, RelHum, WindSpeed, Rain, Snow
    """

    ds = _open_era5_dataset(nc_path)
    # CDS delivers modern ERA5 with ``valid_time`` as the time axis; older
    # exports use ``time``. Normalise to ``time`` for downstream code.
    if "valid_time" in ds.dims and "time" not in ds.dims:
        ds = ds.rename({"valid_time": "time"})
    # Pick nearest grid cell
    ds_pt = ds.sel(latitude=lat, longitude=lon, method="nearest")

    # Convert hourly → daily
    # Temperature, dewpoint → daily mean
    t2m = ds_pt["t2m"].resample(time="1D").mean().values
    td2m = ds_pt["d2m"].resample(time="1D").mean().values

    # Wind: daily mean of speed (not u/v mean)
    u10 = ds_pt["u10"]
    v10 = ds_pt["v10"]
    wspd = np.sqrt(u10 ** 2 + v10 ** 2)
    wspd_daily = wspd.resample(time="1D").mean().values

    # Radiation: ERA5 is accumulated J/m² per hour; convert to daily mean W/m²
    # (J/m² per hour) / 3600 s = W/m² ; daily mean = sum/24
    ssrd = ds_pt["ssrd"].resample(time="1D").sum().values / 86400.0
    strd = ds_pt["strd"].resample(time="1D").sum().values / 86400.0

    # Precip: accumulated m per hour → daily total (m/day)
    tp = ds_pt["tp"].resample(time="1D").sum().values

    # Time axis
    times = pd.to_datetime(ds_pt["t2m"].resample(time="1D").mean().time.values)

    rh = _dewpoint_to_rh(np.asarray(t2m), np.asarray(td2m))
    t_c = np.asarray(t2m) - 273.15

    df = pd.DataFrame(
        {
            "time": times.strftime("%Y-%m-%d 00:00:00"),
            "ShortWave": np.maximum(ssrd, 0.0),
            "LongWave": np.maximum(strd, 0.0),
            "AirTemp": t_c,
            "RelHum": rh,
            "WindSpeed": np.maximum(wspd_daily, 0.0),
            "Rain": np.maximum(tp, 0.0),
            "Snow": 0.0,  # Korean reservoirs: negligible
        }
    )
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_csv, index=False, float_format="%.3f")
    logger.info(f"Wrote GLM met CSV: {out_csv} ({len(df)} days)")
    return out_csv
