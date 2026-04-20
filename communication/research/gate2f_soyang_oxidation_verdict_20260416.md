# Gate 2f Soyang Oxidation Verdict (2026-04-16)

## 04retry
- Unique T_final count: `3`
- Acceptance rate [15, 30] C: `0.60`
- Unique T_final values: `[19.690660927458, 21.451641244309, 34.658732506615]`
- Any repeated T_final across subprocesses: `YES`

## gate2runner
- Unique T_final count: `4`
- Acceptance rate [15, 30] C: `0.80`
- Unique T_final values: `[19.682784581881, 19.690660927458, 21.451641244309, 34.658732506615]`
- Any repeated T_final across subprocesses: `YES`

## Observation
On the full Jun-Sep 2024 Soyang window, both the 04_retry-style and gate2_runner zero-perturbation paths repeated within a small set of fixed T_final values across N=10 fresh subprocesses.

## Recommendation
This does not support calling the earlier Soyang Gate 2 93% improved result fully safe as an uncontaminated subprocess-diversity result, because the same harness state now shows small-set repetition at Soyang as well. It also does not force immediate invalidation of the Soyang comparator, because the repeated Soyang outcomes remain mostly inside the physical band (acceptance 0.60 and 0.80, not Daecheong-level collapse); the prudent status is provisional-use-only pending a rebuilt-binary or independent-harness replication of the Soyang matched-pair run.
