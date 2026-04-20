"""Build a glmpy GLMSim for a Tier A Korean reservoir.

Strategy: start from the bundled ``falling_creek_reservoir`` template
(a US multi-purpose reservoir ~24 m deep, similar stratification regime
to small/mid Korean dams) and override:
  - morphometry (from lake YAML + DEM-derived H-A-V)
  - time (calibration period)
  - meteorology (ERA5-derived met CSV)
  - inflow/outflow (K-water daily CSV)
  - init_profiles (seasonal climatology)

For Tier A lakes that are much larger than Falling Creek (Soyang 2900 Mm³
vs Falling Creek 0.3 Mm³), we use a scaled-up synthetic hypsograph when the
K-water H-A-V table is unavailable.

This file is intentionally lean — the full per-lake parameter sets live
in ``configs/glm/<lake>.yaml``.
"""
from __future__ import annotations

import logging
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from glmpy.simulation import GLMSim

logger = logging.getLogger("cyanokr.glm_runner.build_sim")

REPO_ROOT = Path(__file__).resolve().parents[2]
TIER_A_CFG = REPO_ROOT / "configs" / "lakes_tier_A.yaml"


def _load_lake(lake: str) -> dict[str, Any]:
    data = yaml.safe_load(TIER_A_CFG.read_text())
    entry = data["lakes"].get(lake.lower())
    if not entry:
        raise KeyError(f"Lake not in Tier A config: {lake}")
    return entry


def _synthetic_hypsograph(max_depth: float, surface_area_km2: float, n_layers: int = 31) -> dict:
    """Generate a parabolic synthetic H-A-V when the published K-water table is absent.

    Area ~ (depth / max_depth) ** p * A_surface, with p=2 for typical
    reservoirs carved into valleys. Base elev = 0, crest = max_depth.
    """
    import numpy as np

    surface_m2 = surface_area_km2 * 1_000_000.0
    h = np.linspace(0.0, max_depth, n_layers)
    # Area grows from 0 at bottom to surface_m2 at top
    a = ((h / max_depth) ** 2) * surface_m2
    return {
        "base_elev": 0.0,
        "crest_elev": float(max_depth),
        "bsn_vals": int(n_layers),
        "h": h.tolist(),
        "a": a.tolist(),
        "bsn_len": float((surface_m2 ** 0.5)),  # sqrt assumption
        "bsn_wid": float((surface_m2 ** 0.5)),
    }


def build_base_sim(
    lake: str,
    start: date,
    stop: date,
    use_template: str = "falling_creek_reservoir",
    prefer_dem_hypsograph: bool = True,
) -> GLMSim:
    """Construct a GLMSim for the requested Tier A lake.

    The returned sim has morphometry + time overridden; inflows/outflows/met
    must be wired separately via ``prepare_bcs_and_dbase``.

    If ``prefer_dem_hypsograph`` is True (default), attempts to derive H-A-V
    from the Copernicus 30 m DEM with published ``dam_crest_elev_m`` as the
    waterline anchor. Falls back to a synthetic parabola if DEM tile missing
    or derivation fails.
    """
    cfg = _load_lake(lake)
    # GLMSim.from_example_sim caches the example object; calling multiple
    # times in one process returns aliases that share mutable state, so
    # one lake's overrides bleed into the next. Deepcopy guarantees
    # isolation across calls within the same python process.
    sim = GLMSim.from_example_sim(use_template).get_deepcopy()

    # Attempt DEM-derived hypsograph first
    morph: dict | None = None
    if prefer_dem_hypsograph:
        try:
            from .bathymetry import dem_derived_hypsograph
            morph = dem_derived_hypsograph(
                lat=float(cfg["lat"]),
                lon=float(cfg["lon"]),
                max_depth_m=float(cfg["max_depth_m"]),
                surface_area_km2=float(cfg["surface_area_km2"]),
            )
            # Override crest_elev with published dam crest if available
            if "dam_crest_elev_m" in cfg:
                published_crest = float(cfg["dam_crest_elev_m"])
                dem_crest = morph["crest_elev"]
                shift = published_crest - dem_crest
                morph["crest_elev"] = published_crest
                morph["base_elev"] = published_crest - float(cfg["max_depth_m"])
                # Shift all h values by the same amount
                morph["h"] = [float(v) + shift for v in morph["h"]]
                logger.info(
                    f"DEM hypsograph: DEM crest={dem_crest:.1f} m → "
                    f"published crest={published_crest:.1f} m (shift={shift:+.1f})"
                )
        except (FileNotFoundError, RuntimeError) as e:
            logger.warning(f"DEM hypsograph failed ({e}); using synthetic parabola")

    if morph is None:
        morph = _synthetic_hypsograph(
            max_depth=cfg["max_depth_m"],
            surface_area_km2=cfg["surface_area_km2"],
        )
        morph["source"] = "synthetic_parabolic"
    morph["lake_name"] = cfg["name_en"].replace(" ", "_")
    morph["latitude"] = float(cfg["lat"])
    morph["longitude"] = float(cfg["lon"])
    # Apply only GLM morphometry params (skip metadata keys like source, dem_tile)
    _glm_morph_keys = {
        "lake_name", "latitude", "longitude", "base_elev", "crest_elev",
        "bsn_len", "bsn_wid", "bsn_vals", "h", "a",
    }
    for k, v in morph.items():
        if k not in _glm_morph_keys:
            continue
        sim.set_param_value("glm", "morphometry", k, v)

    # Override time. Both `stop` and `num_days` are set because GLM uses
    # whichever of the two terminates the simulation FIRST; if num_days is
    # left at the Falling Creek template's 1 the run exits at the end of
    # the first calendar day regardless of `stop` (verified 2026-04-14).
    sim.set_param_value("glm", "time", "start", f"{start.isoformat()} 00:00:00")
    sim.set_param_value("glm", "time", "stop", f"{stop.isoformat()} 00:00:00")
    sim.set_param_value("glm", "time", "num_days", max(1, (stop - start).days))
    sim.set_param_value("glm", "time", "timezone", 9.0)  # KST

    # Falling Creek ships with ``subdaily = True`` (hourly met). Our
    # ``src.io.era5.era5_nc_to_glm_met`` aggregates hourly ERA5 to daily
    # means / totals, so GLM must be told the met forcing is daily or it
    # silently exits at the first timestep. Verified 2026-04-14.
    sim.set_param_value("glm", "meteorology", "subdaily", False)

    # v0.9.4/5 calibrated heat-flux coefficients. Shared-default table.
    # Soyang (Jun-Sep 2024): RMSE 4.45 -> 2.15, bias +3.60 -> -0.81.
    # Per-lake overrides are held off until the Daecheong non-determinism
    # (see v0.9.5d limitations note in docs/KNOWN_GAPS.md) is resolved.
    sim.set_param_value("glm", "meteorology", "sw_factor", 0.93)
    sim.set_param_value("glm", "meteorology", "ce", 0.0023)
    sim.set_param_value("glm", "meteorology", "ch", 0.0023)
    sim.set_param_value("glm", "meteorology", "cd", 0.0013)

    # Collapse Falling Creek's two inflow channels (primary weir + side-
    # stream submerged SSS) to a single WAMIS-fed inflow. Without this
    # collapse GLM tries to read inflow2.csv on dates outside the sim
    # window and silently aborts at step 0. Verified 2026-04-14.
    sim.set_param_value("glm", "inflow", "num_inflows", 1)
    sim.set_param_value("glm", "inflow", "names_of_strms", ["weir"])
    sim.set_param_value("glm", "inflow", "subm_flag", [False])
    sim.set_param_value("glm", "inflow", "subm_elev", [82.0])
    sim.set_param_value("glm", "inflow", "strm_hf_angle", [55])
    sim.set_param_value("glm", "inflow", "strmbd_slope", [0.05])
    sim.set_param_value("glm", "inflow", "strmbd_drag", [0.03])
    sim.set_param_value("glm", "inflow", "inflow_factor", [1])
    sim.set_param_value("glm", "inflow", "inflow_fl", ["inputs/inflow1.csv"])

    # glm_setup — layer budget must satisfy max_layers * max_layer_thick >= max_depth
    # Korean reservoirs reach 118 m (Soyang). Use generous layer budget.
    sim.set_param_value("glm", "glm_setup", "sim_name", f"cyanokr_{lake}")
    sim.set_param_value("glm", "glm_setup", "max_layers", 600)
    sim.set_param_value("glm", "glm_setup", "min_layer_thick", 0.15)
    sim.set_param_value("glm", "glm_setup", "max_layer_thick", 0.5)
    sim.set_param_value("glm", "glm_setup", "min_layer_vol", 0.025)

    # init_profiles: depth profile must fit our 0–max_depth range
    # Default template starts at elev 506 m (Falling Creek). Rescale to 0–max_depth.
    max_depth = float(cfg["max_depth_m"])
    sim.set_param_value("glm", "init_profiles", "lake_depth", max_depth * 0.85)

    # Codex v0.9.1 decision: seed init_profiles from the nearest NIER
    # observation on or before the simulation start date. Falls back to
    # generic summer stratification when NIER data are unavailable so
    # smoke tests still run.
    from .forcing import build_init_profile_from_nier  # local import avoids cycle
    seed = build_init_profile_from_nier(lake, start, max_depth_m=max_depth)
    if seed is not None:
        sim.set_param_value("glm", "init_profiles", "num_depths", len(seed["the_depths"]))
        sim.set_param_value("glm", "init_profiles", "the_depths", seed["the_depths"])
        sim.set_param_value("glm", "init_profiles", "the_temps",  seed["the_temps"])
        sim.set_param_value("glm", "init_profiles", "the_sals",   seed["the_sals"])
    else:
        sim.set_param_value("glm", "init_profiles", "num_depths", 3)
        sim.set_param_value("glm", "init_profiles", "the_depths", [0.0, max_depth / 2.0, max_depth * 0.85])
        sim.set_param_value("glm", "init_profiles", "the_temps", [20.0, 12.0, 7.0])  # typical summer strat
        sim.set_param_value("glm", "init_profiles", "the_sals", [0.0, 0.0, 0.0])

    # Boundary-condition elevations must live inside the morphometry range.
    # Use DEM-derived base_elev / crest_elev from `morph` if available.
    base = float(morph.get("base_elev", 0.0))
    crest = float(morph.get("crest_elev", max_depth))
    try:
        # Outflow: near the dam crest (multi-purpose discharge)
        sim.set_param_value("glm", "outflow", "outl_elvs", [crest - 5.0])
        side_m = float(cfg["surface_area_km2"] * 1_000_000.0) ** 0.5
        sim.set_param_value("glm", "outflow", "bsn_len_outl", [side_m])
        sim.set_param_value("glm", "outflow", "bsn_wid_outl", [side_m])
    except Exception:
        pass

    # Inflow: re-anchor submerged-inflow elevation (template uses its own
    # coordinate system, which breaks when we swap morphometry).
    try:
        subm_flag = sim.get_param_value("glm", "inflow", "subm_flag") or []
        if any(subm_flag):
            # Place submerged inflow 2 m above base
            new_subm_elev = [base + 2.0 for _ in subm_flag]
            sim.set_param_value("glm", "inflow", "subm_elev", new_subm_elev)
    except Exception as e:  # pragma: no cover
        logger.warning(f"Could not re-anchor subm_elev for {lake}: {e}")

    logger.info(f"Built base sim for {lake}: morphometry + time overridden")
    return sim
