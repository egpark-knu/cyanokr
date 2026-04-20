"""Focused regression tests for Gate 2 BOA matched-pair wiring.

Run: `.venv/bin/python -m tests.test_gate2_runner`
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def _section(name: str) -> None:
    print()
    print(f"=== {name} ===")


def test_apply_aed2_multipliers() -> None:
    _section("apply AED2 phytoplankton multipliers")
    from src.glm_runner.perturbations import apply_aed2_multipliers

    with tempfile.TemporaryDirectory() as td:
        csv_path = Path(td) / "aed_phyto_pars.csv"
        csv_path.write_text(
            "\n".join(
                [
                    " 'p_name','cyano','green','diatom'",
                    " 'R_growth',1.0,2.0,3.0",
                    " 'K_N',4.0,5.0,6.0",
                    " 'K_P',7.0,8.0,9.0",
                    " 'R_resp',0.1,0.2,0.3",
                    " 'w_p',0.4,0.5,0.6",
                ]
            ),
            encoding="utf-8",
        )
        apply_aed2_multipliers(
            csv_path,
            {
                "cyano_rmax_mult": 1.5,
                "chloro_rmax_mult": 0.5,
                "diatom_rmax_mult": 2.0,
                "half_sat_N_mult": 0.25,
                "half_sat_P_mult": 4.0,
                "respiration_mult": 3.0,
                "sedimentation_mult": 2.0,
            },
        )
        rows = csv_path.read_text(encoding="utf-8").splitlines()

    assert any(" 'R_growth',1.5,1.0,6.0" == row for row in rows), rows
    assert any(" 'K_N',1.0,1.25,1.5" == row for row in rows), rows
    assert any(" 'K_P',28.0,32.0,36.0" == row for row in rows), rows
    assert any(" 'R_resp',0.3,0.6,0.9" == row for row in rows), rows
    assert any(" 'w_p',0.8,1.0,1.2" == row for row in rows), rows
    print("  OK AED2 parameter rows scaled in place")


def test_scale_inflow_nutrients_only() -> None:
    _section("scale nutrient inflow columns only")
    from src.glm_runner.perturbations import scale_inflow_nutrients

    df = pd.DataFrame(
        [
            {
                "time": "2024-07-01",
                "FLOW": 10.0,
                "TEMP": 20.0,
                "SALT": 0.05,
                "NIT_amm": 1.0,
                "NIT_nit": 2.0,
                "PHS_frp": 3.0,
                "PHS_frp_ads": 4.0,
                "OGM_doc": 5.0,
                "OGM_don": 6.0,
                "OGM_pon": 7.0,
                "OGM_dop": 8.0,
                "OGM_pop": 9.0,
                "OGM_docr": 10.0,
                "OGM_donr": 11.0,
                "OGM_dopr": 12.0,
                "PHY_cyano": 13.0,
            }
        ]
    )
    out = scale_inflow_nutrients(df, 1.5)
    row = out.iloc[0].to_dict()
    assert row["FLOW"] == 10.0
    assert row["TEMP"] == 20.0
    assert row["SALT"] == 0.05
    assert row["NIT_amm"] == 1.5
    assert row["NIT_nit"] == 3.0
    assert row["PHS_frp"] == 4.5
    assert row["PHS_frp_ads"] == 6.0
    assert row["OGM_doc"] == 5.0
    assert row["OGM_don"] == 9.0
    assert row["OGM_pon"] == 10.5
    assert row["OGM_dop"] == 12.0
    assert row["OGM_pop"] == 13.5
    assert row["OGM_docr"] == 10.0
    assert row["OGM_donr"] == 16.5
    assert row["OGM_dopr"] == 18.0
    assert row["PHY_cyano"] == 13.0
    print("  OK physical columns and non-nutrient tracers left untouched")


def test_gate2_summary_builder() -> None:
    _section("Gate 2 summary aggregation")
    from src.analysis.gate2_runner import build_summary

    df = pd.DataFrame(
        [
            {
                "lake": "soyang",
                "decision_date": "2024-07-01",
                "iter": 0,
                "pre_residual": -2.0,
                "post_residual": -1.0,
                "delta": 1.0,
                "cluster_accepted": True,
                "cluster_attempts": 1,
                "bounds_violation": False,
            },
            {
                "lake": "soyang",
                "decision_date": "2024-07-02",
                "iter": 0,
                "pre_residual": 1.5,
                "post_residual": 2.5,
                "delta": -1.0,
                "cluster_accepted": True,
                "cluster_attempts": 2,
                "bounds_violation": False,
            },
            {
                "lake": "daecheong",
                "decision_date": "2024-07-03",
                "iter": 0,
                "pre_residual": -4.0,
                "post_residual": -2.0,
                "delta": 2.0,
                "cluster_accepted": False,
                "cluster_attempts": 3,
                "bounds_violation": True,
            },
        ]
    )
    summary = build_summary(df)
    rows = {row["lake"]: row for row in summary.to_dict(orient="records")}
    assert rows["soyang"]["n_rows"] == 2
    assert rows["soyang"]["fraction_improved"] == 0.5
    assert rows["soyang"]["cluster_acceptance_rate"] == round(2 / 3, 4)
    assert rows["daecheong"]["bounds_violation_count"] == 1
    print("  OK summary metrics computed from per-iteration audit rows")


def test_boa_seed_progression() -> None:
    _section("BOA warmup proposals advance under fixed seed")
    from src.baselines.adaptive_boa import run_boa_controller

    seen: list[str] = []

    def residual_fn(params: dict[str, float]) -> float:
        seen.append(json.dumps(params, sort_keys=True))
        return sum((v - 1.0) ** 2 for v in params.values())

    run_boa_controller(residual_fn, budget=3, seed=7)
    assert len(set(seen)) > 1, f"expected >1 unique warmup proposal, got {seen}"
    print(f"  OK {len(set(seen))} unique proposals in first 3 calls")


def test_gate2c_preseed_proposals() -> None:
    _section("Gate 2c pre-seeded proposals")
    from src.analysis.gate2_runner import build_preseed_proposals

    proposals = build_preseed_proposals()
    assert len(proposals) == 3
    assert all(set(p) == set(proposals[0]) for p in proposals)
    assert all(v == 0.9 for v in proposals[0].values())
    assert all(v == 1.0 for v in proposals[1].values())
    assert all(v == 1.1 for v in proposals[2].values())
    print("  OK 0.9 / 1.0 / 1.1 pre-seeds generated for all perturbation dimensions")


def test_gate2c_separation_rules() -> None:
    _section("Gate 2c separation decision rules")
    from src.analysis.gate2_runner import diagnose_gate2c_outcome

    verdict = diagnose_gate2c_outcome(
        exp_a={"cluster_accepted": True, "cluster_attempts": 37},
        exp_b_acceptance_rate=0.5,
        exp_c_acceptance_rate=None,
    )
    assert verdict["label"] == "Hypothesis A confirmed"

    verdict = diagnose_gate2c_outcome(
        exp_a={"cluster_accepted": False, "cluster_attempts": 100},
        exp_b_acceptance_rate=0.5,
        exp_c_acceptance_rate=0.6,
    )
    assert verdict["label"] == "Hypothesis B confirmed"

    verdict = diagnose_gate2c_outcome(
        exp_a={"cluster_accepted": False, "cluster_attempts": 100},
        exp_b_acceptance_rate=0.5,
        exp_c_acceptance_rate=0.0,
    )
    assert verdict["label"] == "Hypothesis C confirmed"

    verdict = diagnose_gate2c_outcome(
        exp_a={"cluster_accepted": False, "cluster_attempts": 100},
        exp_b_acceptance_rate=0.2,
        exp_c_acceptance_rate=None,
    )
    assert verdict["label"] == "Harness drift"
    print("  OK separation rules map A/B/C/harness-drift correctly")


def main() -> int:
    failed = 0
    tests = [
        test_apply_aed2_multipliers,
        test_scale_inflow_nutrients_only,
        test_gate2_summary_builder,
        test_boa_seed_progression,
        test_gate2c_preseed_proposals,
        test_gate2c_separation_rules,
    ]
    for test in tests:
        try:
            test()
        except AssertionError as exc:
            failed += 1
            print(f"  FAIL {test.__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  ERROR {test.__name__}: {type(exc).__name__}: {exc}")
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
