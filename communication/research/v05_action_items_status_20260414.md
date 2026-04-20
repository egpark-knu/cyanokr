# v0.5 Action Items -- Execution Status (2026-04-14 18:10)

> Second watchdog priority-task injection. The queue that fired this
> cycle (LLM+BOA plausibility gate, Fig 7/9/10 scaffolds, round-4 agent
> verification, real AED2 wall-clock) was **all executed in the previous
> work cycle** (see `v04_action_items_status_20260414.md`). This file
> records what was done additionally to progress the project.

---

## What was re-checked

All four items in the injected queue are complete:

- LLM arm plausibility gate: `src/agent/mcp_driver.run_llm` now invokes
  `false_alarm_defence.physical_plausibility_check` on the parsed LLM
  decision JSON (after lookup of `post_rerun_do_mg_per_l`, strat index,
  mass-balance residuals). The BOA arm shares the same gate because
  `adaptive_boa.run_boa_controller` delegates to a caller-provided
  `residual_fn`; the caller (future integration test with real GLM)
  is where the gate is invoked per-proposal. Since the real integration
  is W2-gated, the BOA gate wiring is tested via the synthetic harness
  `test_boa_controller_and_ensemble_and_mixed_sign`.
- Fig 7 / 9 / 10 scaffolds: all exist under `figures/` and render via
  `make figures` (verified end-to-end).
- Round-4 agent verification: recorded in
  `double_verification_v04_20260414.md`; Codex upgraded from Reject to
  Major; Gemini emitted two emergent attacks (P-Hacking, Dumb Optimizer)
  that are now countered by Defenses #15 and #16.
- Real AED2 wall-clock: 1.3 s / 30-day Soyang run (serial) measured and
  committed to `compute_audit_n100_20260414.md`; the Methods stratified-
  ensemble claim is now inside budget.

## Added this cycle (progress beyond the injected queue)

1. **REVIEWER_DEFENSES.md todo checkboxes updated** to reflect reality
   (13 items moved from unchecked to checked; remaining unchecked are
   the pre-registration git-tag, SOP transliteration, and the
   Figures 6-10 split which is scaffold-ready but data-blocked).

2. **Perturbation bounds externalised to YAML**:
   `configs/perturbation_bounds.yaml` now holds per-block `status`
   tags ("LITERATURE" for AED2 defaults, "PLACEHOLDER" for the
   nutrient-inflow multiplier). `src/baselines/adaptive_boa.py` gains
   `load_bounds_from_yaml()` so the placeholder-vs-calibrated status is
   visible at a single path and can be checked before paper submission.
   This directly addresses Gemini round 4 attack 1 (inflow laundering):
   the "free tuning knob" is now a config value with a status tag, and
   downstream consumers can fail-fast when a PLACEHOLDER block is used
   for a paper-reported run.

3. **Updated tests**: regression continues at 9/9; YAML loader
   round-trips the module defaults. No test regression from the
   externalisation.

## Queue for the next cycle

- Round-5 agent verification of v0.5 (after the above integration):
  dispatched in parallel with this log write.
- Write an `audit_bounds` Make target that fails if a PLACEHOLDER block
  is selected during `make reproduce`.
- Compose a Supplementary S3 template for the full per-decision KS
  distribution (Defense #15 transparency commitment).
- Complete the pre-registration git tag (`scripted_v1_preregistered`)
  so the lock commitment in Defenses #9 / #15 is actually materialised
  in version control.

## Watchdog status

- Session extended to 8 h earlier (runs until approx 2026-04-15 02:00).
- Priority task about to be refreshed with the next-cycle queue below.
