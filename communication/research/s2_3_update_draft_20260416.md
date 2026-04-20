# §2.3 Software-Determinism Disclosure — Observation-Only Update Draft

> Draft only, NOT yet committed to manuscript. Prepared during
> refine-gate Round 3 self-reflection. Applied after refine-gate PASS
> + Sentinel/HP review of the edit.

## Current text (manuscript/02_methods_draft.md:29)

> **Software-determinism disclosure.** The published glmpy 0.5.0 GLM
> Fortran binary is thread-order sensitive in its heat-flux reductions
> (confirmed from the bundled `libgomp` dependency). Even with
> `OMP_NUM_THREADS = 1` enforced, repeated single-subprocess runs on
> deep Korean reservoirs (Daecheong / Andong / Yongdam) produce a
> small number of discrete outcome clusters rather than a single
> deterministic time series — one physically plausible cluster (...)
> and one or more runaway clusters (...). The instability is a
> software-level artefact of the bundled binary, not an agent
> ensemble-mode posterior. [...]

## Problem (Gate 2e Branch A evidence)

Two claims in the current paragraph are not supported by the new evidence:

1. **"thread-order sensitive in its heat-flux reductions (confirmed
   from the bundled `libgomp` dependency)"** — Gate 2e N=10 fresh
   subprocess measurements on Daecheong full seasonal window produced
   **bit-identical T_final values across subprocesses** on both paths
   (04_retry and gate2_runner), not the diverse per-subprocess outputs
   that OpenMP thread-order non-determinism would imply. Whether this
   is the GLM binary's actual behavior or an artifact of our current
   harness is mechanism-unresolved.

2. **"The instability is a software-level artefact of the bundled
   binary"** — we do not have evidence confirming causation to the
   binary. We have evidence that under the current harness the fresh-
   subprocess draws repeat a small set of T_final values.

## Proposed replacement text (observation-only)

**Software-determinism disclosure.** The glmpy 0.5.0 GLM Fortran binary
bundles `libgomp`, so OpenMP thread-order sensitivity in its heat-flux
reductions was the initial expectation for the discrete outcome clusters
we observe on deep Korean reservoirs (Daecheong / Andong / Yongdam).
Repeated single-subprocess runs with `OMP_NUM_THREADS = 1` produced, at
the session state reported in §4.1, a small number of discrete outcome
clusters rather than a single time series — one physically plausible
cluster (summer-end surface T in the 15-30 °C band observed by Landsat)
and one or more runaway clusters (sub-zero hypolimnic collapse or >35 °C
surface). Follow-on N=10 fresh-subprocess measurements on Daecheong's
full Jun-Sep 2024 window
(`output/logs/gate2e_path_compare_fullwindow_*.csv`) found that the per-
subprocess T_final values repeated within a small set of fixed values
rather than varying continuously, and this repetition held across two
independent invocation paths (`scripts/04_retry_physical_cluster.sh`
and `src.analysis.gate2_runner` zero-perturbation mode). The observation
does not confirm or refute the thread-order non-determinism expectation;
it records that, at this harness state, fresh-subprocess draws on the
full seasonal window produce a small-set-of-repeating T_final outcomes.
A direct mechanism attribution (binary-level thread-order, invocation-
path interaction, or another cause) is deferred to a physics-focused
follow-on paper. Our §4.1 thermal-skill metrics are therefore computed
on a *physical-cluster-retry* draw: `scripts/04_retry_physical_cluster.sh`
re-invokes the simulation (fresh Python subprocess per call) until the
Sep 30 surface temperature falls inside [15, 30] °C, capped at 20
attempts, and all reported metrics, per-lake attempt counts, and the
exact cluster-acceptance bounds are published alongside the output CSV
for independent reproduction. The physical-cluster frequency per lake
measured over N = 10 subprocess trials was Soyang 100 %, Chungju
~100 %, Daecheong ~50 %, Andong 20 %, and Yongdam 30 %; these
frequencies are themselves a diagnostic of a future GLM binary re-
build and simulation-harness audit rather than a claim about lake
physics.

## Wording-guardrail check
- FORBIDDEN terms check (per Sentinel / HP Round 1 + Codex Round-2 recheck):
  - "deterministic multi-basin collapse" — NOT USED
  - "basin" (dynamical-systems sense) — NOT USED
  - "attractor" — NOT USED
  - "non-determinism overcome" — NOT USED
  - "current-harness perturbation effect" as mechanism — NOT USED
  - "bug localized" / "false alarm" — NOT USED
  - "three fixed values" — NOT USED (Codex Round-2 recheck explicit ban)
  - "3-fixed" / "three-value set" shorthand — NOT USED
- Observation phrases USED:
  - "repeated within a small set of fixed values"
  - "this repetition held across two independent invocation paths"
  - "observation does not confirm or refute ..."
  - "small-set-of-repeating T_final outcomes"
  - "a direct mechanism attribution ... is deferred"

## thermal_skill_table.csv annotation guard
Per Codex Round-2 recheck: the Daecheong row annotation must NOT compress
the observation back to "3-fixed" shorthand. Permitted annotation:
  `daecheong,2024-06-01..2024-09-30,v0.9.7-cluster,...,note="one draw
  among a set of fixed T_final values that repeat across fresh
  subprocesses; mechanism deferred"`

Forbidden shorthand: anything containing "3-fixed", "three values",
"three-basin".

## What changed vs original
- Added: Gate 2e observation (bit-identical repetition, two-path confirmation)
- Softened: "thread-order sensitive (confirmed ...)" → "was the initial expectation"
- Softened: "The instability is a software-level artefact" → attribution deferred
- Preserved: §4.1 cluster-retry procedure (unchanged)
- Preserved: Per-lake acceptance frequencies (observation, not changed)
- Added: "simulation-harness audit" to the follow-on paper scope (was "binary rebuild" only)

## Apply after
1. Codex Round 2 recheck APPROVED (in flight).
2. Sentinel Round 3 review on this exact draft.
3. HP Round 3 review on this exact draft (if HP cache-issue resolved).
4. Refine-gate PASS criteria met.
