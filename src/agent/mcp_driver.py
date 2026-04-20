"""MCP client driver for the CyanoKR agent.

Connects Codex CLI (or any MCP-capable LLM) to the bundled MCP servers and
executes a single decision cycle for a given (lake, decision_date).

This is the *runner* that actually invokes the LLM orchestrator. The
scripted baseline in ``orchestrator.scripted_baseline_decision`` is a
deterministic alternative; both share the same tool set.

Running mode is selected via env var ``CYANOKR_AGENT_VARIANT``:
  - ``scripted`` (default): calls the scripted baseline directly
  - ``llm``: spawns Codex CLI with the system prompt + tool manifest
  - ``dry``: no actual tool calls; prints the plan only
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path

import yaml

from .orchestrator import Decision, log_decision, scripted_baseline_decision
from .policies import Observation, classify_observations_and_forecast

logger = logging.getLogger("cyanokr.agent.mcp_driver")

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIGS = REPO_ROOT / "configs" / "lakes_tier_A.yaml"
SYSTEM_PROMPT = (REPO_ROOT / "src" / "agent" / "system_prompt.md").read_text(encoding="utf-8")


def _load_recent_observations(lake: str, decision_date: date, horizon_days: int = 14) -> list[Observation]:
    """Pull recent chl-a observations for the decision window via direct loaders.

    (In LLM mode the agent will do this through MCP tools; in scripted mode we
    call the loaders directly to preserve the identical tool-set contract.)
    """
    from ..io.gee_chla import fetch_s2_chla_timeseries
    cfg = yaml.safe_load(CONFIGS.read_text())["lakes"][lake]
    start = (decision_date - timedelta(days=horizon_days)).isoformat()
    end = decision_date.isoformat()
    try:
        df = fetch_s2_chla_timeseries(
            lat=cfg["lat"], lon=cfg["lon"], start=start, end=end,
            radius_m=1500.0, max_cloud_pct=30.0,
        )
    except Exception as e:
        logger.warning(f"S-2 fetch failed for {lake}: {e}")
        return []
    if df.empty:
        return []
    df = df.sort_values("date")
    return [Observation(chla_mg_m3=float(x)) for x in df["chla_ms2012"].tail(3)]


def _glm_forecast_observations(lake: str, decision_date: date) -> tuple[Observation | None, Observation | None]:
    """Run GLM for (decision_date − 90d) .. (decision_date + 14d); read surface
    chl-a at D+7 and D+14. Returns (fc_d7, fc_d14)."""
    import netCDF4
    import numpy as np
    from ..glm_runner.wrapper import run_glm_for_lake

    start = decision_date - timedelta(days=90)
    stop = decision_date + timedelta(days=14)
    try:
        res = run_glm_for_lake(lake, start, stop)
    except Exception as e:
        logger.warning(f"GLM run failed for {lake}: {e}")
        return None, None
    try:
        with netCDF4.Dataset(res.output_nc) as ds:
            if "PHY_tchla" not in ds.variables:
                return None, None
            tchla = np.asarray(ds.variables["PHY_tchla"][:], dtype=float)
            if tchla.size == 0:
                return None, None
            tchla = np.where(np.abs(tchla) > 1e30, np.nan, tchla)
            t_surf = np.nanmax(tchla.reshape(tchla.shape[0], -1), axis=1)
            n = len(t_surf)
            if n == 0 or not np.any(np.isfinite(t_surf)):
                return None, None
            if n >= 14:
                fc_d7 = Observation(chla_mg_m3=float(t_surf[-8]))
                fc_d14 = Observation(chla_mg_m3=float(t_surf[-1]))
            else:
                fc_d7 = Observation(chla_mg_m3=float(t_surf[-1]))
                fc_d14 = Observation(chla_mg_m3=float(t_surf[-1]))
    except Exception as e:
        logger.warning(f"GLM forecast extraction failed for {lake}: {e}")
        return None, None
    return fc_d7, fc_d14


def run_scripted(lake: str, decision_date: date) -> Decision:
    """Execute the scripted-baseline agent variant."""
    recent = _load_recent_observations(lake, decision_date)
    fc_d7, fc_d14 = _glm_forecast_observations(lake, decision_date)
    d = scripted_baseline_decision(
        lake=lake,
        decision_date=decision_date,
        recent_observations=recent,
        forecast_d7=fc_d7,
        forecast_d14=fc_d14,
    )
    d.divergence_flags.append("placeholder_falling_creek_forcing")
    d.divergence_flags.append("aed2_us_defaults_inherited")
    log_decision(d)
    return d


def run_llm(lake: str, decision_date: date, timeout: int = 600) -> Decision:
    """Execute the LLM agent variant by spawning Codex CLI in a tmux session.

    The function writes the system prompt + task prompt to a temporary file,
    uses ``mas.agent_comm`` to deliver it to a Codex session, waits for
    completion, and parses the decision JSON.

    MCP servers must be registered in the Codex config; the LLM must emit a
    JSON decision tagged by a sentinel (``<<CYANOKR_DECISION>>``). If any
    step fails, the decision is filled via the scripted baseline and flagged
    with ``llm_fallback_<reason>`` so the paper's ablation still records a
    paired entry.
    """
    import json
    import re
    import tempfile
    import textwrap
    from pathlib import Path

    # Step 1 — prepare task prompt
    task = textwrap.dedent(
        f"""
        {SYSTEM_PROMPT}

        ---
        TASK: Produce one CyanoKR decision for the following (lake, date).

        Lake: {lake}
        Decision date (YYYY-MM-DD): {decision_date.isoformat()}
        Forecast horizon: 14 days.

        Use the MCP tools registered in your Codex config:
          gee_chla_tool.fetch_chla
          gee_lst_tool.fetch_landsat_lst
          gee_lst_tool.fetch_modis_lst
          glm_tool.run_forecast
          alert_tool.classify_observations
          log_tool.append_decision

        Follow the Decision-Rules section. End your reply with a single-line
        JSON object framed by the sentinel tokens below (no pretty-print):

        <<CYANOKR_DECISION_BEGIN>>
        {{"lake": "<name>", "decision_date": "YYYY-MM-DD", "predicted_level": "<none|Caution|Warning|Bloom>", ...}}
        <<CYANOKR_DECISION_END>>
        """
    ).strip()
    prompt_path = Path(tempfile.mkstemp(prefix="cyanokr_prompt_", suffix=".txt")[1])
    prompt_path.write_text(task, encoding="utf-8")

    # Step 2 — deliver to Codex session via mas.agent_comm
    fallback_reason: str | None = None
    raw_output = ""
    try:
        from mas.agent_comm import send_to_agent, wait_for_completion, capture_output  # type: ignore
        send_to_agent("codex", 1, task)
        wait_for_completion("codex", 1, timeout=timeout)
        raw_output = capture_output("codex", 1, lines=300) or ""
    except ImportError:
        fallback_reason = "mas_agent_comm_unavailable"
    except Exception as e:  # network / tmux / session errors
        fallback_reason = f"codex_spawn_error:{type(e).__name__}"

    # Step 3 — parse JSON between sentinels
    decision_json: dict | None = None
    if raw_output:
        m = re.search(r"<<CYANOKR_DECISION_BEGIN>>\s*(\{.*?\})\s*<<CYANOKR_DECISION_END>>",
                      raw_output, flags=re.DOTALL)
        if m:
            try:
                decision_json = json.loads(m.group(1))
            except json.JSONDecodeError:
                fallback_reason = "json_decode_failed"
        else:
            fallback_reason = "sentinels_not_found"

    if decision_json is None:
        # Fallback to scripted with specific flag
        d = run_scripted(lake, decision_date)
        d.agent_variant = "llm"
        d.divergence_flags.append(f"llm_fallback_{fallback_reason or 'unknown'}")
        log_decision(d)
        return d

    # Step 4 — construct Decision from JSON
    d = Decision(
        lake=decision_json.get("lake", lake),
        decision_date=decision_json.get("decision_date", decision_date.isoformat()),
        forecast_horizon_days=int(decision_json.get("forecast_horizon_days", 14)),
        predicted_level=decision_json.get("predicted_level", "none"),
        predicted_chla_d7=decision_json.get("predicted_chla_d7"),
        predicted_chla_d14=decision_json.get("predicted_chla_d14"),
        confidence=decision_json.get("confidence", "medium"),
        tools_used=decision_json.get("tools_used", []),
        justification_ko=decision_json.get("justification_ko", ""),
        justification_en=decision_json.get("justification_en", ""),
        divergence_flags=decision_json.get("divergence_flags", []),
        agent_variant="llm",
    )

    # Step 4b -- Defense #6 physical-plausibility gate applied to LLM output.
    # The LLM response may include post-rerun telemetry; if not, best-effort
    # defaults match the scripted arm's behaviour.
    try:
        from .false_alarm_defence import physical_plausibility_check
        gate_inputs = {
            "do_mg_per_l": float(decision_json.get("post_rerun_do_mg_per_l", 8.0)),
            "stratification_index": float(decision_json.get("post_rerun_strat_idx", 0.20)),
            "seasonal_strat_envelope": tuple(decision_json.get("seasonal_strat_envelope", (0.05, 0.35))),
            "n_mass_balance_residual_pct": float(decision_json.get("n_mass_balance_residual_pct", 0.0)),
            "p_mass_balance_residual_pct": float(decision_json.get("p_mass_balance_residual_pct", 0.0)),
        }
        gate = physical_plausibility_check(**gate_inputs)
        if not gate.passed:
            d.divergence_flags.append("physical_plausibility_fail")
            d.divergence_flags.extend(f"plausibility:{v}" for v in gate.violations)
            d.confidence = "low"
    except Exception as e:
        logger.warning(f"plausibility gate skipped for llm arm: {type(e).__name__}: {e}")
        d.divergence_flags.append("plausibility_gate_skipped")

    log_decision(d)
    return d


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--lake", required=True)
    p.add_argument("--date", required=True, help="YYYY-MM-DD")
    p.add_argument("--variant", default=os.environ.get("CYANOKR_AGENT_VARIANT", "scripted"), choices=["scripted", "llm", "dry"])
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
    d = date.fromisoformat(args.date)

    if args.variant == "scripted":
        result = run_scripted(args.lake, d)
    elif args.variant == "llm":
        result = run_llm(args.lake, d)
    else:
        from .orchestrator import scripted_baseline_decision
        result = scripted_baseline_decision(args.lake, d, [], None, None)

    print(json.dumps(asdict(result), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
