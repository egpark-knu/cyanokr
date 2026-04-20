"""Parameter sensitivity analysis scaffolding for GLM+AED2.

W2 task: Once real forcing is wired, run a one-at-a-time (OAT) and/or Sobol
Global Sensitivity Analysis on the key GLM + AED2 parameters to identify:
  (a) which parameters drive surface-T RMSE
  (b) which drive chl-a RMSE
  (c) which are transferable across lakes (universal) vs site-specific

This module provides the parameter grid definition and a runner scaffold.
The actual sensitivity runs are expensive (100s of GLM runs) and gated on
real forcing being available.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

logger = logging.getLogger("cyanokr.analysis.sensitivity")


# -----------------------------------------------------------------------------
# Parameter sets
# -----------------------------------------------------------------------------

# GLM thermal parameters (most-influential subset per Bruce et al. 2018)
GLM_THERMAL_PARAMS = {
    # name → (nml_name, block, param, baseline, sensitivity_range)
    "wind_factor":     ("glm", "mixing",      "coef_wind_stir", 0.23,  (0.10, 0.40)),
    "sw_factor":       ("glm", "meteorology", "sw_factor",      1.00,  (0.85, 1.15)),
    "lw_factor":       ("glm", "meteorology", "lw_factor",      1.00,  (0.85, 1.15)),
    "at_factor":       ("glm", "meteorology", "at_factor",      1.00,  (0.95, 1.05)),
    "rh_factor":       ("glm", "meteorology", "rh_factor",      1.00,  (0.85, 1.15)),
    "rain_factor":     ("glm", "meteorology", "rain_factor",    1.00,  (0.70, 1.30)),
    "ce":              ("glm", "meteorology", "ce",             0.0013, (0.0010, 0.0016)),
    "ch":              ("glm", "meteorology", "ch",             0.0013, (0.0010, 0.0016)),
    "coef_mix_conv":   ("glm", "mixing",      "coef_mix_conv",  0.125, (0.08, 0.20)),
    "coef_mix_shear":  ("glm", "mixing",      "coef_mix_shear", 0.20,  (0.15, 0.30)),
    "coef_mix_turb":   ("glm", "mixing",      "coef_mix_turb",  0.51,  (0.40, 0.65)),
}

# AED2 phytoplankton + nutrient key parameters
AED_BIOGEOCHEM_PARAMS = {
    # Cyanobacteria growth/mortality
    "cyano_R_growth":  ("aed", "aed_phytoplankton", "R_growth[1]",   1.00, (0.5, 2.0)),
    "cyano_T_std":     ("aed", "aed_phytoplankton", "T_std[1]",      20.0, (18.0, 24.0)),
    "cyano_T_opt":     ("aed", "aed_phytoplankton", "T_opt[1]",      28.0, (24.0, 32.0)),
    "cyano_T_max":     ("aed", "aed_phytoplankton", "T_max[1]",      35.0, (30.0, 40.0)),
    "cyano_Ksat_N":    ("aed", "aed_phytoplankton", "Ksat_N[1]",     0.05, (0.02, 0.10)),
    "cyano_Ksat_P":    ("aed", "aed_phytoplankton", "Ksat_P[1]",     0.005,(0.001,0.015)),
    "cyano_settle":    ("aed", "aed_phytoplankton", "w_p[1]",        -0.05,(-0.15,-0.01)),
    # Nutrient fluxes (sediment)
    "Fsed_frp":        ("aed", "aed_phosphorus",    "Fsed_frp",      0.01, (0.001, 0.05)),
    "Fsed_amm":        ("aed", "aed_nitrogen",      "Fsed_amm",      5.0,  (1.0, 20.0)),
    "Fsed_nit":        ("aed", "aed_nitrogen",      "Fsed_nit",     -1.0,  (-5.0, 0.0)),
}


@dataclass
class SensitivityRun:
    lake: str
    param_name: str
    param_value: float
    metric_name: str
    metric_value: float


def generate_oat_runs(params: dict, baseline: dict, n_levels: int = 5) -> list[dict]:
    """Generate one-at-a-time parameter run list.

    Returns a list of run specs — each is a dict {param_name: value, ...} where
    exactly one parameter is perturbed from the baseline.
    """
    runs = [dict(baseline)]  # baseline run
    for pname, (_, _, _, pbase, (lo, hi)) in params.items():
        for v in np.linspace(lo, hi, n_levels):
            if abs(v - pbase) < 1e-12:
                continue
            run = dict(baseline)
            run[pname] = float(v)
            runs.append(run)
    return runs


def run_sensitivity(
    lakes: list[str],
    params: dict,
    model_fn: Callable[[str, dict], pd.DataFrame],
    metric_fn: Callable[[pd.DataFrame, str], float],
    n_levels: int = 5,
) -> pd.DataFrame:
    """Execute OAT sensitivity across a list of lakes.

    ``model_fn(lake, param_dict) → DataFrame`` runs the simulation with
    perturbed parameters and returns the GLM output as a DataFrame.
    ``metric_fn(df, lake) → float`` converts the simulation output to a scalar
    metric (e.g., RMSE vs MODIS LST).

    Returns a long-format DataFrame for plotting tornado / GSA diagrams.
    """
    baseline = {name: v[3] for name, v in params.items()}
    runs = generate_oat_runs(params, baseline, n_levels=n_levels)
    records = []
    for lake in lakes:
        for run in runs:
            try:
                out = model_fn(lake, run)
                metric_val = metric_fn(out, lake)
            except Exception as e:
                logger.warning(f"sensitivity run {lake} {run}: {e}")
                continue
            # identify which param is perturbed (compared to baseline)
            perturbed = [(k, v) for k, v in run.items() if abs(v - baseline[k]) > 1e-12]
            if not perturbed:
                pname, pval = "baseline", 0.0
            else:
                pname, pval = perturbed[0]
            records.append({"lake": lake, "param": pname, "value": pval, "metric": metric_val})
    return pd.DataFrame(records)


def tornado_from_sensitivity_df(df: pd.DataFrame, metric_col: str = "metric") -> pd.DataFrame:
    """Aggregate an OAT sensitivity DataFrame into a tornado-style summary.

    For each (lake, param), computes (min, max, sensitivity = max − min).
    """
    agg = df.groupby(["lake", "param"])[metric_col].agg(["min", "max", "mean"]).reset_index()
    agg["sensitivity"] = agg["max"] - agg["min"]
    return agg.sort_values("sensitivity", ascending=False)
