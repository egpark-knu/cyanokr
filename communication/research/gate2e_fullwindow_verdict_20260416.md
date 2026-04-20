# Gate 2e Full-Window Verdict (2026-04-16)

## 04retry
- Unique T_final count: `3`
- Acceptance rate [15, 30] C: `0.40`
- Unique T_final values: `[2.975423417085, 3.199055280317, 20.005775953838]`

## gate2runner
- Unique T_final count: `4`
- Acceptance rate [15, 30] C: `0.20`
- Unique T_final values: `[2.975423417085, 3.199055280317, 20.005775953838, 36.096321956395]`

## Gate 2c value check
- `2.9754` appears in `04retry, gate2runner`
- `36.0963` appears in `gate2runner`
- `20.0058` appears in `04retry, gate2runner`

## Branch verdict
`Branch A — Both paths reproduce the Gate 2c 3-fixed-T_final repetition`

*Branch assignment follows the pre-registered nearest-fit category; the operative observation is the sentence below, not literal identity of a three-value set across both paths.*

On the full Jun-Sep 2024 Daecheong window, both the 04_retry and gate2_runner zero-perturbation paths produced a small set of fixed T_final values repeating across N=10 fresh subprocesses.

**Scope clarification (added after Codex Round-2 NEEDS_FIX review).**
The Branch A pre-registered title names *3-fixed-T_final repetition*, but the raw per-path unique-value counts are 3 (04_retry) and 4 (gate2_runner). The literal evidence supports *small-set-of-repeating-outcomes*, not *identical three-value set on both paths*. Specifically:

- 04_retry set: {2.975, 3.199, 20.006} — 3 unique, missing the Gate 2c value 36.096.
- gate2_runner set: {2.975, 3.199, 20.006, 36.096} — 4 unique, contains all three Gate 2c values plus a new 3.199.

The pre-registered Branch A is the best fit among the three branches because both paths exhibit the "small set of fixed values repeating" pattern and both contain multiple Gate 2c values. The branch label should be read as "small-set repetition on both paths", not as "identical three-fixed values on both paths". The downstream §2.3 observation-only update will use the softer "small set of fixed values repeating" wording rather than "three fixed values".
