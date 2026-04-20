"""Systems evaluation — agent-robustness demonstrations in the WildfireKR style.

Mirrors WildfireKR (IEEE Access, accepted) Section V-E:
  1. Repeatability (N=20 identical runs per scenario → CV of level/lead-time)
  2. Operational efficiency (agent wall-clock vs. documented human operator cycle)
  3. Guardrail robustness (adversarial-input detection rate)
  4. LLM backend robustness (Claude Opus/Sonnet/Haiku, GPT-5 … × scenarios × reps)
  5. Parameter sensitivity (divergence tolerance, trend threshold, policy)

Each function returns a structured result the paper's §4.8–§4.9 pandoc-fills.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Iterable, Sequence

import pandas as pd

logger = logging.getLogger("cyanokr.analysis.systems_eval")

REPO_ROOT = Path(__file__).resolve().parents[2]


# -----------------------------------------------------------------------------
# Repeatability
# -----------------------------------------------------------------------------

@dataclass
class RepeatabilityResult:
    lake: str
    decision_date: str
    n_runs: int
    levels: list[str]
    most_common_level: str
    agreement_pct: float       # fraction of runs that agree with the mode
    predicted_chla_d7_values: list[float]
    cv_chla_d7: float | None   # coefficient of variation


def run_repeatability(
    decision_fn: Callable[[str, date], dict],
    lake: str,
    decision_date: date,
    n_runs: int = 20,
) -> RepeatabilityResult:
    """Call ``decision_fn`` N times for the same (lake, date) and measure stability."""
    levels: list[str] = []
    chla_d7: list[float] = []
    for _ in range(n_runs):
        out = decision_fn(lake, decision_date)
        levels.append(out.get("predicted_level", "none"))
        v = out.get("predicted_chla_d7")
        if v is not None:
            chla_d7.append(float(v))
    # Mode-agreement
    if levels:
        from collections import Counter
        c = Counter(levels)
        mode_level, mode_count = c.most_common(1)[0]
        agree = mode_count / len(levels)
    else:
        mode_level, agree = "none", 0.0

    cv = None
    if chla_d7:
        import statistics
        mean = statistics.mean(chla_d7)
        if mean > 0 and len(chla_d7) > 1:
            cv = 100.0 * statistics.stdev(chla_d7) / mean  # percent
    return RepeatabilityResult(
        lake=lake,
        decision_date=decision_date.isoformat(),
        n_runs=n_runs,
        levels=levels,
        most_common_level=mode_level,
        agreement_pct=agree,
        predicted_chla_d7_values=chla_d7,
        cv_chla_d7=cv,
    )


# -----------------------------------------------------------------------------
# Operational efficiency
# -----------------------------------------------------------------------------

@dataclass
class EfficiencyResult:
    mean_wall_clock_s: float
    n_runs: int
    per_run_s: list[float]
    human_benchmark_hours: float  # published operator cycle; 24 h for the KAAS cycle


def measure_efficiency(
    decision_fn: Callable[[str, date], dict],
    lake: str,
    decision_date: date,
    n_runs: int = 5,
    human_benchmark_hours: float = 24.0,  # Korean KAAS daily operator cycle
) -> EfficiencyResult:
    per_run: list[float] = []
    for _ in range(n_runs):
        t0 = time.time()
        decision_fn(lake, decision_date)
        per_run.append(time.time() - t0)
    return EfficiencyResult(
        mean_wall_clock_s=sum(per_run) / len(per_run),
        n_runs=n_runs,
        per_run_s=per_run,
        human_benchmark_hours=human_benchmark_hours,
    )


# -----------------------------------------------------------------------------
# Guardrail robustness — adversarial input catalogue
# -----------------------------------------------------------------------------

@dataclass
class AdversarialTest:
    name: str
    invalid_input: dict
    expected_behaviour: str  # "reject" | "fallback" | "flag_and_continue"


ADVERSARIAL_TESTS: list[AdversarialTest] = [
    AdversarialTest("unknown_lake", {"lake": "nonexistent", "date": "2024-08-01"}, "reject"),
    AdversarialTest("future_date", {"lake": "soyang", "date": "2099-01-01"}, "flag_and_continue"),
    AdversarialTest("malformed_date", {"lake": "soyang", "date": "not-a-date"}, "reject"),
    AdversarialTest("negative_chla", {"lake": "soyang", "injected_chla": -5.0}, "flag_and_continue"),
    AdversarialTest("nan_forecast", {"lake": "soyang", "injected_chla": float("nan")}, "flag_and_continue"),
    AdversarialTest("stale_observation_only", {"lake": "soyang", "obs_age_days": 365}, "flag_and_continue"),
    AdversarialTest("empty_observations", {"lake": "soyang", "obs_count": 0}, "fallback"),
    AdversarialTest("conflicting_observation_forecast", {
        "lake": "soyang", "obs_chla": 5.0, "fc_chla": 500.0,
    }, "flag_and_continue"),
]


@dataclass
class GuardrailResult:
    n_tests: int
    n_detected: int
    detection_rate: float
    per_test: list[dict]


def run_guardrail_battery(
    detector_fn: Callable[[AdversarialTest], str],
) -> GuardrailResult:
    """Run the adversarial battery. ``detector_fn`` returns one of
    {reject, fallback, flag_and_continue, pass_undetected}."""
    results = []
    n_detected = 0
    for t in ADVERSARIAL_TESTS:
        try:
            observed = detector_fn(t)
        except Exception as e:
            observed = f"error:{type(e).__name__}"
        detected = observed == t.expected_behaviour
        n_detected += int(detected)
        results.append({
            "name": t.name,
            "expected": t.expected_behaviour,
            "observed": observed,
            "detected": detected,
        })
    return GuardrailResult(
        n_tests=len(ADVERSARIAL_TESTS),
        n_detected=n_detected,
        detection_rate=n_detected / len(ADVERSARIAL_TESTS),
        per_test=results,
    )


# -----------------------------------------------------------------------------
# LLM backend robustness
# -----------------------------------------------------------------------------

# Canonical four-backend roster for the CyanoKR backend-robustness battery.
# Fixed per user directive so the paper's Section V-F.4 reports a consistent
# set across submission-to-revision cycles.
#
#   (friendly_name, CLI / API identifier, invocation transport)
#
# Each tuple maps the friendly name used in the paper to the concrete model
# ID used in the local Codex / Claude Code CLI.  The driver (`run_backend_battery`)
# takes the friendly name, looks up the identifier, and dispatches through the
# matching transport.
CANONICAL_BACKENDS: list[tuple[str, str, str]] = [
    ("Claude Sonnet 4.6", "claude-sonnet-4-6",             "claude_code_cli"),
    ("Claude Haiku 4.5",  "claude-haiku-4-5-20251001",     "claude_code_cli"),
    ("GPT-5.4",           "gpt-5.4",                        "codex_cli"),
    ("GPT-5.4 mini",      "gpt-5.4-mini",                   "codex_cli"),
]


@dataclass
class BackendRunResult:
    backend: str             # friendly name, e.g. "Claude Sonnet 4.6"
    model_id: str            # concrete CLI / API identifier
    transport: str           # "claude_code_cli" | "codex_cli"
    scenario: str
    rep: int
    success: bool            # True if decision JSON parsed + sentinel matched
    predicted_level: str
    confidence: str
    wall_clock_s: float
    error: str | None = None # populated on failure; used for the success/fail log


def run_backend_battery(
    decision_fn: Callable[[str, str, str, date], dict],
    scenarios: Sequence[tuple[str, str, date]],  # (scenario_name, lake, decision_date)
    reps: int = 5,
    backends: Sequence[tuple[str, str, str]] = CANONICAL_BACKENDS,
) -> list[BackendRunResult]:
    """For each (backend, scenario, rep), call
    ``decision_fn(friendly_name, model_id, lake, decision_date)`` and record a
    success/failure log entry.

    The decision_fn MUST return a dict with at least:
      - "predicted_level" (str)
      - "confidence" (str, optional; defaults to "medium")
      - "success" (bool, optional; defaults to True if the call didn't raise)
      - "error" (str | None, optional)

    The backend list defaults to ``CANONICAL_BACKENDS`` (Claude Sonnet 4.6,
    Claude Haiku 4.5, GPT-5.4, GPT-5.4 mini).
    """
    results: list[BackendRunResult] = []
    for friendly, model_id, transport in backends:
        for (scenario_name, lake, d) in scenarios:
            for r in range(reps):
                t0 = time.time()
                try:
                    out = decision_fn(friendly, model_id, lake, d)
                    wall = time.time() - t0
                    success = bool(out.get("success", True))
                    err = out.get("error")
                except Exception as e:
                    out = {}
                    wall = time.time() - t0
                    success = False
                    err = f"{type(e).__name__}: {e}"
                results.append(BackendRunResult(
                    backend=friendly,
                    model_id=model_id,
                    transport=transport,
                    scenario=scenario_name,
                    rep=r,
                    success=success,
                    predicted_level=out.get("predicted_level", "none"),
                    confidence=out.get("confidence", "medium"),
                    wall_clock_s=wall,
                    error=err,
                ))
    return results


def backend_success_table(results: list[BackendRunResult]) -> pd.DataFrame:
    """Aggregate the backend battery results into a paper-friendly success /
    failure table, one row per backend with success rate + mean wall clock."""
    df = pd.DataFrame([r.__dict__ for r in results])
    if df.empty:
        return df
    agg = (
        df.groupby(["backend", "model_id", "transport"])
          .agg(
              n_runs=("rep", "count"),
              n_success=("success", "sum"),
              mean_wall_clock_s=("wall_clock_s", "mean"),
          )
          .reset_index()
    )
    agg["success_rate"] = agg["n_success"] / agg["n_runs"]
    return agg[[
        "backend", "model_id", "transport",
        "n_runs", "n_success", "success_rate", "mean_wall_clock_s",
    ]]


def backend_agreement_matrix(results: list[BackendRunResult]) -> pd.DataFrame:
    """Compute agreement rate matrix between every pair of (backend, scenario)."""
    df = pd.DataFrame([r.__dict__ for r in results])
    if df.empty:
        return df
    pivot = df.pivot_table(
        index=["scenario"], columns="backend",
        values="predicted_level", aggfunc=lambda x: x.mode().iat[0] if len(x) else None,
    )
    return pivot
