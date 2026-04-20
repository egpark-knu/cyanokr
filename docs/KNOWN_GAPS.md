# Known Gaps — honest self-audit (2026-04-18, v0.9.9 scope)

> Updated after Soyang-only scope restructure. Previous version (2026-04-14) retained in git history.

---

## Current paper scope

**1-lake proof-of-concept + framework contribution.** Soyang is the sole quantitatively validated lake for biogeochemistry. Thermal validation covers all 5 lakes. AED2 calibration gap (3–30× chl-a overestimation at 4 non-Soyang lakes) is the primary limitation and the primary scope expansion for follow-on.

## Defense classification status (v0.9.9)

| Defense | Classification | Notes |
|---------|---------------|-------|
| #1 LLM-mediated recalibration | **EXECUTED (Soyang thermal)** | 15/15 decisions, null finding Δ=−0.045°C vs BOA |
| #2 SOP-derived baseline | **SCAFFOLDED → DEFERRED** | Code exists (`scripted_sop.py`), F1 undefined at Soyang (zero events) |
| #3 Robustness → transferability | **TEXT_ONLY** | Cross-density deferred (single-lake scope) |
| #4 Citation accuracy | **EXECUTED** | references.bib regenerated |
| #5 False-alarm control | **SCAFFOLDED** | Code tested synthetically; zero-event Soyang = trivially correct |
| #6 Equifinality / forcing partition | **EXECUTED (thermal)** | perturbation_bounds.yaml LITERATURE + plausibility gate |
| #7 KAAS vs CyAN re-scoping | **TEXT_ONLY** | §5.4 Lake Erie porting |
| #8 Ensemble decisions | **SCAFFOLDED** | N=500 thermal at Soyang; multi-channel deferred |
| #9 Mixed-sign residual subset | **EXECUTED (thermal-only)** | 3 thermal mixed-sign dates at Soyang; biogeo deferred |
| #10 BOA 4th arm | **EXECUTED (Soyang)** | gate2_boa_matched_pair CSV + null finding |
| #11 Lake Erie porting | **TEXT_ONLY** | §5.4 framing |
| #12 Inflow ±1σ | **SCAFFOLDED, real sigma pending** | perturbation_bounds PLACEHOLDER; NIER A-code station selection needed |
| #13 Stratified N=20/500 + KS convergence | **SCAFFOLDED (thermal)** | Soyang thermal KS <0.05 on 15 dates; Daecheong N=1000 deferred |
| #14 Software-demo teaches | **TEXT_ONLY** | unchanged |

## Remaining gaps (v0.9.9)

| Gap | Severity | Status |
|-----|----------|--------|
| AED2 per-lake biogeochem recalibration | **CRITICAL** | Falling Creek defaults → 3–30× chl-a overestimation. Primary follow-on scope. |
| Full 2018-2024 hindcast | HIGH | Only Jun-Sep 2024 run. ERA5 2018-2023 not fetched. |
| KAAS F1 at Tier A lake | HIGH | Daecheong (n=11 events) requires calibrated AED2 first. |
| Multi-backend LLM battery | MED | Only Claude Sonnet 4.6 run; Haiku/GPT deferred. |
| Rebuilt-binary / independent-harness replication | MED | Promotes provisional → robust for Soyang results. |
| Per-date GEE LST → §4.5 3DVAR-nudge improvement | **EXECUTED** | nudge 14/15 thermal-only (negative finding). |
| NIER A-code inflow station selection | MED | Unblocked but PI input pending. |
| Figure generation scripts | MED | Fig 4 + Fig 5 exist; others textual. |
| Graphical Abstract | LOW | Not started. |
| Cover letter + response-to-reviewers outline | LOW | W5 scope. |

## [NUM] placeholder status

- **Manuscript body (§0/§1/§2/§4/§5): 0 remaining** — all filled with real numbers or explicit deferrals
- Supplementary S3/S5: retain W4-deferred [NUM] templates (by design)

## Implication

Paper is at **v0.9.9 proof-of-concept** state: internally consistent, zero body placeholders, honest scope limitations. Submittable to EMS / J.Hydrology as a framework paper. The "execution gap" (concept 8/10, execution 4/10) narrows to execution 6/10 with the scope-honest restructure — the framework is sound, the single-lake validation is clean, and the limitations are transparent.
