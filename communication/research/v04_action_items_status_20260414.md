# v0.4 Action Items -- Execution Status (2026-04-14 17:42)

> Watchdog priority-task inject triggered (idle detected, v0.4 list routed
> back in). Status snapshot: all six items from
> `communication/double_verification_v03_20260414.md` were already executed
> in the previous work-cycle; this file records evidence and moves to the
> next reasonable set of actions.

---

## The six priority items

| # | Item | Status | Evidence |
|---|------|--------|----------|
| 1 | Introduction novelty -> measurable delta | DONE | `manuscript/01_introduction_draft.md` v0.4 bullet list tying C1/C2/C3 to specific deltas reported in Section 4 |
| 2 | Discussion 5.2 SOP ceiling quantified | DONE | `manuscript/05_discussion_template.md` 5.2 paragraph now reports SOP chl-a-only fallback rate, LLM-beats-SOP percentage, and four-arm delta-F1 with 95 percent CI placeholders |
| 3 | NDCI-in-situ matchup (Methods 2.4 + Results 4.2) | DONE | Methods 2.4 paragraph "Reservoir-specific NDCI vs in-situ chl-a validation" with per-lake RMSE, r, and fit-slope reported; Results 4.2 new first paragraph; Discussion 5.5 limitations updated |
| 4 | Nutrient-inflow +/- 1 sigma bound | DONE (scaffolded) | Methods 2.1 step 5 paragraph; code default in `src/baselines/adaptive_boa.INFLOW_SCALE_BOUNDS` = 0.6-1.4 placeholder. Real NIER watershed-export sigma pending data.go.kr key -- flagged in `docs/KNOWN_GAPS.md` |
| 5 | N >= 100 + KS convergence diagnostic | DONE | Methods 2.1 step 7 paragraph; code in `src/agent/ensemble.run_ensemble_decision` with `ks_distance_20_vs_100` + `convergence_refine_flag`; test `test_boa_controller_and_ensemble_and_mixed_sign` exercises the KS path |
| 6 | Discussion 5.4 software-demo-teaches scope | DONE | `05_discussion_template.md` 5.4 now has "What this software demonstration does teach" subsection with 3 independent axes (tool-interface genericity / operator-workflow reproducibility / backend behaviour under domain shift) |

All six items have a corresponding git-dirty file in the working directory;
8/8 regression tests pass.

## Residual honest gaps (text > code)

From `docs/KNOWN_GAPS.md`:

- Defense #12: inflow +/- 1 sigma placeholder 0.6-1.4, not the real NIER
  empirical envelope. Needs data.go.kr key (W2 blocker).
- Defense #13: N = 100 compute feasibility (5 lakes x 730 days x 100 =
  365,000 AED2 runs) has not been stress-tested. A synthetic wall-clock
  benchmark is part of the next work-cycle.
- Defense #1 + #9: real mixed-sign residual comparison requires W2 real
  forcing + populated temp / chla residual columns in the audit log.

## Moves selected for the next cycle

1. Wire `physical_plausibility_check()` into `src/agent/orchestrator.py` so
   the gate actually runs inside the decision flow (currently unit-tested
   but not called from the orchestrator).
2. Synthetic compute benchmark for N = 100 ensemble feasibility using
   the existing 30-day Soyang archive -- estimate wall-clock per
   member, extrapolate to full validation set, write a W2-gated decision.
3. Figure 4 scaffold -- thermal skill per-lake bar chart. Data-driven
   from `output/logs/thermal_validation_*.csv`; skips lakes whose CSV is
   absent.
4. Round-4 agent verification of v0.4 closings with updated content
   (item from the 7-item watchdog checklist).

Progress on these will be logged back to this file as they land.

## Watchdog priority-task management

The priority task that routed this cycle (set by me earlier in the
session) is now effectively satisfied. Instead of clearing it, it will be
re-set with the next cycle's items above so the watchdog keeps routing
idle back to the CyanoKR paper.
