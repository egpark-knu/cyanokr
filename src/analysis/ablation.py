"""LLM-vs-scripted ablation harness (the paper's quantitative headline).

Per SCOPE.md §Paper-Narrative contribution (3): same MCP tool set, two
drivers — the LLM orchestrator and a fixed-rule script — so the value of
LLM reasoning is *measured*, not assumed.

This module provides:
  - ``run_ablation(dates, lakes)`` — produce decisions with both variants
  - ``compare_variants(llm_log, scripted_log)`` — compute δ-F1, δ-lead-time,
    divergence catalogue between the two agent variants

The LLM driver itself runs inside Codex CLI (via MCP tools). This module is
the Python-side driver for the scripted baseline and the post-hoc
comparison.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from ..agent.orchestrator import log_decision, scripted_baseline_decision
from ..agent.policies import Observation, classify_observations_and_forecast

logger = logging.getLogger("cyanokr.analysis.ablation")

REPO_ROOT = Path(__file__).resolve().parents[2]
AUDIT_LOG = REPO_ROOT / "output" / "logs" / "agent_decisions.jsonl"


def select_mixed_sign_residual_subset(
    decisions: "pd.DataFrame",
    thermal_residual_col: str = "temp_residual_c",
    chla_residual_col: str = "chla_residual_mg_m3",
) -> "pd.DataFrame":
    """Defense #9 helper: return the subset of decision rows whose forecast-
    observation residuals have *opposite signs* across the surface-temperature
    and chl-a channels (T low while chl-a high, or vice versa).

    Rows missing either residual are excluded. The subset is the pre-registered
    set on which Section 4.5 reports the head-to-head LLM-vs-3DVAR-nudge
    comparison (Methods 2.3).
    """
    df = decisions.dropna(subset=[thermal_residual_col, chla_residual_col]).copy()
    df["__t_sign"] = (df[thermal_residual_col] > 0).astype(int)
    df["__c_sign"] = (df[chla_residual_col] > 0).astype(int)
    sub = df[df["__t_sign"] != df["__c_sign"]].drop(columns=["__t_sign", "__c_sign"])
    return sub


@dataclass
class AblationComparison:
    n_events: int
    n_matched_level: int
    agreement_rate: float
    scripted_mean_lead_d: float | None
    llm_mean_lead_d: float | None
    scripted_f1: float | None
    llm_f1: float | None

    def summary(self) -> str:
        return (
            f"N={self.n_events}, agreement={self.agreement_rate:.1%}, "
            f"scripted_F1={self.scripted_f1}, llm_F1={self.llm_f1}, "
            f"scripted_lead={self.scripted_mean_lead_d}, llm_lead={self.llm_mean_lead_d}"
        )


def _load_log(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    df = pd.DataFrame(rows)
    if not df.empty:
        df["decision_date"] = pd.to_datetime(df["decision_date"])
    return df


def compare_variants(log_path: Path = AUDIT_LOG) -> AblationComparison:
    """Compare decision quality between ``agent_variant=llm`` and
    ``agent_variant=scripted`` runs in the shared audit log.

    Paired comparisons require matched (lake, decision_date) entries.
    """
    df = _load_log(log_path)
    if df.empty or "agent_variant" not in df.columns:
        return AblationComparison(
            n_events=0, n_matched_level=0, agreement_rate=float("nan"),
            scripted_mean_lead_d=None, llm_mean_lead_d=None,
            scripted_f1=None, llm_f1=None,
        )

    llm = df[df["agent_variant"] == "llm"][["lake", "decision_date", "predicted_level"]].rename(
        columns={"predicted_level": "llm_level"}
    )
    sc = df[df["agent_variant"] == "scripted"][["lake", "decision_date", "predicted_level"]].rename(
        columns={"predicted_level": "scripted_level"}
    )
    paired = llm.merge(sc, on=["lake", "decision_date"], how="inner")
    if paired.empty:
        return AblationComparison(
            n_events=0, n_matched_level=0, agreement_rate=float("nan"),
            scripted_mean_lead_d=None, llm_mean_lead_d=None,
            scripted_f1=None, llm_f1=None,
        )
    n_matched = int((paired["llm_level"] == paired["scripted_level"]).sum())
    rate = n_matched / len(paired)
    return AblationComparison(
        n_events=len(paired),
        n_matched_level=n_matched,
        agreement_rate=rate,
        scripted_mean_lead_d=None,  # filled when ground truth CSV wired (W2)
        llm_mean_lead_d=None,
        scripted_f1=None,
        llm_f1=None,
    )


def compute_f1_and_lead_time(
    decisions: pd.DataFrame,
    ground_truth: pd.DataFrame,
    horizon_days: int = 14,
) -> dict:
    """Compute per-alert-level F1 and mean lead-time vs ground-truth transitions.

    ``ground_truth`` must have columns ``lake, date_from, date_to, level``.
    ``decisions`` must have ``lake, decision_date, predicted_level``.

    Lead-time = (date_from − decision_date) on events where the agent
    *predicted* a level that matches the upcoming transition.
    """
    if ground_truth.empty:
        return {"note": "no_ground_truth"}
    ground_truth = ground_truth.copy()
    ground_truth["date_from"] = pd.to_datetime(ground_truth["date_from"])
    decisions = decisions.copy()
    decisions["decision_date"] = pd.to_datetime(decisions["decision_date"])

    results = {}
    for level in ("Caution", "Warning", "Bloom"):
        transitions = ground_truth[ground_truth["level"] == level]
        if transitions.empty:
            continue
        lead_times = []
        tp = 0
        fp = 0
        fn = 0
        for _, row in transitions.iterrows():
            lake = row["lake"]
            gt_start = row["date_from"]
            window = decisions[
                (decisions["lake"] == lake)
                & (decisions["decision_date"] <= gt_start)
                & (decisions["decision_date"] >= gt_start - pd.Timedelta(days=horizon_days))
            ]
            if window.empty:
                fn += 1
                continue
            hits = window[window["predicted_level"] == level]
            if hits.empty:
                fn += 1
            else:
                tp += 1
                lead = (gt_start - hits["decision_date"].max()).days
                lead_times.append(lead)

        # False positives: decisions forecasting this level outside any actual transition
        agent_alerts = decisions[decisions["predicted_level"] == level]
        for _, row in agent_alerts.iterrows():
            match = ground_truth[
                (ground_truth["level"] == level)
                & (ground_truth["lake"] == row["lake"])
                & (ground_truth["date_from"] >= row["decision_date"])
                & (ground_truth["date_from"] <= row["decision_date"] + pd.Timedelta(days=horizon_days))
            ]
            if match.empty:
                fp += 1

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        results[level] = {
            "tp": tp, "fp": fp, "fn": fn,
            "precision": precision, "recall": recall, "f1": f1,
            "mean_lead_days": float(pd.Series(lead_times).mean()) if lead_times else None,
        }
    return results
