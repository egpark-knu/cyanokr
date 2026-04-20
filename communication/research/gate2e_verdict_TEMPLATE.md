# Gate 2e Full-Seasonal-Window Path-Compare Verdict — TEMPLATE

> 2026-04-16, Round 2 refine gate pre-draft. Fill in [BRACKETS] after
> Codex delivers `gate2e_path_compare_fullwindow_{04retry,gate2runner}.csv`.
> Remove this entire header before committing the filled version.

## Experiment parameters

- **Lake**: Daecheong
- **Simulation window**: 2024-06-01 → 2024-09-30 (full seasonal, 122 days)
- **Perturbation**: None (baseline GLM + AED2 with LITERATURE-status bounds)
- **N**: 10 fresh subprocess invocations per path
- **Paths compared**:
  - Path 1: `scripts/04_retry_physical_cluster.sh` style subprocess entry
  - Path 2: `src.analysis.gate2_runner` zero-perturbation mode

## Raw observation per path

### Path 1 — 04_retry
- Unique T_final count: [N_UNIQUE_04]
- Acceptance rate [15, 30] °C: [ACCEPT_04]
- Unique T_final values: `[LIST_04]`
- Mean wall-time per run: [WT_04]s

### Path 2 — gate2_runner
- Unique T_final count: [N_UNIQUE_G2]
- Acceptance rate [15, 30] °C: [ACCEPT_G2]
- Unique T_final values: `[LIST_G2]`
- Mean wall-time per run: [WT_G2]s

### Gate 2c specific values check
Do the Gate 2c values (2.9754, 36.0963, 20.0058 °C) appear in either path's N=10 set?
- 04_retry: [YES/NO — if yes, which?]
- gate2_runner: [YES/NO — if yes, which?]

## Branch verdict (pre-registered in `gate2e_prereg_20260416.md`)

**[BRANCH: A / B / C]**

### Branch A — Both paths reproduce the Gate 2c 3-fixed-T_final repetition
(delete this section unless Branch A)

Acceptable statement:
> On the full Jun-Sep 2024 Daecheong window, both the 04_retry and
> gate2_runner zero-perturbation paths produced a small set of fixed
> T_final values repeating across N=10 fresh subprocesses. The Gate 2c
> observation is reproduced at the path-level; path mechanics do not
> explain the difference from the Gate 2d short-window result.

Next action: observation-only update to §2.3 annotating that the
OpenMP thread-order non-determinism claim requires direct re-evaluation.
`thermal_skill_table.csv` Daecheong row annotated accordingly.

### Branch B — 04_retry diverse, gate2_runner collapses
(delete this section unless Branch B)

Acceptable statement:
> On the full seasonal window, the 04_retry subprocess invocation
> produces more diverse T_final outcomes than the gate2_runner zero-
> perturbation invocation. The difference is reproducible across
> N=10 runs per path.

Next action: gate2_runner invocation detail audit (seed handling, env
var forwarding, sim_name uniqueness). Soyang Gate 2 93%-improved
result marked contaminated pending re-execution via 04_retry subprocess.

### Branch C — Both paths diverse (Gate 2c not reproduced)
(delete this section unless Branch C)

Acceptable statement:
> Gate 2c's 3-fixed-T_final repetition pattern does not reproduce on
> repeated full-window execution across either path. The Gate 2c
> observation is treated as non-reproducing at this harness state.

Next action: retain taint_manifest.json with the Gate 2c timestamp.
§2.3 / §4.1 Daecheong claims released from provisional hold, §2.3
sentence added: "A single observation of 3-fixed-T_final repetition
at [Gate 2c date] did not reproduce on subsequent full-window
execution."

## Cross-window observation

Regardless of branch, the 3-day Gate 2d window produced diverse outcomes
while the full Jun-Sep window's behavior is what the branches
discriminate. No mechanism sentence on window-length effect is allowed
at this stage.

## Guardrails honored

- Forbidden wording ("deterministic", "multi-basin", "attractor",
  "basin", "bug localized", "false alarm"): verified absent from this
  verdict.
- No cross-branch reframing: verdict names exactly ONE pre-registered
  branch.
- Soyang oxidation check: NOT run in parallel; deferred to post-branch.

## Refine gate compliance

Round: [ROUND_NUMBER] / 10
Codex review marker: [pending | [REVIEW:CODEX:APPROVED]]
Gemini review marker: [pending | [REVIEW:GEMINI:APPROVED]]
