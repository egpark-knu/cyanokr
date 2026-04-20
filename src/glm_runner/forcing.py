"""Real-forcing builders for CyanoKR GLM runs (Codex Option A wiring).

The v0.8.0-v0.8.5 pipeline writes real ERA5 + WAMIS + NIER + ASOS data to
``data/processed/<lake>/``. This module reshapes those CSVs into the
exact boundary-condition DataFrames glmpy's GLMSim expects, so the
existing Falling Creek template can be reused with Korean-lake forcing
instead of its bundled US placeholder time series.

Schemas (verified 2026-04-14 against glmpy 0.5.0
``from_example_sim('falling_creek_reservoir')``):

    met      -- time, AirTemp, ShortWave, LongWave, RelHum, WindSpeed, Rain, Snow
    inflow1  -- time, FLOW, TEMP, SALT, [38 AED2 tracer columns filled from template]
    outflow  -- time, FLOW
"""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .perturbations import scale_inflow_nutrients

logger = logging.getLogger("cyanokr.glm_runner.forcing")

REPO_ROOT = Path(__file__).resolve().parents[2]

# Canonical ordering for the met BC (matches the Falling Creek example).
MET_COLUMNS = ["time", "AirTemp", "ShortWave", "LongWave", "RelHum", "WindSpeed", "Rain", "Snow"]


class ForcingMissing(RuntimeError):
    """Raised when a required forcing CSV is absent or empty."""


def _require_csv(path: Path, label: str) -> pd.DataFrame:
    if not path.exists():
        raise ForcingMissing(
            f"{label} forcing missing at {path}. Run "
            f"`bash scripts/01_fetch_real_forcing.sh <lake> <start> <end>` first."
        )
    df = pd.read_csv(path)
    if df.empty:
        raise ForcingMissing(f"{label} forcing at {path} is empty.")
    return df


def load_met_bc(lake: str, repo: Path = REPO_ROOT) -> pd.DataFrame:
    """Load ``data/processed/<lake>/met.csv`` in GLM BC order."""
    df = _require_csv(repo / "data" / "processed" / lake / "met.csv", f"ERA5 met ({lake})")
    df["time"] = pd.to_datetime(df["time"])
    missing = [c for c in MET_COLUMNS if c not in df.columns]
    if missing:
        raise ForcingMissing(f"met.csv for {lake} missing columns: {missing}")
    return df[MET_COLUMNS].reset_index(drop=True)


def load_ops_daily(lake: str, repo: Path = REPO_ROOT) -> pd.DataFrame:
    """Load ``data/processed/<lake>/dam_ops.csv`` (WAMIS keyless dam operations)."""
    df = _require_csv(repo / "data" / "processed" / lake / "dam_ops.csv", f"K-water ops ({lake})")
    df["date"] = pd.to_datetime(df["date"])
    return df.reset_index(drop=True)


def build_met_bc(lake: str, start: date, stop: date) -> pd.DataFrame:
    """Clip + order the ERA5 daily met.csv to [start, stop] for GLM."""
    met = load_met_bc(lake)
    mask = (met["time"] >= pd.Timestamp(start)) & (met["time"] <= pd.Timestamp(stop) + pd.Timedelta(days=1))
    met = met.loc[mask].copy()
    if met.empty:
        raise ForcingMissing(f"ERA5 met has no rows in [{start}, {stop}] for {lake}")
    return met


def _default_inflow_biogeochem_row(template_inflow: pd.DataFrame) -> dict:
    """Derive a climatological-mean biogeochem inflow row from the Falling Creek template.

    We reuse Falling Creek's AED2 tracer concentrations as a conservative
    placeholder. NIER-derived TN/TP will override the TN/TP-relevant
    columns once the agent's AED2 recalibration sub-study wires per-
    lake nutrient inflow (v0.9+).
    """
    non_physical_cols = [c for c in template_inflow.columns if c not in ("time", "FLOW", "TEMP", "SALT")]
    return {c: float(template_inflow[c].mean()) for c in non_physical_cols}


def build_inflow_bc(
    lake: str,
    start: date,
    stop: date,
    template_inflow: pd.DataFrame,
    temp_fallback_c: float = 18.0,
    salt_fallback_psu: float = 0.05,
    nutrient_inflow_mult: float = 1.0,
) -> pd.DataFrame:
    """Build the inflow1 DataFrame from WAMIS inflow + biogeochem template mean.

    Parameters
    ----------
    template_inflow
        The Falling Creek example inflow1 BC (used for AED2 tracer column
        ordering and climatological-mean placeholder values).
    temp_fallback_c
        River inflow temperature assumed when NIER river-mouth temp is
        not yet wired (v0.8.6 scope).
    salt_fallback_psu
        Korean freshwater dams have negligible salinity; 0.05 psu is a
        round-number placeholder that avoids GLM's zero-salt numerical
        quirks.
    """
    ops = load_ops_daily(lake)
    mask = (ops["date"] >= pd.Timestamp(start)) & (ops["date"] <= pd.Timestamp(stop))
    ops = ops.loc[mask].copy()
    if ops.empty:
        raise ForcingMissing(f"WAMIS dam_ops has no rows in [{start}, {stop}] for {lake}")

    biogeo_defaults = _default_inflow_biogeochem_row(template_inflow)
    rows = []
    for _, r in ops.iterrows():
        flow = float(r["inflow_m3s"]) if pd.notna(r["inflow_m3s"]) else 0.0
        row = {"time": r["date"], "FLOW": max(flow, 0.0), "TEMP": temp_fallback_c, "SALT": salt_fallback_psu}
        row.update(biogeo_defaults)
        rows.append(row)
    df = pd.DataFrame(rows)
    # Enforce the column order the template declares.
    df = df[template_inflow.columns.tolist()].reset_index(drop=True)
    return scale_inflow_nutrients(df, nutrient_inflow_mult)


def build_outflow_bc(lake: str, start: date, stop: date) -> pd.DataFrame:
    """Build the outflow DataFrame from WAMIS total discharge."""
    ops = load_ops_daily(lake)
    mask = (ops["date"] >= pd.Timestamp(start)) & (ops["date"] <= pd.Timestamp(stop))
    ops = ops.loc[mask].copy()
    if ops.empty:
        raise ForcingMissing(f"WAMIS dam_ops has no rows in [{start}, {stop}] for {lake}")
    return pd.DataFrame({
        "time": ops["date"],
        "FLOW": ops["outflow_m3s"].fillna(0.0).clip(lower=0.0).astype(float),
    }).reset_index(drop=True)


def build_init_profile_from_nier(
    lake: str,
    start: date,
    lookback_days: int = 45,
    max_depth_m: float | None = None,
    repo: Path = REPO_ROOT,
) -> dict[str, list[float]] | None:
    """Seed GLM init_profiles from the nearest NIER dam-axis profile.

    NIER samples the water column at multiple depths (``WMDEP``) per
    station on each observation date: typically a surface reading at
    1 m plus thermocline (~40 m) and hypolimnion (~90 m) readings for
    the deep Tier A reservoirs. This helper picks the nearest date
    prior to ``start``, prefers the dam-axis PT_NO (the station whose
    PT_NO encodes ``<damcd_base>B40`` or the numerically highest
    B-prefix), and returns that real multi-depth profile as the GLM
    init seed -- no synthetic stratification.

    Returns ``None`` when no usable depth-stratified NIER observation is
    found; callers should fall back to the template defaults.
    """
    nier_csv = repo / "data" / "processed" / lake / "nier_wq.csv"
    if not nier_csv.exists():
        return None
    df = pd.read_csv(nier_csv)
    required = {"temp_c", "depth_m", "date", "station_code"}
    if df.empty or not required.issubset(df.columns):
        return None
    df["_dt"] = pd.to_datetime(df["date"], format="%Y.%m.%d", errors="coerce")
    df = df.dropna(subset=["_dt", "temp_c", "depth_m"])
    if df.empty:
        return None
    # Search window: lookback_days BEFORE start AND up to 14 days AFTER start
    # so v0.9.5d can pick the first-2-weeks NIER sampling campaign (which is
    # typically the richest profile for a Tier A reservoir). 14 days of
    # spin-up error is small next to the 8.5 degC interpolation error that
    # v0.9.5c had when it was forced onto an 18 m profile.
    window_lo = pd.Timestamp(start) - pd.Timedelta(days=lookback_days)
    window_hi = pd.Timestamp(start) + pd.Timedelta(days=14)
    recent = df[(df["_dt"] >= window_lo) & (df["_dt"] <= window_hi)]
    if recent.empty:
        # Fallback: whole closest-date profile (idxmin would return a single
        # row and therefore lose the stratification).
        closest_date = df["_dt"].iloc[(df["_dt"] - pd.Timestamp(start)).abs().argsort().iloc[0]]
        recent = df[df["_dt"] == closest_date]
    # v0.9.5d: Search across ALL dates in the recent window for the richest
    # profile (deepest max depth), not just the latest date. NIER samples
    # different stations on different dates; the 2024-06-11 B60 profile at
    # Daecheong reaches 41.5 m (vs the B40 2024-06-03 profile stopping at
    # 18 m) and gives GLM a gentler thermocline that avoids the numerical
    # instability v0.9.5c flagged.
    import re
    best_code, best_n, best_deepest, best_suffix, best_date = None, 0, 0.0, -1, None
    for (dt, code), grp in recent.groupby(["_dt", "station_code"]):
        n = grp["depth_m"].nunique()
        deepest = float(grp["depth_m"].max())
        m = re.search(r"B(\d+)", str(code))
        suffix = int(m.group(1)) if m else 0
        # Prefer profiles with greater max-depth (primary), then more
        # levels (secondary), then higher B-prefix (tertiary).
        better = (deepest > best_deepest
                  or (deepest == best_deepest and n > best_n)
                  or (deepest == best_deepest and n == best_n and suffix > best_suffix))
        if better:
            best_code, best_n, best_deepest, best_suffix, best_date = code, n, deepest, suffix, dt
    if best_code is None:
        return None
    profile = recent[(recent["_dt"] == best_date) & (recent["station_code"] == best_code)].copy()
    profile = profile.sort_values("depth_m")
    nearest_date = best_date

    depths = profile["depth_m"].astype(float).tolist()
    temps  = profile["temp_c"].astype(float).tolist()

    # GLM requires depths strictly increasing and starting at 0.
    if depths[0] > 0.5:
        depths = [0.0] + depths
        temps  = [temps[0]] + temps      # replicate topmost observation at 0 m
    # Cap the deepest entry at lake_depth (0.85 * max_depth in build_sim)
    # so the init profile never exceeds the active water column. GLM
    # silently crashes when profile depths exceed lake_depth; verified
    # 2026-04-14 on Daecheong where profile at 72 m on a lake_depth of
    # 61.2 m crashes at AED init before the thermal solver starts.
    max_d = float(max_depth_m) if max_depth_m is not None else max(depths)
    lake_depth = max_d * 0.85
    depths = [min(d, lake_depth) for d in depths]
    # Deduplicate any clamped-to-max repeats.
    clean_d, clean_t = [], []
    for d, t in zip(depths, temps):
        if clean_d and abs(d - clean_d[-1]) < 1e-6:
            continue
        clean_d.append(d); clean_t.append(t)
    # Critical: if the deepest observed station is shallower than the lake's
    # max_depth (NIER B-prefix stations routinely cap at 15-45 m on lakes
    # that are 70-120 m deep), extrapolate to max_depth with the deepest
    # observed temperature. Without this GLM leaves the bottom of the water
    # column uninitialised and the sim collapses to unphysical bottom
    # temperatures. Verified 2026-04-14 on Daecheong 2024-06-01 where the
    # B40 profile stops at 18 m but the lake is 73 m deep -- without this
    # pad the run finishes at T_surf = 3.08 degC (catastrophic).
    if lake_depth - clean_d[-1] > 1.0:
        clean_d.append(lake_depth)
        clean_t.append(clean_t[-1])
    # v0.9.5d tail fix: real NIER profiles sometimes show a thermal
    # inversion in the hypolimnion (e.g. Daecheong 2024-06-11 B60:
    # 22.5 m = 13.6 C under 41.5 m = 15.6 C -- probably cold dense
    # inflow/release plume). GLM's finite-difference thermal solver
    # goes unstable on these inverted init profiles. Enforce
    # monotonically non-increasing temperature with depth by taking
    # the running minimum from the surface downward.
    for i in range(1, len(clean_t)):
        if clean_t[i] > clean_t[i - 1]:
            clean_t[i] = clean_t[i - 1]
    sals = [0.05] * len(clean_d)
    logger.info(
        "init_profiles seeded from NIER %s station=%s @ %s: depths=%s temps=%s",
        lake, best_code, nearest_date.date(),
        [round(d, 1) for d in clean_d], [round(t, 2) for t in clean_t],
    )
    return {"the_depths": clean_d, "the_temps": clean_t, "the_sals": sals}


def wire_real_forcing(
    sim,
    lake: str,
    start: date,
    stop: date,
    nutrient_inflow_mult: float = 1.0,
) -> dict[str, int]:
    """Attach real CyanoKR forcing (met + inflow1 + outflow) to a GLMSim.

    Returns a report dict ``{bc_name: n_rows}`` that callers should log
    and assert non-zero.
    """
    template_inflow = sim.get_bc_pd("inflow1")
    met_df = build_met_bc(lake, start, stop)
    inflow_df = build_inflow_bc(
        lake, start, stop, template_inflow, nutrient_inflow_mult=nutrient_inflow_mult
    )
    outflow_df = build_outflow_bc(lake, start, stop)
    sim.set_bc("met", met_df)
    sim.set_bc("inflow1", inflow_df)
    sim.set_bc("outflow", outflow_df)
    # Drop the second inflow channel Falling Creek uses; Korean dams in this
    # scope have a single primary inflow gauge. We zero out inflow2's FLOW
    # so glmpy keeps the BC slot but does not inject a phantom tributary.
    try:
        inflow2 = sim.get_bc_pd("inflow2")
        if "FLOW" in inflow2.columns:
            zeroed = inflow2.copy()
            zeroed["FLOW"] = 0.0
            sim.set_bc("inflow2", zeroed)
    except Exception as exc:  # noqa: BLE001
        logger.debug("inflow2 zeroing skipped (%s)", exc)
    return {"met": len(met_df), "inflow1": len(inflow_df), "outflow": len(outflow_df)}
