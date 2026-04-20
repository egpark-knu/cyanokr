"""Thermal validation: GLM surface T vs MODIS/Landsat LST.

W2 task #1 (Codex-ranked highest priority): once real ERA5 forcing is wired,
validate the GLM surface-layer temperature against satellite LST time series
for each Tier A lake. This is the *first quantitative check* of physics model
skill before any biogeochem claim can be made.

Metrics:
  - NSE (Nash-Sutcliffe Efficiency)
  - KGE (Kling-Gupta Efficiency)
  - RMSE (°C)
  - Bias (°C)
  - Pearson r
  - N_matched observations

Inputs:
  - GLM output netCDF (time × z × x × y)
  - Satellite LST CSV (date, lst_c)

Output: dict of metrics + optional plot.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger("cyanokr.analysis.thermal_validation")


@dataclass
class ThermalValidationResult:
    lake: str
    n_matched: int
    rmse_c: float
    bias_c: float
    pearson_r: float
    nse: float
    kge: float
    dates: list[str]
    glm_t_c: list[float]
    sat_t_c: list[float]

    def summary(self) -> str:
        return (
            f"{self.lake}: N={self.n_matched}, "
            f"RMSE={self.rmse_c:.2f}°C, bias={self.bias_c:+.2f}°C, "
            f"r={self.pearson_r:.3f}, NSE={self.nse:.3f}, KGE={self.kge:.3f}"
        )


def _extract_glm_surface_t_daily(nc_path: Path) -> pd.DataFrame:
    """Extract daily surface (warmest) temperature from a GLM output netCDF."""
    import netCDF4
    with netCDF4.Dataset(nc_path) as ds:
        t = np.asarray(ds.variables["temp"][:], dtype=float)
        t = np.where(np.abs(t) > 1e30, np.nan, t)
        # Surface (max across layers per time step, since wet layers are highest)
        t_surf = np.nanmax(t.reshape(t.shape[0], -1), axis=1)

        # Time axis
        time_var = ds.variables["time"]
        tunits = getattr(time_var, "units", "days since 1970-01-01 00:00:00")
        tvals = np.asarray(time_var[:], dtype=float)
        ref = pd.to_datetime(tunits.split("since")[-1].strip())
        # GLM outputs day-of-step typically in hours or days
        if "hour" in tunits.lower():
            dates = ref + pd.to_timedelta(tvals, unit="h")
        elif "second" in tunits.lower():
            dates = ref + pd.to_timedelta(tvals, unit="s")
        else:
            dates = ref + pd.to_timedelta(tvals, unit="D")
    df = pd.DataFrame({"date": pd.to_datetime(dates), "glm_t_c": t_surf})
    df = df.dropna().copy()
    df["date"] = df["date"].dt.floor("D")
    df = df.groupby("date", as_index=False)["glm_t_c"].mean()
    return df


def validate_thermal(
    lake: str,
    glm_nc: Path,
    satellite_lst: pd.DataFrame,
) -> ThermalValidationResult:
    """Compute skill metrics between GLM surface T and satellite LST.

    Parameters
    ----------
    lake : str
        Lake name (for reporting).
    glm_nc : Path
        GLM output netCDF.
    satellite_lst : DataFrame
        Must have columns ``date`` (datetime) and ``lst_c`` (Celsius).
    """
    glm_df = _extract_glm_surface_t_daily(glm_nc)
    sat_df = satellite_lst[["date", "lst_c"]].dropna().copy()
    sat_df["date"] = pd.to_datetime(sat_df["date"]).dt.floor("D")
    # One LST value per day (median if multiple passes)
    sat_df = sat_df.groupby("date", as_index=False)["lst_c"].median()

    merged = pd.merge(glm_df, sat_df, on="date", how="inner")
    if merged.empty:
        logger.warning(f"No overlapping dates between GLM and satellite for {lake}")
        return ThermalValidationResult(
            lake=lake, n_matched=0, rmse_c=float("nan"), bias_c=float("nan"),
            pearson_r=float("nan"), nse=float("nan"), kge=float("nan"),
            dates=[], glm_t_c=[], sat_t_c=[],
        )

    g = merged["glm_t_c"].values
    s = merged["lst_c"].values
    rmse = float(np.sqrt(np.mean((g - s) ** 2)))
    bias = float(np.mean(g - s))
    r = float(np.corrcoef(g, s)[0, 1]) if len(g) > 1 else float("nan")

    # NSE = 1 − SSE / SST (SST = sum of squares around obs mean)
    s_mean = s.mean()
    sse = float(np.sum((g - s) ** 2))
    sst = float(np.sum((s - s_mean) ** 2))
    nse = 1.0 - sse / sst if sst > 0 else float("nan")

    # KGE
    beta = g.mean() / s.mean() if s.mean() != 0 else float("nan")
    alpha = g.std() / s.std() if s.std() > 0 else float("nan")
    kge = 1.0 - np.sqrt((r - 1) ** 2 + (alpha - 1) ** 2 + (beta - 1) ** 2) if not np.isnan(r) else float("nan")

    return ThermalValidationResult(
        lake=lake,
        n_matched=len(merged),
        rmse_c=rmse,
        bias_c=bias,
        pearson_r=r,
        nse=nse,
        kge=float(kge),
        dates=merged["date"].dt.strftime("%Y-%m-%d").tolist(),
        glm_t_c=merged["glm_t_c"].tolist(),
        sat_t_c=merged["lst_c"].tolist(),
    )
