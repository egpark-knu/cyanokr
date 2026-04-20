"""End-to-end smoke test (Phase-0 minimum viable chain):
   GEE chl-a → GEE LST → Alert classification → Audit log

This proves the agent loop works with real Korean reservoir data (Soyang)
BEFORE GLM is wired in. Once GLM is ready, the forecast path gets added.
"""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
log = logging.getLogger("smoke")

import sys
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.io.gee_chla import fetch_s2_chla_timeseries
from src.io.gee_lst import fetch_landsat_lst_timeseries, fetch_modis_lst_timeseries
from src.agent.policies import Observation, classify
from src.agent.orchestrator import scripted_baseline_decision, log_decision


def main() -> None:
    # Soyang dam (from configs/lakes_tier_A.yaml)
    lat, lon = 37.9644, 127.8163
    decision_date = date(2024, 8, 20)
    start_dt = "2024-07-01"
    end_dt = "2024-08-31"

    log.info("1) Fetch Sentinel-2 NDCI chl-a (Soyang)")
    chla_df = fetch_s2_chla_timeseries(
        lat=lat, lon=lon, start=start_dt, end=end_dt,
        radius_m=1500.0, max_cloud_pct=30.0,
    )
    log.info(f"   chl-a rows: {len(chla_df)}")
    if chla_df.empty:
        log.error("No chl-a data. Smoke test cannot proceed.")
        return

    log.info("2) Fetch Landsat LST")
    lst_df = fetch_landsat_lst_timeseries(
        lat=lat, lon=lon, start=start_dt, end=end_dt, radius_m=1000.0,
    )
    log.info(f"   Landsat LST rows: {len(lst_df)}")

    log.info("3) Fetch MODIS LST")
    mod_df = fetch_modis_lst_timeseries(
        lat=lat, lon=lon, start=start_dt, end=end_dt, radius_m=2000.0,
    )
    log.info(f"   MODIS LST rows: {len(mod_df)}")

    log.info("4) Build recent observation sequence from chl-a df")
    # Use last 2 observations before decision_date
    chla_df_sorted = chla_df.sort_values("date")
    recent_mask = chla_df_sorted["date"] <= str(decision_date)
    recent = chla_df_sorted[recent_mask].tail(2)
    log.info(f"   Recent observations (pre {decision_date}):")
    for _, row in recent.iterrows():
        log.info(f"     {row['date'].strftime('%Y-%m-%d')}: chl-a = {row['chla_ms2012']:.2f} mg/m³")
    recent_obs = [Observation(chla_mg_m3=float(row["chla_ms2012"])) for _, row in recent.iterrows()]

    log.info("5) Scripted baseline decision (no GLM yet; use last obs as D+7/D+14 proxy)")
    last_obs = recent_obs[-1] if recent_obs else None
    decision = scripted_baseline_decision(
        lake="soyang",
        decision_date=decision_date,
        recent_observations=recent_obs,
        forecast_d7=last_obs,
        forecast_d14=last_obs,
    )
    log.info(f"   → predicted_level = {decision.predicted_level}")
    log.info(f"   → confidence = {decision.confidence}")
    log.info(f"   → Korean: {decision.justification_ko}")

    log.info("6) Log decision to audit trail")
    log_decision(decision)
    log.info(f"   → {REPO_ROOT/'output/logs/agent_decisions.jsonl'}")

    log.info("✅ END-TO-END SMOKE PASS")


if __name__ == "__main__":
    main()
