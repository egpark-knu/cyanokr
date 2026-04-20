# Gate 2 Daecheong Cluster-Retry Exhaustion — Cause Decomposition Attempt

> 2026-04-16, 15:30 KST. Sentinel (codex-98) flagged the honest-scope-out
> of Daecheong Gate 2 as potentially reviewer-vulnerable without a
> budget-vs-pathology-vs-artifact decomposition.

## Observation (Codex session log)

On the first Daecheong decision, `scripts/06_gate2_boa_matched_pair.sh`
began burning through the per-decision cluster-retry budget within the
very first BOA proposal iteration. Codex stopped the run, cleaned the
scratch directory, and committed **no partial Daecheong artifact** —
the deliberate choice is to avoid pretending the run was cheap when it
was not.

## Candidate causes

**Hypothesis A — Budget issue (cheapest).** Daecheong's native
physical-cluster acceptance rate is ~50 % (Methods §2.3). Every BOA
iteration triggers a fresh GLM subprocess, and each such subprocess
has independently ~50 % chance of landing in the physical cluster
(T_final ∈ [15, 30] °C). Over 10 iterations per decision this compounds
to a geometric series in retry attempts. The fix is simply a larger
`MAX_RETRIES` per iteration or amortising retries across the 10-iter
budget. This is an operational cost and not a scientific issue.

**Hypothesis B — Controller pathology.** BOA's perturbation proposals
in the early iterations (before the surrogate is seeded) may
systematically select parameter draws that push GLM into the runaway
cluster region. If the proposal distribution has heavy tails into
parameter zones that the binary's OpenMP non-determinism amplifies into
runaway trajectories, the controller itself is biasing GLM toward
non-physical outcomes, and the retry-cluster wrapper is doing double
duty suppressing controller-induced plus binary-induced non-physicals.
This would be a scientific issue — the controller and the physics
substrate would be interacting adversarially.

**Hypothesis C — Forcing / search-space artifact.** The Daecheong-
specific forcing or initial-profile interaction with the perturbed AED2
parameters may produce a unique failure mode not present at Soyang.
For example, Daecheong's steeper thermal gradient (70 m depth vs
Soyang 118 m; shorter residence time) could be more sensitive to the
sw_factor / ce heat-flux coefficients already calibrated on Soyang —
and small perturbations to AED2 biology that couple to temperature
could cascade. This is a scope / generalizability issue.

## Evidence separation protocol (future W4 work)

To decompose cleanly:

1. **Run a budget-only test.** Execute Daecheong with `MAX_RETRIES =
   100` (vs 20) per GLM subprocess; if all 10 BOA iters complete at
   similar per-iter retry counts to Soyang, Hypothesis A is confirmed.
2. **Run a zero-perturbation control.** Execute Daecheong with BOA
   budget = 0 (no perturbation) for 10 fresh-subprocess draws of the
   baseline GLM; if cluster acceptance matches the §2.3 native ~50 %,
   Hypotheses B and C both survive; if it falls below 50 %, something
   in the Gate 2 harness itself is introducing drift.
3. **Seed the BOA surrogate with synthetic early draws.** Pre-seed
   the surrogate with 3 hand-chosen in-bounds draws so it never issues
   the pathological cold-start proposals; if cluster acceptance
   recovers, Hypothesis B is confirmed.

## Manuscript treatment

v0.9.8-gate2b §4.4 Gate-2 prelude is **scope-limited to Soyang only**.
Daecheong is named as an open decomposition target, not as a
validation failure. This is the honest framing a reviewer can accept
without the manuscript over-claiming field-level robustness from one
lake.

The W4 overnight batch will:

1. Re-run Daecheong with `MAX_RETRIES=100` (Hypothesis A test).
2. Zero-perturbation Daecheong baseline draws × 10 (Hypothesis B/C
   separator).
3. If Hypothesis A alone closes the gap, Daecheong Gate-2 numbers
   join the §4.4 prelude and the matched-pair ablation proceeds on
   2 lakes (Soyang + Daecheong).
4. If Hypothesis B or C remains live, §4.4 prelude disclose-and-
   limit both lakes and the ablation headline is restricted to
   Soyang + whichever other lake passes the separation protocol (most
   likely Chungju or Andong, whose cluster acceptance are higher in
   §2.3).

## Reviewer-pre-emption note

This document exists specifically so that a reviewer who asks "why did
you skip Daecheong in Gate 2?" gets a decomposed hypothesis space plus
a concrete W4 separation protocol — not a hand-wave about 'cluster
budget issues'.
