"""LLM backend driver for CyanoKR's backend-robustness battery (Section V-F.4).

Dispatches a single CyanoKR decision through each of the four canonical
backends (Claude Sonnet 4.6, Claude Haiku 4.5, GPT-5.4, GPT-5.4 mini) via
the local subscription CLIs (Claude Code CLI for Anthropic models, Codex CLI
for OpenAI models), so no pay-per-token API calls are incurred.

The driver is consumed by ``src.analysis.systems_evaluation.run_backend_battery``
as the ``decision_fn`` argument; it returns a dict with the predicted level,
confidence, per-call success flag, and an error string on failure.

Success / failure log format (one line per call)::

  {"ts": "...", "backend": "Claude Sonnet 4.6", "model_id": "claude-sonnet-4-6",
   "transport": "claude_code_cli", "lake": "soyang", "date": "2024-08-01",
   "success": true, "predicted_level": "Warning", "wall_clock_s": 42.3}

Invocation transports
---------------------

* ``claude_code_cli``: ``claude --model <id> --output-format stream-json <<< <prompt>``
  with ``CLAUDE_CODE_ENTRYPOINT=cli`` and a scratch working directory. We
  parse the final message's ``result`` field for the decision JSON.

* ``codex_cli``: ``codex exec --model <id> --json <<< <prompt>``.
  We parse the sentinel-framed JSON between ``<<CYANOKR_DECISION_BEGIN>>``
  and ``<<CYANOKR_DECISION_END>>``.

Both transports respect a hard 10-minute timeout per invocation. A timeout,
non-zero exit code, or a missing / unparseable decision JSON is recorded as
``success=False`` with the corresponding ``error`` string.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

logger = logging.getLogger("cyanokr.analysis.llm_backend")

REPO = Path(__file__).resolve().parents[2]
SYSTEM_PROMPT = (REPO / "src" / "agent" / "system_prompt.md").read_text(encoding="utf-8")

_DECISION_RE = re.compile(
    r"<<CYANOKR_DECISION_BEGIN>>\s*(\{.*?\})\s*<<CYANOKR_DECISION_END>>",
    flags=re.DOTALL,
)


@dataclass
class BackendInvocation:
    friendly: str
    model_id: str
    transport: str   # "claude_code_cli" | "codex_cli"
    lake: str
    decision_date: date
    timeout_s: int = 600


def _build_task_prompt(lake: str, decision_date: date) -> str:
    """Build the per-decision prompt sent to whichever backend."""
    return (
        f"{SYSTEM_PROMPT}\n\n"
        "---\n"
        "TASK: Produce one CyanoKR decision for the following (lake, date).\n\n"
        f"Lake: {lake}\n"
        f"Decision date (YYYY-MM-DD): {decision_date.isoformat()}\n"
        "Forecast horizon: 14 days.\n\n"
        "End your reply with a single-line JSON object framed by the sentinel\n"
        "tokens below (no pretty-print):\n\n"
        "<<CYANOKR_DECISION_BEGIN>>\n"
        '{"lake": "<name>", "decision_date": "YYYY-MM-DD", '
        '"predicted_level": "<none|Caution|Warning|Bloom>", '
        '"predicted_chla_d7": <float>, "predicted_chla_d14": <float>, '
        '"confidence": "<high|medium|low>", "tools_used": [...], '
        '"justification_en": "...", "divergence_flags": [...]}\n'
        "<<CYANOKR_DECISION_END>>\n"
    )


def _parse_decision_from_output(raw: str) -> dict | None:
    m = _DECISION_RE.search(raw or "")
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def _run_claude_code_cli(model_id: str, prompt: str, timeout_s: int) -> tuple[str, int]:
    """Invoke Claude Code CLI headlessly with the given model ID.

    Returns (stdout, returncode). Raises subprocess.TimeoutExpired on timeout.
    """
    claude_bin = shutil.which("claude")
    if not claude_bin:
        raise RuntimeError("claude CLI not found on PATH")
    cmd = [
        claude_bin,
        "--model", model_id,
        "--output-format", "json",
        "--allowed-tools", "Read,Bash,Grep,Glob",
        "--print",
    ]
    env = dict(os.environ)
    env["CLAUDE_CODE_ENTRYPOINT"] = "cli"
    proc = subprocess.run(
        cmd, input=prompt, capture_output=True, text=True,
        timeout=timeout_s, env=env,
    )
    return proc.stdout, proc.returncode


def _run_codex_cli(model_id: str, prompt: str, timeout_s: int) -> tuple[str, int]:
    """Invoke Codex CLI headlessly via ``codex exec`` with the given model ID."""
    codex_bin = shutil.which("codex")
    if not codex_bin:
        raise RuntimeError("codex CLI not found on PATH")
    cmd = [
        codex_bin, "exec",
        "--model", model_id,
        "--dangerously-bypass-approvals-and-sandbox",
    ]
    proc = subprocess.run(
        cmd, input=prompt, capture_output=True, text=True,
        timeout=timeout_s,
    )
    return proc.stdout, proc.returncode


def dispatch_decision(inv: BackendInvocation) -> dict:
    """Dispatch a single decision to the named backend, returning a result dict
    compatible with ``run_backend_battery``'s ``decision_fn`` contract.

    On success::

        {"success": True, "predicted_level": "Warning",
         "predicted_chla_d7": 28.4, "confidence": "high", ...}

    On failure::

        {"success": False, "predicted_level": "none", "confidence": "low",
         "error": "timeout|exit_nonzero|sentinels_not_found|json_decode_failed|..."}
    """
    prompt = _build_task_prompt(inv.lake, inv.decision_date)
    t0 = time.time()
    try:
        if inv.transport == "claude_code_cli":
            out, rc = _run_claude_code_cli(inv.model_id, prompt, inv.timeout_s)
        elif inv.transport == "codex_cli":
            out, rc = _run_codex_cli(inv.model_id, prompt, inv.timeout_s)
        else:
            return {
                "success": False, "predicted_level": "none",
                "confidence": "low", "error": f"unknown_transport:{inv.transport}",
            }
    except subprocess.TimeoutExpired:
        return {
            "success": False, "predicted_level": "none",
            "confidence": "low", "error": "timeout",
            "wall_clock_s": time.time() - t0,
        }
    except Exception as e:
        return {
            "success": False, "predicted_level": "none",
            "confidence": "low",
            "error": f"{type(e).__name__}:{e}",
            "wall_clock_s": time.time() - t0,
        }
    wall = time.time() - t0
    if rc != 0:
        return {
            "success": False, "predicted_level": "none",
            "confidence": "low", "error": f"exit_nonzero:{rc}",
            "wall_clock_s": wall, "raw_stdout_tail": out[-500:],
        }
    decision = _parse_decision_from_output(out)
    if decision is None:
        return {
            "success": False, "predicted_level": "none",
            "confidence": "low", "error": "sentinels_not_found_or_json_decode_failed",
            "wall_clock_s": wall, "raw_stdout_tail": out[-500:],
        }
    decision.setdefault("confidence", "medium")
    decision["success"] = True
    decision["wall_clock_s"] = wall
    return decision


def decision_fn_for_battery(
    friendly: str, model_id: str, lake: str, decision_date: date, timeout_s: int = 600,
) -> dict:
    """Adapter matching ``run_backend_battery``'s ``decision_fn`` signature."""
    # Look up transport by friendly name via CANONICAL_BACKENDS.
    from .systems_evaluation import CANONICAL_BACKENDS
    transport = None
    for f, mid, t in CANONICAL_BACKENDS:
        if f == friendly:
            transport = t
            break
    if transport is None:
        return {
            "success": False, "predicted_level": "none",
            "confidence": "low", "error": f"unknown_backend:{friendly}",
        }
    return dispatch_decision(BackendInvocation(
        friendly=friendly, model_id=model_id, transport=transport,
        lake=lake, decision_date=decision_date, timeout_s=timeout_s,
    ))
