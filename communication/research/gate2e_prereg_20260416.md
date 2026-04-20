# Gate 2e Pre-Registered Analysis Branches

> 2026-04-16, 18:30 KST. Written BEFORE running the full-seasonal-window path
> compare on Daecheong. Sentinel (codex-98) requires this lock file to prevent
> post-hoc narrative drift in either direction.
>
> User directive: 이상한 이론 밀어붙이지 마. Codex-98 + 99 지속 점검. Refine
> gate 유지.

## Experiment definition (Gate 2e)

Exactly re-run the Gate 2d path comparison but on the **full Jun-Sep 2024
seasonal window** for Daecheong:

- **Path 1**: `scripts/04_retry_physical_cluster.sh` zero-perturbation style
  (no BOA proposal; baseline GLM only, fresh subprocess × N=10).
- **Path 2**: `src.analysis.gate2_runner --lake daecheong --start 2024-06-01
  --stop 2024-09-30` zero-perturbation mode (no BOA; baseline GLM only,
  fresh subprocess × N=10).
- Record T_final per run, unique T_final count, cluster acceptance rate
  ([15, 30] °C), wall time per run, subprocess PID.
- Output: `output/logs/gate2e_path_compare_fullwindow_{04retry,gate2runner}.csv`.

## Three pre-registered branches

### Branch A — Both paths reproduce the Gate 2c 3-fixed-T_final repetition

**Observation label only.** Acceptable wording:
> "On the full Jun-Sep 2024 Daecheong window, both the 04_retry and
> gate2_runner zero-perturbation paths produced a small set of fixed T_final
> values repeating across N=10 fresh subprocesses."

**Allowed next action:**
- Observation-only update to §2.3 (the OpenMP non-determinism claim
  requires direct re-evaluation; this is a claim-level correction, not a
  mechanism proposal).
- Thermal_skill_table.csv Daecheong row annotated as "observation-only,
  single-outcome-of-repeating-set" pending mechanism closure.

**Forbidden wording:**
- "deterministic", "multi-basin", "attractor", "dynamical systems"
- "non-determinism disproven" (we do not have the counter-evidence; we only
  have observation that draws repeat under the current harness on the
  current window)

### Branch B — 04_retry diverse, gate2_runner collapses

**Observation label only.** Acceptable wording:
> "On the full seasonal window, the 04_retry subprocess invocation
> produces more diverse T_final outcomes than the gate2_runner zero-
> perturbation invocation."

**Allowed next action:**
- Gate2_runner invocation detail audit (seed handling, env var forwarding,
  sim_name uniqueness).
- Soyang Gate 2 93%-improved result marked contaminated pending
  re-execution via 04_retry subprocess.

**Forbidden wording:**
- "Bug localized" (diagnosis is observation-at-boundary, not mechanism
  confirmation).
- Any claim that 04_retry is "correct" — we only know the two paths behave
  differently.

### Branch C — Both paths diverse (Gate 2c not reproduced)

**Observation label only.** Acceptable wording:
> "Gate 2c's 3-fixed-T_final repetition pattern does not reproduce on
> repeated full-window execution. The Gate 2c observation is treated as
> non-reproducing at this harness state."

**Allowed next action:**
- Retain taint_manifest.json with the Gate 2c timestamp noted.
- §2.3 / §4.1 Daecheong claims RELEASED from provisional hold, but with
  a §2.3 sentence acknowledging the single Gate 2c observation and its
  non-reproduction.

**Forbidden wording:**
- "Gate 2c was a false alarm" (we cannot confirm that without understanding
  what differed).
- "OpenMP non-determinism confirmed" (non-reproduction doesn't prove the
  original mechanism).

## Guardrails during interpretation

1. No cross-branch reframing — whatever branch the observation falls into,
   stay inside that branch's allowed wording.
2. No mechanism sentence of form "X causes Y" anywhere in this document or
   downstream commits until a separate mechanism-isolation experiment
   demonstrates it.
3. Soyang oxidation check NOT run in parallel — it is deferred until
   Daecheong branch resolution, per Sentinel guidance.
4. Refine gate remains active (max_rounds=10) across this work.

## Done criteria for Gate 2e

The experiment completes when:
- Both N=10 runs finish within a 45 min wall-clock cap.
- Output CSVs are written.
- A one-paragraph verdict file names the branch (A, B, or C) **verbatim**
  from this pre-reg, with no new branch invented.

If the cap is hit partially, treat the partial run as failed-to-reach-verdict
and record that honestly; do NOT extrapolate from fewer than 10 draws per path.
