# CyanoKR — Whole-Paper Plan (for external LLM collaborators)

> **v1.0 — 2026-04-14.** Self-contained briefing. Hand this to any LLM (Claude, Codex,
> Gemini, GPT-5.4, GPT-5.4 mini, etc.) when you need a second opinion, a critic pass,
> a reviewer-role red-team, or a drafting assistant. No prior context required.

---

## 0. One-paragraph project statement

**CyanoKR** is a decision-support framework for cyanobacterial harmful-algal-bloom
(HAB) early warning in inland reservoirs. An LLM agent orchestrates (i) a
process-based coupled lake model (GLM 3.3.3 + AED2), (ii) multi-source
observations (Sentinel-2 NDCI chl-a, MODIS + Landsat LST, in-situ water quality,
dam operations), and (iii) a legally-binding regulatory alert taxonomy. The
novelty is that the physics model sits **inside** the agent's reasoning loop:
when forecast and observation disagree beyond a fixed tolerance, the agent
selects which forcing variable to perturb and re-runs the simulation. The paper
demonstrates this on five Korean multi-purpose reservoirs (the Tier A set:
Soyang, Chungju, Daecheong, Andong, Yongdam) over 2018–2024 and provides a
feasibility transfer to Lake Erie.

---

## 1. Target venue & positioning

| Item | Value |
|------|-------|
| Target journal | *Water Research* (IF ≈ 12) or *Environmental Science & Technology* |
| Manuscript type | Research article, ~9,000 words + 8–10 figures + supplement |
| Positioning | **Water-systems LLM-agent paper**, not Korea-domain case study |
| Code license | Apache-2.0 |
| Code repo (planned) | `github.com/egpark-knu/cyanokr` |
| Companion-paper guard | No self-citation to first-author's prior Korean-reservoir ML work; companion paper is not referenced |

**Not the framing:**

- ❌ "First Korean reservoir HAB framework" (a Korea-first claim cannot carry an international journal)
- ❌ "Deep-learning HAB forecaster" (we are an agent orchestrator, not a predictor)
- ❌ "Hybrid physics-ML" (the LLM is not a statistical surrogate; it is a controller)

---

## 2. Three contributions (lock these)

**C1. LLM-mediated adaptive recalibration.**
The LLM compares each GLM+AED2 forecast against Landsat/MODIS LST and in-situ
chl-a. When the residual exceeds a fixed tolerance, the agent selects which
forcing variable to perturb and re-runs the simulation. This differs from the
FLARE system (Thomas et al. 2020 WRR, GLM+EnKF at Falling Creek Reservoir) and
from Delft3D-EnKF (Baracchini et al. 2020 GMD) in that the choice of *what* to
re-fit is made by natural-language reasoning over tool outputs, not by a
pre-specified cost functional. We quantify the added value against a matched
3DVAR-nudge control.

**C2. Policy-grounded decision taxonomy.**
Output is an action class — *none*, *Caution*, *Warning*, or *Bloom-alarm* — not
a chl-a number. Thresholds (chl-a ≥ 15, 25, 100 mg m⁻³, or equivalent cell
counts, two consecutive observations) are the regulator's, not ours. The
framework is audit-compatible and swap-compatible with other national protocols
(WHO, US EPA CyAN).

**C3. Pre-registered, triple-arm ablation.**
The same MCP tool set is driven by three orchestrators:
(i) the LLM agent,
(ii) a fixed decision-tree baseline git-tagged **before** the 2023–2024
validation window,
(iii) a baseline transliterated from the K-water / NIER operator Standard
Operating Procedure — not authored by this paper.
The triple comparison separates LLM reasoning value from tool quality and
baseline-design bias.

---

## 3. Methods skeleton (7 subsections)

| § | Title | One-line content |
|---|-------|------------------|
| 2.1 | Agent–physics coupled architecture | 5-step decision cycle; LLM picks what to re-run |
| 2.2 | Decision taxonomy | 2-consecutive-observation rule, observation-side vs forecast-side classifiers |
| 2.3 | Triple-arm ablation and controls | LLM / pre-reg scripted / SOP-derived / 3DVAR nudge |
| 2.4 | GLM + AED2 + DEM bathymetry | Copernicus 30 m DSM → hypsography; AED2 Falling-Creek priors |
| 2.5 | MCP tool interface | Six tools: GEE chl-a, Landsat LST, MODIS LST, GLM runner, classifier, logger |
| 2.6 | LLM orchestrator variants | `scripted`, `llm`, `dry` via `CYANOKR_AGENT_VARIANT` env var |
| 2.7 | False-alarm defence | 4 code-backed mechanisms: divergence check, rolling trend, cross-sensor triangulation, aggregate confidence |

**All seven methods subsections are backed by unit-tested code** (see §7).

---

## 4. Data (all public, APIs only)

| Category | Source | Access |
|----------|--------|--------|
| Meteorology | ECMWF ERA5 (CDS API) | free / registration |
| Local met validation | KMA APIHub AWS stations | free / registration |
| Dam operations | K-water Mydam via data.go.kr OpenAPI | free / registration |
| Dam ops backup | WAMIS OpenAPI | free |
| In-situ water quality | NIER Water Environment Information System | free / registration |
| Satellite chl-a proxy | Sentinel-2 MSI L2A via Google Earth Engine | free / EE project |
| Satellite LST | Landsat 8/9 C2 L2 ST_B10, MODIS MOD/MYD11A1 | free / EE project |
| Bathymetry | Copernicus 30 m DSM | free / EE |
| Water mask | JRC Global Surface Water | free / EE |
| Ground-truth | NIER Algae Alert archive + ME press releases | public |

**No proprietary data.** Everything is reproducible from public APIs.

---

## 5. Evaluation plan

### 5.1 Headline numbers (filled after real-forcing runs)

- **Caution-level F1** on the Tier A set, with mean lead time (days)
- **Δ-F1** of LLM vs SOP-derived baseline (the "LLM contribution" isolator)
- **Δ-F1** of LLM vs pre-registered scripted tree
- **Δ-RMSE** of LLM recalibration vs 3DVAR nudge (mixed-sign residual subset)

### 5.2 Robustness (WildfireKR-style systems-evaluation section)

- **Repeatability** — N=20 identical runs → CV of decision stability
- **Wall-clock efficiency** — agent runtime vs 24 h human-analyst benchmark
- **Adversarial guardrail battery** — 8 malformed-input scenarios (unknown lake,
  future date, malformed date, negative chl-a, NaN forecast, stale obs only,
  empty obs, conflicting obs-vs-forecast)
- **LLM-backend comparison** — same task across four backends:
  Claude Sonnet 4.6, Claude Haiku 4.5, GPT-5.4, GPT-5.4 mini.
  Report success / failure / mean Δ-F1 / mean runtime; quantify reliance on any
  single backend.

### 5.3 Transferability (not replication)

- Single **out-of-regime** case study: Lake Erie 2019 western-basin bloom, using
  NOAA water level, USGS inflow, ERA5, EPA CyAN ground truth. Taxonomy module
  swapped to CyAN-tier. Feasibility demonstration only; not a calibration run.

---

## 6. Reviewer-defense strategy

Anticipated top-4 reviewer objections and how we dispatch them:

| # | Likely objection | Defense |
|---|------------------|---------|
| 1 | "LLM-agent is not novel; EnKF-GLM already couples physics + obs" | §2.3 + 3DVAR-nudge control; show LLM wins on *mixed-sign residual* cases specifically, where scalar-gain Kalman is suboptimal |
| 2 | "Your scripted baseline is a strawman" | Triple-arm: SOP-derived baseline is **transliterated from the regulator manual**, not authored by us. Δ-F1 vs SOP is the headline. |
| 3 | "Five Korean lakes ≠ generalisable" | §5.3 Lake Erie feasibility, with *unchanged framework + taxonomy swap*. Framed as feasibility, not calibration. |
| 4 | "LLM reasoning is opaque; not reproducible" | Git-tagged pre-registration, per-decision audit log (`output/logs/decisions.jsonl`), backend comparison §5.2 with four models. |

Each defense has corresponding code (unit-tested) and a manuscript paragraph.

---

## 7. Build status (as of 2026-04-14 16:10)

### 7.1 Code (all Python 3.11, tested)

| Module | Purpose | Test |
|--------|---------|------|
| `src/agent/policies.py` | Separate observation-side / forecast-side classifiers for the KAAS taxonomy | ✅ |
| `src/agent/orchestrator.py` | `Decision` dataclass + scripted baseline + audit log | ✅ |
| `src/agent/false_alarm_defence.py` | 6-layer defence: divergence, rolling trend, cross-sensor, aggregate | ✅ |
| `src/agent/mcp_driver.py` | `run_scripted`, `run_llm` (Codex spawn + sentinel-framed JSON), `dry` | ✅ |
| `src/baselines/da_3dvar_nudge.py` | BLUE-weighted Kalman nudge `K = P/(P+R)` | ✅ |
| `src/baselines/scripted_sop.py` | SOP-derived baseline with strict AND rule | ✅ |
| `src/glm_runner/bathymetry.py` | DEM-derived hypsography (Copernicus 30 m DSM) + bottom-area floor fix | ✅ |
| `src/glm_runner/build_sim.py` | Morphometry + YAML → GLM simulation wrapper | ✅ |
| `src/io/gee_chla.py` | Earth Engine Sentinel-2 NDCI time series | ✅ |
| `src/io/gee_lst.py` | Earth Engine Landsat / MODIS LST | ✅ |
| `src/io/era5_loader.py` | ERA5 CDS API retrieval | ✅ |
| `src/io/kwater.py` | K-water Mydam / WAMIS | ✅ |
| `src/io/nier.py` | NIER Water Environment Information System | stub (data.go.kr key pending) |
| `src/io/algae_alert.py` | KAAS archive scrape | stub |
| `src/analysis/ablation.py` | Paired F1 + lead-time + Δ-metrics | ✅ |
| `src/analysis/systems_evaluation.py` | Robustness battery (repeatability, efficiency, guardrails, backend battery) | scaffold, 4-backend driver pending |
| `tests/test_regression.py` | 7/7 regression tests green | ✅ |

### 7.2 Manuscript files (all English, no Korean)

| File | Status |
|------|--------|
| `manuscript/00_abstract_template.md` | v0.2 trimmed ✅ |
| `manuscript/01_introduction_draft.md` | v0.2 trimmed (675 words) ✅ |
| `manuscript/02_methods_draft.md` | v0.2 trimmed (999 words) ✅ |
| `manuscript/03_data_section_draft.md` | v0.3 ✅ |
| `manuscript/04_results_template.md` | placeholder scaffolding ✅ |
| `manuscript/05_discussion_template.md` | v0.2 trimmed ✅ |
| `manuscript/figure_plan.md` | 10 main figures + supplementary ✅ |
| `manuscript/references.md` | 15 verified entries, 22 `⚠` pending verification |
| `manuscript/references.bib` | BibTeX for verified subset ✅ |

### 7.3 Figures

| Figure | Status |
|--------|--------|
| Fig 1 framework schematic | PaperBanana A/B rendered — **needs regeneration in English-only** |
| Fig 2 study-area map | cartopy lat/lon — **needs regeneration with English dam names** |
| Fig 3–10 | generation scripts planned; data-driven once real forcing runs complete |

### 7.4 Documentation

| Doc | Purpose |
|-----|---------|
| `SCOPE.md v3.3` | Locked scope, contributions, exclusions |
| `docs/CRITIC_PROTOCOL.md` | Codex-adversarial critic procedure (invoked between stages) |
| `docs/KNOWN_GAPS.md` | Honest inventory of stubs and pending items |
| `docs/OUT_OF_REGIME_CASE_STUDY.md` | Lake Erie plan for §5.4 |
| `docs/REVIEWER_DEFENSES.md` | Defenses #1–#4 with code citations |
| `docs/W1_ARTIFACTS.md`, `W1_UPDATE_DEM_HYPSO.md`, `W2_PRIORITIES.md` | Weekly snapshots |

---

## 8. Writing / editorial ground rules (all collaborators)

1. **No Korean in manuscript body, figures, or figure captions.** Use romanized
   place names (Soyang, Chungju, Daecheong, Andong, Yongdam) and the acronym
   **KAAS** (Korean Algae Alert System).
2. **No Korea-first novelty claim.** The novelty is the LLM-agent pattern; the
   Tier A set is the validation test-bed.
3. **No novelty inflation.** Do not say "first", "only", "qualitatively
   different", or "to our knowledge, no published system does X" without a
   cite-counter-cite.
4. **No ghost citations.** Every citation must verify against a primary source
   (DOI or PubMed). Marked `⚠` entries in `references.md` must be resolved
   before submission.
5. **No companion-paper self-citation.** Avoid colliding with the first
   author's prior Korean-reservoir ML work.
6. **Concise, audit-ready, non-breathless prose.** AI verbosity is a known
   problem; Codex-adversarial critic trims every draft before acceptance.
7. **Every claim is code-backed.** If the Methods says it, there is a unit
   test that exercises it.

---

## 9. Known gaps (from `docs/KNOWN_GAPS.md`, public)

- Real ERA5 + K-water forcing integration pending (`data.go.kr` key with
  teammate).
- NIER station codes per lake pending.
- Ground-truth KAAS event roster to populate Table 1 pending.
- Reference verification: 22 `⚠` entries.
- Lake Erie out-of-regime run (§5.4) not yet executed.
- LLM-backend battery (§5.2): the four-backend driver exists as scaffold;
  real runs pending.

---

## 10. Repo layout

```
dev_260414_reservoir/
├─ SCOPE.md                     (locked scope v3.3)
├─ PAPER_PLAN.md                (this file)
├─ configs/
│   └─ lakes_tier_A.yaml        (5-lake geometry + forcing pointers)
├─ docs/                        (critic protocol, reviewer defenses, gaps)
├─ manuscript/                  (markdown drafts; English only)
├─ figures/                     (generation scripts)
├─ output/
│   ├─ figures/                 (rendered PNGs)
│   ├─ logs/                    (thermal validation CSVs, decisions.jsonl)
│   └─ netcdf/                  (archived GLM runs)
├─ src/
│   ├─ agent/                   (policies, orchestrator, mcp_driver, defence)
│   ├─ baselines/               (3DVAR nudge, SOP-derived scripted)
│   ├─ glm_runner/              (bathymetry, build_sim, wrapper)
│   ├─ io/                      (ERA5, K-water, NIER, GEE, alert harvester)
│   └─ analysis/                (ablation, systems_evaluation)
└─ tests/                       (regression; 7/7 green)
```

---

## 11. How to help (for external LLM collaborators)

When asked to review or contribute, please:

1. Keep the **three contributions** intact. Do not reframe the paper as an
   ML forecaster or a Korea-case study.
2. Flag any **novelty-inflation** language (words listed in §8.3) and propose a
   concrete cite-counter-cite replacement.
3. Flag any **ghost citation** (an author / year / DOI combination you cannot
   verify). Do not invent replacements; mark for human verification instead.
4. Keep all **Korean text out** of manuscript body, figures, and code strings
   that surface in the paper. Code comments may stay in English.
5. Prefer **code-backed claims**: if you propose a new method sentence, say
   which module + test backs it, or flag that one is needed.
6. Stay within the 200–250-word Abstract limit and ~9,000-word main-text
   budget. Trim ruthlessly before adding.

---

## 12. Quick-reference canonical citations (verified)

- HAB framing: Paerl & Huisman 2008 *Science*; Huisman et al. 2018 *Nat Rev
  Microbiol*; Ho et al. 2019 *Nature*; Paerl et al. 2011 *STOTEN*.
- GLM+AED2: Hipsey et al. 2019 *GMD*.
- GLM+EnKF (FLARE): Thomas et al. 2020 *WRR*, 10.1029/2019WR026138.
- Delft3D-EnKF: Baracchini et al. 2020 *GMD*, 10.5194/gmd-13-1267-2020.
- Sentinel-2 NDCI: Mishra & Mishra 2012 *RSE*.
- JRC water mask: Pekel et al. 2016 *Nature*.
- ERA5: Hersbach et al. 2020 *QJRMS*.
- DEM-derived bathymetry: Li et al. 2021 *Journal of Hydrology*
  10.1016/j.jhydrol.2021.127092 (replaces earlier ghost citations).
- LLM-water systems direct competition: He et al. 2025 (IWMS-LLM); Ren et al.
  2024 (WaterGPT); Goldshtein et al. 2025 (LLM-EPANET); Rothfarb et al. 2025
  (multi-agent wastewater).
- Lake Champlain Transformer-BiLSTM: arXiv 2512.06598 (2025).

---

## 13. Where to look next

- `CHECKLIST.md` — phase-gate tracker (W0 pre-registration → W5 submission). Current position: W1 complete, W2 blocked on data.go.kr key.
- `docs/REVIEWER_DEFENSES.md` — 18 defenses with attack-response structure.
- `communication/research/` — per-round verification logs from Codex and Gemini (rounds 2–6) and the KAAS event research subagent.
- `scripted_v1_preregistered` git tag (commit 558ea01) — pre-registration lock anchor.

---

*End of PAPER_PLAN.md — hand this whole file to any LLM collaborator before
asking for a contribution.*
