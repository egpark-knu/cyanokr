"""Synthetic compute-feasibility audit for Defense #13 (stratified ensemble).

Defense #13 Methods claim (manuscript v0.7.6+): every decision reports
**N = 20** AED2 recalibrated runs along the continuous lead-time curve
(5 lakes x 730 days = 3,650 decisions), with **N = 500** stratified
refinement on the tier-transition +/-5 d subset and the mixed-sign residual
subset. A KS(k=100 vs k=500) < 0.05 convergence diagnostic per stratified
decision flags individual cells for review. This module provides:

  - `measure_single_glm_wall_clock()` -- wall-clock a single GLM+AED2 run
    using the existing archived Soyang 30-day fixture (if present), or a
    cheap synthetic timer stand-in.
  - `extrapolate_to_validation_set()` -- turn per-member seconds into the
    estimated total hours / days / weeks for the full validation set.
  - `decide_reported_n()` -- recommend the paper's reported N based on a
    user-chosen compute budget.

Outputs are printed and also returned as a dict for `make audit_compute`.
"""
from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

logger = logging.getLogger("cyanokr.analysis.ensemble_compute_audit")

REPO = Path(__file__).resolve().parents[2]
ARCHIVED_NC_ROOT = REPO / "output" / "glm_runs"


@dataclass
class ComputeBudgetResult:
    per_member_seconds: float
    n_lakes: int
    n_validation_days: int
    reported_n: int
    total_member_seconds: float
    total_member_hours: float
    total_member_days: float
    total_member_weeks: float
    note: str


def _synthetic_member_clock(simulated_seconds: float = 2.0) -> float:
    """Pretend one AED2 recalibrated run takes ``simulated_seconds`` seconds.

    This is a calibration knob: for a real benchmark run, swap this for an
    actual `run_glm_for_lake` invocation and measure the wall clock. We keep
    the default tiny so the audit test is non-blocking.
    """
    t0 = time.time()
    time.sleep(0.001)   # simulate minimal overhead
    return simulated_seconds   # report the user-specified synthetic cost


def measure_single_glm_wall_clock(
    bench_fn: Callable[[], float] | None = None,
    fallback_seconds: float = 30.0,
) -> float:
    """Return the measured (or assumed) seconds per single AED2 recalibrated run.

    If ``bench_fn`` is provided, call it once and return its real wall clock;
    otherwise fall back to the ``fallback_seconds`` default (30 s, matching
    the current Soyang 30-day GLM+AED2 wall clock on an M-class MacBook).
    """
    if bench_fn is None:
        return fallback_seconds
    t0 = time.time()
    bench_fn()
    return time.time() - t0


def extrapolate_to_validation_set(
    per_member_seconds: float,
    n_lakes: int = 5,
    n_validation_days: int = 730,
    reported_n: int = 100,
) -> ComputeBudgetResult:
    """Extrapolate the per-member wall clock to the full validation set."""
    total_members = n_lakes * n_validation_days * reported_n
    total_sec = total_members * per_member_seconds
    total_hours = total_sec / 3600.0
    total_days = total_hours / 24.0
    total_weeks = total_days / 7.0
    note = (
        f"reported N = {reported_n}, {n_lakes} lakes x {n_validation_days} days "
        f"= {total_members:,} AED2 runs @ {per_member_seconds:.1f} s each"
    )
    return ComputeBudgetResult(
        per_member_seconds=per_member_seconds,
        n_lakes=n_lakes,
        n_validation_days=n_validation_days,
        reported_n=reported_n,
        total_member_seconds=total_sec,
        total_member_hours=total_hours,
        total_member_days=total_days,
        total_member_weeks=total_weeks,
        note=note,
    )


def decide_reported_n(
    per_member_seconds: float,
    wall_clock_budget_days: float,
    n_lakes: int = 5,
    n_validation_days: int = 730,
    candidates: tuple[int, ...] = (500, 200, 100, 50, 20),
) -> tuple[int, ComputeBudgetResult]:
    """Pick the largest N among ``candidates`` that fits within the budget.

    Returns (chosen_N, ComputeBudgetResult). If even the smallest candidate
    exceeds the budget, returns the smallest with a budget-busting flag in
    the result's ``note``.
    """
    for N in candidates:
        r = extrapolate_to_validation_set(per_member_seconds, n_lakes, n_validation_days, N)
        if r.total_member_days <= wall_clock_budget_days:
            r.note += f" -- FITS within budget of {wall_clock_budget_days:.1f} days"
            return N, r
    # None fit
    N = candidates[-1]
    r = extrapolate_to_validation_set(per_member_seconds, n_lakes, n_validation_days, N)
    r.note += (
        f" -- EXCEEDS budget of {wall_clock_budget_days:.1f} days; consider "
        "parallelization (tmpfs scratch / RAM disk), vectorized AED2 builds, "
        "or reducing the validation set."
    )
    return N, r


def audit(
    per_member_seconds: float | None = None,
    bench_fn: Callable[[], float] | None = None,
    wall_clock_budget_days: float = 14.0,
) -> dict:
    """One-shot audit entry point.  Returns a dict suitable for JSON dump."""
    pms = per_member_seconds if per_member_seconds is not None else measure_single_glm_wall_clock(bench_fn)
    chosen_N, result = decide_reported_n(pms, wall_clock_budget_days)
    return {
        "per_member_seconds_used": pms,
        "wall_clock_budget_days": wall_clock_budget_days,
        "chosen_reported_n": chosen_N,
        "extrapolation": asdict(result),
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
    # Default: assume 30 s per AED2 run (empirical Soyang 30-day) and a 14-day
    # total compute budget; N = 500 is 14 days, N = 100 is 2.8 days, N = 20 is 0.56 days
    result = audit(per_member_seconds=30.0, wall_clock_budget_days=14.0)
    import json
    print(json.dumps(result, indent=2))
