# Gate 2d Path Compare Verdict (2026-04-16)

## 04retry
- Unique T_final count: `5`
- Acceptance rate [15,30] C: `1.00`
- Unique T_final values: `[22.404630935906, 22.442884750461, 24.145431741406, 24.217124770667, 24.436206810641]`
- Mean wall time: `0.489s`

## gate2runner
- Unique T_final count: `4`
- Acceptance rate [15,30] C: `1.00`
- Unique T_final values: `[22.404630935906, 22.442884750461, 24.145431741406, 24.436206810641]`
- Mean wall time: `0.429s`

## Conclusion
Neither path reproduces the Gate 2c three-basin collapse on the requested 2024-06-01 to 2024-06-03 window. The 04_retry-style subprocess path yields 5 unique in-cluster T_final values with 100% acceptance, and the gate2_runner zero-perturbation subprocess path yields 4 unique in-cluster T_final values with 100% acceptance. That means the current evidence does **not** support the hypothesis that gate2_runner path mechanics alone caused the Gate 2c harness-drift result.

The strongest next action is to isolate the **window-definition mismatch** explicitly: Gate 2c drift was observed on the full 2024-06-01 to 2024-09-30 seasonal run, while this Gate 2d comparison used the short 2024-06-01 to 2024-06-03 window requested here. Before any manuscript claim or gate2_runner fix, rerun the same fresh-subprocess apples-to-apples comparison on the full seasonal window; if both paths collapse there too, the bug is not path style but the long-window physics/non-determinism regime itself.
