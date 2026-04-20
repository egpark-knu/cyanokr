"""Bayesian-optimization adaptive controller -- non-LLM arm (iv) of the
four-arm ablation (Defense #10).

Shares the LLM arm's perturbation space and tool budget (Methods 2.1 step 5).
Given the same forecast-observation residual signal the LLM sees, this
controller proposes an AED2 parameter draw + a nutrient-inflow scaling using
Bayesian optimization over the ecologically-bounded priors; it then re-runs
GLM+AED2 and returns the post-rerun residual for the orchestrator to
evaluate. Successive residuals drive the BO surrogate.

We use scikit-optimize if available; otherwise a lightweight random-search
fallback with identical API so the test suite can exercise the arm without
the optional dependency.

The perturbation bounds are externalised to
``configs/perturbation_bounds.yaml`` so the placeholder-vs-calibrated
status is visible in one place (Defense #12). The constants
``AED2_PARAM_BOUNDS`` / ``INFLOW_SCALE_BOUNDS`` / ``PERTURBATION_BOUNDS``
exposed here are the module-level defaults used when the YAML cannot be
loaded; they match the YAML's literature / placeholder block verbatim.
"""
from __future__ import annotations

import logging
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

logger = logging.getLogger("cyanokr.baselines.adaptive_boa")


# ---------------------------------------------------------------------------
# Ecological bounds (match Methods 2.1 step 5 + configs/perturbation_bounds.yaml)
# ---------------------------------------------------------------------------

# Each entry: (name, low, high). Values are multiplicative relative to the
# per-lake calibrated centroid (centroid = 1.0).
AED2_PARAM_BOUNDS: list[tuple[str, float, float]] = [
    ("cyano_rmax_mult",        0.5, 2.0),   # Microcystis max growth rate
    ("chloro_rmax_mult",       0.5, 2.0),   # Chlorophyte max growth rate
    ("diatom_rmax_mult",       0.5, 2.0),   # Diatom max growth rate
    ("half_sat_N_mult",        0.5, 2.0),   # N half-saturation
    ("half_sat_P_mult",        0.5, 2.0),   # P half-saturation
    ("sedimentation_mult",     0.5, 2.0),   # group-averaged sedimentation
    ("respiration_mult",       0.5, 2.0),   # group-averaged respiration
]

# Nutrient-inflow scaling is bounded to +/- 1 sigma of the watershed-export
# empirical distribution (Defense #12). Until the NIER empirical sigma is
# computed, the default +/- 1 sigma multiplier is 0.6 ... 1.4 (typical
# coefficient of variation for monthly TN/TP at K-water inflow stations).
INFLOW_SCALE_BOUNDS: tuple[str, float, float] = ("nutrient_inflow_mult", 0.6, 1.4)

PERTURBATION_BOUNDS: list[tuple[str, float, float]] = AED2_PARAM_BOUNDS + [INFLOW_SCALE_BOUNDS]

_YAML_PATH = Path(__file__).resolve().parents[2] / "configs" / "perturbation_bounds.yaml"


def load_bounds_from_yaml(path: Path = _YAML_PATH) -> tuple[list[tuple[str, float, float]], dict]:
    """Load the per-run perturbation bounds from the YAML config.

    Returns ``(bounds_list, metadata_dict)`` where ``metadata_dict`` carries
    ``{"aed2_status", "inflow_status", "inflow_note"}`` so callers can decide
    whether to fail-fast on PLACEHOLDER values when producing paper-ready
    runs. On any load failure, returns the module-level defaults with
    status "MODULE_DEFAULT".
    """
    try:
        import yaml
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"perturbation_bounds.yaml load failed: {e}; using module defaults")
        return PERTURBATION_BOUNDS, {
            "aed2_status":  "MODULE_DEFAULT",
            "inflow_status": "MODULE_DEFAULT",
            "inflow_note":   "yaml load failed",
        }
    aed = cfg.get("aed2_biogeochem", {})
    inflow = cfg.get("nutrient_inflow_scale", {})
    bounds: list[tuple[str, float, float]] = []
    for name in [k for k in aed.keys() if k.endswith("_mult")]:
        lo, hi = aed[name]
        bounds.append((name, float(lo), float(hi)))
    for name in [k for k in inflow.keys() if k.endswith("_mult")]:
        lo, hi = inflow[name]
        bounds.append((name, float(lo), float(hi)))
    meta = {
        "aed2_status":   aed.get("status", "UNKNOWN"),
        "inflow_status": inflow.get("status", "UNKNOWN"),
        "inflow_note":   inflow.get("note", ""),
    }
    return bounds, meta


@dataclass
class BOAProposal:
    params: dict[str, float]
    iteration: int


@dataclass
class BOAState:
    history_x: list[list[float]] = field(default_factory=list)
    history_y: list[float] = field(default_factory=list)   # scalar loss (residual)
    best_x: list[float] | None = None
    best_y: float = math.inf
    iteration: int = 0


def _skopt_available() -> bool:
    try:
        import skopt  # noqa: F401
        return True
    except ImportError:
        return False


def propose_next(state: BOAState, seed: int | None = None) -> BOAProposal:
    """Propose the next parameter draw. Uses skopt's Gaussian-process
    surrogate when available; otherwise uniform random search."""
    rng = random.Random(seed)
    if _skopt_available() and len(state.history_x) >= 3:
        import numpy as np  # local import
        from skopt import Optimizer
        dims = [(lo, hi) for (_, lo, hi) in PERTURBATION_BOUNDS]
        opt = Optimizer(
            dimensions=dims, base_estimator="GP", acq_func="EI",
            random_state=seed,
        )
        # Replay history
        for x, y in zip(state.history_x, state.history_y):
            opt.tell(list(x), float(y))
        x_next = opt.ask()
    else:
        x_next = [rng.uniform(lo, hi) for (_, lo, hi) in PERTURBATION_BOUNDS]
    params = {name: v for (name, _, _), v in zip(PERTURBATION_BOUNDS, x_next)}
    return BOAProposal(params=params, iteration=state.iteration)


def record_outcome(state: BOAState, proposal: BOAProposal, loss: float) -> BOAState:
    """Register the loss achieved by ``proposal`` and update the state."""
    x = [proposal.params[name] for (name, _, _) in PERTURBATION_BOUNDS]
    state.history_x.append(x)
    state.history_y.append(float(loss))
    if loss < state.best_y:
        state.best_y = float(loss)
        state.best_x = x
    state.iteration += 1
    return state


def run_boa_controller(
    residual_fn: Callable[[dict[str, float]], float],
    budget: int = 10,
    seed: int | None = 42,
) -> tuple[dict[str, float], float, BOAState]:
    """Run the Bayesian-optimization controller for ``budget`` iterations.

    Parameters
    ----------
    residual_fn:
        Callable that takes the proposal's parameter dict, runs GLM+AED2
        (or a cheap surrogate in tests) with those perturbations, and
        returns a scalar loss (e.g. weighted RMSE on chl-a + surface T).
    budget:
        Max number of re-runs the controller is allowed -- matches the
        LLM arm's per-decision tool budget (Methods 2.8).

    Returns
    -------
    (best_params, best_loss, state)
    """
    state = BOAState()
    for i in range(budget):
        proposal_seed = None if seed is None else seed + i
        proposal = propose_next(state, seed=proposal_seed)
        try:
            loss = residual_fn(proposal.params)
        except Exception as e:
            logger.warning(f"residual_fn raised {type(e).__name__}: {e}; skipping iteration")
            continue
        state = record_outcome(state, proposal, loss)
    best_params = dict(
        zip((name for name, _, _ in PERTURBATION_BOUNDS), state.best_x)
    ) if state.best_x is not None else {}
    return best_params, state.best_y, state
