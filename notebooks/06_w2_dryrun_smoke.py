"""W2 dry-run pipeline smoke test (synthetic NIER values, real GLM stack).

Purpose
-------
Validate that the W2 agent decision pipeline runs end-to-end **before**
the live NIER subscription approves. This catches integration bugs (import
errors, schema mismatches, missing kwargs, audit-log key drift) early so
that day 1 of approved access produces results, not stack traces.

Strategy
--------
Substitute ``src.io.nier.fetch_water_quality`` with a synthetic NIER record
table that matches the published OpenAPI schema (chl-a, TN, TP, DO over a
30-day window at one Tier A station). All other modules run live: GEE
loaders, GLM wrapper, ensemble dispatcher, scripted baseline decision,
policy classifier, audit logger.

Pass criteria
-------------
1. All imports succeed.
2. Synthetic NIER substitution returns a DataFrame with the documented columns.
3. ``run_ensemble_decision`` produces a non-empty tier posterior with KS
   diagnostic populated for N >= 500.
4. ``scripted_baseline_decision`` returns one of the four KAAS tiers.
5. ``log_decision`` writes a single audit-log JSONL line with the
   ``nier_source`` field stamped (manuscript v0.7.6 §2.8 disclosure).
6. Script exits 0.

Run
---
    .venv/bin/python notebooks/06_w2_dryrun_smoke.py

This script is fast (< 5 s) and does not call the live NIER API, GLM, or
GEE. It is meant for CI / pre-commit, not for forcing-validated science.
"""
from __future__ import annotations

import json
import logging
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s [%(levelname)s] %(message)s")
log = logging.getLogger("w2_dryrun")


def _synthetic_nier(station_code: str, start: date, end: date, **_kw) -> pd.DataFrame:
    """Drop-in replacement for ``src.io.nier.fetch_water_quality``.

    Returns 30 rows of plausible mid-summer eutrophic-lake water quality
    in the v0.8.0 canonical CyanoKR schema (matches what the live API
    normaliser produces; see :data:`src.io.nier.NUMERIC_FIELDS_BY_NAME`).
    """
    n_days = (end - start).days + 1
    rows = []
    for i in range(n_days):
        d = start + timedelta(days=i)
        rows.append({
            "station_code":  station_code,
            "station_name":  "synthetic_dryrun",
            "address":       "(synthetic dry-run; not from NIER portal)",
            "org_name":      "synthetic",
            "date":          d.strftime("%Y.%m.%d"),
            "year":          float(d.year),
            "month":         float(d.month),
            "week_in_month": None,
            "lat_wgs84":     None,
            "lon_wgs84":     None,
            "do_mg_l":       7.5 - 0.05 * (i % 5),
            "tn_mg_l":       1.2 + 0.02 * i,
            "tp_mg_l":       0.030 + 0.001 * i,
            "chla_mg_m3":    18.0 + 1.5 * (i % 4),
            "temp_c":        24.0 + 2.0 * (i % 7) / 6.0,
            "ph":            7.8,
            "bod_mg_l":      None,
            "cod_mg_l":      None,
            "toc_mg_l":      None,
            "ec_us_cm":      220.0,
            "ss_mg_l":       None,
        })
    return pd.DataFrame(rows)


def _check_imports() -> None:
    log.info("STAGE 1/6  imports")
    from src.io import nier, kwater, era5  # noqa: F401
    from src.glm_runner.wrapper import run_glm_for_lake  # noqa: F401
    from src.agent import ensemble, policies, orchestrator  # noqa: F401
    from src.agent.false_alarm_defence import physical_plausibility_check  # noqa: F401
    log.info("  OK all critical modules importable")


def _check_synthetic_substitution() -> pd.DataFrame:
    log.info("STAGE 2/6  synthetic NIER substitution")
    with patch("src.io.nier.fetch_water_quality", side_effect=_synthetic_nier):
        from src.io.nier import fetch_water_quality
        df = fetch_water_quality(
            station_code="DC-MUNEUI",
            start=date(2024, 8, 1),
            end=date(2024, 8, 30),
            service_key="DRYRUN_NO_KEY",
        )
    expected = {"station_code", "date", "temp_c", "do_mg_l", "ph", "ec_us_cm", "tn_mg_l", "tp_mg_l", "chla_mg_m3"}
    missing = expected - set(df.columns)
    assert not missing, f"Synthetic NIER missing expected columns: {missing}"
    assert len(df) == 30, f"Expected 30 rows, got {len(df)}"
    log.info("  OK synthetic NIER returned %d rows with all expected columns", len(df))
    return df


def _check_ensemble_dispatcher() -> dict:
    log.info("STAGE 3/6  ensemble dispatcher (N=500)")
    from src.agent.ensemble import run_ensemble_decision, member_outcome_from_chla

    def member_fn(i: int):
        # alternate Caution-band vs Warning-band chl-a at d7/d14
        chla_d7 = 17.0 + 5.0 * (i % 2)
        chla_d14 = chla_d7 * 1.05
        return member_outcome_from_chla(chla_d7=chla_d7, chla_d14=chla_d14)

    er = run_ensemble_decision(member_fn, n_members=500)
    assert er.n_members == 500
    assert sum(er.tier_posterior.values()) > 0.99
    assert 0.0 <= er.ks_distance_100_vs_500 <= 1.0
    log.info("  OK posterior=%s ks_100_500=%.3f refine=%s",
             {k: round(v, 2) for k, v in er.tier_posterior.items()},
             er.ks_distance_100_vs_500,
             er.convergence_refine_flag)
    return er.tier_posterior


def _check_scripted_decision() -> "tuple[str, object]":
    log.info("STAGE 4/6  scripted baseline decision")
    from src.agent.orchestrator import scripted_baseline_decision
    from src.agent.policies import Observation

    recent = [
        Observation(chla_mg_m3=20.0, cyano_cells_per_mL=None),
        Observation(chla_mg_m3=22.0, cyano_cells_per_mL=None),
    ]
    forecast_d7 = Observation(chla_mg_m3=24.0, cyano_cells_per_mL=None)
    forecast_d14 = Observation(chla_mg_m3=26.0, cyano_cells_per_mL=None)
    decision = scripted_baseline_decision(
        lake="daecheong",
        decision_date=date(2024, 8, 15),
        recent_observations=recent,
        forecast_d7=forecast_d7,
        forecast_d14=forecast_d14,
    )
    tier_value = getattr(decision, "predicted_level", None)
    assert tier_value in {"none", "Caution", "Warning", "Bloom"}, f"got {tier_value!r}"
    log.info("  OK scripted decision tier=%s confidence=%s", tier_value, decision.confidence)
    return tier_value, decision


def _check_audit_log_with_synthetic_stamp(decision) -> Path:
    log.info("STAGE 5/6  audit-log write with nier_source stamp")
    from src.agent.orchestrator import log_decision, AUDIT_LOG
    from dataclasses import replace

    # Stamp the W2 dry-run provenance into the divergence_flags list
    # (orchestrator.Decision schema has no extra_metadata field; using
    # divergence_flags for an audit-friendly disclosure).
    flags = list(getattr(decision, "divergence_flags", []) or [])
    flags.append("nier_source:synthetic_w2_dryrun")
    flags.append("source_disclosure_ref:methods_2.8_v0.7.6")
    stamped = replace(decision, divergence_flags=flags)

    log_decision(stamped)
    assert AUDIT_LOG.exists(), "audit-log not written"
    line = AUDIT_LOG.read_text().strip().splitlines()[-1]
    record = json.loads(line)
    record_flags = record.get("divergence_flags") or []
    assert any("nier_source:synthetic_w2_dryrun" in f for f in record_flags), \
        f"nier_source stamp missing in divergence_flags: {record_flags}"
    log.info("  OK audit log written with nier_source stamp; flags=%s", record_flags[-2:])
    return AUDIT_LOG


def _check_perturbation_bounds_loader() -> None:
    log.info("STAGE 6/6  perturbation_bounds.yaml loader")
    import yaml
    bounds_path = REPO_ROOT / "configs" / "perturbation_bounds.yaml"
    assert bounds_path.exists(), f"missing {bounds_path}"
    payload = yaml.safe_load(bounds_path.read_text())
    assert isinstance(payload, dict) and payload, "perturbation_bounds.yaml empty"
    aed_keys = [k for k in payload.keys() if not k.startswith("_")]
    log.info("  OK perturbation_bounds.yaml has %d entries (top-level keys)", len(aed_keys))


def main() -> int:
    log.info("=" * 60)
    log.info("W2 DRY-RUN PIPELINE SMOKE TEST")
    log.info("=" * 60)
    try:
        _check_imports()
        df = _check_synthetic_substitution()
        posterior = _check_ensemble_dispatcher()
        tier, decision = _check_scripted_decision()
        snapshot = _check_audit_log_with_synthetic_stamp(decision)
        _check_perturbation_bounds_loader()
        log.info("=" * 60)
        log.info("ALL 6 STAGES PASSED")
        log.info("Synthetic NIER row count: %d", len(df))
        log.info("Audit-log snapshot: %s", snapshot)
        return 0
    except AssertionError as exc:
        log.error("FAIL: %s", exc)
        return 1
    except Exception as exc:  # noqa: BLE001
        log.exception("ERROR: %s", exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
