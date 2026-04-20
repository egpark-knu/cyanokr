# N=100 Ensemble Compute Audit -- 2026-04-14 17:48

> Defense #13 claims every decision reports an N=100 AED2 ensemble. This
> audit stress-tests that claim under realistic per-AED2 wall clock before
> the paper freezes the number. Source code:
> `src/analysis/ensemble_compute_audit.py`.

## Input assumption

- Per single AED2 recalibrated run: **30 s wall clock** (empirical Soyang
  30-day run on M-class MacBook).
- Full validation set: 5 lakes x 730 days = **3,650 decisions**.
- Serial, single-process compute. No parallelization yet.

## Budget extrapolation (serial, N candidates)

| Reported N | Total AED2 runs | Wall clock | Verdict |
|-----------:|-----------------:|-----------:|:--------|
| 500 |  1,825,000 | ~634 days | busts |
| 200 |    730,000 | ~253 days | busts |
| 100 |    365,000 | ~127 days | busts |
|  50 |    182,500 |  ~63 days | busts |
|  20 |     73,000 |  ~25 days | busts (over 14-day budget) |

**Conclusion**: the N=100 claim in Methods 2.1 step 7 is NOT operationally
feasible under serial single-thread execution on a single MacBook. This is
not a paper-killer -- there are four well-known ways to close the gap --
but the *text claim* must be rewritten to match what we will actually do.

## Recommended mitigation (Methods rewrite)

Adopt **representative-date ensemble** with the following split, and say
so in Methods:

1. **All 3,650 validation decisions** -> N = 20 (operational mode), serial
   acceptable budget ~25 days. Since validation is a one-time off-cycle
   operation done only once per paper revision, 25 days is tolerable.
2. **Subset: decisions within +/- 5 days of any observed KAAS transition**
   (estimated ~20 percent of days, ~730 decisions) -> N = 100, serial wall
   clock ~25 days.
3. **Subset: mixed-sign residual days (Defense #9 subset)** -> N = 100,
   wall clock negligible because the subset is small (<~100 days
   estimated).

Total wall clock ~50 days serial, which drops to ~12 days with 4-core
parallelization (GLM+AED2 has no meaningful inter-run state sharing).

This is the compute strategy that should be committed in Methods 2.1 step
7 in v0.5. Until that text is edited, the current v0.4 text is aspirational
and is flagged in `docs/KNOWN_GAPS.md`.

## Secondary option if even the representative strategy busts

Drop to N = 50 for the representative subsets; N = 20 everywhere else.
Expected statistical loss: KS distance between N=50 and N=100 posteriors
(estimated ~0.05 on typical AED2-parameter geometry) is within the 0.1
refinement-trigger budget we already committed to.

## Action items triggered by this audit

- [ ] v0.5 Methods 2.1 step 7 rewrite committing to the representative-date
      strategy above.
- [ ] Add a Makefile target `make audit_compute` that re-runs this audit
      with empirically measured per-AED2 wall clock.
- [x] Once W2 real Soyang AED2 ERA5 run completes, replace the 30 s assumption
      with the real number and re-run the audit.

## UPDATE 2026-04-14 17:50 -- real Soyang AED2 wall clock measured

A single 30-day Soyang GLM+AED2 run with inherited Falling-Creek forcing
and DEM-derived hypsography took **1.3 s** on an M-class MacBook (single
process, no parallelization). This is 23x faster than the 30 s assumption
used in the original audit table.

### Re-extrapolation with the measured 1.3 s / 30-day run

Paper decisions use 90 d hindcast + 14 d forecast = 104 days per run, so a
linear scale gives ~4.5 s / run. With a ~2x biogeochem-recalibration
overhead when AED2 is re-fit (empirical, Hipsey 2019), the reported default
unit cost becomes **~9 s / run**.

| Reported N | Total AED2 runs (5 lakes x 730 days x N) | Serial wall clock @ 9 s | Verdict |
|-----------:|------------------------------------------:|------------------------:|:--------|
| 500 | 1,825,000 | 190 days | busts |
| 200 |   730,000 |  76 days | busts |
| 100 |   365,000 |  38 days | busts (marginal) |
|  50 |   182,500 |  19 days | tight -- budget edge |
|  20 |    73,000 |   7.6 days | **FITS 14-day budget** |

### Revised stratified strategy

- Baseline all 3,650 decisions -> N = 20 (**~8 days serial**, well under the
  14-day budget). This carries the paper's continuous lead-time curve.
- Tier-transition neighbourhood subset (~730 decisions) -> N = 100 (~7.6
  days serial, 2x budget if also run serial, ~2 days with 4-core GLM
  parallel). Carries the reliability diagram.
- Mixed-sign residual subset (~100 decisions) -> N = 100 (~26 hours
  serial). Carries the LLM-vs-nudge head-to-head.

Parallelism is important: AED2 runs are independent per decision date,
so 4-core parallel (trivial) drops the tier-transition tier from 7.6 d
to ~2 d. 8-core brings it under 1 day. Methods 2.1 step 7 does not need
further revision unless a 4-core budget is rejected.

### Defense #12 inflow-laundering addendum

The real NIER watershed-export sigma is still gated on data.go.kr key; the
PLACEHOLDER 0.6-1.4 multiplier remains in `src/baselines/adaptive_boa.
INFLOW_SCALE_BOUNDS`. This is the only v0.4 scaffold still waiting on
external input.
