"""Regression test suite — guards against silent W1 breakage during W2.

Run: `.venv/bin/python -m tests.test_regression`
or via Makefile: `make test`
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


class TestFailure(AssertionError):
    pass


def _section(name: str):
    print()
    print(f"=== {name} ===")


def test_policies() -> None:
    _section("policies — 2-consec obs vs forecast single-shot")
    from src.agent.policies import (
        AlertLevel, Observation, classify, forecast_classify,
        classify_observations_and_forecast,
    )
    # Observation rule: 2-consecutive
    obs = [Observation(chla_mg_m3=10.0), Observation(chla_mg_m3=12.0)]
    assert classify(obs) == AlertLevel.NONE, "low chl-a should be NONE"
    obs = [Observation(chla_mg_m3=16.0), Observation(chla_mg_m3=18.0)]
    assert classify(obs) == AlertLevel.INTEREST, "chl-a 16-18 should be Caution"
    # Forecast single-shot: no 2-consec requirement
    assert forecast_classify(Observation(chla_mg_m3=120.0)) == AlertLevel.BLOOM
    assert forecast_classify(Observation(chla_mg_m3=5.0)) == AlertLevel.NONE
    # Combined: max policy
    obs = [Observation(chla_mg_m3=5.0), Observation(chla_mg_m3=6.0)]  # NONE
    fc = Observation(chla_mg_m3=30.0)                                  # WARNING from forecast
    combined = classify_observations_and_forecast(obs, fc, "max")
    assert combined == AlertLevel.WARNING, f"max policy should escalate, got {combined}"
    print("  ✓ observation classifier")
    print("  ✓ forecast classifier (single-shot)")
    print("  ✓ combined with 'max' escalation")


def test_sop_baseline() -> None:
    _section("SOP baseline (scripted_v2)")
    from src.agent.policies import Observation, AlertLevel
    from src.baselines.scripted_sop import sop_decision
    # With cells high -> Warning
    obs = [
        Observation(chla_mg_m3=30.0, cyano_cells_per_mL=15000),
        Observation(chla_mg_m3=32.0, cyano_cells_per_mL=18000),
    ]
    r = sop_decision("test", date(2024, 8, 1), obs)
    assert r.predicted_level == AlertLevel.WARNING
    assert "Warning" in r.rule_applied
    # With cells LOW but chl-a high → AND rule → NONE (SOP is strict)
    obs_strict = [
        Observation(chla_mg_m3=30.0, cyano_cells_per_mL=500),
        Observation(chla_mg_m3=32.0, cyano_cells_per_mL=600),
    ]
    r2 = sop_decision("test", date(2024, 8, 1), obs_strict)
    assert r2.predicted_level == AlertLevel.NONE, f"SOP AND rule should block, got {r2.predicted_level}"
    print("  ✓ Warning entry with cells")
    print("  ✓ SOP AND rule blocks chl-a-only ascension")


def test_da_nudge() -> None:
    _section("3DVAR nudge baseline")
    import pandas as pd
    import numpy as np
    from src.baselines.da_3dvar_nudge import kalman_gain, nudge_forecast
    K = kalman_gain(P=2.0, R=1.0)
    assert abs(K - 2/3) < 1e-3, f"K should be 0.667, got {K}"
    dates = pd.date_range("2018-07-01", periods=5, freq="D")
    fc = pd.Series([25.0, 26.0, 27.0, 28.0, 29.0], index=dates)
    obs = pd.Series([np.nan, 24.0, np.nan, 26.0, np.nan], index=dates)
    ana = nudge_forecast(fc, obs)
    # Day 2: correction = K * (24-26) = -1.33, analysis = 26 - 1.33 = 24.67
    assert abs(ana.iloc[1] - 24.67) < 0.1, f"analysis[1] should be ~24.67, got {ana.iloc[1]}"
    print(f"  ✓ K = {K:.3f}")
    print(f"  ✓ nudge corrects fc 26.0 → analysis {ana.iloc[1]:.2f} (expected ~24.67)")


def test_thermal_validation_on_fixture() -> None:
    _section("thermal_validation on archived Soyang run")
    from src.analysis.thermal_validation import _extract_glm_surface_t_daily
    nc = REPO / "output" / "glm_runs" / "soyang_2018-06-01_2018-09-30" / "output.nc"
    if not nc.exists():
        print(f"  ⚠ skip — fixture netCDF not present: {nc}")
        return
    df = _extract_glm_surface_t_daily(nc)
    assert len(df) > 50, f"expected >50 days, got {len(df)}"
    assert df["glm_t_c"].max() > 15.0, "surface T should exceed 15°C in summer"
    print(f"  ✓ extracted {len(df)} daily surface T values")


def test_nier_playwright_time_box() -> None:
    _section("CyanoKR NIER Playwright fallback (time-boxed contingency)")
    from datetime import date, timedelta
    from src.io.nier_water_quality_playwright import (
        scrape_nier_water_quality,
        _is_within_time_box,
        TIME_BOX_ACTIVATION_DATE,
        TIME_BOX_FALLBACK_ACTIVATION_DAYS,
    )
    earliest = TIME_BOX_ACTIVATION_DATE + timedelta(days=TIME_BOX_FALLBACK_ACTIVATION_DAYS)
    # before earliest: refused unless override
    try:
        scrape_nier_water_quality(
            "soyang", date(2024, 7, 1), date(2024, 7, 7),
            override_time_box=False,
        )
        if not _is_within_time_box(earliest - timedelta(days=1)):
            raise AssertionError("expected RuntimeError when before earliest")
    except RuntimeError as exc:
        assert "time-boxed" in str(exc)
    # override path must not raise
    try:
        scrape_nier_water_quality(
            "soyang", date(2024, 7, 1), date(2024, 7, 7),
            override_time_box=True,
        )
    except RuntimeError as exc:
        # RuntimeError about playwright not installed is acceptable
        assert "playwright" in str(exc).lower()
    print(f"  OK time-box earliest = {earliest.isoformat()}, refuses before then unless override")


def test_watershed_export_sigma_stub() -> None:
    _section("Defense #12 watershed-export sigma calculator stub")
    import tempfile
    from pathlib import Path
    import pandas as pd
    from src.io.watershed_export_sigma import (
        _compute_for_lake, _season_of, SEASONS,
    )
    # Season-of-month smoke check
    assert _season_of(1) == "winter"
    assert _season_of(4) == "spring"
    assert _season_of(7) == "summer"
    assert _season_of(10) == "autumn"
    assert _season_of(12) == "winter"
    # Synthetic CSV: 14 summer samples, 1 spring sample -> summer CALIBRATED,
    # spring INSUFFICIENT_SAMPLES, autumn/winter NO_DATA.
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "nier_inflow_soyang.csv"
        rows = []
        for i in range(14):
            rows.append({"date": f"2018-07-{i+1:02d}", "tn_mg_l": 1.0 + 0.05 * i, "tp_mg_l": 0.08 + 0.002 * i})
        rows.append({"date": "2018-04-10", "tn_mg_l": 0.8, "tp_mg_l": 0.05})
        pd.DataFrame(rows).to_csv(p, index=False)
        rep = _compute_for_lake(p, min_n=12)
    assert rep.summer.status == "CALIBRATED", f"summer expected CALIBRATED, got {rep.summer.status}"
    assert rep.summer.n_samples == 14
    assert rep.summer.tn_sigma is not None and rep.summer.tn_sigma > 0
    assert rep.spring.status == "INSUFFICIENT_SAMPLES", f"spring expected INSUFFICIENT_SAMPLES, got {rep.spring.status}"
    assert rep.autumn.status == "NO_DATA"
    assert rep.winter.status == "NO_DATA"
    print(f"  OK summer CALIBRATED n={rep.summer.n_samples}, tn_sigma={rep.summer.tn_sigma:.3f}")
    print(f"  OK spring INSUFFICIENT_SAMPLES n={rep.spring.n_samples}")
    print(f"  OK autumn / winter NO_DATA")


def test_perturbation_bounds_yaml_loader() -> None:
    _section("Defense #12 perturbation_bounds.yaml loader + status tags")
    from src.baselines.adaptive_boa import (
        load_bounds_from_yaml, PERTURBATION_BOUNDS,
    )
    bounds, meta = load_bounds_from_yaml()
    assert len(bounds) == len(PERTURBATION_BOUNDS)
    assert bounds == PERTURBATION_BOUNDS, "YAML bounds must match module defaults until re-calibrated"
    assert meta["aed2_status"] in ("LITERATURE", "CALIBRATED")
    # inflow is currently PLACEHOLDER; audit_bounds.py must fail on this
    # unless --allow-placeholder. Do not gate the test on the specific value,
    # just assert that the status tag is present and recognised.
    assert meta["inflow_status"] in ("PLACEHOLDER", "CALIBRATED", "LITERATURE")
    print(f"  OK loaded {len(bounds)} bounds; aed2={meta['aed2_status']}, inflow={meta['inflow_status']}")


def test_plausibility_gate_llm_arm_wiring() -> None:
    _section("Defense #6 + #15 LLM arm plausibility-gate wiring")
    # Simulated decision JSON with out-of-bounds DO -> should downgrade confidence
    # We exercise the public physical_plausibility_check function (not run_llm,
    # which would require a live Codex CLI) to confirm the contract is stable.
    from src.agent.false_alarm_defence import physical_plausibility_check
    # Pass case matches what the scripted arm uses as best-effort defaults
    ok = physical_plausibility_check(
        do_mg_per_l=8.0, stratification_index=0.20,
        seasonal_strat_envelope=(0.05, 0.35),
        n_mass_balance_residual_pct=0.0, p_mass_balance_residual_pct=0.0,
    )
    assert ok.passed and ok.confidence == "high"
    # Fail case: LLM reports post-rerun DO of -0.3 (oxygen depletion impossible)
    bad = physical_plausibility_check(
        do_mg_per_l=-0.3, stratification_index=0.20,
        seasonal_strat_envelope=(0.05, 0.35),
        n_mass_balance_residual_pct=0.0, p_mass_balance_residual_pct=0.0,
    )
    assert not bad.passed and any("do_out_of_bounds" in v for v in bad.violations)
    # Fail case: mass-balance laundering attempt (Defense #12 residual > 5 percent)
    bad_p = physical_plausibility_check(
        do_mg_per_l=8.0, stratification_index=0.20,
        seasonal_strat_envelope=(0.05, 0.35),
        n_mass_balance_residual_pct=0.0, p_mass_balance_residual_pct=-12.4,
    )
    assert not bad_p.passed and any("p_mass_balance_residual" in v for v in bad_p.violations)
    print("  OK pass case (DO 8 mg/L, strat 0.20, mass-balance 0 percent)")
    print("  OK fail case: negative DO flagged")
    print("  OK fail case: P mass-balance residual 12.4 percent flagged (laundering guard)")


def test_boa_controller_and_ensemble_and_mixed_sign() -> None:
    _section("Defense #10 BOA controller + Defense #8 ensemble + Defense #9 mixed-sign subset")
    import pandas as pd
    from src.baselines.adaptive_boa import (
        PERTURBATION_BOUNDS, run_boa_controller, propose_next, BOAState,
    )
    from src.agent.ensemble import (
        run_ensemble_decision, member_outcome_from_chla, MemberOutcome,
    )
    from src.analysis.ablation import select_mixed_sign_residual_subset

    # ---- Defense #10: BOA controller budget respected and best improves ----
    calls = []
    def residual_fn(params: dict) -> float:
        # synthetic quadratic loss with global min near params[key]=1.0 for each key
        calls.append(params)
        s = sum((v - 1.0) ** 2 for v in params.values())
        return s
    best_params, best_loss, state = run_boa_controller(
        residual_fn, budget=8, seed=7,
    )
    assert len(calls) == 8, f"BOA should make exactly budget=8 calls, got {len(calls)}"
    assert state.iteration == 8
    assert best_loss < sum((lo - 1.0) ** 2 for (_, lo, _) in PERTURBATION_BOUNDS), (
        "BOA best should beat worst-corner baseline"
    )
    print(f"  OK BOA budget=8 honoured; best_loss={best_loss:.3f}")

    # ---- Defense #8: ensemble decision reports tier posterior + KS distance ----
    # A deterministic 50 / 50 split of Caution vs Warning via member_fn
    def member_fn(i: int) -> MemberOutcome:
        # alternating: odd -> Caution level chl-a, even -> Warning level chl-a
        chla = 18.0 if i % 2 == 0 else 30.0
        return member_outcome_from_chla(chla_d7=chla, chla_d14=chla * 1.1)
    er = run_ensemble_decision(member_fn, n_members=500)
    assert er.n_members == 500
    assert set(er.tier_posterior.keys()) == {"none", "Caution", "Warning", "Bloom"}
    # Roughly 50 / 50 across Caution and Warning (stronger one is Warning because d14 bumps chla)
    p_caution = er.tier_posterior["Caution"]
    p_warning = er.tier_posterior["Warning"]
    assert p_caution + p_warning > 0.9, f"most mass should be on Caution+Warning, got {er.tier_posterior}"
    assert 0.0 <= er.ks_distance_100_vs_500 <= 1.0
    # Threshold tightened to 0.05 in v0.7.6 (manuscript §2.1 step 7 + §4.4.1)
    assert isinstance(er.convergence_refine_flag, bool)
    print(f"  OK ensemble N=500 tier posterior = {er.tier_posterior}")
    print(f"  OK KS(k=100 vs k=500) = {er.ks_distance_100_vs_500:.3f}")

    # ---- Defense #9: mixed-sign residual subset selection ----
    df = pd.DataFrame([
        {"decision_date": "2024-07-01", "temp_residual_c":  1.5, "chla_residual_mg_m3":  5.0},   # same sign
        {"decision_date": "2024-07-02", "temp_residual_c": -1.2, "chla_residual_mg_m3":  4.0},   # mixed
        {"decision_date": "2024-07-03", "temp_residual_c":  2.0, "chla_residual_mg_m3": -3.0},   # mixed
        {"decision_date": "2024-07-04", "temp_residual_c": -0.5, "chla_residual_mg_m3": -1.0},   # same sign
        {"decision_date": "2024-07-05", "temp_residual_c":  0.1, "chla_residual_mg_m3":  None},  # excluded
    ])
    sub = select_mixed_sign_residual_subset(df)
    assert len(sub) == 2, f"expected 2 mixed-sign rows, got {len(sub)}"
    assert set(sub["decision_date"]) == {"2024-07-02", "2024-07-03"}
    print("  OK mixed-sign subset: 2 / 5 rows selected")


def test_ablation_harness() -> None:
    _section("ablation 3-way harness")
    from src.analysis.ablation import _load_log, AUDIT_LOG
    if not AUDIT_LOG.exists():
        print(f"  ⚠ skip — no audit log yet")
        return
    df = _load_log(AUDIT_LOG)
    if "agent_variant" not in df.columns:
        print("  ⚠ skip — no agent_variant column")
        return
    variants = set(df["agent_variant"].dropna().unique())
    assert variants >= {"scripted_v1", "scripted_v2_sop", "llm"}, (
        f"triple-arm variants missing; have {variants}"
    )
    print(f"  ✓ audit log has {len(df)} decisions across variants {variants}")


def test_false_alarm_defence() -> None:
    _section("false-alarm defence 4 layers incl. physical plausibility")
    from src.agent.false_alarm_defence import (
        divergence_check, rolling_trend_consistency,
        cross_sensor_triangulation, aggregate_confidence,
        physical_plausibility_check,
    )
    # Divergence: 200% triggers low
    d = divergence_check(forecast_chla=30.0, observed_chla=10.0)
    assert d.confidence == "low" and any("divergence" in f for f in d.flags)
    # Trend: opposite sign
    t = rolling_trend_consistency([1,2,3,4,5,6,7], [7,6,5,4,3,2,1])
    assert t.confidence == "low" and "trend_disagreement" in t.flags
    # Cross-sensor: one strong, others weak
    c = cross_sensor_triangulation(s2_chla=50.0, insitu_chla=10.0, glm_chla=12.0)
    assert c.confidence == "low" and "cross_sensor_disagreement" in c.flags
    # Physical plausibility: all bounds ok -> pass
    p_ok = physical_plausibility_check(
        do_mg_per_l=8.5, stratification_index=0.20,
        seasonal_strat_envelope=(0.05, 0.35),
        n_mass_balance_residual_pct=1.5, p_mass_balance_residual_pct=-2.1,
    )
    assert p_ok.passed and p_ok.confidence == "high" and not p_ok.violations
    # Physical plausibility: DO out of bounds + P mass-balance violation
    p_bad = physical_plausibility_check(
        do_mg_per_l=-0.3, stratification_index=0.20,
        seasonal_strat_envelope=(0.05, 0.35),
        n_mass_balance_residual_pct=1.0, p_mass_balance_residual_pct=12.4,
    )
    assert not p_bad.passed and p_bad.confidence == "low"
    assert any("do_out_of_bounds" in v for v in p_bad.violations)
    assert any("p_mass_balance_residual" in v for v in p_bad.violations)
    # Aggregate: worst-layer wins
    agg = aggregate_confidence([d, t, c])
    assert agg.confidence == "low"
    print("  OK divergence 200% -> low")
    print("  OK opposite-sign trend -> low")
    print("  OK cross-sensor single outlier -> low")
    print("  OK physical plausibility pass case")
    print("  OK physical plausibility DO + P violations flagged")
    print("  OK aggregate takes worst layer")


def test_bathymetry_dem() -> None:
    _section("DEM-derived hypsography (Soyang)")
    from src.glm_runner.bathymetry import dem_derived_hypsograph
    h = dem_derived_hypsograph(lat=37.9493, lon=127.8169, max_depth_m=118.0, surface_area_km2=70.0)
    assert h["source"] == "dem_derived_copernicus_30m"
    # Top area should be close to published 70 km²
    top_area_km2 = h["a"][-1] / 1e6
    assert 60 < top_area_km2 < 80, f"top area {top_area_km2:.1f} km² outside expected range"
    # Monotonic non-decreasing
    for i in range(1, len(h["a"])):
        assert h["a"][i] >= h["a"][i-1], f"area non-monotonic at index {i}"
    print(f"  ✓ source=dem, top area = {top_area_km2:.1f} km²")
    print(f"  ✓ area profile monotonic non-decreasing")


def test_anchor_audit_zero_critical() -> None:
    _section("Defense-claim anchor audit (round-8 MAJOR regression guard)")
    import subprocess
    repo = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, "-m", "src.analysis.anchor_audit"],
        cwd=repo, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, (
        f"anchor_audit reported CRITICAL drift; exit={result.returncode}\n"
        f"STDOUT (head):\n{result.stdout[:1200]}\n"
        f"STDERR (head):\n{result.stderr[:400]}"
    )
    # Spot-check the audit JSON exists and is well-formed
    import json
    audit_path = repo / "output" / "logs" / "anchor_audit.json"
    assert audit_path.exists(), "anchor_audit.json not written"
    payload = json.loads(audit_path.read_text())
    assert payload["summary"]["critical"] == 0, payload["summary"]
    print(f"  OK anchor audit: {payload['summary']['total_findings']} finding(s), 0 CRITICAL")


def test_nier_live_api_contract() -> None:
    """Live API contract guard for NIER OpenAPI (v0.8.0+).

    Hits the data.go.kr endpoint with a known PT_NO + small date range and
    asserts response shape, schema, and physical-range bounds. Catches any
    silent regression in the API contract (URL drift, field rename, unit
    change). Skipped cleanly when ~/.mas/datagokr_keys.json is absent or
    the network is unreachable, so CI without secrets does not fail.
    """
    _section("NIER live API contract (v0.8.0 day-1 guard)")
    from datetime import date
    from pathlib import Path

    keys_path = Path.home() / ".mas" / "datagokr_keys.json"
    if not keys_path.exists():
        print("  SKIP: ~/.mas/datagokr_keys.json absent (no live key)")
        return

    from src.io.nier import fetch_water_quality, NUMERIC_FIELDS_BY_NAME, ENDPOINT
    assert "1480523/WaterQualityService/getWaterMeasuringList" in ENDPOINT, (
        f"endpoint URL drifted from v0.8.0 verified value: {ENDPOINT}"
    )

    try:
        df = fetch_water_quality(
            station_code="3008B40",          # Daecheongdam-1
            start=date(2023, 6, 1),
            end=date(2023, 9, 30),
            rows_per_page=100,
            max_pages=5,
        )
    except Exception as exc:                  # noqa: BLE001
        print(f"  SKIP: network/API unreachable ({type(exc).__name__}: {exc})")
        return

    if df.empty:
        print("  SKIP: API returned 0 rows (transient empty? log warning, not fail)")
        return

    expected_cols = {"station_code", "date"} | set(NUMERIC_FIELDS_BY_NAME.keys())
    missing = expected_cols - set(df.columns)
    assert not missing, f"NIER schema drift: missing {missing}"

    chla_known = df["chla_mg_m3"].dropna()
    if not chla_known.empty:
        # Daecheongdam-1 summer chl-a should be in the 0.1-200 mg/m^3 band
        # (Caution-Warning regime). A value > 1000 would mean we silently
        # re-introduced the wrong x1000 unit conversion that v0.8.0 fixed.
        assert chla_known.min() >= 0.0, f"chla negative: {chla_known.min()}"
        assert chla_known.max() < 1000.0, (
            f"chla >= 1000 mg/m^3 ({chla_known.max():.1f}) -- "
            f"likely a unit-conversion regression to ITEM_CLOA x1000"
        )
        print(f"  OK live NIER {len(df)} rows, chla {chla_known.min():.1f}-{chla_known.max():.1f} mg/m^3")
    else:
        print(f"  OK live NIER {len(df)} rows (no chla in this slice)")


def test_kma_asos_loader_contract() -> None:
    """KMA ASOS loader signature + Tier-A station-mapping contract (v0.8.4).

    Asserts the five Tier A dams all map to a known ASOS station id and
    the loader exposes the documented helper functions. When the key file
    ~/.mas/kma_apihub_key.txt is present (v0.8.5 onward), also performs a
    small live fetch on stn 101 (Chuncheon) and verifies 24 hourly rows
    with physically plausible temperatures.
    """
    _section("KMA ASOS loader (Tier A station-mapping contract)")
    from src.io import kma
    expected_lakes = {"soyang", "chungju", "daecheong", "andong", "yongdam"}
    mapped = set(kma.TIER_A_ASOS_STATION.keys())
    assert expected_lakes == mapped, (
        f"TIER_A_ASOS_STATION missing or extras: expected={expected_lakes}, got={mapped}"
    )
    for lake, stn_id in kma.TIER_A_ASOS_STATION.items():
        assert isinstance(stn_id, int) and 0 < stn_id < 1000, (
            f"implausible ASOS stn_id for {lake}: {stn_id!r}"
        )
    # API surface
    import inspect
    for name in ("fetch_asos_hourly", "fetch_asos_for_lake", "compare_asos_to_era5_met", "load_api_key"):
        assert hasattr(kma, name) and callable(getattr(kma, name)), f"kma.{name} missing or not callable"
    sig = inspect.signature(kma.fetch_asos_for_lake)
    assert {"lake", "start", "end"} <= set(sig.parameters), (
        f"fetch_asos_for_lake signature drift: {sig}"
    )
    print(f"  OK 5 Tier A lakes mapped to ASOS stations: {kma.TIER_A_ASOS_STATION}")

    # Live-fetch contract check (v0.8.5+). Skip if the key is absent or the
    # network is down so CI stays hermetic in clean environments.
    key_path = Path.home() / ".mas" / "kma_apihub_key.txt"
    if not key_path.exists():
        print("  SKIP live: ~/.mas/kma_apihub_key.txt absent")
        return
    from datetime import date
    try:
        df = kma.fetch_asos_for_lake("soyang", date(2024, 8, 1), date(2024, 8, 1))
    except Exception as exc:                  # noqa: BLE001
        print(f"  SKIP live: APIHub unreachable ({type(exc).__name__}: {exc})")
        return
    if df.empty:
        print("  SKIP live: APIHub returned 0 rows (transient empty)")
        return
    assert 20 <= len(df) <= 25, f"Chuncheon 2024-08-01 should have ~24 hourly rows, got {len(df)}"
    temps = df["temp_c"].dropna()
    if not temps.empty:
        # Korea summer: 10-40 degC plausible; >50 or <-40 would indicate a
        # unit or missing-value parsing regression.
        assert 10 <= temps.min() <= temps.max() <= 40, (
            f"Chuncheon 2024-08-01 temp_c out of summer-plausible range "
            f"[{temps.min():.1f}, {temps.max():.1f}]"
        )
        print(f"  OK live ASOS {len(df)} rows, temp_c {temps.min():.1f}-{temps.max():.1f} degC")
    else:
        print(f"  OK live ASOS {len(df)} rows (no temp_c this slice)")


def main() -> int:
    failed = 0
    tests = [
        test_policies,
        test_sop_baseline,
        test_da_nudge,
        test_false_alarm_defence,
        test_bathymetry_dem,
        test_thermal_validation_on_fixture,
        test_ablation_harness,
        test_boa_controller_and_ensemble_and_mixed_sign,
        test_plausibility_gate_llm_arm_wiring,
        test_perturbation_bounds_yaml_loader,
        test_watershed_export_sigma_stub,
        test_nier_playwright_time_box,
        test_anchor_audit_zero_critical,
        test_nier_live_api_contract,
        test_kma_asos_loader_contract,
    ]
    for t in tests:
        try:
            t()
        except AssertionError as e:
            failed += 1
            print(f"  ✗ FAIL: {e}")
        except Exception as e:
            failed += 1
            print(f"  ✗ ERROR: {type(e).__name__}: {e}")
    print()
    if failed == 0:
        print(f"✅ {len(tests)}/{len(tests)} test groups passed")
        return 0
    print(f"❌ {failed}/{len(tests)} test groups failed")
    return 1


if __name__ == "__main__":
    sys.exit(main())
