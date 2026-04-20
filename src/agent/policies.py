"""Korean Algae Alert System (KAAS) thresholds + decision mapping.

Source: K-water / NIER operational thresholds for the Korean Algae Alert
System. The agent maps forecasted chl-a and cyanobacteria cell counts to one
of four levels:
    none | Caution | Warning | Bloom
Triggers are based on two consecutive observations meeting criteria.

The enum values are English to keep every downstream log / decision JSON /
figure caption English-only (per paper style rule).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class AlertLevel(str, Enum):
    NONE = "none"
    INTEREST = "Caution"   # KAAS level 1
    WARNING = "Warning"    # KAAS level 2
    BLOOM = "Bloom"        # KAAS level 3 (alarm)


# NIER KAAS thresholds (official operational values)
# Ref: https://water.nier.go.kr (Algae Alert operations)
THRESHOLDS = {
    AlertLevel.INTEREST: {"chla_mg_m3": 15.0,       "cyano_cells_per_mL": 1_000},
    AlertLevel.WARNING:  {"chla_mg_m3": 25.0,       "cyano_cells_per_mL": 10_000},
    AlertLevel.BLOOM:    {"chla_mg_m3": 100.0,      "cyano_cells_per_mL": 1_000_000},
}


@dataclass
class Observation:
    """A single snapshot of chl-a + (optional) cyanobacteria cells."""

    chla_mg_m3: float
    cyano_cells_per_mL: float | None = None

    def meets(self, level: AlertLevel) -> bool:
        """True if this observation meets `level`'s criteria via either metric."""
        if level == AlertLevel.NONE:
            return True
        t = THRESHOLDS[level]
        chla_ok = self.chla_mg_m3 >= t["chla_mg_m3"]
        cells_ok = (
            self.cyano_cells_per_mL is not None
            and self.cyano_cells_per_mL >= t["cyano_cells_per_mL"]
        )
        return chla_ok or cells_ok


def classify(seq: list[Observation]) -> AlertLevel:
    """**OBSERVATION-SIDE** classifier: applies the KAAS 2-consecutive rule.

    Policy: KAAS requires 2 consecutive observations meeting the level.
    We use the *last two* values. If only one value is available, return NONE
    conservatively (insufficient evidence to trigger an alert).

    WARNING: Do NOT use this for forecast-triggering; use ``forecast_classify``
    instead. Applying the 2-consecutive rule to single-forecast values would
    bias lead-time curves low by one sampling interval (Codex review, W1).
    """
    if len(seq) < 2:
        return AlertLevel.NONE
    last_two = seq[-2:]
    for level in (AlertLevel.BLOOM, AlertLevel.WARNING, AlertLevel.INTEREST):
        if all(o.meets(level) for o in last_two):
            return level
    return AlertLevel.NONE


def forecast_classify(obs: Observation) -> AlertLevel:
    """**FORECAST-SIDE** classifier: single-shot threshold check for an
    agent-generated model projection (no 2-consecutive rule).

    Use this when mapping a GLM+AED2 forecast at day D+N to an alert level.
    The 2-consecutive rule applies to **operational observations**, not to
    model forecasts -- they are already continuous in time.

    Returns the highest threshold the projected value satisfies.
    """
    for level in (AlertLevel.BLOOM, AlertLevel.WARNING, AlertLevel.INTEREST):
        if obs.meets(level):
            return level
    return AlertLevel.NONE


def classify_observations_and_forecast(
    recent_obs: list[Observation],
    forecast: Observation,
    escalation_policy: str = "max",
) -> AlertLevel:
    """Combine observation-side (2-consecutive) and forecast-side (single-shot)
    classifications into the agent's final predicted level.

    ``escalation_policy``:
      - "max": take the higher of obs_level / forecast_level (conservative)
      - "forecast_only": use only the forecast (for pure prediction evaluation)
      - "obs_only": use only observations (ablation: no physics forecast)
    """
    order = [AlertLevel.NONE, AlertLevel.INTEREST, AlertLevel.WARNING, AlertLevel.BLOOM]
    obs_lvl = classify(recent_obs)
    fc_lvl = forecast_classify(forecast)
    if escalation_policy == "forecast_only":
        return fc_lvl
    if escalation_policy == "obs_only":
        return obs_lvl
    return max(obs_lvl, fc_lvl, key=lambda L: order.index(L))


def transition(prev: AlertLevel, curr: AlertLevel) -> str | None:
    """Describe transition between two alert states, or None if no change."""
    if prev == curr:
        return None
    order = [AlertLevel.NONE, AlertLevel.INTEREST, AlertLevel.WARNING, AlertLevel.BLOOM]
    prev_i, curr_i = order.index(prev), order.index(curr)
    if curr_i > prev_i:
        return f"escalate: {prev.value} -> {curr.value}"
    return f"de-escalate: {prev.value} -> {curr.value}"
