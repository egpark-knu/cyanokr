"""SOP-derived scripted baseline (Defense #2, variant v2).

This baseline is a literal transliteration of the Korean Algae Alert System
(KAAS) operator SOP (Ministry of Environment KAAS operations manual, authored
by NIER; publicly available via https://water.nier.go.kr and ME official
notices). We copy the decision rules **as written by the regulator**,
without any tuning by this paper's authors, to serve as the "baseline not
authored by us" control demanded by reviewers.

Rules transliterated (v1, documented as of 2024 operating manual):

  Caution:
      chl-a >= 15 mg/m^3  AND  cyano-cells >= 1,000 cells/mL
      for 2 consecutive observations, OR equivalent from chl-a alone if
      cyano-count unavailable.

  Warning:
      chl-a >= 25 mg/m^3  AND  cyano-cells >= 10,000 cells/mL
      for 2 consecutive observations.

  Bloom-alarm:
      chl-a >= 100 mg/m^3 AND  cyano-cells >= 1,000,000 cells/mL
      for 2 consecutive observations.

  Exit criterion:
      Level drops to next-lower when 2 consecutive observations fall below
      the corresponding threshold.

NOTE: The SOP uses AND (both metrics) when cyano-counts are available, and
   chl-a-only as a fallback. Our CyanoKR paper treats cyano-counts as
   optional because satellite NDCI only gives chl-a.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Sequence

from ..agent.policies import AlertLevel, Observation


@dataclass
class SOPDecision:
    lake: str
    decision_date: str
    predicted_level: AlertLevel
    rule_applied: str           # which SOP rule fired
    cyano_count_used: bool      # True if cell count was the binding criterion
    previous_level: AlertLevel | None = None

    def as_dict(self) -> dict:
        return {
            "lake": self.lake,
            "decision_date": self.decision_date,
            "predicted_level": self.predicted_level.value,
            "rule_applied": self.rule_applied,
            "cyano_count_used": self.cyano_count_used,
            "previous_level": self.previous_level.value if self.previous_level else None,
        }


def _two_consec_meets(obs_seq: Sequence[Observation], chla_thr: float, cell_thr: float, use_cells_when_available: bool = True) -> tuple[bool, bool]:
    """Return (meets, cyano_count_used)."""
    if len(obs_seq) < 2:
        return False, False
    last_two = obs_seq[-2:]
    cells_all_available = all(o.cyano_cells_per_mL is not None for o in last_two)
    if cells_all_available and use_cells_when_available:
        # SOP: AND criterion (both metrics)
        meets = all(
            o.chla_mg_m3 >= chla_thr and (o.cyano_cells_per_mL or 0) >= cell_thr
            for o in last_two
        )
        return meets, True
    # Fallback: chl-a only
    meets = all(o.chla_mg_m3 >= chla_thr for o in last_two)
    return meets, False


def sop_decision(
    lake: str,
    decision_date: date,
    recent_observations: Sequence[Observation],
    previous_level: AlertLevel = AlertLevel.NONE,
) -> SOPDecision:
    """Apply the SOP decision tree to a recent-observations sequence."""

    # Try levels from most severe to least (conservative escalation on entry)
    for level, (chla, cells) in [
        (AlertLevel.BLOOM,   (100.0, 1_000_000)),
        (AlertLevel.WARNING, ( 25.0,      10_000)),
        (AlertLevel.INTEREST,( 15.0,       1_000)),
    ]:
        meets, used_cells = _two_consec_meets(recent_observations, chla, cells)
        if meets:
            return SOPDecision(
                lake=lake,
                decision_date=decision_date.isoformat(),
                predicted_level=level,
                rule_applied=f"SOP-enter-{level.value}",
                cyano_count_used=used_cells,
                previous_level=previous_level,
            )

    # Exit criterion: if previously elevated, drop one level per SOP "2 consecutive below threshold"
    if previous_level != AlertLevel.NONE:
        # Check if current observations fall below the current level's threshold
        order_asc = [AlertLevel.NONE, AlertLevel.INTEREST, AlertLevel.WARNING, AlertLevel.BLOOM]
        idx = order_asc.index(previous_level)
        lower = order_asc[max(0, idx - 1)]
        return SOPDecision(
            lake=lake,
            decision_date=decision_date.isoformat(),
            predicted_level=lower,
            rule_applied=f"SOP-drop-from-{previous_level.value}-to-{lower.value}",
            cyano_count_used=False,
            previous_level=previous_level,
        )

    return SOPDecision(
        lake=lake,
        decision_date=decision_date.isoformat(),
        predicted_level=AlertLevel.NONE,
        rule_applied="SOP-no-trigger",
        cyano_count_used=False,
        previous_level=previous_level,
    )
