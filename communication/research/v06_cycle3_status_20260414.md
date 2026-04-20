# v0.6 Cycle-3 Queue Status -- 2026-04-14 18:50

> Watchdog priority-task inject fired with a 5-item queue. Snapshot:
> items (a), (b), (c) were executed in prior cycles; items (d) and (e)
> were outstanding and are completed this cycle.

| Item | Status | Evidence |
|------|--------|----------|
| (a) Integrate KAAS subagent research into Table 1 | DONE (earlier) | commit `40ae692` v0.6.1; real numbers in `manuscript/03_data_section_draft.md` §3.7 Table 1 |
| (b) Codex round-6 after Table 1 populate | DONE (earlier) | verdict: MAJOR → MINOR; `communication/research/codex_round6_verdict_20260414.md` |
| (c) Gemini round-6 on N=500 + wall-clock response | DONE (earlier) | `communication/research/gemini_round6_verdict_20260414.md` + commit `2788dfa` v0.6.3 |
| (d) Per-lake watershed-export empirical sigma calculator stub | DONE this cycle | `src/io/watershed_export_sigma.py` with stub + `compute_all_lakes` + YAML writer |
| (e) Paper CHECKLIST.md modeled after paper-lifecycle-checklist | DONE this cycle | `CHECKLIST.md` at project root with W0–W5 phase gates |

## (d) watershed-export sigma calculator

`src/io/watershed_export_sigma.py` implements per-lake, per-season TN
and TP mean / σ / *n* on NIER inflow-gauge records. Key features:

- Reference period default 2015–2019 (Methods 2.1 step 5).
- Minimum sample size `min_n = 12` per season cell; below that, status
  is `INSUFFICIENT_SAMPLES` not `CALIBRATED`.
- Output YAML lives at `configs/nutrient_inflow_sigma.yaml`. When
  populated, the YAML replaces the PLACEHOLDER envelope in
  `configs/perturbation_bounds.yaml` consumed by
  `src/baselines/adaptive_boa.load_bounds_from_yaml`.
- Stub mode (current default): no NIER CSVs under
  `data/raw/nier_inflow/`, so the module prints a "blocked on
  data.go.kr key" message and exits 0 without side effects. This lets
  `make audit_bounds` continue to warn on PLACEHOLDER until the key
  lands.

## (e) CHECKLIST.md

`CHECKLIST.md` at the project root with five phases (W0 pre-registration
lock, W1 infra complete, W2 real-forcing calibration, W3 hindcast +
validation, W4 ablation + UQ sub-studies, W5 submission-ready). Each
phase has an explicit gate condition; each item has a check-box. Standing
gates at the bottom encode the process rules (regression green, no
Korean, bounds-audit must pass, body is prose, length discipline).

W0 and W1 gates are green; W2 is blocked on data.go.kr key; W3–W5 are
blocked on their predecessors by construction.

## Next-cycle candidates

- Add a unit test for `src/io/watershed_export_sigma.py` (synthetic CSV,
  verify CALIBRATED vs INSUFFICIENT_SAMPLES classification)
- Surface `CHECKLIST.md` in the README / PAPER_PLAN cross-reference so
  external collaborators see the phase-gate structure on first look
- Once Codex-HP / Gemini are idle: round-7 independent audit of the
  v0.7.2 prose-converted manuscript (to confirm the length + bullet
  removal did not drop any Defense content)
