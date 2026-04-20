# CyanoKR paper lifecycle checklist

Phase-gated progression through the CyanoKR paper, modelled on the
MAS `knowledge/core/paper-lifecycle-checklist.md` pattern. Each phase's
gate must be green before advancing. Current position:
**W2 entry gate (W1 complete; W2 PARTIAL — v0.9.7g ships thermal-skill table with honest RMSE/NSE target miss; remaining W2 items and W3 scope require user direction at 07:00 KST review)**.

---

## W0 — Pre-registration lock (gate: complete)

Commit `scripted_v1_preregistered` (558ea01) pins the pre-validation
state of `policies.py`, `orchestrator.py::scripted_baseline_decision`,
`scripted_sop.py`, `false_alarm_defence.py`, `perturbation_bounds.yaml`,
and `lakes_tier_A.yaml`. Any post-tag change to these files must be
flagged in the decision audit log (Defense #9 / #15). The tag is the
verifiable anchor for the paper's "git-tagged before validation" claim.

- [x] git init on project root
- [x] `.gitignore` separates tracked source from generated outputs
- [x] 100 paper files committed as W0 baseline
- [x] Tag `scripted_v1_preregistered` applied at commit 558ea01

## W1 — Infra complete (gate: complete)

- [x] Tier A five-lake YAML (`configs/lakes_tier_A.yaml`)
- [x] DEM-derived hypsography + bottom-area floor (`src/glm_runner/bathymetry.py`)
- [x] GEE loaders for S2 NDCI and MODIS/Landsat LST
- [x] ERA5 + KMA-AWS + K-water Mydam + NIER water-quality I/O stubs
- [x] KAAS policy classifier (two-consec + forecast single-shot + conservative-max combine)
- [x] Scripted decision tree `scripted_v1` and SOP transliteration `scripted_v2_sop`
- [x] 3DVAR-nudge DA control (`src/baselines/da_3dvar_nudge.py`)
- [x] Bayesian-optimization adaptive controller (`src/baselines/adaptive_boa.py`) with YAML-driven bounds
- [x] Ensemble-mode decisions + KS convergence diagnostic (`src/agent/ensemble.py`)
- [x] Physical-plausibility gate wired into scripted and LLM arms
- [x] 5 MCP servers (gee_chla, gee_lst, alert, log, glm)
- [x] Regression suite (10/10 passes)
- [x] W2 compute audit (1.3 s / 30-d AED2 run measured on Soyang)
- [x] Paper-plan and scope-lock docs (`PAPER_PLAN.md`, `SCOPE.md`)
- [x] Reference verification (`references.md` v0.2 + `references.bib` regenerated; ghost citations removed)
- [x] Table 1 KAAS event counts populated from public sources

## W2 — Real-forcing calibration (gate: **PARTIAL — target miss on thermal RMSE/NSE**)

Blocker resolved 2026-04-14: data.go.kr NIER subscription approved
(dataset 15118794); same ServiceKey drives K-water Mydam + NIER +
Forest Service.

- [~] ERA5 forcing ingest for all five lakes — Jun-Sep 2024 shipped in v0.9.7; full 2018-2024 deferred to W3 hindcast phase
- [x] K-water daily inflow/outflow CSVs wired to `glm_run` — WAMIS keyless path via 7-digit `damcd` working
- [x] NIER in-situ chl-a, TN, TP matchups assembled per lake — 25 in-reservoir B-code stations in `configs/nier_stations.yaml` v0.9.7
- [ ] Watershed-export empirical ±1σ — **UNBLOCKED but station selection pending** (see `communication/research/nier_inflow_smoke_test_20260415.md`; 2015-2019 historical API confirmed working, awaiting per-lake A-code station selection from PI)
- [ ] `make audit_bounds` returns exit 0 without `--allow-placeholder` — blocked on above
- [~] GLM + AED2 thermal calibration — v0.9.7-cluster Jun-Sep 2024 Landsat aggregate RMSE **3.91 °C** (target 2 °C miss), NSE > 0 at **2/5 lakes** (Andong 0.47, Soyang 0.27) vs target "NSE > 0.7" (miss at all 5). Physical-cluster acceptance rate (Soyang 100% → Andong 20%, Yongdam 30%) carried forward as explicit UQ in §4.1 + §5.5. Fresh-subprocess GLM draws on deep Korean reservoirs produce small-set-of-repeating T_final outcomes at current harness state (Gate 2e Branch A, Codex+Gemini APPROVED); direct mechanism attribution deferred to follow-on paper
- [ ] AED2 biogeochem recalibration per lake against NIER chl-a / TN / TP — W3 scope

## W3 — Hindcast + validation (gate: BLOCKED ON W2)

- [ ] 2018-2022 hindcast runs archived for every Tier A lake
- [ ] 2023-2024 validation runs (no hyper-parameter tuning)
- [ ] NDCI vs in-situ matchup validation per lake (RMSE, slope, fit table)
- [ ] Per-lake linear correction applied where |slope−1| > 0.15
- [ ] Audit log populated with `rerun_triggered`, `convergence_refine_needed`, `physical_plausibility_fail` flags at realistic rates

## W4 — Ablation + UQ sub-studies (gate: BLOCKED ON W3)

- [ ] Full four-arm ablation (LLM / `scripted_v1` / `scripted_v2_sop` / `adaptive_boa`) on matched (lake, date) decisions
- [ ] Paired bootstrap Δ-F1 and Δ-lead-time with 95 % CIs against each non-LLM arm
- [ ] Mixed-sign residual subset selection (`select_mixed_sign_residual_subset`) + LLM-vs-nudge head-to-head (§4.5)
- [ ] Reliability diagram + Brier score per arm (§4.4.1)
- [ ] One-month Daecheong N = 1000 UQ sub-study (§4.4.2); KS(500, 1000) p95 < 0.05 → N = 500 accepted
- [ ] LLM-backend battery across `CANONICAL_BACKENDS` (Claude Sonnet 4.6, Haiku 4.5, GPT-5.4, GPT-5.4 mini)
- [ ] Supplementary S3 KS distribution populated per arm
- [ ] Supplementary S5 N = 20 reasoning-trace sample published with scripted_v1 matched traces

## W5 — Submission-ready (gate: BLOCKED ON W4)

- [ ] Every `[NUM]` placeholder in Abstract / Introduction / Methods / Data / Results / Discussion filled by a one-shot pandoc-like pass
- [ ] `make figures` regenerates all 10 figures from source with no skipped panels
- [ ] `make test` returns 10/10 (or higher) on the post-W4 regression
- [ ] Full KNOWN_GAPS.md audit: every "SCAFFOLDED" entry now "EXECUTED" (or honestly admitted as future work)
- [ ] Codex + Gemini round-*N* verification on post-W4 draft; target Codex ≥ MINOR, Gemini attacks classified CLEAN/WEAKENED
- [ ] Cover-letter + response-to-reviewers outline

## Standing gates (apply at every phase)

- Regression `make test` must pass 13/13 before any commit that alters `src/agent/`, `src/baselines/`, or `configs/perturbation_bounds.yaml`
- No Korean characters in manuscript body, figures, `PAPER_PLAN.md`, `SCOPE.md`, `docs/`, `CHECKLIST.md`, or code released under Apache-2.0
- `make audit_bounds` must return 0 (or explicitly be invoked with `--allow-placeholder` and the rationale logged)
- `make audit_anchors` must return 0 CRITICAL (every backticked code reference in the defense log + manuscript must point to a real file/symbol; v0.7.8 institutional check)
- Every new defense added to `docs/REVIEWER_DEFENSES.md` must have either a TEXT_ONLY classification with justification, or a corresponding code test in `tests/test_regression.py`
- Paper-length discipline (Water Research target ~4000-5000 words body): compression pass before each new version bump
- Body text is prose; bullet / numbered lists reserved for algorithm specifications, table data, or Elsevier-required Highlights

## Current snapshot (2026-04-18 15:50)

- Manuscript version: **v0.9.9** (commit 6839a90); Soyang proof-of-concept + framework scope
- **SCOPE CHANGE (2026-04-18)**: 5-lake → Soyang-only quantitative biogeochem (HP C verdict); thermal remains 5-lake; 4-arm ablation → 2-arm thermal null finding (HP E verdict); all per-level F1 / KAAS alert claims deferred
- Codex+Gemini multi-round review: **APPROVED** (Round 6, on-disk state verified)
- Regression: **15/15 PASS** + **audit_anchors 0 CRITICAL**
- [NUM] placeholders in manuscript body: **0** (supplementary S3/S5 retain W4-deferred templates)
- Forbidden wording ("head-to-head", "robust four-arm ablation", etc.): **0 in body** (negation patterns in §4.4 prelude accepted as precedent)
- W2 gate: PARTIAL (unchanged — RMSE/NSE target miss, T_final repetition disclosed, AED2 calibration gap now primary blocker)
- **AED2 calibration gap (discovered 2026-04-18)**: Falling Creek defaults produce 3–30× chl-a overestimation at Chungju/Andong/Daecheong; Soyang passes (RMSE 2.66 mg/m³). Per-lake recal is follow-on scope.
- **Wrapper bug discovered + fixed (2026-04-18)**: glmpy sim.run() double-prepare + CSV int→float formatting crash. Fix: call run_glm() directly + preserve original formatting. After fix: Daecheong AED2 calibrated (rmax=0.40, chl-a 44→16), KAAS Warning 3-day lead time on 2024-08-14. Soyang perturbation also now works (1.24→12.60 at rmax=0.5). LLM-vs-BOA null finding was pre-fix → replication pending.
- LLM arm (2026-04-16): full 15/15 Soyang decisions, Claude Sonnet 4.6, null finding Δ=−0.045 °C vs BOA, provisional-pending-replication
- Live data streams verified 2026-04-14 → 2026-04-18: ERA5, K-water WAMIS, NIER water quality, KMA ASOS all operational
- GLM fresh-subprocess T_final behavior: small-set-of-repeating outcomes observed (Gate 2e Branch A, mechanism deferred)
