"""False-alarm control -- multi-layer defence mechanisms (Methods 2.7).

Each function is a single defence layer; the orchestrator calls them in
sequence and aggregates into a final (predicted_level, confidence, flags)
tuple.

Mechanisms implemented here:
  3. Divergence-flag + confidence tag
  5. Rolling trend consistency check
  6. Cross-sensor triangulation
  7. Physical-plausibility gate (Defense #6 -- equifinality mitigation)
(Mechanisms 1, 2, 4 live in policies.py and orchestrator.py.)
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import mean
from typing import Sequence

import numpy as np


@dataclass
class DefenceResult:
    confidence: str               # "high" | "medium" | "low"
    flags: list[str]
    notes: list[str]


def divergence_check(
    forecast_chla: float,
    observed_chla: float | None,
    rel_tol: float = 0.50,
) -> DefenceResult:
    """Mechanism 3 — residual > tolerance → low confidence + flag.

    If observed_chla is None (no nearby satellite observation), return
    'medium' confidence by default (no evidence either way).
    """
    if observed_chla is None or observed_chla <= 0:
        return DefenceResult(
            confidence="medium",
            flags=["no_matched_observation"],
            notes=["no satellite/in-situ chl-a within ±3 days; proceeding with forecast only"],
        )
    residual = abs(forecast_chla - observed_chla) / max(observed_chla, 1.0)
    if residual > rel_tol:
        return DefenceResult(
            confidence="low",
            flags=[f"divergence_{residual:.0%}_rel"],
            notes=[
                f"forecast {forecast_chla:.1f} vs obs {observed_chla:.1f} "
                f"— {residual:.0%} relative residual exceeds {rel_tol:.0%} tolerance"
            ],
        )
    return DefenceResult(
        confidence="high" if residual < 0.20 else "medium",
        flags=[],
        notes=[f"forecast {forecast_chla:.1f} vs obs {observed_chla:.1f} — {residual:.0%} agree"],
    )


def rolling_trend_consistency(
    observed_chla_series: Sequence[float],
    forecast_chla_series: Sequence[float],
    window: int = 7,
    slope_agreement_tol: float = 0.6,
) -> DefenceResult:
    """Mechanism 5 — GLM-predicted 7-day slope vs observed 7-day slope.

    When the two slopes diverge by more than ``slope_agreement_tol``, the
    forecast is deemed insufficiently supported by observations and the
    confidence is downgraded.
    """
    if len(observed_chla_series) < window or len(forecast_chla_series) < window:
        return DefenceResult(
            confidence="medium",
            flags=["insufficient_trend_window"],
            notes=[f"need ≥{window} values; have obs={len(observed_chla_series)}, fc={len(forecast_chla_series)}"],
        )

    def _slope(y: Sequence[float]) -> float:
        y = np.asarray(list(y)[-window:], dtype=float)
        x = np.arange(len(y))
        if np.all(np.isnan(y)):
            return float("nan")
        mask = ~np.isnan(y)
        if mask.sum() < 2:
            return float("nan")
        return float(np.polyfit(x[mask], y[mask], 1)[0])

    obs_slope = _slope(observed_chla_series)
    fc_slope = _slope(forecast_chla_series)
    if np.isnan(obs_slope) or np.isnan(fc_slope):
        return DefenceResult(
            confidence="medium",
            flags=["slope_nan"],
            notes=[f"slope computation failed (obs={obs_slope}, fc={fc_slope})"],
        )

    same_sign = (obs_slope >= 0) == (fc_slope >= 0)
    mag_diff = abs(abs(obs_slope) - abs(fc_slope))
    if not same_sign or mag_diff > slope_agreement_tol:
        return DefenceResult(
            confidence="low",
            flags=["trend_disagreement"],
            notes=[f"obs_slope={obs_slope:.2f} vs fc_slope={fc_slope:.2f}: sign_match={same_sign}, |Δ|={mag_diff:.2f}"],
        )
    return DefenceResult(
        confidence="high",
        flags=[],
        notes=[f"obs_slope={obs_slope:.2f} ~ fc_slope={fc_slope:.2f} (same sign, |Δ|={mag_diff:.2f})"],
    )


def cross_sensor_triangulation(
    s2_chla: float | None,
    insitu_chla: float | None,
    glm_chla: float,
    agreement_tol: float = 0.4,
) -> DefenceResult:
    """Mechanism 6 — multi-sensor agreement check.

    All three sources should trend in the same direction (high together or
    low together). If only one of S2/in-situ signals bloom while the others
    do not, flag as weak evidence.
    """
    signals = [("GLM", glm_chla), ("S2", s2_chla), ("in-situ", insitu_chla)]
    available = [(n, v) for (n, v) in signals if v is not None and v > 0]
    if len(available) < 2:
        return DefenceResult(
            confidence="medium",
            flags=["single_sensor"],
            notes=["only one sensor available — no triangulation possible"],
        )
    # Agreement = max/min ratio within tolerance
    values = [v for (_, v) in available]
    ratio = max(values) / min(values)
    if ratio > 1 / (1 - agreement_tol):
        # Strongly discordant
        max_src = max(available, key=lambda x: x[1])
        return DefenceResult(
            confidence="low",
            flags=["cross_sensor_disagreement"],
            notes=[f"values {values} — max-min ratio {ratio:.1f}x, driven by {max_src[0]}"],
        )
    return DefenceResult(
        confidence="high",
        flags=[],
        notes=[f"cross-sensor agreement: values {values}, ratio {ratio:.2f}x"],
    )


@dataclass
class PlausibilityCheck:
    """Return value of ``physical_plausibility_check``."""

    passed: bool
    violations: list[str]
    confidence: str   # "high" (all bounds ok) | "low" (any violation)


def physical_plausibility_check(
    do_mg_per_l: float,
    stratification_index: float,
    seasonal_strat_envelope: tuple[float, float],
    n_mass_balance_residual_pct: float,
    p_mass_balance_residual_pct: float,
    mass_balance_tol_pct: float = 5.0,
    do_bounds: tuple[float, float] = (0.0, 20.0),
) -> PlausibilityCheck:
    """Mechanism 7 (Defense #6) -- post-rerun physical-plausibility gate.

    After the agent re-runs GLM with an adjusted AED2 parameter draw
    (Methods 2.1 step 5), the new state must satisfy four bounds:

      1. ``do_mg_per_l`` lies within ``do_bounds`` (default 0-20 mg/L).
      2. ``stratification_index`` lies within the seasonal envelope
         ``seasonal_strat_envelope`` estimated from the hindcast climatology.
      3. Nitrogen mass-balance residual (percent of total budget) does not
         exceed ``mass_balance_tol_pct``.
      4. Phosphorus mass-balance residual does not exceed
         ``mass_balance_tol_pct``.

    Violations trigger a rollback to the pre-rerun state by the caller, and
    the returned object is attached to the decision's divergence flags.
    """
    violations: list[str] = []
    do_lo, do_hi = do_bounds
    if not (do_lo <= do_mg_per_l <= do_hi):
        violations.append(
            f"do_out_of_bounds:{do_mg_per_l:.2f}_not_in_[{do_lo:.1f},{do_hi:.1f}]"
        )
    strat_lo, strat_hi = seasonal_strat_envelope
    if not (strat_lo <= stratification_index <= strat_hi):
        violations.append(
            f"stratification_out_of_envelope:{stratification_index:.3f}_not_in_"
            f"[{strat_lo:.3f},{strat_hi:.3f}]"
        )
    if abs(n_mass_balance_residual_pct) > mass_balance_tol_pct:
        violations.append(
            f"n_mass_balance_residual:{n_mass_balance_residual_pct:+.1f}%_exceeds_"
            f"+/-{mass_balance_tol_pct:.1f}%"
        )
    if abs(p_mass_balance_residual_pct) > mass_balance_tol_pct:
        violations.append(
            f"p_mass_balance_residual:{p_mass_balance_residual_pct:+.1f}%_exceeds_"
            f"+/-{mass_balance_tol_pct:.1f}%"
        )
    passed = not violations
    return PlausibilityCheck(
        passed=passed,
        violations=violations,
        confidence="high" if passed else "low",
    )


def aggregate_confidence(layers: Sequence[DefenceResult]) -> DefenceResult:
    """Combine multiple defence-layer outputs using a most-cautious policy."""
    order = {"high": 2, "medium": 1, "low": 0}
    worst = min(layers, key=lambda L: order[L.confidence])
    merged_flags: list[str] = []
    merged_notes: list[str] = []
    for L in layers:
        merged_flags.extend(L.flags)
        merged_notes.extend(L.notes)
    return DefenceResult(
        confidence=worst.confidence,
        flags=merged_flags,
        notes=merged_notes,
    )
