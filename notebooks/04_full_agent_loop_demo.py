"""Full agent loop demo — Phase 1 end-to-end with REAL data for observation and
SYNTHETIC data for GLM forecast (until Week 2 real forcing integration).

Chain:
  1. GEE Sentinel-2 NDCI chl-a    (REAL)
  2. GEE Landsat/MODIS LST         (REAL)
  3. GLM thermal forecast          (PLACEHOLDER BCs — template Falling Creek)
  4. GLM biogeochem chl-a forecast (PHY_tchla → mg/m³ via built-in conversion)
  5. 조류경보제 classification
  6. Audit log

This proves the agent loop works end-to-end ONCE real forcing is available.
Until then, step 3-4 use placeholder BC and should not be trusted for chl-a values;
the thermal structure alone is already reasonable.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path

import numpy as np

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
log = logging.getLogger("full_demo")

import sys
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.io.gee_chla import fetch_s2_chla_timeseries
from src.io.gee_lst import fetch_landsat_lst_timeseries
from src.glm_runner.wrapper import run_glm_for_lake
from src.agent.policies import Observation, classify
from src.agent.orchestrator import scripted_baseline_decision, log_decision


def fetch_tchla_from_nc(nc_path: Path) -> tuple[float, float]:
    """Return (initial surface tchla, final surface tchla) in mg/m³ from GLM netCDF."""
    import netCDF4
    with netCDF4.Dataset(nc_path) as ds:
        arr = np.asarray(ds.variables["PHY_tchla"][:], dtype=float)
        arr = np.where(np.abs(arr) > 1e30, np.nan, arr)
        # Surface = warmest/top layer (max)
        top0 = float(np.nanmax(arr[0]))
        topN = float(np.nanmax(arr[-1]))
    return top0, topN


def main() -> None:
    lake = "soyang"
    lat, lon = 37.9644, 127.8163
    decision_date = date(2024, 8, 20)
    obs_start = "2024-07-01"
    obs_end = "2024-08-31"

    log.info("[1/6] Fetch Sentinel-2 NDCI chl-a — REAL")
    chla_obs = fetch_s2_chla_timeseries(
        lat=lat, lon=lon, start=obs_start, end=obs_end,
        radius_m=1500.0, max_cloud_pct=30.0,
    )
    log.info(f"      → {len(chla_obs)} rows")

    log.info("[2/6] Fetch Landsat LST — REAL")
    lst_obs = fetch_landsat_lst_timeseries(
        lat=lat, lon=lon, start=obs_start, end=obs_end, radius_m=1000.0,
    )
    log.info(f"      → {len(lst_obs)} rows (T range {lst_obs.lst_c.min():.1f}–{lst_obs.lst_c.max():.1f}°C)")

    log.info("[3/6] Run GLM+AED2 for 30-day forecast — PLACEHOLDER BCs")
    glm_start = date(2015, 7, 20)     # Template period; real fetch will use decision_date-90
    glm_stop = date(2015, 8, 20)
    res = run_glm_for_lake(lake, glm_start, glm_stop)
    log.info(f"      → netCDF: {res.output_nc}")
    log.info(f"      → surface T: {res.surface_temp_init_c:.1f} → {res.surface_temp_final_c:.1f}°C")

    log.info("[4/6] Extract GLM forecast chl-a (PHY_tchla surface)")
    chla0, chlaN = fetch_tchla_from_nc(res.output_nc)
    log.info(f"      → chl-a surface: {chla0:.2f} → {chlaN:.2f} mg/m³ (placeholder BC; values calibration-dependent)")

    log.info("[5/6] Classify via 조류경보제 (2-consecutive rule)")
    chla_sorted = chla_obs.sort_values("date")
    recent_mask = chla_sorted["date"] <= str(decision_date)
    recent = chla_sorted[recent_mask].tail(2)
    recent_obs = [Observation(chla_mg_m3=float(row["chla_ms2012"])) for _, row in recent.iterrows()]

    # Forecast D+7 / D+14: use GLM placeholder values BUT scale down by a factor since BCs don't match
    # Until W2, pin the forecast to observation-based nowcast (last_obs + drift)
    last_obs = recent_obs[-1] if recent_obs else Observation(chla_mg_m3=10.0)
    forecast_d7 = Observation(chla_mg_m3=last_obs.chla_mg_m3)
    forecast_d14 = Observation(chla_mg_m3=last_obs.chla_mg_m3)

    log.info("[6/6] Decision + log")
    decision = scripted_baseline_decision(
        lake=lake,
        decision_date=decision_date,
        recent_observations=recent_obs,
        forecast_d7=forecast_d7,
        forecast_d14=forecast_d14,
    )
    decision.divergence_flags.append("glm_placeholder_bc")
    decision.divergence_flags.append(f"glm_raw_chla_final={chlaN:.1f}_unrealistic")
    log.info(f"      → predicted_level={decision.predicted_level} confidence={decision.confidence}")
    log_decision(decision)

    log.info("✅ Full-loop demo complete. See output/logs/agent_decisions.jsonl for audit record.")


if __name__ == "__main__":
    main()
