"""MCP server: audit trail append-only log for agent decisions."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from fastmcp import FastMCP

REPO_ROOT = Path(__file__).resolve().parents[3]
AUDIT_LOG = REPO_ROOT / "output" / "logs" / "agent_decisions.jsonl"

mcp = FastMCP("cyanokr-audit-log")


@mcp.tool()
def append_decision(decision: dict) -> dict:
    """Append a decision record to the agent audit JSONL.

    Expected fields (per system_prompt.md):
        lake, decision_date, forecast_horizon_days, predicted_level,
        predicted_chla_d7, predicted_chla_d14, confidence, tools_used,
        justification_ko, justification_en, divergence_flags
    """
    AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
    record = dict(decision)
    record.setdefault("timestamp_utc", datetime.utcnow().isoformat())
    with AUDIT_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"ok": True, "log_path": str(AUDIT_LOG), "record": record}


@mcp.tool()
def tail(n: int = 10) -> dict:
    """Return the last N decisions in the audit log."""
    if not AUDIT_LOG.exists():
        return {"records": [], "n": 0}
    lines = AUDIT_LOG.read_text(encoding="utf-8").splitlines()
    last = [json.loads(x) for x in lines[-n:] if x.strip()]
    return {"records": last, "n": len(last)}


if __name__ == "__main__":
    mcp.run()
