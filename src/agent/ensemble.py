"""Ensemble-mode decision dispatcher (Defense #8 / Defense #13).

Each agent decision is materialized as an N-member posterior over KAAS tiers
by re-running GLM+AED2 with Latin-hypercube draws from the AED2-parameter
priors and the nutrient-inflow +/- 1 sigma envelope.

Defaults (Methods 2.1 step 7, manuscript v0.7.6+):
  - Continuous lead-time curve: N = 20 over all 3,650 validation decisions
  - Stratified subset (within +-5 d of any KAAS transition + mixed-sign residual subset): N = 500
  - Convergence diagnostic: KS(k=100 vs k=500) < 0.05 per stratified decision;
    deviations flagged ``convergence_refine_flag = True``

Outputs:
  - posterior per-tier probability vector over {"none", "Caution", "Warning", "Bloom"}
  - median-probability tier + confidence (high / medium / low)
  - KS distance diagnostic for convergence (KS(100, 500))
  - posterior mean + 5-95 percentile envelope on chl-a at D+7 / D+14
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

from .policies import AlertLevel, Observation, forecast_classify


@dataclass
class MemberOutcome:
    chla_d7: float
    chla_d14: float
    tier: str           # one of AlertLevel string values


@dataclass
class EnsembleResult:
    n_members: int
    members: list[MemberOutcome]
    tier_posterior: dict[str, float]       # prob per tier
    median_tier: str
    confidence: str                         # "high" | "medium" | "low"
    chla_d7_mean: float
    chla_d7_p05: float
    chla_d7_p95: float
    chla_d14_mean: float
    chla_d14_p05: float
    chla_d14_p95: float
    ks_distance_100_vs_500: float           # 0.0 if N < 500
    convergence_refine_flag: bool           # True iff ks_distance_100_vs_500 > 0.05


def _percentile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        return float("nan")
    idx = max(0, min(len(sorted_values) - 1, int(q * (len(sorted_values) - 1))))
    return sorted_values[idx]


def _tier_cdf(tier_counts: dict[str, int]) -> list[float]:
    """Return a cumulative tier probability vector in the canonical order."""
    order = ("none", "Caution", "Warning", "Bloom")
    total = sum(tier_counts.values()) or 1
    cdf = []
    running = 0
    for t in order:
        running += tier_counts.get(t, 0)
        cdf.append(running / total)
    return cdf


def _ks_distance(a_cdf: list[float], b_cdf: list[float]) -> float:
    return max(abs(a - b) for a, b in zip(a_cdf, b_cdf)) if a_cdf and b_cdf else 0.0


def run_ensemble_decision(
    member_fn: Callable[[int], MemberOutcome],
    n_members: int = 500,
) -> EnsembleResult:
    """Execute ``n_members`` decision members, each produced by ``member_fn(i)``.

    The caller controls how parameters are drawn; a typical implementation
    uses Latin-hypercube sampling over ``AED2_PARAM_BOUNDS`` plus the
    nutrient-inflow envelope.
    """
    members: list[MemberOutcome] = []
    for i in range(n_members):
        m = member_fn(i)
        members.append(m)

    # Tier posterior
    from collections import Counter
    tier_counter = Counter(m.tier for m in members)
    total = sum(tier_counter.values()) or 1
    tier_posterior = {
        t: tier_counter.get(t, 0) / total
        for t in ("none", "Caution", "Warning", "Bloom")
    }
    median_tier = max(tier_posterior, key=tier_posterior.get)

    # chl-a statistics
    d7_sorted = sorted(m.chla_d7 for m in members)
    d14_sorted = sorted(m.chla_d14 for m in members)
    d7_mean = sum(d7_sorted) / len(d7_sorted)
    d14_mean = sum(d14_sorted) / len(d14_sorted)

    # KS convergence between first-100 and full-500 tier CDFs (manuscript v0.7.6+)
    # Threshold: 0.05 (was 0.1 in pre-v0.7 scaffold; manuscript §2.1 step 7 + §4.4.1 align)
    ks = 0.0
    if n_members >= 500:
        sub100 = members[:100]
        sub_counter = Counter(m.tier for m in sub100)
        ks = _ks_distance(_tier_cdf(dict(sub_counter)), _tier_cdf(dict(tier_counter)))

    # Confidence: top-tier probability
    top_p = max(tier_posterior.values())
    if top_p >= 0.7:
        confidence = "high"
    elif top_p >= 0.45:
        confidence = "medium"
    else:
        confidence = "low"

    return EnsembleResult(
        n_members=n_members,
        members=members,
        tier_posterior=tier_posterior,
        median_tier=median_tier,
        confidence=confidence,
        chla_d7_mean=d7_mean,
        chla_d7_p05=_percentile(d7_sorted, 0.05),
        chla_d7_p95=_percentile(d7_sorted, 0.95),
        chla_d14_mean=d14_mean,
        chla_d14_p05=_percentile(d14_sorted, 0.05),
        chla_d14_p95=_percentile(d14_sorted, 0.95),
        ks_distance_100_vs_500=ks,
        convergence_refine_flag=(ks > 0.05),
    )


def member_outcome_from_chla(chla_d7: float, chla_d14: float) -> MemberOutcome:
    """Utility: classify a (d7, d14) chl-a pair into a tier label."""
    # Conservative-max of the two horizons
    from .policies import forecast_classify, Observation, AlertLevel
    d7_tier = forecast_classify(Observation(chla_mg_m3=chla_d7))
    d14_tier = forecast_classify(Observation(chla_mg_m3=chla_d14))
    order = {AlertLevel.NONE: 0, AlertLevel.INTEREST: 1, AlertLevel.WARNING: 2, AlertLevel.BLOOM: 3}
    pick = d7_tier if order[d7_tier] >= order[d14_tier] else d14_tier
    return MemberOutcome(chla_d7=chla_d7, chla_d14=chla_d14, tier=pick.value)
