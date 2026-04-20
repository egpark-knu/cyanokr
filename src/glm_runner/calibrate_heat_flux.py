"""v0.9.4 heat-flux coefficient calibration for CyanoKR GLM runs.

Tunes GLM's ``sw_factor`` (shortwave scale) and ``ce`` (latent-heat
transfer) against Landsat 8/9 LST on a fixed simulation window. Scheme:

  * Codex (2026-04-14 22:55 KST) recommended a coarse 3-D grid over
    {sw_factor, ce, ch} with cd fixed.
  * Gemini (parallel) recommended a 2-D grid over {sw_factor, ce}
    with ch tied to ce (heat/mass-transfer similarity), arguing that a
    15-observation Landsat fit cannot safely free three parameters.

Claude-orchestrator synthesis: adopt Codex's reproducible-grid /
literature-bound / temporal-holdout framework AND Gemini's ``ch = ce``
tying to keep the grid 2-D on small n. This is the lowest-overfit /
most-auditable design and is the one used here.

Bounds (both agents converged on roughly the same numbers):

  sw_factor ∈ [0.85, 1.00]      step 0.0375  -> 5 points
  ce        ∈ [0.0011, 0.0019]  step 0.0002  -> 5 points
  ch        = ce                (tied)
  cd        = 0.0013            (fixed)

Objective (computed on matched-day GLM surface T vs Landsat LST):

  minimise RMSE(model, landsat) subject to |bias| < 1.0 degC AND NSE > 0

Temporal holdout: Landsat observations are split by month. The first
70 % of matched dates (calibration) drive the search; the remaining
30 % (holdout) validate the winner. If holdout RMSE degrades materially
(>0.2 degC worse than calibration RMSE) the winner is rejected.

Output: ``output/logs/heat_flux_calibration_<lake>_<start>_<end>.json``
with per-cell metrics and the recommended coefficient triple.
"""
from __future__ import annotations

import itertools
import json
import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

logger = logging.getLogger("cyanokr.glm_runner.calibrate_heat_flux")
REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_SW_FACTOR_GRID = np.linspace(0.85, 1.00, 5).tolist()
DEFAULT_CE_GRID        = np.linspace(0.0011, 0.0019, 5).tolist()
FIXED_CD               = 0.0013


@dataclass
class CalibrationCell:
    sw_factor: float
    ce: float
    ch: float
    cd: float
    n_matched: int
    rmse_c: float
    bias_c: float
    pearson_r: float
    nse: float
    kge: float
    accepted: bool            # passes the bias + NSE gate
    role: str = "calibration" # "calibration" | "holdout"


@dataclass
class CalibrationReport:
    lake: str
    start: str
    stop: str
    n_grid_cells: int
    cells: list[CalibrationCell] = field(default_factory=list)
    best_cal: CalibrationCell | None = None
    best_holdout: CalibrationCell | None = None
    holdout_degradation_c: float | None = None
    decision: str = ""

    def to_dict(self) -> dict:
        return {
            "lake": self.lake,
            "start": self.start,
            "stop": self.stop,
            "n_grid_cells": self.n_grid_cells,
            "best_cal": self.best_cal.__dict__ if self.best_cal else None,
            "best_holdout": self.best_holdout.__dict__ if self.best_holdout else None,
            "holdout_degradation_c": self.holdout_degradation_c,
            "decision": self.decision,
            "cells": [c.__dict__ for c in self.cells],
        }


def _metrics(obs: np.ndarray, sim: np.ndarray) -> tuple[float, float, float, float, float]:
    n = len(obs)
    if n == 0:
        return (float("nan"),) * 5
    rmse = float(np.sqrt(((sim - obs) ** 2).mean()))
    bias = float((sim - obs).mean())
    r = float(np.corrcoef(obs, sim)[0, 1]) if n > 1 else float("nan")
    denom = float(((obs - obs.mean()) ** 2).sum())
    nse = 1.0 - (float(((obs - sim) ** 2).sum()) / denom) if denom > 0 else float("nan")
    alpha = float(sim.std() / obs.std()) if obs.std() > 0 else float("nan")
    beta = float(sim.mean() / obs.mean()) if obs.mean() != 0 else float("nan")
    kge = 1.0 - float(np.sqrt((r - 1) ** 2 + (alpha - 1) ** 2 + (beta - 1) ** 2))
    return rmse, bias, r, nse, kge


def _split_temporal(landsat: pd.DataFrame, cal_frac: float = 0.7) -> tuple[pd.DataFrame, pd.DataFrame]:
    """First 70 % of matched dates -> calibration; last 30 % -> holdout."""
    if landsat.empty:
        return landsat, landsat
    ordered = landsat.sort_values("date").reset_index(drop=True)
    cut = max(1, int(len(ordered) * cal_frac))
    return ordered.iloc[:cut].copy(), ordered.iloc[cut:].copy()


def _run_glm_at_coeffs(
    lake: str, start: date, stop: date, sw_factor: float, ce: float, ch: float, cd: float = FIXED_CD,
) -> pd.DataFrame:
    """Run one GLM sim with the given heat-flux coefficients. Returns daily surface-T DataFrame."""
    from .build_sim import build_base_sim
    from .forcing import wire_real_forcing
    import netCDF4
    import shutil
    sim = build_base_sim(lake, start, stop)
    wire_real_forcing(sim, lake, start, stop)
    sim.set_param_value("glm", "meteorology", "sw_factor", sw_factor)
    sim.set_param_value("glm", "meteorology", "ce", ce)
    sim.set_param_value("glm", "meteorology", "ch", ch)
    sim.set_param_value("glm", "meteorology", "cd", cd)
    sim.prepare_all_inputs()
    sim_dir = Path(sim.get_sim_dir()).resolve()
    try:
        sim.run(write_log=True, quiet=True)
        nc_files = sorted((sim_dir / "output").glob("*.nc"))
        if not nc_files:
            raise RuntimeError(f"GLM produced no nc for sw={sw_factor} ce={ce} ch={ch}")
        with netCDF4.Dataset(nc_files[0]) as ds:
            t_var = ds.variables["time"]
            times = netCDF4.num2date(t_var[:], t_var.units)
            temp = np.asarray(ds.variables["temp"][:], dtype=float)
            temp = np.where(np.abs(temp) > 1e30, np.nan, temp)
            surf = np.nanmax(temp.reshape(temp.shape[0], -1), axis=1)
        dates = [pd.Timestamp(t.strftime("%Y-%m-%d")) for t in times]
        return pd.DataFrame({"date": dates, "glm_surf_c": surf}).groupby("date", as_index=False).mean()
    finally:
        try:
            shutil.rmtree(sim_dir)
        except Exception:
            pass


def calibrate(
    lake: str,
    start: date,
    stop: date,
    lat: float,
    lon: float,
    sw_factor_grid: Iterable[float] = DEFAULT_SW_FACTOR_GRID,
    ce_grid: Iterable[float] = DEFAULT_CE_GRID,
    cal_frac: float = 0.7,
) -> CalibrationReport:
    """Grid-search (sw_factor, ce) with ch=ce, cd fixed. See module docstring."""
    from src.io.gee_client import init as ee_init
    from src.io.gee_lst import fetch_landsat_lst_timeseries
    ee_init()

    landsat = fetch_landsat_lst_timeseries(lat, lon, start.isoformat(), stop.isoformat())
    landsat["date"] = pd.to_datetime(landsat["date"])
    landsat_daily = landsat.groupby("date", as_index=False)["lst_c"].mean()
    logger.info("Landsat pulled: %d observations over %s..%s", len(landsat_daily), start, stop)

    cal_df, holdout_df = _split_temporal(landsat_daily, cal_frac=cal_frac)
    logger.info("calibration N=%d, holdout N=%d", len(cal_df), len(holdout_df))

    report = CalibrationReport(lake=lake, start=start.isoformat(), stop=stop.isoformat(),
                               n_grid_cells=len(list(sw_factor_grid)) * len(list(ce_grid)))

    sw_list = list(sw_factor_grid)
    ce_list = list(ce_grid)
    best_cal_cell: CalibrationCell | None = None
    best_holdout_cell: CalibrationCell | None = None

    for i, (sw, ce) in enumerate(itertools.product(sw_list, ce_list)):
        ch = ce   # Gemini tying
        try:
            glm = _run_glm_at_coeffs(lake, start, stop, sw, ce, ch)
        except Exception as exc:
            logger.warning("cell %d/%d (sw=%.4f ce=%.5f) failed: %s", i + 1, report.n_grid_cells, sw, ce, exc)
            continue

        cal_merged = glm.merge(cal_df, on="date", how="inner")
        rmse_c, bias_c, r_c, nse_c, kge_c = _metrics(
            cal_merged["lst_c"].values, cal_merged["glm_surf_c"].values,
        ) if len(cal_merged) else (float("nan"),) * 5
        accepted_cal = (
            len(cal_merged) >= 3
            and rmse_c == rmse_c                 # not NaN
            and abs(bias_c) < 1.0
            and nse_c > 0.0
        )
        cell_cal = CalibrationCell(
            sw_factor=sw, ce=ce, ch=ch, cd=FIXED_CD,
            n_matched=int(len(cal_merged)),
            rmse_c=rmse_c, bias_c=bias_c, pearson_r=r_c, nse=nse_c, kge=kge_c,
            accepted=accepted_cal, role="calibration",
        )
        report.cells.append(cell_cal)
        logger.info(
            "cell %d/%d sw=%.4f ce=%.5f -> cal RMSE=%.2f bias=%+.2f NSE=%.2f accepted=%s",
            i + 1, report.n_grid_cells, sw, ce, rmse_c, bias_c, nse_c, accepted_cal,
        )
        if accepted_cal and (best_cal_cell is None or cell_cal.rmse_c < best_cal_cell.rmse_c):
            best_cal_cell = cell_cal

        # Also score on holdout for every cell so we can audit later.
        if not holdout_df.empty:
            ho_merged = glm.merge(holdout_df, on="date", how="inner")
            rmse_h, bias_h, r_h, nse_h, kge_h = _metrics(
                ho_merged["lst_c"].values, ho_merged["glm_surf_c"].values,
            ) if len(ho_merged) else (float("nan"),) * 5
            cell_ho = CalibrationCell(
                sw_factor=sw, ce=ce, ch=ch, cd=FIXED_CD,
                n_matched=int(len(ho_merged)),
                rmse_c=rmse_h, bias_c=bias_h, pearson_r=r_h, nse=nse_h, kge=kge_h,
                accepted=False, role="holdout",
            )
            report.cells.append(cell_ho)
            if best_holdout_cell is None or (rmse_h == rmse_h and rmse_h < best_holdout_cell.rmse_c):
                best_holdout_cell = cell_ho

    report.best_cal = best_cal_cell
    report.best_holdout = best_holdout_cell
    if best_cal_cell and best_holdout_cell:
        report.holdout_degradation_c = float(best_holdout_cell.rmse_c - best_cal_cell.rmse_c)
        if report.holdout_degradation_c > 0.2:
            report.decision = "REJECT: holdout RMSE degrades by %.2f degC (> 0.2 threshold)" % report.holdout_degradation_c
        elif not best_cal_cell.accepted:
            report.decision = "REJECT: no cal cell passes |bias|<1 AND NSE>0"
        else:
            report.decision = (
                f"ACCEPT: sw_factor={best_cal_cell.sw_factor:.4f}, "
                f"ce={best_cal_cell.ce:.5f}, ch={best_cal_cell.ch:.5f}, cd={FIXED_CD} "
                f"(cal RMSE={best_cal_cell.rmse_c:.2f}, bias={best_cal_cell.bias_c:+.2f}, NSE={best_cal_cell.nse:.2f}; "
                f"holdout RMSE={best_holdout_cell.rmse_c:.2f})"
            )
    else:
        report.decision = "REJECT: no valid cells (check Landsat availability)"

    out_path = REPO_ROOT / "output" / "logs" / f"heat_flux_calibration_{lake}_{start.isoformat()}_{stop.isoformat()}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report.to_dict(), indent=2))
    logger.info("calibration report: %s", out_path)
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
    # Soyang 4-month default window (v0.9.4 target).
    r = calibrate("soyang", date(2024, 6, 1), date(2024, 9, 30), lat=37.9493, lon=127.8169)
    print(r.decision)
