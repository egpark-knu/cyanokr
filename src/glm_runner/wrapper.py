"""Thin wrapper around glmpy's GLMSim for Tier A lakes.

Provides a minimal runnable GLM simulation for a given lake + time window.
Currently uses the bundled ``falling_creek_reservoir`` template's BC data
(inflow/outflow/met) as placeholders until real ERA5 forcing and K-water
dam ops are wired in.

Returns a dict with output path + quick summary.
"""
from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np

from .build_sim import build_base_sim
from .forcing import ForcingMissing, wire_real_forcing
from .perturbations import apply_aed2_multipliers

logger = logging.getLogger("cyanokr.glm_runner.wrapper")

# Force single-threaded GLM Fortran execution. glmpy 0.5.0 bundles a
# gfortran + OpenMP (libgomp) build; default multi-thread reductions
# yield non-deterministic floating-point order and, on steep-thermocline
# deep reservoirs (Daecheong, Andong), cascade into catastrophic numerical
# divergence. v0.9.5e confirms a 4-cluster non-determinism pattern
# across OMP_NUM_THREADS=1 vs default, so threading is a major but
# not sole contributor. Single-thread is the minimum guard; Daecheong
# still benefits from ensemble-mode reporting (Methods §2.1 step 7).
import os as _os
_os.environ.setdefault("OMP_NUM_THREADS", "1")

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class GLMRunResult:
    lake: str
    start: str
    stop: str
    output_nc: Path
    n_timesteps: int
    surface_temp_init_c: float | None
    surface_temp_final_c: float | None

    def as_dict(self) -> dict:
        return {
            "lake": self.lake,
            "start": self.start,
            "stop": self.stop,
            "output_nc": str(self.output_nc),
            "n_timesteps": self.n_timesteps,
            "surface_temp_init_c": self.surface_temp_init_c,
            "surface_temp_final_c": self.surface_temp_final_c,
        }


def run_glm_for_lake(
    lake: str,
    start: date,
    stop: date,
    run_dir: Path | None = None,
    use_real_forcing: bool = True,
    perturbations: dict[str, float] | None = None,
) -> GLMRunResult:
    """Run GLM for a Tier A lake between start/stop dates.

    By default (``use_real_forcing=True``) wires the Falling Creek-scaffolded
    sim to the CyanoKR forcing CSVs at ``data/processed/<lake>/``
    (ERA5 met + WAMIS inflow/outflow). Pass ``use_real_forcing=False`` to
    keep the template's placeholder BCs (regression-style smoke only).

    Output netCDF is copied to
    ``output/glm_runs/<lake>_<start>_<stop>/output.nc``.
    """
    import uuid
    sim = build_base_sim(lake, start, stop)
    # Rename the underlying sim dir to a PER-CALL unique name so repeated
    # runs of the same lake in one process never share scratch state.
    # Even with a lake+date-keyed name, successive calls in the same
    # process non-deterministically produced different T_surf -- the
    # glmpy sim object carries mutable input references that bleed
    # between prepare_all_inputs calls. A fresh uuid per call makes
    # collision impossible. Scratch dirs are cleaned at the end.
    sim.sim_name = f"cyanokr_{lake}_{uuid.uuid4().hex[:12]}"
    if use_real_forcing:
        try:
            nutrient_inflow_mult = float((perturbations or {}).get("nutrient_inflow_mult", 1.0))
            bc_report = wire_real_forcing(
                sim, lake, start, stop, nutrient_inflow_mult=nutrient_inflow_mult
            )
            logger.info(f"GLM BC wired (real forcing): {bc_report}")
        except ForcingMissing as exc:
            raise RuntimeError(
                f"GLM cannot run for {lake} {start}..{stop}: {exc}. "
                f"Pass use_real_forcing=False to fall back to the template BCs."
            ) from exc
    sim.prepare_all_inputs()
    sim_dir = Path(sim.get_sim_dir()).resolve()
    if perturbations:
        aed_phyto_csv = sim_dir / "aed" / "aed_phyto_pars.csv"
        if aed_phyto_csv.exists():
            apply_aed2_multipliers(aed_phyto_csv, perturbations)
        else:
            logger.warning("AED2 phyto parameter file not found for perturbation patch: %s", aed_phyto_csv)
    (sim_dir / "output").mkdir(exist_ok=True)
    try:
        # CRITICAL FIX (2026-04-18): glmpy's sim.run() internally calls
        # prepare_all_inputs() AGAIN, overwriting our perturbation patch.
        # We call validate() + run_glm() directly to skip the redundant
        # prepare step and preserve the patched AED2 parameters.
        from glmpy.simulation import run_glm
        sim.validate()
        run_glm(
            sim_dir_path=sim.get_sim_dir(),
            write_log=True,
            quiet=True,
        )
    finally:
        pass

    nc_files = sorted((sim_dir / "output").glob("*.nc"))
    if not nc_files:
        raise RuntimeError(f"GLM run for {lake} produced no netCDF")

    # Archive into persistent location
    target_root = run_dir or (
        REPO_ROOT / "output" / "glm_runs" / f"{lake}_{start.isoformat()}_{stop.isoformat()}"
    )
    target_root.mkdir(parents=True, exist_ok=True)
    target_nc = target_root / "output.nc"
    shutil.copy2(nc_files[0], target_nc)
    logger.info(f"GLM {lake} → {target_nc}")

    # Quick summary
    n_steps = 0
    t_init_surf = None
    t_final_surf = None
    try:
        with netCDF4.Dataset(target_nc) as ds:
            n_steps = int(ds.variables["time"].size)
            if "temp" in ds.variables:
                temp = ds.variables["temp"]
                fill = getattr(temp, "_FillValue", 9.969209968386869e36)
                arr = np.asarray(temp[:], dtype=float)
                arr = np.where(np.abs(arr - fill) < 1e30, np.nan, arr)
                arr = np.where(arr > 1e30, np.nan, arr)
                # Surface = warmest active layer (top)
                t_init_surf = float(np.nanmax(arr[0]))
                t_final_surf = float(np.nanmax(arr[-1]))
    except Exception as e:
        logger.warning(f"Could not summarize {target_nc}: {e}")

    # Archive glm.log if present (useful for debugging), then clean sim dir
    log_src = sim_dir / "glm.log"
    if log_src.exists():
        shutil.copy2(log_src, target_root / "glm.log")
    try:
        shutil.rmtree(sim_dir)
    except Exception:
        pass

    if use_real_forcing and n_steps == 0:
        raise RuntimeError(
            f"GLM run for {lake} {start}..{stop} produced 0 timesteps despite "
            f"real forcing wiring. Inspect {target_root / 'glm.log'}."
        )
    return GLMRunResult(
        lake=lake,
        start=start.isoformat(),
        stop=stop.isoformat(),
        output_nc=target_nc,
        n_timesteps=n_steps,
        surface_temp_init_c=t_init_surf,
        surface_temp_final_c=t_final_surf,
    )
