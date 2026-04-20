"""Gate 2 matched-pair harness for the adaptive BOA arm."""
from __future__ import annotations

import argparse
import json
import logging
import math
import shutil
import time
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

import pandas as pd
import yaml

from src.baselines.adaptive_boa import (
    BOAState,
    load_bounds_from_yaml,
    propose_next,
    record_outcome,
    run_boa_controller,
)
from src.glm_runner.wrapper import run_glm_for_lake

logger = logging.getLogger("cyanokr.analysis.gate2_runner")

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIGS = REPO_ROOT / "configs" / "lakes_tier_A.yaml"
TMP_ROOT = REPO_ROOT / "tmp" / "gate2_glm_runs"
OUTPUT_ROOT = REPO_ROOT / "output" / "logs"
THERMAL_CLUSTER_RANGE_C = (15.0, 30.0)
GATE2C_DIAGNOSTIC_CSV = OUTPUT_ROOT / "gate2c_daecheong_diagnostic.csv"
GATE2C_VERDICT_MD = REPO_ROOT / "communication" / "research" / "gate2c_daecheong_verdict_20260416.md"


def _with_suffix(path: Path, suffix: str) -> Path:
    if not suffix:
        return path
    return path.with_name(f"{path.stem}_{suffix}{path.suffix}")


def _load_lake_config(lake: str) -> dict:
    lakes = yaml.safe_load(CONFIGS.read_text(encoding="utf-8"))["lakes"]
    try:
        return lakes[lake.lower()]
    except KeyError as exc:
        raise KeyError(f"Lake not found in Tier A config: {lake}") from exc


def fetch_decision_observations(lake: str, start: date, stop: date) -> pd.DataFrame:
    """Return Landsat observation dates and temperatures used as decision anchors."""
    from src.io.gee_lst import fetch_landsat_lst_timeseries

    cfg = _load_lake_config(lake)
    df = fetch_landsat_lst_timeseries(
        lat=float(cfg["lat"]),
        lon=float(cfg["lon"]),
        start=start.isoformat(),
        end=stop.isoformat(),
    )
    if df.empty:
        raise RuntimeError(f"No Landsat LST observations found for {lake} in {start}..{stop}")
    out = df[["date", "lst_c"]].copy()
    out["date"] = pd.to_datetime(out["date"]).dt.floor("D")
    out = out.groupby("date", as_index=False)["lst_c"].mean().sort_values("date").reset_index(drop=True)
    return out


def first_decision_date(lake: str, start: date, stop: date) -> date:
    observations = fetch_decision_observations(lake, start, stop)
    return pd.Timestamp(observations.iloc[0]["date"]).date()


def _extract_daily_surface_t(nc_path: Path) -> pd.DataFrame:
    from src.analysis.thermal_validation import _extract_glm_surface_t_daily

    return _extract_glm_surface_t_daily(nc_path)


def _surface_temp_on_date(nc_path: Path, decision_date: date) -> float:
    df = _extract_daily_surface_t(nc_path)
    match = df.loc[df["date"] == pd.Timestamp(decision_date), "glm_t_c"]
    if match.empty:
        raise RuntimeError(f"No GLM surface temperature found on {decision_date} in {nc_path}")
    return float(match.iloc[0])


def _cleanup_run_artifact(nc_path: Path | None) -> None:
    if nc_path is None:
        return
    try:
        shutil.rmtree(nc_path.parent, ignore_errors=True)
    except Exception:  # noqa: BLE001
        pass


def build_preseed_proposals() -> list[dict[str, float]]:
    bounds, _ = load_bounds_from_yaml()
    names = [name for name, _, _ in bounds]
    return [{name: value for name in names} for value in (0.9, 1.0, 1.1)]


def diagnose_gate2c_outcome(
    exp_a: dict[str, object],
    exp_b_acceptance_rate: float,
    exp_c_acceptance_rate: float | None,
) -> dict[str, str]:
    if exp_b_acceptance_rate < 0.5:
        return {
            "label": "Harness drift",
            "recommendation": "Do not run full Daecheong Gate 2 until native baseline acceptance returns to the expected ~50% regime.",
        }
    if bool(exp_a.get("cluster_accepted")):
        return {
            "label": "Hypothesis A confirmed",
            "recommendation": "Full Daecheong Gate 2 is viable if the harness raises the retry cap materially above 20 for hard-case lakes.",
        }
    if exp_c_acceptance_rate is not None and exp_c_acceptance_rate > 0.0:
        return {
            "label": "Hypothesis B confirmed",
            "recommendation": "Use a pre-seeded or constrained warmup before BOA surrogate iterations on Daecheong; avoid raw random warmup proposals.",
        }
    return {
        "label": "Hypothesis C confirmed",
        "recommendation": "Do not schedule full Daecheong Gate 2 or any LLM hard-case battery until the forcing or AED2 perturbation cascade is stabilized.",
    }


def _proposal_within_bounds(params: dict[str, float], bounds: list[tuple[str, float, float]]) -> bool:
    for name, lo, hi in bounds:
        value = float(params.get(name, 1.0))
        if value < float(lo) or value > float(hi):
            return False
    return True


def _cluster_accepts(surface_temp_final_c: float | None) -> bool:
    if surface_temp_final_c is None or math.isnan(surface_temp_final_c):
        return False
    lo, hi = THERMAL_CLUSTER_RANGE_C
    return lo <= float(surface_temp_final_c) <= hi


def run_cluster_retry(
    lake: str,
    start: date,
    stop: date,
    perturbations: dict[str, float] | None,
    max_retries: int,
    run_label: str,
) -> tuple[Path | None, int, bool]:
    """Mirror `scripts/04_retry_physical_cluster.sh` with perturbation support."""
    for attempt in range(1, max_retries + 1):
        run_dir = TMP_ROOT / lake / run_label / f"attempt_{attempt:02d}"
        if run_dir.exists():
            shutil.rmtree(run_dir, ignore_errors=True)
        result = run_glm_for_lake(
            lake,
            start,
            stop,
            run_dir=run_dir,
            perturbations=perturbations,
        )
        if _cluster_accepts(result.surface_temp_final_c):
            return result.output_nc, attempt, True
        shutil.rmtree(run_dir, ignore_errors=True)
    return None, max_retries, False


def _run_cluster_diagnostic(
    lake: str,
    start: date,
    stop: date,
    perturbations: dict[str, float] | None,
    max_retries: int,
    run_label: str,
) -> tuple[int, bool, float | None]:
    last_t_final: float | None = None
    for attempt in range(1, max_retries + 1):
        run_dir = TMP_ROOT / lake / run_label / f"attempt_{attempt:02d}"
        if run_dir.exists():
            shutil.rmtree(run_dir, ignore_errors=True)
        result = run_glm_for_lake(
            lake,
            start,
            stop,
            run_dir=run_dir,
            perturbations=perturbations,
        )
        last_t_final = result.surface_temp_final_c
        accepted = _cluster_accepts(result.surface_temp_final_c)
        _cleanup_run_artifact(result.output_nc)
        if accepted:
            return attempt, True, last_t_final
    return max_retries, False, last_t_final


def _run_single_draw(
    lake: str,
    start: date,
    stop: date,
    perturbations: dict[str, float] | None,
    run_label: str,
) -> tuple[bool, float | None]:
    run_dir = TMP_ROOT / lake / run_label
    if run_dir.exists():
        shutil.rmtree(run_dir, ignore_errors=True)
    result = run_glm_for_lake(
        lake,
        start,
        stop,
        run_dir=run_dir,
        perturbations=perturbations,
    )
    accepted = _cluster_accepts(result.surface_temp_final_c)
    t_final = result.surface_temp_final_c
    _cleanup_run_artifact(result.output_nc)
    return accepted, t_final


def _decision_rows_to_best(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df.copy()
    ranked = df.copy()
    ranked["post_abs"] = ranked["post_residual"].abs()
    ranked["accepted_rank"] = ranked["cluster_accepted"].astype(int)
    ranked = ranked.sort_values(
        ["lake", "decision_date", "accepted_rank", "post_abs", "iter"],
        ascending=[True, True, False, True, True],
    )
    best = ranked.groupby(["lake", "decision_date"], as_index=False).head(1).copy()
    return best.drop(columns=["post_abs", "accepted_rank"], errors="ignore")


def build_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate per-lake Gate 2 summary metrics from audit rows."""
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
            ]
        )
    best = _decision_rows_to_best(df)
    rows = []
    for lake, lake_df in best.groupby("lake"):
        full_df = df[df["lake"] == lake]
        total_attempts = int(full_df["cluster_attempts"].sum()) if "cluster_attempts" in full_df else len(full_df)
        accepted = int(full_df["cluster_accepted"].sum()) if "cluster_accepted" in full_df else 0
        rows.append(
            {
                "lake": lake,
                "n_rows": int(len(lake_df)),
                "mean_delta": round(float(lake_df["delta"].mean()), 4),
                "median_delta": round(float(lake_df["delta"].median()), 4),
                "cluster_acceptance_rate": round(accepted / total_attempts, 4) if total_attempts else float("nan"),
                "fraction_improved": round(float((lake_df["delta"] > 0).mean()), 4),
                "bounds_violation_count": int(full_df.get("bounds_violation", pd.Series(dtype=bool)).sum()),
            }
        )
    return pd.DataFrame(rows).sort_values("lake").reset_index(drop=True)


def run_gate2c_diagnostic(
    lake: str,
    start: date,
    stop: date,
    wall_time_cap_s: int = 45 * 60,
    seed: int = 42,
) -> tuple[pd.DataFrame, dict[str, str]]:
    if lake.lower() != "daecheong":
        raise ValueError("Gate 2c diagnostic is currently defined only for daecheong")

    started = time.monotonic()

    def check_time() -> None:
        elapsed = time.monotonic() - started
        if elapsed > wall_time_cap_s:
            raise TimeoutError(f"Gate 2c exceeded wall-time cap ({elapsed:.0f}s > {wall_time_cap_s}s)")

    decision_date = first_decision_date(lake, start, stop)
    observations = fetch_decision_observations(lake, start, stop)
    observed_surface_t_c = float(
        observations.loc[observations["date"] == pd.Timestamp(decision_date), "lst_c"].iloc[0]
    )
    bounds, _ = load_bounds_from_yaml()
    rows: list[dict[str, object]] = []

    def log_row(
        experiment: str,
        iter_idx: int,
        proposal_params: dict[str, float] | None,
        max_retries: int,
        cluster_attempts: int,
        cluster_accepted: bool,
        t_final: float | None,
        notes: str,
    ) -> None:
        rows.append(
            {
                "experiment": experiment,
                "iter": iter_idx,
                "proposal_params_json": json.dumps(proposal_params or {}, sort_keys=True),
                "max_retries": max_retries,
                "cluster_attempts": cluster_attempts,
                "cluster_accepted": cluster_accepted,
                "T_final": t_final,
                "notes": notes,
            }
        )

    check_time()
    captured_a: dict[str, object] = {}

    def residual_fn_a(params: dict[str, float]) -> float:
        attempts, accepted, t_final = _run_cluster_diagnostic(
            lake=lake,
            start=start,
            stop=stop,
            perturbations=params,
            max_retries=100,
            run_label=f"gate2c_A_{decision_date.isoformat()}",
        )
        captured_a.update(
            {
                "proposal": params,
                "cluster_attempts": attempts,
                "cluster_accepted": accepted,
                "T_final": t_final,
            }
        )
        log_row(
            experiment="A_budget",
            iter_idx=1,
            proposal_params=params,
            max_retries=100,
            cluster_attempts=attempts,
            cluster_accepted=accepted,
            t_final=t_final,
            notes="single BOA proposal under retry cap 100",
        )
        if accepted and t_final is not None:
            # We only need a scalar to satisfy the controller interface.
            baseline_like = abs(float(t_final) - observed_surface_t_c)
            return baseline_like
        return float("inf")

    run_boa_controller(residual_fn_a, budget=1, seed=seed)

    check_time()
    baseline_accepts = 0
    for draw in range(1, 11):
        accepted, t_final = _run_single_draw(
            lake=lake,
            start=start,
            stop=stop,
            perturbations=None,
            run_label=f"gate2c_B_draw_{draw:02d}_{decision_date.isoformat()}",
        )
        baseline_accepts += int(accepted)
        log_row(
            experiment="B_zero_perturbation",
            iter_idx=draw,
            proposal_params=None,
            max_retries=20,
            cluster_attempts=1,
            cluster_accepted=accepted,
            t_final=t_final,
            notes="fresh baseline subprocess draw; native acceptance sample",
        )
    exp_b_acceptance_rate = baseline_accepts / 10.0

    exp_c_acceptance_rate: float | None = None
    if not bool(captured_a.get("cluster_accepted")) and exp_b_acceptance_rate >= 0.5:
        check_time()
        state = BOAState()
        c_accepts = 0
        c_total = 0
        for idx, params in enumerate(build_preseed_proposals(), start=1):
            attempts, accepted, t_final = _run_cluster_diagnostic(
                lake=lake,
                start=start,
                stop=stop,
                perturbations=params,
                max_retries=20,
                run_label=f"gate2c_C_preseed_{idx}_{decision_date.isoformat()}",
            )
            c_accepts += int(accepted)
            c_total += 1
            loss = abs(float(t_final) - observed_surface_t_c) if accepted and t_final is not None else float("inf")
            record_outcome(state, type("P", (), {"params": params})(), loss)
            log_row(
                experiment="C_surrogate_preseed",
                iter_idx=idx,
                proposal_params=params,
                max_retries=20,
                cluster_attempts=attempts,
                cluster_accepted=accepted,
                t_final=t_final,
                notes="pre-seeded proposal",
            )
        for offset in range(2):
            proposal = propose_next(state, seed=seed + 100 + offset)
            attempts, accepted, t_final = _run_cluster_diagnostic(
                lake=lake,
                start=start,
                stop=stop,
                perturbations=proposal.params,
                max_retries=20,
                run_label=f"gate2c_C_boa_{offset + 1}_{decision_date.isoformat()}",
            )
            c_accepts += int(accepted)
            c_total += 1
            loss = abs(float(t_final) - observed_surface_t_c) if accepted and t_final is not None else float("inf")
            state = record_outcome(state, proposal, loss)
            log_row(
                experiment="C_surrogate_preseed",
                iter_idx=3 + offset + 1,
                proposal_params=proposal.params,
                max_retries=20,
                cluster_attempts=attempts,
                cluster_accepted=accepted,
                t_final=t_final,
                notes="BOA-driven after pre-seed",
            )
        exp_c_acceptance_rate = c_accepts / c_total if c_total else None

    verdict = diagnose_gate2c_outcome(captured_a, exp_b_acceptance_rate, exp_c_acceptance_rate)
    df = pd.DataFrame(rows)
    GATE2C_DIAGNOSTIC_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(GATE2C_DIAGNOSTIC_CSV, index=False)

    recommendation = verdict["recommendation"]
    lines = [
        f"# Gate 2c Daecheong Verdict ({date.today().isoformat()})",
        "",
        f"- First decision date: `{decision_date.isoformat()}`",
        f"- Experiment A: accepted=`{captured_a.get('cluster_accepted')}` attempts=`{captured_a.get('cluster_attempts')}` T_final=`{captured_a.get('T_final')}`",
        f"- Experiment B native acceptance: `{exp_b_acceptance_rate:.2f}` (10 fresh draws)",
    ]
    if exp_c_acceptance_rate is not None:
        lines.append(f"- Experiment C acceptance: `{exp_c_acceptance_rate:.2f}` (3 pre-seeds + 2 BOA-driven)")
    lines.extend(
        [
            "",
            f"## Separation Decision",
            f"`{verdict['label']}`",
            "",
            recommendation,
        ]
    )
    GATE2C_VERDICT_MD.parent.mkdir(parents=True, exist_ok=True)
    GATE2C_VERDICT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return df, {
        "label": verdict["label"],
        "decision_date": decision_date.isoformat(),
        "exp_a_attempts": str(captured_a.get("cluster_attempts")),
        "exp_b_acceptance_rate": f"{exp_b_acceptance_rate:.2f}",
        "exp_c_acceptance_rate": f"{exp_c_acceptance_rate:.2f}" if exp_c_acceptance_rate is not None else "NA",
        "recommendation": recommendation,
    }


def run_gate2_for_lake(
    lake: str,
    start: date,
    stop: date,
    decision_dates: Iterable[date] | None = None,
    tool_budget: int = 10,
    max_retries: int = 20,
    seed: int = 42,
    output_suffix: str = "",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    observations = fetch_decision_observations(lake, start, stop)
    if decision_dates is None:
        selected = set(observations["date"].dt.date.tolist())
    else:
        selected = {pd.Timestamp(d).date() for d in decision_dates}
    obs_df = observations[observations["date"].dt.date.isin(selected)].copy()
    if obs_df.empty:
        raise RuntimeError(f"No decision dates selected for {lake}")

    bounds, bounds_meta = load_bounds_from_yaml()
    placeholder_bounds_inherited = any(
        bounds_meta.get(key) == "PLACEHOLDER" for key in ("aed2_status", "inflow_status")
    )
    baseline_nc, baseline_attempts, baseline_accepted = run_cluster_retry(
        lake=lake,
        start=start,
        stop=stop,
        perturbations=None,
        max_retries=max_retries,
        run_label=f"baseline_{start.isoformat()}_{stop.isoformat()}",
    )
    if not baseline_accepted or baseline_nc is None:
        raise RuntimeError(f"Baseline cluster retry failed for {lake} in {start}..{stop}")
    baseline_daily = _extract_daily_surface_t(baseline_nc)
    baseline_daily["date"] = pd.to_datetime(baseline_daily["date"]).dt.floor("D")
    _cleanup_run_artifact(baseline_nc)
    base_join = obs_df.merge(baseline_daily, on="date", how="left")
    if base_join["glm_t_c"].isna().any():
        missing = base_join.loc[base_join["glm_t_c"].isna(), "date"].dt.strftime("%Y-%m-%d").tolist()
        raise RuntimeError(f"Baseline run missing decision-date temperatures for {lake}: {missing}")

    audit_rows: list[dict] = []
    for decision_row in base_join.itertuples(index=False):
        decision_ts = pd.Timestamp(decision_row.date)
        decision_date = decision_ts.date()
        observed_surface_t_c = float(decision_row.lst_c)
        pre_residual = float(decision_row.glm_t_c - observed_surface_t_c)
        iteration_counter = {"count": 0}

        def residual_fn(params: dict[str, float]) -> float:
            iteration_counter["count"] += 1
            iter_idx = iteration_counter["count"]
            bounds_violation = not _proposal_within_bounds(params, bounds)
            if bounds_violation:
                audit_rows.append(
                    {
                        "lake": lake,
                        "agent_variant": "adaptive_boa",
                        "decision_date": decision_date.isoformat(),
                        "iter": iter_idx,
                        "proposed_params_json": json.dumps(params, sort_keys=True),
                        "inflow_scale": float(params.get("nutrient_inflow_mult", 1.0)),
                        "pre_residual": pre_residual,
                        "post_residual": pre_residual,
                        "delta": 0.0,
                        "tool_calls_used": iter_idx,
                        "cluster_attempts": 0,
                        "cluster_accepted": False,
                        "bounds_violation": True,
                        "placeholder_bounds_inherited": placeholder_bounds_inherited,
                        "bounds_meta_json": json.dumps(bounds_meta, sort_keys=True),
                    }
                )
                return abs(pre_residual)

            nc_path, attempts, accepted = run_cluster_retry(
                lake=lake,
                start=start,
                stop=stop,
                perturbations=params,
                max_retries=max_retries,
                run_label=f"{decision_date.isoformat()}_iter_{iter_idx:02d}",
            )
            if not accepted or nc_path is None:
                post_residual = float("nan")
                loss = float("inf")
            else:
                modeled = _surface_temp_on_date(nc_path, decision_date)
                post_residual = float(modeled - observed_surface_t_c)
                loss = abs(post_residual)
                _cleanup_run_artifact(nc_path)
            audit_rows.append(
                {
                    "lake": lake,
                    "agent_variant": "adaptive_boa",
                    "decision_date": decision_date.isoformat(),
                    "iter": iter_idx,
                    "proposed_params_json": json.dumps(params, sort_keys=True),
                    "inflow_scale": float(params.get("nutrient_inflow_mult", 1.0)),
                    "pre_residual": pre_residual,
                    "post_residual": post_residual,
                    "delta": abs(pre_residual) - abs(post_residual) if math.isfinite(post_residual) else float("nan"),
                    "tool_calls_used": iter_idx,
                    "cluster_attempts": attempts,
                    "cluster_accepted": accepted,
                    "bounds_violation": False,
                    "placeholder_bounds_inherited": placeholder_bounds_inherited,
                    "bounds_meta_json": json.dumps(bounds_meta, sort_keys=True),
                }
            )
            return loss

        best_params, best_loss, state = run_boa_controller(
            residual_fn=residual_fn,
            budget=tool_budget,
            seed=seed,
        )
        logger.info(
            "Gate 2 %s %s -> best_loss=%.3f, iterations=%d, best_params=%s",
            lake,
            decision_date,
            best_loss,
            state.iteration,
            best_params,
        )

    audit_df = pd.DataFrame(audit_rows)
    out_path = OUTPUT_ROOT / f"gate2_boa_matched_pair_{lake}_{start.isoformat()}_{stop.isoformat()}.csv"
    out_path = _with_suffix(out_path, output_suffix)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ordered_cols = [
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
    ]
    audit_df = audit_df[ordered_cols]
    audit_df.to_csv(out_path, index=False)

    summary = build_summary(audit_df)
    summary_path = _with_suffix(OUTPUT_ROOT / "gate2_boa_summary.csv", output_suffix)
    if summary_path.exists():
        old = pd.read_csv(summary_path)
        if "lake" in old.columns:
            old = old[old["lake"] != lake]
            summary = pd.concat([old, summary], ignore_index=True)
    summary.sort_values("lake").to_csv(summary_path, index=False)
    logger.info("Gate 2 audit written: %s", out_path)
    logger.info("Gate 2 summary written: %s", summary_path)
    return audit_df, summary


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--lake", required=True)
    p.add_argument("--start", required=True, help="YYYY-MM-DD")
    p.add_argument("--stop", required=True, help="YYYY-MM-DD")
    p.add_argument("--decision-date", action="append", default=[], help="Optional repeated YYYY-MM-DD")
    p.add_argument("--tool-budget", type=int, default=10)
    p.add_argument("--max-retries", type=int, default=20)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--output-suffix", default="")
    p.add_argument("--gate2c-diagnostic", action="store_true")
    p.add_argument("--wall-time-cap-s", type=int, default=45 * 60)
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
    start = date.fromisoformat(args.start)
    stop = date.fromisoformat(args.stop)
    if args.gate2c_diagnostic:
        df, verdict = run_gate2c_diagnostic(
            lake=args.lake,
            start=start,
            stop=stop,
            wall_time_cap_s=args.wall_time_cap_s,
            seed=args.seed,
        )
        print(df.to_string(index=False))
        print(json.dumps(verdict, indent=2))
    else:
        decision_dates = [datetime.strptime(d, "%Y-%m-%d").date() for d in args.decision_date] or None
        audit_df, summary_df = run_gate2_for_lake(
            lake=args.lake,
            start=start,
            stop=stop,
            decision_dates=decision_dates,
            tool_budget=args.tool_budget,
            max_retries=args.max_retries,
            seed=args.seed,
            output_suffix=args.output_suffix,
        )
        best = _decision_rows_to_best(audit_df)
        print(best[["decision_date", "delta", "bounds_violation"]].to_string(index=False))
        print(summary_df.to_string(index=False))


if __name__ == "__main__":
    main()
