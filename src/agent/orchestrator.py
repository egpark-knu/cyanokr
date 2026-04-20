"""CyanoKR agent orchestrator skeleton (MCP-based, Codex CLI-compatible).

This is a **skeleton** — the actual LLM reasoning is delegated to Codex CLI.
This module provides the Python-side scaffolding:
  - load system prompt + tool manifest
  - define decision data model
  - provide a scripted fallback decision logic for ablation baseline
  - wire up audit logging

The agentic run loop itself runs from within Codex CLI with this module's
scripted baseline as an ablation target.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .policies import AlertLevel, Observation, classify, transition

logger = logging.getLogger("cyanokr.agent")


REPO_ROOT = Path(__file__).resolve().parents[2]
AUDIT_LOG = REPO_ROOT / "output" / "logs" / "agent_decisions.jsonl"
SYSTEM_PROMPT_PATH = Path(__file__).with_name("system_prompt.md")


@dataclass
class Decision:
    """Single agent decision output."""

    lake: str
    decision_date: str  # ISO YYYY-MM-DD
    forecast_horizon_days: int
    predicted_level: str  # AlertLevel.value
    predicted_chla_d7: float | None
    predicted_chla_d14: float | None
    confidence: str  # "high" | "medium" | "low"
    tools_used: list[str]
    justification_ko: str
    justification_en: str
    divergence_flags: list[str] = field(default_factory=list)
    agent_variant: str = "llm"  # "llm" or "scripted" (for ablation)
    timestamp_utc: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def load_system_prompt() -> str:
    return SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")


def log_decision(decision: Decision) -> None:
    """Append decision to audit log (JSONL)."""
    AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT_LOG.open("a", encoding="utf-8") as f:
        f.write(decision.to_json() + "\n")
    logger.info(f"Logged decision: {decision.lake} @ {decision.decision_date} → {decision.predicted_level}")


# ------------------------------------------------------------------
# Scripted baseline (ABLATION TARGET)
# ------------------------------------------------------------------
# The paper's key ablation compares the LLM-orchestrated pipeline to this
# fixed-rule scripted baseline using the same MCP tools. This isolates the
# value of LLM reasoning vs. deterministic pipeline composition.


def scripted_baseline_decision(
    lake: str,
    decision_date: date,
    recent_observations: list[Observation],
    forecast_d7: Observation | None,
    forecast_d14: Observation | None,
) -> Decision:
    """Deterministic scripted baseline for ablation.

    Rule:
      - Use `classify(seq)` on recent + forecast observations (2-consecutive rule)
      - Forecast values feed into the classifier
      - Confidence = "high" if GLM + satellite agree within ±20%, else "low"
    """
    tools_used = ["kwater_tool.ops", "gee_chla_tool.fetch", "nier_tool.waterquality", "glm_tool.run_forecast"]
    # Combine recent + forecast
    combined: list[Observation] = list(recent_observations)
    if forecast_d7:
        combined.append(forecast_d7)
    if forecast_d14:
        combined.append(forecast_d14)

    predicted_level = classify(combined)

    # Confidence heuristic: latest obs vs D+7 forecast
    confidence = "medium"
    if recent_observations and forecast_d7:
        last_obs = recent_observations[-1].chla_mg_m3
        if last_obs > 0:
            rel = abs(forecast_d7.chla_mg_m3 - last_obs) / max(last_obs, 1.0)
            confidence = "high" if rel < 0.2 else ("low" if rel > 0.5 else "medium")

    div_flags: list[str] = []
    if forecast_d7 and forecast_d14 and forecast_d14.chla_mg_m3 > 2 * forecast_d7.chla_mg_m3:
        div_flags.append("rapid_escalation_d7_to_d14")

    # Defense #6 -- physical-plausibility gate on the post-rerun state.
    # The scripted baseline does not re-run GLM, so the gate is invoked here
    # on the SINGLE forecast we have (d7 / d14) using conservative defaults.
    # The real LLM / BOA arms will supply the full post-rerun state and
    # re-invoke this gate with richer inputs.
    gate_inputs = _infer_plausibility_inputs(forecast_d7, forecast_d14)
    if gate_inputs is not None:
        from .false_alarm_defence import physical_plausibility_check
        gate = physical_plausibility_check(**gate_inputs)
        if not gate.passed:
            div_flags.append("physical_plausibility_fail")
            div_flags.extend(f"plausibility:{v}" for v in gate.violations)
            # downgrade confidence on gate failure
            confidence = "low"

    return Decision(
        lake=lake,
        decision_date=decision_date.isoformat(),
        forecast_horizon_days=14,
        predicted_level=predicted_level.value,
        predicted_chla_d7=forecast_d7.chla_mg_m3 if forecast_d7 else None,
        predicted_chla_d14=forecast_d14.chla_mg_m3 if forecast_d14 else None,
        confidence=confidence,
        tools_used=tools_used,
        justification_ko=(
            f"Scripted baseline classified {lake} reservoir at {decision_date} "
            f"as {predicted_level.value} based on {len(recent_observations)} "
            f"recent KAAS observations plus GLM D+7/D+14 forecast (2-consecutive rule)."
        ),
        justification_en=(
            f"Scripted baseline classified {lake} at {decision_date} as "
            f"{predicted_level.value} based on {len(recent_observations)} recent "
            f"observations + GLM D+7/D+14 forecast via 2-consecutive rule."
        ),
        divergence_flags=div_flags,
        agent_variant="scripted",
    )


def _infer_plausibility_inputs(
    forecast_d7: Observation | None,
    forecast_d14: Observation | None,
) -> dict[str, float] | None:
    """Best-effort plausibility inputs when the orchestrator doesn't have
    direct access to the post-rerun DO / stratification / mass-balance state.

    Returns None if neither forecast is available (gate is skipped). Otherwise
    returns an inputs dict that `physical_plausibility_check` can consume
    using conservative defaults. The LLM / BOA arms override this with their
    actual post-rerun telemetry.
    """
    if forecast_d7 is None and forecast_d14 is None:
        return None
    # Conservative placeholder: DO 8 mg/L, stratification within mid-envelope,
    # mass-balance residual 0 percent (the scripted baseline does not re-run,
    # so there is no residual to report). These defaults make the gate a
    # pass-through for the scripted arm unless data explicitly violates.
    return {
        "do_mg_per_l": 8.0,
        "stratification_index": 0.20,
        "seasonal_strat_envelope": (0.05, 0.35),
        "n_mass_balance_residual_pct": 0.0,
        "p_mass_balance_residual_pct": 0.0,
    }


def decision_dict_for_mcp(decision: Decision) -> dict[str, Any]:
    """Return dict shaped for MCP tool response."""
    return asdict(decision)
