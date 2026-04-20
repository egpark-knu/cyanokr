"""Classical 3DVAR-nudge data-assimilation baseline (Defense #1).

This is a deliberately simple post-hoc nudge that applies a BLUE-weighted
correction to each GLM surface-variable forecast using the nearest satellite
observation. It does NOT modify the GLM binary. It is sufficient as a
*classical DA control* against which the LLM-mediated adaptive
recalibration must justify its added value.

Math (per time step *k*):

    x_a(k) = x_f(k) + K(k) · [ y(k) − H x_f(k) ]

where
    x_f(k) = GLM surface forecast at time k
    y(k)   = nearest-in-time satellite observation (Landsat/MODIS LST or Sentinel-2 chl-a)
    H      = identity (both are surface-layer quantities matched in space/time)
    K(k)   = P / (P + R), Kalman gain
    P      = model error variance (empirical, estimated from residual autocorrelation)
    R      = observation error variance (MODIS LST ≈ 1.0°C², Landsat ≈ 0.6°C²,
             Sentinel-2 NDCI-derived chl-a ≈ 10 mg²/m⁶)

We use a constant P over the forecast window (a 3DVAR-like assumption that
bypasses the Kalman filter's forecast-error-covariance evolution). For a
defensible baseline this is standard [cite: Thomas et al. 2020 WRR for
GLM+EnKF at Falling Creek; Baracchini et al. 2020 GMD for Delft3D+EnKF
at Lake Geneva; Bruce et al. 2018 for nudging].
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd

logger = logging.getLogger("cyanokr.baselines.da_3dvar")


# Default observation error variances (°C² for T; (mg m⁻³)² for chl-a)
_DEFAULT_R = {
    "MODIS_LST": 1.0,        # ≈ 1 K RMSE reported by Wan 2014
    "Landsat_LST": 0.6,
    "Sentinel2_chla_ms2012": 10.0,  # conservative
}


@dataclass
class NudgeConfig:
    P_model_var: float = 2.0             # default model error variance
    R_obs_var: float = 1.0               # default observation error variance
    max_gain: float = 0.7                # upper bound on Kalman gain
    min_gain: float = 0.05
    max_correction: float = 5.0          # hard clip on single-step correction


def kalman_gain(P: float, R: float, cfg: NudgeConfig = NudgeConfig()) -> float:
    """K = P / (P + R) with clipping."""
    K_raw = P / (P + R)
    return float(np.clip(K_raw, cfg.min_gain, cfg.max_gain))


def nudge_forecast(
    forecast: pd.Series,
    obs: pd.Series,
    P: float | None = None,
    R: float | None = None,
    cfg: NudgeConfig = NudgeConfig(),
) -> pd.Series:
    """Apply 3DVAR-style nudge to a forecast series using aligned observations.

    Parameters
    ----------
    forecast : pd.Series
        Indexed by date, GLM forecast values.
    obs : pd.Series
        Indexed by date, observed values (same quantity). Must align where obs exists.
    P, R : optional scalar variances. If None, use ``cfg``.
    """
    P = P if P is not None else cfg.P_model_var
    R = R if R is not None else cfg.R_obs_var
    K = kalman_gain(P, R, cfg)
    merged = pd.concat([forecast.rename("fc"), obs.rename("obs")], axis=1)
    merged["innov"] = (merged["obs"] - merged["fc"]).where(~merged["obs"].isna())
    merged["correction"] = (K * merged["innov"]).clip(-cfg.max_correction, cfg.max_correction)
    merged["analysis"] = merged["fc"] + merged["correction"].fillna(0.0)
    return merged["analysis"]


def run_nudge_baseline(
    glm_series: pd.Series,
    obs_series: pd.Series,
    obs_kind: str = "MODIS_LST",
    P: float | None = None,
) -> dict:
    """Wrapper producing analysis series + diagnostic scalars."""
    R = _DEFAULT_R.get(obs_kind, 1.0)
    analysis = nudge_forecast(glm_series, obs_series, P=P, R=R)
    # Diagnostic: percentage of forecast values actually nudged (had obs)
    nudged_frac = float(obs_series.reindex(glm_series.index).notna().mean())
    return {
        "analysis": analysis,
        "nudged_fraction": nudged_frac,
        "obs_kind": obs_kind,
        "R": R,
        "P": P if P is not None else NudgeConfig().P_model_var,
        "K": kalman_gain(P if P is not None else NudgeConfig().P_model_var, R),
    }
