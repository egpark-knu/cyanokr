"""Single-backend Soyang matched-pair runner for the provisional LLM arm."""
from __future__ import annotations

import argparse
import json
import logging
import math
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from src.analysis.gate2_runner import (
    OUTPUT_ROOT,
    _decision_rows_to_best,
    _extract_daily_surface_t,
    _proposal_within_bounds,
    _surface_temp_on_date,
    build_summary,
    fetch_decision_observations,
    run_cluster_retry,
)
from src.analysis.llm_backend_driver import _run_claude_code_cli
from src.analysis.systems_evaluation import CANONICAL_BACKENDS
from src.baselines.adaptive_boa import load_bounds_from_yaml

logger = logging.getLogger("cyanokr.analysis.llm_arm_runner")

REPO_ROOT = Path(__file__).resolve().parents[2]
BOA_AUDIT = OUTPUT_ROOT / "gate2_boa_matched_pair_soyang_2024-06-01_2024-09-30.csv"
MATCHED_PAIR_OUT = OUTPUT_ROOT / "llm_arm_matched_pair_soyang_claude_sonnet_46_2024-06-01_2024-09-30.csv"
SUMMARY_OUT = OUTPUT_ROOT / "llm_arm_summary_soyang_claude_sonnet_46.csv"
AUDIT_JSONL = OUTPUT_ROOT / "llm_arm_audit_soyang_claude_sonnet_46.jsonl"
NOTES_OUT = REPO_ROOT / "communication" / "research" / "llm_arm_soyang_claude_sonnet_46_20260416.md"
LAKE = "soyang"
START = date(2024, 6, 1)
STOP = date(2024, 9, 30)
AGENT_VARIANT = "llm_claude_sonnet_46"
SCOPE_BOUND = "provisional-pending-replication:single-backend-claude-sonnet-46:c3-fallback-preregistered"
BACKEND_FRIENDLY, MODEL_ID, TRANSPORT = CANONICAL_BACKENDS[0]
PER_CALL_TIMEOUT_S = 600
TOTAL_WALL_CAP_S = 3 * 60 * 60
DEFAULT_TOOL_BUDGET = 10
DEFAULT_MAX_RETRIES = 20
SCOPE_SENTENCE = (
    "This Claude Sonnet 4.6 single-backend Soyang matched-pair run is a "
    "provisional-pending-replication directional signal. It is not a "
    "four-arm ablation benchmark, and it does not establish a durable "
    "LLM-vs-BOA paired-comparison claim. The other three backends (Haiku 4.5, "
    "GPT-5.4, GPT-5.4-mini) are deferred to morning review per HP (d3). "
    "If the rebuilt-binary or independent-harness replication window does "
    "not open, the §4.4 claim falls back to single-lake comparator-readiness "
    "only (the pre-registered c3 fallback)."
)
MATCHED_PAIR_COLUMNS = [
    "lake",
    "agent_variant",
    "decision_date",
    "iter",
    "proposed_params_json",
    "inflow_scale",
    "pre_residual",
    "post_residual",
    "delta",
    "tool_calls_used",
    "cluster_attempts",
    "cluster_accepted",
    "bounds_violation",
    "placeholder_bounds_inherited",
    "bounds_meta_json",
    "scope_bound",
]
_PROPOSAL_RE = re.compile(
    r"<<CYANOKR_PROPOSAL_BEGIN>>\s*(\{.*?\})\s*<<CYANOKR_PROPOSAL_END>>",
    flags=re.DOTALL,
)


def _with_suffix(path: Path, suffix: str) -> Path:
    if not suffix:
        return path
    return path.with_name(f"{path.stem}_{suffix}{path.suffix}")


@dataclass
class DecisionTarget:
    decision_date: date
    observed_surface_t_c: float
    pre_residual: float


def build_output_dataframe(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=MATCHED_PAIR_COLUMNS)
    df = pd.DataFrame(rows)
    for col in MATCHED_PAIR_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA
    return df[MATCHED_PAIR_COLUMNS].copy()


def build_summary_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(
            columns=[
                "lake",
                "n_rows",
                "mean_delta",
                "median_delta",
                "cluster_acceptance_rate",
                "fraction_improved",
                "bounds_violation_count",
                "scope_bound",
            ]
        )
    summary = build_summary(df.drop(columns=["scope_bound"], errors="ignore"))
    summary["scope_bound"] = SCOPE_BOUND
    return summary[
        [
            "lake",
            "n_rows",
            "mean_delta",
            "median_delta",
            "cluster_acceptance_rate",
            "fraction_improved",
            "bounds_violation_count",
            "scope_bound",
        ]
    ].copy()


def _load_targets() -> list[DecisionTarget]:
    audit = pd.read_csv(BOA_AUDIT)
    best = _decision_rows_to_best(audit)
    observations = fetch_decision_observations(LAKE, START, STOP)
    obs_map = {
        pd.Timestamp(row.date).date(): float(row.lst_c)
        for row in observations.itertuples(index=False)
    }
    targets: list[DecisionTarget] = []
    for row in best.sort_values("decision_date").itertuples(index=False):
        d = date.fromisoformat(str(row.decision_date))
        targets.append(
            DecisionTarget(
                decision_date=d,
                observed_surface_t_c=obs_map[d],
                pre_residual=float(row.pre_residual),
            )
        )
    return targets


def _history_block(history: list[dict]) -> str:
    if not history:
        return "No previous proposals yet."
    return json.dumps(history, ensure_ascii=False, sort_keys=True)


def _build_prompt(
    target: DecisionTarget,
    bounds: list[tuple[str, float, float]],
    history: list[dict],
) -> str:
    bounds_json = json.dumps(
        [{"name": name, "low": lo, "high": hi} for name, lo, hi in bounds],
        sort_keys=True,
    )
    return (
        "You are proposing one bounded GLM+AED2 perturbation set for a single "
        "reservoir/date thermal matched-pair experiment.\n\n"
        f"Lake: {LAKE}\n"
        f"Decision date: {target.decision_date.isoformat()}\n"
        f"Observed surface temperature C: {target.observed_surface_t_c:.6f}\n"
        f"Baseline pre_residual C: {target.pre_residual:.6f}\n"
        f"Parameter bounds: {bounds_json}\n"
        f"Previous proposals and outcomes: {_history_block(history)}\n\n"
        "Goal: propose one new parameter set that may reduce the absolute "
        "surface-temperature residual on this decision date. Stay strictly "
        "within the provided bounds. Return JSON only between the sentinels "
        "below with all eight multipliers present.\n\n"
        "<<CYANOKR_PROPOSAL_BEGIN>>\n"
        '{"cyano_rmax_mult": 1.0, "chloro_rmax_mult": 1.0, '
        '"diatom_rmax_mult": 1.0, "half_sat_N_mult": 1.0, '
        '"half_sat_P_mult": 1.0, "sedimentation_mult": 1.0, '
        '"respiration_mult": 1.0, "nutrient_inflow_mult": 1.0}\n'
        "<<CYANOKR_PROPOSAL_END>>\n"
    )


def _parse_params(raw: str) -> dict[str, float] | None:
    candidates = [raw or ""]
    try:
        outer = json.loads(raw)
        if isinstance(outer, dict) and isinstance(outer.get("result"), str):
            candidates.insert(0, outer["result"])
    except Exception:
        pass
    match = None
    for candidate in candidates:
        match = _PROPOSAL_RE.search(candidate)
        if match:
            break
    if not match:
        return None
    try:
        payload = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None
    try:
        return {str(k): float(v) for k, v in payload.items()}
    except Exception:
        return None


def _append_jsonl(record: dict, audit_jsonl_path: Path) -> None:
    audit_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_jsonl_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _invoke_llm_prompt(
    prompt: str,
    decision_date: date,
    iter_idx: int,
    scope_bound: str,
    audit_jsonl_path: Path,
) -> tuple[dict[str, float] | None, dict]:
    started = time.time()
    error = ""
    params: dict[str, float] | None = None
    success = False
    try:
        out, rc = _run_claude_code_cli(MODEL_ID, prompt, PER_CALL_TIMEOUT_S)
        if rc == 0:
            params = _parse_params(out)
            if params is None:
                error = "proposal_json_missing_or_invalid"
            else:
                success = True
        else:
            error = f"exit_nonzero:{rc}"
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}:{exc}"
    wall = time.time() - started
    record = {
        "ts": datetime.utcnow().isoformat(),
        "lake": LAKE,
        "decision_date": decision_date.isoformat(),
        "iter": iter_idx,
        "backend": BACKEND_FRIENDLY,
        "model_id": MODEL_ID,
        "transport": TRANSPORT,
        "success": success,
        "wall_clock_s": wall,
        "error": error,
        "scope_bound": scope_bound,
    }
    _append_jsonl(record, audit_jsonl_path)
    return params, record


def _row_for_failure(
    target: DecisionTarget,
    iter_idx: int,
    bounds_meta: dict[str, str],
    scope_bound: str,
    proposed_params_json: str = "{}",
) -> dict:
    return {
        "lake": LAKE,
        "agent_variant": AGENT_VARIANT,
        "decision_date": target.decision_date.isoformat(),
        "iter": iter_idx,
        "proposed_params_json": proposed_params_json,
        "inflow_scale": 1.0,
        "pre_residual": target.pre_residual,
        "post_residual": target.pre_residual,
        "delta": 0.0,
        "tool_calls_used": iter_idx,
        "cluster_attempts": 0,
        "cluster_accepted": False,
        "bounds_violation": True,
        "placeholder_bounds_inherited": bounds_meta.get("inflow_status") == "PLACEHOLDER",
        "bounds_meta_json": json.dumps(bounds_meta, sort_keys=True),
        "scope_bound": scope_bound,
    }


def _run_replay_from_csv(
    replay_csv: Path,
    max_retries: int,
    output_suffix: str,
    scope_bound: str,
) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    bounds, bounds_meta = load_bounds_from_yaml()
    placeholder_bounds_inherited = bounds_meta.get("inflow_status") == "PLACEHOLDER"
    matched_pair_out = _with_suffix(MATCHED_PAIR_OUT, output_suffix)
    summary_out = _with_suffix(SUMMARY_OUT, output_suffix)
    audit_jsonl_path = _with_suffix(AUDIT_JSONL, output_suffix)
    if audit_jsonl_path.exists():
        audit_jsonl_path.unlink()

    source_df = pd.read_csv(replay_csv)
    source_df = source_df.sort_values(["decision_date", "iter"]).reset_index(drop=True)
    observations = fetch_decision_observations(LAKE, START, STOP)
    obs_map = {
        pd.Timestamp(row.date).date(): float(row.lst_c)
        for row in observations.itertuples(index=False)
    }
    rows: list[dict] = []
    for src in source_df.itertuples(index=False):
        decision_date = date.fromisoformat(str(src.decision_date))
        params = json.loads(src.proposed_params_json)
        started = time.time()
        accepted = False
        attempts = 0
        if _proposal_within_bounds(params, bounds):
            nc_path, attempts, accepted = run_cluster_retry(
                lake=LAKE,
                start=START,
                stop=STOP,
                perturbations=params,
                max_retries=max_retries,
                run_label=f"llm_replay_{decision_date.isoformat()}_iter_{int(src.iter):02d}",
            )
        else:
            nc_path = None
        if not accepted or nc_path is None:
            post_residual = float("nan")
            delta = float("nan")
            bounds_violation = not _proposal_within_bounds(params, bounds)
        else:
            post_residual = float(_surface_temp_on_date(nc_path, decision_date) - obs_map[decision_date])
            delta = abs(float(src.pre_residual)) - abs(post_residual)
            bounds_violation = False
        rows.append(
            {
                "lake": LAKE,
                "agent_variant": AGENT_VARIANT,
                "decision_date": decision_date.isoformat(),
                "iter": int(src.iter),
                "proposed_params_json": json.dumps(params, sort_keys=True),
                "inflow_scale": float(params.get("nutrient_inflow_mult", 1.0)),
                "pre_residual": float(src.pre_residual),
                "post_residual": post_residual,
                "delta": delta,
                "tool_calls_used": int(src.iter),
                "cluster_attempts": attempts,
                "cluster_accepted": accepted,
                "bounds_violation": bounds_violation,
                "placeholder_bounds_inherited": placeholder_bounds_inherited,
                "bounds_meta_json": json.dumps(bounds_meta, sort_keys=True),
                "scope_bound": scope_bound,
            }
        )
        _append_jsonl(
            {
                "ts": datetime.utcnow().isoformat(),
                "lake": LAKE,
                "decision_date": decision_date.isoformat(),
                "iter": int(src.iter),
                "backend": BACKEND_FRIENDLY,
                "model_id": MODEL_ID,
                "transport": TRANSPORT,
                "success": True,
                "wall_clock_s": time.time() - started,
                "error": "",
                "scope_bound": scope_bound,
                "replay_source": str(replay_csv),
            },
            audit_jsonl_path,
        )
    df = build_output_dataframe(rows)
    summary = build_summary_dataframe(df)
    summary["scope_bound"] = scope_bound
    matched_pair_out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(matched_pair_out, index=False)
    summary.to_csv(summary_out, index=False)
    return df, summary, 100.0


def run_llm_arm_soyang(
    tool_budget: int = DEFAULT_TOOL_BUDGET,
    max_retries: int = DEFAULT_MAX_RETRIES,
    total_wall_cap_s: int = TOTAL_WALL_CAP_S,
    output_suffix: str = "",
    scope_bound: str = SCOPE_BOUND,
    replay_from: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    if replay_from is not None:
        return _run_replay_from_csv(
            replay_csv=replay_from,
            max_retries=max_retries,
            output_suffix=output_suffix,
            scope_bound=scope_bound,
        )
    started = time.monotonic()
    bounds, bounds_meta = load_bounds_from_yaml()
    targets = _load_targets()
    rows: list[dict] = []
    completed_decisions = 0
    placeholder_bounds_inherited = bounds_meta.get("inflow_status") == "PLACEHOLDER"
    matched_pair_out = _with_suffix(MATCHED_PAIR_OUT, output_suffix)
    summary_out = _with_suffix(SUMMARY_OUT, output_suffix)
    audit_jsonl_path = _with_suffix(AUDIT_JSONL, output_suffix)

    if audit_jsonl_path.exists():
        audit_jsonl_path.unlink()

    for target in targets:
        if time.monotonic() - started > total_wall_cap_s:
            logger.warning("Total wall cap reached before %s", target.decision_date)
            break
        history: list[dict] = []
        for iter_idx in range(1, tool_budget + 1):
            prompt = _build_prompt(target, bounds, history)
            params, audit_record = _invoke_llm_prompt(
                prompt,
                target.decision_date,
                iter_idx,
                scope_bound,
                audit_jsonl_path,
            )
            if params is None:
                rows.append(_row_for_failure(target, iter_idx, bounds_meta, scope_bound))
                history.append({"iter": iter_idx, "status": "invoke_failed"})
                continue
            params_json = json.dumps(params, sort_keys=True)
            if not _proposal_within_bounds(params, bounds):
                rows.append(
                    _row_for_failure(
                        target,
                        iter_idx,
                        bounds_meta,
                        scope_bound,
                        proposed_params_json=params_json,
                    )
                )
                history.append({"iter": iter_idx, "status": "bounds_violation", "params": params})
                continue
            nc_path, attempts, accepted = run_cluster_retry(
                lake=LAKE,
                start=START,
                stop=STOP,
                perturbations=params,
                max_retries=max_retries,
                run_label=f"llm_arm_{target.decision_date.isoformat()}_iter_{iter_idx:02d}",
            )
            if not accepted or nc_path is None:
                post_residual = float("nan")
                delta = float("nan")
            else:
                post_residual = float(_surface_temp_on_date(nc_path, target.decision_date) - target.observed_surface_t_c)
                delta = abs(target.pre_residual) - abs(post_residual)
            rows.append(
                {
                    "lake": LAKE,
                    "agent_variant": AGENT_VARIANT,
                    "decision_date": target.decision_date.isoformat(),
                    "iter": iter_idx,
                    "proposed_params_json": params_json,
                    "inflow_scale": float(params.get("nutrient_inflow_mult", 1.0)),
                    "pre_residual": target.pre_residual,
                    "post_residual": post_residual,
                    "delta": delta,
                    "tool_calls_used": iter_idx,
                    "cluster_attempts": attempts,
                    "cluster_accepted": accepted,
                    "bounds_violation": False,
                    "placeholder_bounds_inherited": placeholder_bounds_inherited,
                    "bounds_meta_json": json.dumps(bounds_meta, sort_keys=True),
                    "scope_bound": scope_bound,
                }
            )
            history.append(
                {
                    "iter": iter_idx,
                    "params": params,
                    "cluster_accepted": accepted,
                    "cluster_attempts": attempts,
                    "post_residual": None if not math.isfinite(post_residual) else round(post_residual, 6),
                    "delta": None if not math.isfinite(delta) else round(delta, 6),
                    "wall_clock_s": round(float(audit_record["wall_clock_s"]), 3),
                }
            )
        completed_decisions += 1

    df = build_output_dataframe(rows)
    summary = build_summary_dataframe(df)
    summary["scope_bound"] = scope_bound
    completion_pct = 100.0 * completed_decisions / len(targets) if targets else 0.0
    matched_pair_out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(matched_pair_out, index=False)
    summary.to_csv(summary_out, index=False)
    return df, summary, completion_pct


def write_notes(
    df: pd.DataFrame,
    summary: pd.DataFrame,
    completion_pct: float,
    output_suffix: str = "",
    replay_from: str | None = None,
) -> None:
    best = _decision_rows_to_best(df.drop(columns=["scope_bound"], errors="ignore")) if not df.empty else df
    mean_delta = summary.iloc[0]["mean_delta"] if not summary.empty else float("nan")
    median_delta = summary.iloc[0]["median_delta"] if not summary.empty else float("nan")
    cluster_rate = summary.iloc[0]["cluster_acceptance_rate"] if not summary.empty else float("nan")
    lines = [
        "# LLM Arm Soyang Claude Sonnet 4.6 (2026-04-16)",
        "",
        SCOPE_SENTENCE,
        "",
    ]
    if replay_from:
        lines.extend(
            [
                f"- replay_source: `{replay_from}`",
                "",
            ]
        )
    lines.extend(
        [
        f"- completion_pct: `{completion_pct:.1f}`",
        f"- rows_written: `{len(df)}`",
        f"- completed_decisions: `{best['decision_date'].nunique() if not df.empty else 0}` / `15`",
        f"- mean_delta: `{mean_delta}`",
        f"- median_delta: `{median_delta}`",
        f"- cluster_acceptance_rate: `{cluster_rate}`",
        "",
        "This single-backend result is reported as a directional signal for "
        "single-lake comparator-readiness only. It remains bounded by the "
        "same provisional-pending-replication scope as the Soyang non-LLM "
        "comparator run under the current harness state.",
    ])
    notes_out = _with_suffix(NOTES_OUT, output_suffix)
    notes_out.parent.mkdir(parents=True, exist_ok=True)
    notes_out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tool-budget", type=int, default=DEFAULT_TOOL_BUDGET)
    parser.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES)
    parser.add_argument("--total-wall-cap-s", type=int, default=TOTAL_WALL_CAP_S)
    parser.add_argument("--output-suffix", default="")
    parser.add_argument("--scope-bound", default=SCOPE_BOUND)
    parser.add_argument("--replay-from")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
    df, summary, completion_pct = run_llm_arm_soyang(
        tool_budget=args.tool_budget,
        max_retries=args.max_retries,
        total_wall_cap_s=args.total_wall_cap_s,
        output_suffix=args.output_suffix,
        scope_bound=args.scope_bound,
        replay_from=Path(args.replay_from) if args.replay_from else None,
    )
    write_notes(
        df,
        summary,
        completion_pct,
        output_suffix=args.output_suffix,
        replay_from=args.replay_from,
    )
    print(summary.to_string(index=False))
    print(f"completion_pct={completion_pct:.1f}")


if __name__ == "__main__":
    main()
