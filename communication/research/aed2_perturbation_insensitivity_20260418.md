# AED2 Parameter Perturbation Insensitivity Finding

> Date: 2026-04-18 16:55 KST
> Context: Strategy B (Daecheong AED2 calibration) attempt

## Observation

20-point grid search over AED2 phytoplankton parameters at Daecheong:
- rmax_mult: [0.05, 0.1, 0.15, 0.2, 0.3] (cyano/green/diatom all set equal)
- sedimentation_mult: [1.0, 1.5, 2.0, 3.0]

**All 20 combinations produced identical output**: RMSE = 73.98 mg/m³, bias = +29.89 mg/m³, n = 17 matched dates.

## Diagnostic verification

- `aed_phyto_pars.csv` EXISTS in the sim directory (confirmed by diagnostic run)
- `R_growth` values present: cyano=1.1, green=0.7, diatom=2.8
- `apply_aed2_multipliers()` function confirmed to modify the CSV file on disk
- The perturbation is applied AFTER `prepare_all_inputs()` and BEFORE `sim.run()`

## Root cause hypothesis

The GLM Fortran binary's "small-set-of-repeating T_final values" issue (documented in §2.3) extends to biogeochemistry:
- The physical-cluster-retry wrapper selects for the plausible thermal outcome
- But this outcome is DETERMINISTIC — every accepted run at Daecheong produces the same exact time series regardless of AED2 parameter modifications
- Therefore: parameter perturbations to AED2 growth rates, half-saturation constants, sedimentation, and respiration have ZERO effect on the model output at the current harness state

## Implications

1. **LLM-vs-BOA null finding was inevitable**: both arms perturb the same parameters that the binary ignores → neither can outperform the other because neither's perturbations take effect
2. **3DVAR-nudge "won" for a different reason**: nudge directly corrects the output post-hoc, bypassing the binary's input insensitivity
3. **AED2 calibration at ANY non-Soyang lake is structurally impossible** at the current harness state
4. **Soyang's "good" chl-a (RMSE 2.66)** may be coincidental — the default parameters happen to produce oligotrophic-compatible output, not because the calibration "worked"

## Path forward

- **GLM binary rebuild** (different Fortran compiler, or source-level build with debug flags) is required before any meaningful AED2 calibration or perturbation-based DA can be attempted
- The paper should disclose this as a harness-level limitation, not just a "future work" item
- Strategy A (Framework paper at EMS) is confirmed as the only viable submission path at current harness state

## Scope impact on manuscript

This finding STRENGTHENS the §2.3 software-determinism disclosure and provides a concrete mechanism for why perturbation-based approaches (LLM and BOA) are indistinguishable. It should be added to §5.5 Limitations.
