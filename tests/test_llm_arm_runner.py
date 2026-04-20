from __future__ import annotations

import pandas as pd


def test_llm_arm_output_schema_and_variant() -> None:
    from src.analysis.llm_arm_runner import (
        AGENT_VARIANT,
        MATCHED_PAIR_COLUMNS,
        SCOPE_BOUND,
        _parse_params,
        build_output_dataframe,
        build_summary_dataframe,
    )

    row = {
        "lake": "soyang",
        "agent_variant": AGENT_VARIANT,
        "decision_date": "2024-06-03",
        "iter": 1,
        "proposed_params_json": "{}",
        "inflow_scale": 1.0,
        "pre_residual": 0.2,
        "post_residual": 0.1,
        "delta": 0.1,
        "tool_calls_used": 1,
        "cluster_attempts": 1,
        "cluster_accepted": True,
        "bounds_violation": False,
        "placeholder_bounds_inherited": True,
        "bounds_meta_json": '{"aed2_status":"LITERATURE","inflow_status":"PLACEHOLDER"}',
        "scope_bound": SCOPE_BOUND,
    }

    df = build_output_dataframe([row])
    assert list(df.columns) == MATCHED_PAIR_COLUMNS
    assert set(df["agent_variant"].unique()) == {AGENT_VARIANT}
    assert set(df["scope_bound"].unique()) == {SCOPE_BOUND}

    summary = build_summary_dataframe(df)
    assert list(summary.columns) == [
        "lake",
        "n_rows",
        "mean_delta",
        "median_delta",
        "cluster_acceptance_rate",
        "fraction_improved",
        "bounds_violation_count",
        "scope_bound",
    ]
    assert summary.iloc[0]["scope_bound"] == SCOPE_BOUND

    wrapped = (
        '{"result":"prefix\\n<<CYANOKR_PROPOSAL_BEGIN>>\\n'
        '{\\"cyano_rmax_mult\\":1.0,\\"chloro_rmax_mult\\":1.1,\\"diatom_rmax_mult\\":0.9,'
        '\\"half_sat_N_mult\\":1.2,\\"half_sat_P_mult\\":1.3,\\"sedimentation_mult\\":1.4,'
        '\\"respiration_mult\\":0.8,\\"nutrient_inflow_mult\\":0.95}'
        '\\n<<CYANOKR_PROPOSAL_END>>"}'
    )
    params = _parse_params(wrapped)
    assert params is not None
    assert params["nutrient_inflow_mult"] == 0.95
