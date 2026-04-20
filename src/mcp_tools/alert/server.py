"""MCP server: Korean Algae Alert System (KAAS) classification + threshold lookup."""
from __future__ import annotations

import sys
from pathlib import Path

from fastmcp import FastMCP

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

from src.agent.policies import AlertLevel, Observation, THRESHOLDS, classify, transition  # noqa: E402

mcp = FastMCP("cyanokr-alert")


@mcp.tool()
def thresholds() -> dict:
    """Return NIER KAAS thresholds for all levels (chl-a mg/m^3, cyano cells/mL)."""
    return {lvl.value: t for lvl, t in THRESHOLDS.items()}


@mcp.tool()
def classify_observations(
    chla_series: list[float],
    cells_series: list[float] | None = None,
) -> dict:
    """Classify a sequence of observations into a KAAS level (2-consecutive rule).

    Args:
        chla_series: list of chl-a values (mg/m^3), ordered old -> new.
        cells_series: optional matching cyano cells/mL series; None = chl-a only.

    Returns:
        {"level": "none|Caution|Warning|Bloom", "n_observations": N}
    """
    if cells_series is None:
        cells_series = [None] * len(chla_series)
    if len(chla_series) != len(cells_series):
        return {"error": "length_mismatch", "level": "none"}
    seq = [Observation(chla_mg_m3=c, cyano_cells_per_mL=k) for c, k in zip(chla_series, cells_series)]
    level = classify(seq)
    return {"level": level.value, "n_observations": len(seq)}


@mcp.tool()
def transition_between(previous_level: str, current_level: str) -> dict:
    """Describe transition between two alert levels."""
    try:
        prev = AlertLevel(previous_level)
        curr = AlertLevel(current_level)
    except ValueError:
        return {"error": "invalid_level"}
    return {"transition": transition(prev, curr)}


if __name__ == "__main__":
    mcp.run()
