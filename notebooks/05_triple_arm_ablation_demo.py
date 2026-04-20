"""Triple-arm ablation demo — Defense #2/#3 integration test.

Runs the three agent variants for the same (lake, decision_date) combinations:
  1. scripted_v1 — the paper's own decision-tree (orchestrator.scripted_baseline_decision)
  2. scripted_v2_sop — the NIER 조류경보제 SOP transliteration (baselines.scripted_sop)
  3. llm_placeholder — currently executes scripted_v1 with an ``llm_mock_pending`` flag
     (W2 task: replace with Codex CLI spawn)

All three variants write to the same JSONL audit log with different
``agent_variant`` tags. The ablation.compute_f1_and_lead_time() function
can then compute per-variant F1 against ground truth (when ground truth
is available).

This smoke test uses *synthetic observations* to prove the harness works
end-to-end without real data.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path

import numpy as np

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
log = logging.getLogger("triple_ablation")

import sys
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from src.agent.orchestrator import scripted_baseline_decision, log_decision, Decision
from src.agent.policies import Observation, AlertLevel
from src.baselines.scripted_sop import sop_decision


def run_triple(lake: str, d: date, recent_obs: list[Observation], forecast_d7: Observation, forecast_d14: Observation) -> list[Decision]:
    decisions = []

    # Arm 1: scripted_v1 (paper's own tree)
    dec1 = scripted_baseline_decision(lake, d, recent_obs, forecast_d7, forecast_d14)
    dec1.agent_variant = "scripted_v1"
    decisions.append(dec1)

    # Arm 2: scripted_v2_sop (SOP-derived)
    sop_out = sop_decision(lake, d, recent_obs)
    dec2 = Decision(
        lake=lake,
        decision_date=d.isoformat(),
        forecast_horizon_days=14,
        predicted_level=sop_out.predicted_level.value,
        predicted_chla_d7=forecast_d7.chla_mg_m3 if forecast_d7 else None,
        predicted_chla_d14=forecast_d14.chla_mg_m3 if forecast_d14 else None,
        confidence="high" if sop_out.rule_applied.startswith("SOP-enter") else "medium",
        tools_used=["gee_chla", "nier_wq", "alert"],
        justification_ko=f"조류경보제 SOP 규칙 적용: {sop_out.rule_applied} (cells_used={sop_out.cyano_count_used})",
        justification_en=f"SOP rule applied: {sop_out.rule_applied} (cells_used={sop_out.cyano_count_used})",
        agent_variant="scripted_v2_sop",
    )
    decisions.append(dec2)

    # Arm 3: llm (placeholder — runs scripted + flag)
    dec3 = scripted_baseline_decision(lake, d, recent_obs, forecast_d7, forecast_d14)
    dec3.agent_variant = "llm"
    dec3.divergence_flags.append("llm_mock_pending")
    decisions.append(dec3)

    for d_ in decisions:
        log_decision(d_)
    return decisions


def main() -> None:
    """Run 3-way ablation on 3 synthetic scenarios."""

    # Scenario A: chl-a below all thresholds → none from all 3
    log.info("=== Scenario A: low chl-a ===")
    obs_a = [Observation(chla_mg_m3=8.0), Observation(chla_mg_m3=10.0)]
    fc_a = Observation(chla_mg_m3=12.0)
    decisions_a = run_triple("soyang", date(2024, 5, 1), obs_a, fc_a, fc_a)
    for d in decisions_a:
        log.info(f"   {d.agent_variant:20s} → {d.predicted_level}")

    # Scenario B: chl-a without cell counts, crossing 관심 threshold
    log.info("=== Scenario B: 관심 chl-a, no cell counts ===")
    obs_b = [Observation(chla_mg_m3=18.0), Observation(chla_mg_m3=20.0)]
    fc_b = Observation(chla_mg_m3=22.0)
    decisions_b = run_triple("soyang", date(2024, 7, 1), obs_b, fc_b, fc_b)
    for d in decisions_b:
        log.info(f"   {d.agent_variant:20s} → {d.predicted_level}")

    # Scenario C: chl-a high with cell counts → 경계 (AND rule in SOP)
    log.info("=== Scenario C: 경계 with cells ===")
    obs_c = [Observation(chla_mg_m3=30.0, cyano_cells_per_mL=15000),
             Observation(chla_mg_m3=32.0, cyano_cells_per_mL=20000)]
    fc_c = Observation(chla_mg_m3=40.0)
    decisions_c = run_triple("soyang", date(2024, 8, 1), obs_c, fc_c, fc_c)
    for d in decisions_c:
        log.info(f"   {d.agent_variant:20s} → {d.predicted_level}")

    # Scenario D: chl-a high BUT cells low → SOP AND rule returns NONE, but scripted_v1 returns INTEREST
    log.info("=== Scenario D: chl-a high, cells low (SOP vs scripted_v1 disagreement expected) ===")
    obs_d = [Observation(chla_mg_m3=30.0, cyano_cells_per_mL=500),
             Observation(chla_mg_m3=32.0, cyano_cells_per_mL=600)]
    fc_d = Observation(chla_mg_m3=35.0)
    decisions_d = run_triple("soyang", date(2024, 9, 1), obs_d, fc_d, fc_d)
    for d in decisions_d:
        log.info(f"   {d.agent_variant:20s} → {d.predicted_level}")

    log.info("✅ 4 scenarios × 3 variants = 12 audit records written")


if __name__ == "__main__":
    main()
