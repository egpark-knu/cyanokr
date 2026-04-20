"""MCP server: GLM+AED2 forecast tool for Tier A Korean reservoirs.

Exposes a single tool `run_forecast(lake, start_date, stop_date)` that
runs GLM for the requested window and returns a summary + output netCDF path.
The agent (Codex CLI or Claude) invokes this tool when it needs a
physics-based thermal/biogeochemical projection.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from fastmcp import FastMCP

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

from src.glm_runner.wrapper import run_glm_for_lake  # noqa: E402

mcp = FastMCP("cyanokr-glm")


@mcp.tool()
def run_forecast(
    lake: str,
    start_date: str,
    stop_date: str,
) -> dict:
    """Run GLM+AED2 for a Tier A Korean reservoir over the given window.

    Args:
        lake: One of soyang | chungju | daecheong | andong | yongdam
        start_date, stop_date: ISO YYYY-MM-DD

    Returns:
        ``{lake, start, stop, output_nc, n_timesteps, surface_temp_init_c, surface_temp_final_c}``
    """
    s = date.fromisoformat(start_date)
    e = date.fromisoformat(stop_date)
    res = run_glm_for_lake(lake=lake, start=s, stop=e)
    return res.as_dict()


if __name__ == "__main__":
    mcp.run()
