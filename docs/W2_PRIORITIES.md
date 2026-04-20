# W2 Priorities — post-Codex review (2026-04-14)

> Codex human-proxy review identified 3 structural concerns + killer-objection.
> W2 reordered accordingly.

## Codex's killer objection (reviewer posture)

> "The authors demonstrate an LLM orchestrator, but every quantitative claim
> rests on a GLM+AED2 configuration inherited from a US reservoir template
> with synthetic hypsography and un-calibrated biogeochemistry — the reported
> agent skill is therefore indistinguishable from the physics model's bias."

Fix order that blocks this: **real H-A-V → real forcing → thermal validation → AED2 recalibration → then agent claims.**

## W2 ranked tasks

| # | Task | Status | Blocker dependency |
|---|------|--------|-------------------|
| **1** | Real K-water H-A-V tables for 5 Tier A lakes (replace synthetic parabola) | W2 start | Published K-water PDFs or WAMIS table |
| **2** | ERA5 forcing via CDS → Soyang `met.csv` | ready to run once creds set | `~/.cdsapirc` |
| **3** | K-water inflow/outflow daily -> GLM inflow.csv, outflow.csv | ready once key set | teammate's data.go.kr key |
| **4** | GLM thermal validation vs MODIS LST | ready | tasks 1-3 above |
| **5** | KAAS ground-truth CSV (Playwright scrape + MOE press releases, parallel I/O) | seed CSV ready | manual/Playwright |
| **6** | AED2 biogeochem calibration for Korean nutrient loads | W2 end | tasks 1-4 |

## Patches from Codex concerns (W1 residual fixes applied)

- ✅ Split observation-side `classify()` (2-consecutive rule) from
  `forecast_classify()` (single-shot). Added
  `classify_observations_and_forecast()` with escalation policy choice
  for the agent + ablation variants.
- ⏳ H-A-V real curves — open task, highest priority
- ⏳ AED2 nutrient loads inherit Falling Creek defaults — mark with
  explicit divergence flag in decision log until calibrated

## Novelty re-framing (to be adopted in SCOPE.md + Intro)

**Old frame (weak)**: "LLM orchestrates physics + satellite + in-situ + policy"

**New frame (from Codex review)**:
> Prior LLM-water work (IWMS-LLM, WaterGPT, LLM-EPANET) treats the LLM as a
> retrieval / reporting layer over static outputs. CyanoKR is the first to
> place the LLM inside the physics iteration loop with:
> (a) closed-loop physics-in-the-loop — the agent critiques GLM vs observation
>     and *reruns* the simulation when they diverge;
> (b) policy-grounded alert taxonomy — decisions map to a legally-binding
>     national system (KAAS) rather than invented thresholds;
> (c) explicit LLM-vs-scripted ablation — the value of LLM reasoning is
>     measured, not assumed.

Make the LLM-vs-scripted ablation the paper's **quantitative headline**.

## Operational note

Until real H-A-V and nutrient calibration exist, all GLM outputs are
flagged with `"synthetic_hypsography_placeholder"` and
`"aed2_us_defaults_inherited"` in the decision log `divergence_flags` field,
so no W1 output can accidentally be reported as a paper result.
