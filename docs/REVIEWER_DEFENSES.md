# Reviewer Defenses — Devil's-Advocate Integration Log

> 2026-04-14 post-session. Three fatal-flaw concerns from simulated
> Water Research reviewer (manuscript-writer human-proxy). All three are now
> addressed in SCOPE v3.3 + manuscript drafts. This file records the
> before/after so the defenses survive future edits.

---

## Defense #1 — Physics-in-loop ≠ DA; over-claim withdrawn

**Attack**: *"This is a thresholded rerun wrapper, not 'physics-in-the-loop.' True closed-loop integration means state updating (EnKF, particle filter, 4D-Var). Hipsey's own group (Huang et al.) already coupled GLM with EnKF a decade ago. The novelty claim collapses on inspection."*

**Before (v3.2)**: "Closed-loop physics-in-the-agent-loop. Placing the LLM *inside* the physics iteration is novel anywhere, not just Korea."

**After (v3.3)**: Renamed contribution (1) to **"LLM-mediated adaptive recalibration"**. Explicitly differentiates from Baracchini 2020, Huang 2019, Bruce 2018. Adds a **classical 3DVAR-nudge DA baseline** so LLM-mediated adaptation is measured, not claimed.

**Evidence line**: Methods will add a classical-DA comparison run; δ-skill vs DA goes into ablation results.

## Defense #2 — Ablation blinding + SOP baseline

**Attack**: *"A 'fixed decision tree' built by the same authors who designed the LLM prompts is not a credible control. The ablation answers whether the authors wrote a good tree, not whether the LLM adds value."*

**Before (v3.2)**: "LLM-vs-scripted ablation. Two drivers."

**After (v3.3)**: **Three** drivers —
  (a) LLM agent
  (b) Pre-registered scripted decision tree (commit-timestamped before 2023–2024 validation)
  (c) SOP-derived scripted baseline from NIER/K-water KAAS operator manual

Implementation requirement added to W2 task list:
- `scripted_v1_preregistered/` directory locked with `git tag` before any 2023-2024 LLM run
- `scripted_v2_sop/` populated by transliterating the published operator manual into decision tree

## Defense #3 — Transferability language de-inflated; event counts up front

**Attack**: *"You cannot evaluate 7-day lead time against ground truth sampled monthly. All five lakes are K-water-operated temperate reservoirs on the same peninsula under the same regulatory regime; that is not transferability, it is replication."*

**Before (v3.2)**: "Transferability tested Soyang (data-rich) → Yongdam (data-sparse)."

**After (v3.3)**:
- Within-test-bed experiment renamed **"robustness across instrumentation density"** (truthful)
- Introduction now states we only compute 7-day lead-time where cadence permits; sparse sites go to case-study panel
- **Genuine transferability** moved to Discussion section as out-of-regime public-data case study on Lake Erie or Taihu
- Table 1 gets a new column: `n_events_2018_2024` per lake × alert level; lakes with n<5 are flagged and excluded from headline F1

## Defense #4 — Citation accuracy (added 2026-04-14 15:45)

**Attack vector**: Mis-attribution of EnKF+GLM to Baracchini et al. 2020, which is actually a 3D Delft3D-FLOW + EnKF study on Lake Geneva, not GLM.

**Before**: SCOPE, Intro, da_3dvar_nudge.py docstring all cited Baracchini 2020 as the canonical GLM-EnKF reference.

**After**: Corrected to **Thomas et al. 2020 WRR (10.1029/2019WR026138)** — the FLARE GLM+EnKF system at Falling Creek Reservoir. Baracchini 2020 retained as separate citation for "3D Delft3D+EnKF" context. `manuscript/references.md` flags both entries with explicit clarifying notes.

**Why this matters**: if the reviewer is a lake-modeling specialist, catching this mis-attribution in one read would derail the paper's "differentiate from DA" argument at its most critical step.

## Defense #5 — Multi-layer false-alarm control (added 2026-04-14 15:15)

**Attack vector**: "How do you avoid false alarms? Alert systems notorious for over-warning destroy user trust."

**Resolution**: Methods §2.7 enumerates six mechanisms (2-consec rule, SOP AND rule, divergence flag, agent rerun, rolling trend, cross-sensor triangulation). Mechanisms 3, 5, 6 are backed by `src/agent/false_alarm_defence.py` with unit tests in `tests/test_regression.py::test_false_alarm_defence`. 7/7 regression green.

**Defensibility**: If the reviewer asks "do you actually do this or just claim it?", answer = `make test` demonstrates each layer's behavior on synthetic cases.

## Defense #6 -- Equifinality / forcing compensation (added 2026-04-14 17:00 after Gemini devil round 2)

**Attack vector** (see `communication/gemini_devil_critique_20260414.md`): *"The LLM agent can perturb meteorological forcings (wind, T, radiation) to minimize chl-a residuals. Classic Beven 2001 equifinality -- right answer for wrong physical reasons. In a true forecast, forcings are exogenous inputs from weather models; post-hoc tuning is scientifically invalid and makes the lead-time curves deceptive."*

**Before**: Methods Section 2.1 allowed the agent to "select which forcing variable to perturb and re-run the simulation."

**After** (to be applied in Methods v0.3):
- **Perturbation-space partition** in Methods Section 2.1 step 5:
  * Meteorological forcings are **exogenous** and **NOT** tunable. They are fixed at ERA5 / KMA-AWS values.
  * Perturbation is restricted to **(i) ecologically-bounded AED2 biogeochemical parameters** (Microcystis / diatom max growth rate, half-saturation constants, sedimentation rates) within Bayesian priors, and **(ii) nutrient-inflow concentration scaling** (to cover unmodeled NIER load uncertainty).
- **Physical-plausibility gate**: every post-rerun state must pass bounds checks (0 <= DO <= 20 mg/L; stratification index within seasonal envelope; nutrient mass-balance closure within +/-5 percent). Violations trigger a rollback to the pre-rerun state plus a divergence flag.
- **Evidence line**: `src/agent/false_alarm_defence.py::physical_plausibility_check()` (W2) with unit test in `tests/test_regression.py::test_physical_plausibility_gate`.

## Defense #7 -- Ecological incommensurability KAAS vs CyAN (added 2026-04-14 17:00)

**Attack vector** (Gemini devil round 2): *"KAAS is cell-count-heavy for deep stratified reservoirs; Lake Erie's Western Basin is shallow and polymictic, dominated by CI / biomass. The Lake Erie 'feasibility' case shows the framework's I/O, not its biological portability."*

**Before**: Section 5.4 stated "framework detects the 2019 western-basin bloom at the 'High' tier."

**After** (to be applied in Discussion v0.3):
- Section 5.4 explicitly re-scoped as a **framework-I/O feasibility test**, not a biological-equivalence test.
- Claim restricted to: "the agent can swap the KAAS taxonomy module for a CyAN-tier module and run end-to-end on public-API Lake Erie data." The paper does **not** claim that KAAS-trained reasoning generalizes to polymictic systems.
- Biological portability (retraining the agent's decision prompt on CyAN-tier plus polymictic dynamics) is scoped as future work in the final paragraph of Section 5.4.

## Defense #8 -- Error covariance and UQ (added 2026-04-14 17:00)

**Attack vector** (Gemini devil round 2): *"Unlike 3DVAR-nudge which has a mathematical framework for state estimation, the LLM's pick-a-variable heuristic has no error covariance matrix. No UQ; no ensemble spread. Output is a single unvalidated point estimate."*

**Resolution**:
- **Ensemble-mode decisions**: every agent decision generates *N* = 20 recalibrated runs with perturbed AED2 parameter draws from the priors used in Defense #6. Reported outputs are (i) posterior mean chl-a, (ii) 5th-95th percentile envelope, (iii) decision-level *probability* per KAAS tier (not a point-estimate tier).
- **Comparability to 3DVAR-nudge**: the nudge baseline is run with the same *N* draws of observation noise; both variants produce a distribution. `ablation.compute_f1_and_lead_time()` takes the median-probability tier as the point estimate and also reports the probability bands.
- **Implementation**: `src/agent/ensemble.py::run_ensemble_decision()` (W2). Paper Section 4.4 gains a "probability-of-tier" subsection and a reliability-diagram panel in Figure 8C.

## Defense #9 -- Novelty vs FLARE parameter DA (added 2026-04-14 17:00 after Codex reviewer-2)

**Attack vector** (see `communication/codex_reviewer_critique_20260414.md` Section 1): *"FLARE already used GLM with daily EnKF updates of both states and selected parameters. The delta here is a controller heuristic, not a new scientific class of model-observation coupling."*

**Before**: Introduction framed C1 as "the choice of *what* to re-fit is made by natural-language reasoning over tool outputs, not by a pre-specified cost functional."

**After** (Introduction v0.3):
- Reframe C1 as **an operational LLM-controller layered on top of a physics-based DA system**, not a replacement for DA.
- Add a concrete, pre-specified failure mode of scalar-gain DA where the controller is expected to win: *mixed-sign multi-channel residuals* (surface T low while chl-a high). Show this is a well-defined decision problem where a single Kalman gain cannot satisfy all channels, and a classifier-over-tool-outputs can.
- Report head-to-head LLM-vs-EnKF (not just 3DVAR-nudge) on the *mixed-sign residual* subset as the paper's quantitative headline for C1.

## Defense #10 -- SOP is a low-ceiling baseline (added 2026-04-14 17:00 after Codex reviewer-2)

**Attack vector** (Codex reviewer-2 Section 2): *"A transliterated SOP is a low-ceiling rule system that lacks the model-based look-ahead the LLM arm is allowed to use. Comparison is vulnerable to 'baseline constrained to lose by construction.'"*

**Before**: Triple-arm ablation with (a) LLM, (b) pre-reg scripted, (c) SOP-derived.

**After** (Methods Section 2.3): add a **fourth arm** with the same physics-tool budget as the LLM but driven by a **non-LLM adaptive controller** -- Bayesian optimization over the same perturbation space, or a rule search, or a human-operator replay (a KAAS expert's retrospective decisions on the same data, collected separately).
- Arm (d) shares the LLM arm's model-based look-ahead; it differs only in the controller substrate (optimization vs LLM reasoning). Δ-F1 of LLM vs (d) is the *fair* contribution isolator.
- SOP arm remains as the regulator-fidelity floor; pre-reg scripted remains as a blinding control.

## Defense #11 -- Lake Erie "applied unchanged" is a lie (added 2026-04-14 17:00 after Codex reviewer-2)

**Attack vector** (Codex reviewer-2 Section 3 + 4): *"The Lake Erie section says the framework was 'applied unchanged' while requiring new loaders, new lake config, and a swapped taxonomy. Weakest sentence: '[the Lake Erie case] refutes only the objection that the test-bed constitutes replication rather than transferability.'"*

**Before**: Section 5.4 said "Applied unchanged to Lake Erie..." and claimed the case refuted the replication objection.

**After** (Discussion v0.3):
- Delete "applied unchanged".
- Re-label Section 5.4 as **"Framework porting demonstration"**, not transferability demonstration.
- Explicit scope: "Porting required a new I/O loader (NOAA + USGS), a new lake config, and a taxonomy module swap (KAAS -> CyAN). No agent-prompt retuning was performed. The demonstration therefore tests **framework I/O portability under author porting**, not transferability."
- Delete the "refutes only the objection" sentence entirely.
- Transferability is explicitly named as future work.

## Missing items surfaced by Codex reviewer-2 (to be addressed before submission)

- Reservoir-specific Sentinel-2 NDCI validation against in-situ chl-a (Tier A lakes where in-situ is dense)
- Event-count / class-balance table per lake and alert level (without this, F1 is uninterpretable)
- Calibration identifiability + uncertainty treatment for AED2 parameters
- Reproducibility protocol for the LLM arm:
  * fixed model version (frozen model IDs from `CANONICAL_BACKENDS`)
  * prompt lock (git-tagged prompts)
  * determinism policy (seed where possible; temperature 0)
  * retry policy (max 1 retry on tool failure)
  * tool-call budget per decision
  * backend sensitivity results from Section V-F.4
- Real external validation beyond one author-ported case study (long-term: seek collaborator-run external site)

## Follow-up todos

- [x] Before starting 2023-2024 validation runs: commit & tag `scripted_v1_preregistered` (commit 558ea01 on 2026-04-14 18:15 KST; tag applied to W0 baseline of policies / orchestrator / scripted_sop / false_alarm_defence / perturbation_bounds / lakes_tier_A)
- [ ] Transliterate NIER KAAS SOP into `scripted_v2_sop`
- [x] Add `src/baselines/da_3dvar_nudge.py` classical nudging implementation (done v0.3; tested in `test_da_nudge`)
- [ ] Table 1 expansion: `n_events` column **scaffold added with [NUM] placeholders** in `manuscript/03_data_section_draft.md` Section 3.7 v0.5; real numbers blocked on KAAS-archive scrape
- [x] Discussion draft: out-of-regime case study plan (Lake Erie) -- Section 5.4 v0.4
- [ ] Update Figures 6-10 plan to split "headline lakes" (n>=5) from "case-study lakes" (Figure 6 scaffold supports split; real split blocked on event-count data)
- [x] **W2 (Defense #6)**: partition perturbation space in Methods Section 2.1 (v0.4 step 5); `physical_plausibility_check()` in `src/agent/false_alarm_defence.py` + test_false_alarm_defence + wired into both scripted and LLM arms
- [x] **W2 (Defense #7)**: re-scope Discussion Section 5.4 framing (v0.4) + biological-portability-as-future-work closer (v0.4)
- [x] **W2 (Defense #8)**: `src/agent/ensemble.py::run_ensemble_decision` with KS(20/100) convergence diagnostic + test_boa_controller_and_ensemble_and_mixed_sign; reliability-diagram block reported in manuscript/04_results_template.md Section 4.4.1
- [x] **W2 (Defense #9)**: pre-specified mixed-sign-residual subset via `src.analysis.ablation.select_mixed_sign_residual_subset` + test; Methods 2.3 cites the pre-registered threshold
- [x] **W2 (Defense #10)**: non-LLM adaptive-controller arm via `src/baselines/adaptive_boa.py::run_boa_controller` + tests; Methods 2.3 arm (iv); Results 4.4 delta_F1(LLM vs BOA) headline
- [x] **W2 (Defense #11)**: "applied unchanged" phrasing removed; Section 5.4 re-labelled "Framework porting demonstration" (v0.4) + "software-demo teaches" subsection with 3 axes (v0.4)
- [x] **W2**: reservoir-specific NDCI-vs-in-situ validation: Methods 2.4 + Results 4.2 v0.4 paragraphs with per-lake slope correction (real data blocked on W2 in-situ matchups)
- [x] **W2**: reproducibility protocol box in Methods 2.8 (v0.3) with `CANONICAL_BACKENDS` frozen model IDs, prompt lock, determinism, retry, tool-budget

## Defense #15 -- Pre-registered KS refinement criterion (added 2026-04-14 17:52 after Gemini round 4)

**Attack vector**: *"The stratified ensemble approach creates a deceptive hybrid reliability metric. If the KS-test trigger is used to selectively refine only subsets that show poor initial results, the authors are performing UQ-hacking."*

**Resolution (v0.7.6 reframe; threshold and ensemble sizes consolidated)**:
- The KS(k=100 vs k=500) > 0.05 trigger is committed and **git-tagged before the 2023-2024 validation window** along with the pre-registered scripted tree. No retroactive threshold tuning.
- The trigger is applied **symmetrically across the two arms that produce non-degenerate ensembles** (LLM, adaptive_boa) on every decision that qualifies for stratification. The two scripted arms are deterministic single-decision producers and structurally cannot be subjected to the same KS audit; they are reported as "deterministic; KS not applicable" rather than synthesised into a degenerate KS = 0 row (Codex round-8 fix).
- The audit log records the KS value for every probabilistic-arm decision, not only refined ones; Supplementary Material S3 publishes the full KS distribution histogram per probabilistic arm so readers can inspect the refinement asymmetry (or absence of it) directly.
- `src/agent/ensemble.EnsembleResult.ks_distance_100_vs_500` is populated for every probabilistic-arm decision; Results 4.4.1 reports the total fraction of decisions with KS > 0.05, split by arm.

## Defense #16 -- "Dumb optimizer" alternative is the BOA arm (added 2026-04-14 17:52 after Gemini round 4)

**Attack vector**: *"Replace the LLM with a standard Bayesian Optimization or EnKF using the exact same +/- 1 sigma bounds. If these classical non-agentic methods yield similar performance, the 'LLM reasoning' is redundant hype-ware."*

**Resolution**:
- The fourth ablation arm (Defense #10) is exactly this classical adaptive controller: Bayesian optimization over the same perturbation space and tool budget. `src/baselines/adaptive_boa.py` implements it; `run_boa_controller()` drives it.
- Paper Result 4.4 explicitly states the null-finding acceptability: if delta_F1 (LLM vs BOA) is consistent with zero under the paired bootstrap, we report that as a null finding, not hide it. The LLM contribution claim **stands or falls** on that delta, not on framing.
- Methods 2.3 arm (iv) and the paper's quantitative C3 are therefore a hypothesis test, not a strawman comparison.

## Defense #17 -- Negligence of speed (added 2026-04-14 18:22 after Gemini round 5)

**Attack vector** (Gemini round 5): *"If N=100 Monte Carlo takes only a few seconds, a statistically defensible N=1000 across the entire validation period would cost 'less than an hour'. The authors are voluntarily choosing statistical inadequacy (N=20/100) when the cost of rigour is negligible -- academic negligence."*

**Factual correction**: Gemini's "less than an hour" conflates single-decision cost with full-set cost. At the paper's 104-day window with ~9 s per AED2 run (not the 30-day headline figure), the full-set N=1000 takes 5 lakes x 730 days x 1000 x 9 s = ~32.85 M s = ~380 days serial, ~24 days on 16-core. Not one hour.

**Structural response (v0.6)**:

- Stratified-subset N bumped from 100 to **500** in Methods 2.1 step 7 and `src/agent/ensemble.run_ensemble_decision` defaults. At 4-core parallel: tier-transition subset ~9.5 days (was ~1.9 days); mixed-sign subset ~5 days (was ~1 day). Both still fit a single-month revision cycle.
- KS convergence threshold tightened from 0.1 to **0.05** at the new N=500 boundary.
- Baseline (non-stratified) N=20 retained because the lead-time curve does not require fine tier-probability resolution -- the full 3,650 decisions are driven by the deterministic mean forecast, ensemble spread is reported only on stratified subsets.
- `src/analysis/ensemble_compute_audit.py` updated extrapolation note to reject the "N=1000 is free" framing explicitly.

**Honest residual**: The GLUE / MCMC literature uses N > 1000. At N = 500 we are at half that threshold. We do not claim full MCMC posterior identification; we claim "empirical tier-probability posterior sufficient for operational decision support in a Water Research DSS paper," and we expose the full KS distribution in Supplementary S3 so any reviewer who wants to judge Monte Carlo sufficiency can do so from raw evidence.

## Defense #18 -- "How is this different from a well-engineered workflow?" (added 2026-04-14 18:20 per user question)

**Attack vector**: *"Everything the agent does -- call Sentinel-2, run GLM, look up NIER, classify against KAAS, log -- could be implemented as a deterministic Python workflow. Why does it need an LLM?"*

**Response** (now lives in manuscript Discussion 5.1.1):

A deterministic workflow commits at design time to a fixed tool DAG, fixed conflict-resolution rule, fixed rerun trigger, fixed structured output. A hand-authored rule tree can match the LLM on well-characterized regimes -- which is exactly what `scripted_v1` is designed to test. The LLM's claimed value is on regimes the rule engineer *cannot anticipate*, and four measurable contributions support that claim:

1. **Ambiguous evidence weighting** -- quantified on the pre-registered mixed-sign residual subset (Methods 2.3 / Results 4.5).
2. **Novel-divergence classification** -- measured by counting `divergence_flags` that fall *outside* the pre-registered flag vocabulary and whose inclusion changed the final tier assignment. A deterministic pipeline cannot emit a novel flag type by construction.
3. **Natural-language auditable justification** -- `justification_en` on every decision is a reasoning trace; Supplementary S5 publishes N = 20 randomly-sampled traces for direct reviewer inspection.
4. **Ad-hoc tool composition** -- measured by per-decision tool-call order entropy. A deterministic workflow has zero entropy on a given class; the LLM's entropy is non-zero and should correlate with residual pattern.

**Empirical answer**: the four-arm ablation (Methods 2.3 arm iv) is exactly the "well-engineered workflow": Bayesian-optimization adaptive controller, same tool budget, same perturbation space, same plausibility gate. `delta-F1(LLM vs adaptive_BOA)` in Results 4.4 is the measurable value of "LLM reasoning over deterministic workflow", with Defense #16's null-finding pre-commitment attached.

**Status**: a dedicated subsection (5.1.1) has been added to Discussion v0.6.2. The empirical measurement awaits full validation run.

## Defense #19 -- Black-Box Aggregator (added 2026-04-14 19:05 after Gemini round 7)

**Attack vector**: *"Compression of the aggregate-policy mechanism into a single prose clause ('collapses the four layers into the most cautious verdict via `aggregate_confidence`') turns the aggregator into a black box. A reviewer can argue the system is a pessimistic ensemble heuristic defaulting to worst-case -- not actual LLM reasoning -- and call the AI label hype-ware."*

**Response**:
- Methods 2.7 v0.7.3 now states the aggregator's explicit rule: **minimum confidence over the five layers**, i.e. worst-layer-wins. This is not a weighting network, not a learned model — it is an auditable one-line policy.
- Every triggering layer and the specific flag it raised is preserved in the decision audit log (`output/logs/agent_decisions.jsonl` `divergence_flags` field). The aggregator's decision can be reconstructed from the log entry alone, and Supplementary S3 will publish the per-decision layer-firing record.
- `tests/test_regression.py::test_false_alarm_defence` asserts the worst-layer-wins contract on synthetic inputs (`aggregate` takes the minimum of `{high, medium, low}`), so the aggregator cannot silently change behaviour.
- The LLM arm's contribution does not live in the aggregator (a shared-policy component) but in *what the individual layers flag*: the LLM decides which tool to skip, which residual to weight, which novel divergence pattern to emit as a flag. These LLM-specific decisions are measured by Δ-F1(LLM vs `adaptive_boa`) in §4.4, the reasoning traces in Supplementary S5, and the tool-call entropy metric referenced in Defense #18.

## Residual concerns still open after round 4 / 5

- **Impact collapse (Gemini #3)**: Lake Erie "software demo" framing. Accepted in part. The paper does not claim biological transferability; we argue the three axes the Erie case does teach (tool-interface genericity, operator-workflow reproducibility, backend robustness under domain shift) are scientific contributions for an agent-based environmental DSS paper. A reviewer who rejects this framing on "infrastructure engineering" grounds cannot be appeased without executing a biologically-retrained Erie run, which is future work.
- **Event-count sufficiency (Codex #5)**: still absent pending ground-truth CSV populate. Table 1 will gain an `n_events_2018_2024` column and a `class_balance_note` cell once the data is in.
