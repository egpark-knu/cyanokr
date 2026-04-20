# CyanoKR — Final Scope (v3.3, Locked)

> **v3.3 (2026-04-14 15:17) — reviewer-devil's-advocate integration**
> v3.1: Codex review integrated (physics-in-loop emphasis)
> v3.2: "first in Korea" framing removed
> v3.3: manuscript-writer reviewer identified three fatal novelty/ablation/transferability flaws; corrected.
> Supersedes SCOPE_v2.md. v1 PLAN.md archived.

---

## Locked Decisions

| Item | Decision |
|------|----------|
| Title | **CyanoKR** |
| Full title | *CyanoKR: An LLM-Agent Decision Support Framework for Autonomous Cyanobacterial Bloom Early Warning in South Korean Multi-Purpose Reservoirs* |
| Target journal | Water Research (IF ~12.8) |
| Study sites | **Tier A × 5**: Soyang, Chungju, Daecheong, Andong, Yongdam |
| Alert taxonomy | Use **existing KAAS** (Caution / Warning / Bloom) — do not invent our own |
| DNN | **Use only if genuinely required** — no forced baseline |
| Companion paper | **Do not cite 0_HAB**. Stand alone. |
| Implementation | **MCP-based** (Codex CLI + FastMCP servers — WildfireKR approach) |
| Judgment calls | Spawn **new Codex agent as human proxy** and proceed. Do not ask user mid-work. |
| Compute | MacBook + local GLM binary. No GPU required unless DNN invoked. |
| Timeline | 12 weeks (see below). Continuous work. |

## Hero / Tool / Helper Roles

| Role | Component |
|------|-----------|
| **Hero (paper's central contribution)** | The LLM-agent that orchestrates everything |
| **Physics tool** | GLM+AED2 (called by agent via MCP) |
| **Observation tools** | GEE (S3 chl-a, MODIS LST, Landsat ST), K-water Mydam scraper, NIER water-quality scraper |
| **Forcing tool** | ERA5 (CDS), KMA (APIHub) |
| **Policy tool** | KAAS mapping (Caution/Warning/Bloom thresholds) |
| **Helper (optional, invoked only if needed)** | DNN surrogate for fast inference, when GLM compute becomes a bottleneck |

## Alert Taxonomy (KAAS, K-water/NIER)

| Level | Trigger condition (chl-a, cyano cells) | Agent action |
|------|--------------------------|--------------|
| **Caution** | chl-a >= 15 mg/m^3 OR cyanobacterial cells >= 1,000 cells/mL (two consecutive observations) | Agent: Activate 7-day forecast, increase satellite poll cadence |
| **Warning** | chl-a >= 25 mg/m^3 OR cyanobacterial cells >= 10,000 cells/mL | Agent: Issue alert, recommend in-situ sampling increase |
| **Bloom** (alarm) | chl-a >= 100 mg/m^3 OR cyanobacterial cells >= 1,000,000 cells/mL | Agent: Escalate; compute mitigation scenarios (inflow / outflow adjustment) |

The paper evaluates the agent's **ability to predict transitions between these levels** with 7-14 day lead.

## Paper Narrative (tight, no tangents)

> **Novelty framing (global, methodological)**: The contribution is *methodological*, not geographic. "First application in Korea" is NEVER the claim. Korea is the test-bed; the methodology generalizes.

**Opening**: Cyanobacterial HABs are accelerating globally in eutrophic reservoirs under warming climate and increased nutrient loading. Existing AI-HAB work produces point predictions (CNN/Transformer chl-a regression, EPA CyAN products) but **no autonomous management loop** — human operators must still interpret, run physics models, cross-check observations, and issue regulatory alerts.

**Tension**: Can a generic framework — in which an LLM-agent orchestrates a deterministic process model, satellite + in-situ observations, and a nation's regulatory alert protocol — deliver bloom-onset decisions that are simultaneously (a) more timely than human operators, (b) policy-compliant, and (c) auditable?

**Contribution — three-legged, globally general** (v3.3 — anti-reviewer-rejection hardened):

1. **LLM-mediated adaptive recalibration.** The LLM does not consume static model output; it critiques GLM+AED2 forecasts against satellite + in-situ observations and, when the residual exceeds a data-driven tolerance, re-parameterises the forcing window and reruns the simulation. We **explicitly differentiate** from classical data-assimilation approaches (the FLARE GLM+EnKF system in Thomas et al. 2020; 3D EnKF on Delft3D lakes in Baracchini et al. 2020; particle filters; 3DVAR/nudging): those approaches optimise state or parameter estimates against a mathematically specified cost; our agent chooses *which* forcing to perturb and *which* observations to trust based on natural-language reasoning over tool outputs. We provide a classical 3DVAR-nudge baseline as a control, so the added value of LLM-mediated choice over a fixed DA nudge is *measured*, not claimed.

2. **Policy-grounded decision taxonomy.** Agent output is bound to a legally-binding national alert protocol (here: Korea's KAAS Caution/Warning/Bloom, equivalent in role to WHO cyanotoxin guidance, US EPA CyAN tiered advisories, and EU WFD chemical-ecological classification). Using a live regulatory taxonomy rather than invented thresholds is itself the methodological point — the framework applies unchanged to any country's protocol.

3. **Blind, pre-registered LLM-vs-scripted ablation.** Same MCP tool set, **three** drivers: (a) the LLM orchestrator, (b) a fixed decision-tree scripted baseline pre-registered and timestamped *before* the 2023–2024 validation run, and (c) a second scripted baseline derived directly from the published K-water / NIER KAAS operator standard operating procedure (SOP) — *not* authored by this paper's authors. δ-F1 and δ-lead-time against (b) and (c) together isolate LLM value from strawman-baseline bias.

**Test-bed**: 5 well-instrumented temperate multi-purpose reservoirs (Soyang, Chungju, Daecheong, Andong, Yongdam) spanning 36 – 2 900 Mm³ storage and 70 – 118 m depth, with 2018-2024 hindcast + 2024 operational window. Selection criterion is *diversity of instrumentation density and hydrologic regime*, not national exemplar status. We call the within-test-bed experiment **robustness across instrumentation density**, not *transferability*; genuine transferability is demonstrated in the Discussion via an out-of-regime public-data hindcast on one international lake (candidates: Lake Erie or Lake Taihu).

**Evidence** (v3.3 tightened):
- Every decision auditable (JSONL log with tool calls, reasoning, divergence flags)
- Alert-event counts per lake × level reported **in Table 1 up front**; lakes with n<5 events are moved to a case-study panel and excluded from headline F1 (honest statistics)
- Measurable lead-time curves on national-protocol transitions (target: ≥ 7-day before observed Warning onset), evaluated only where ground-truth sampling cadence permits
- Triple ablation: LLM vs. (pre-registered scripted tree) vs. (SOP-derived scripted) on same MCP tool set
- Controlled comparison against a classical 3DVAR-nudge data-assimilation baseline (from EnKF-GLM literature) so LLM-mediated adaptation is measured against DA, not against nothing
- Robustness across instrumentation density: data-rich (Soyang, hourly in-situ) vs. sparse (Yongdam, monthly) — within-test-bed; a Discussion-section out-of-regime case study demonstrates true transferability

**Closing**: Agent-led management of physical environmental systems with process models *inside* the reasoning loop is feasible now with public-API data only. The blueprint generalizes (i) across eutrophication-prone reservoirs in any climate where a coupled thermal-biogeochemical model exists, and (ii) methodologically to any domain where a process model + observation + policy must be reconciled in real time (air-quality episodes, flood-warning protocols, dispersion-based chemical emergencies).

## Architecture (MCP-based)

```
┌────────────────────────────────────────────────────────────────┐
│  CyanoKR Agent (Codex CLI orchestrator)                         │
│  ├── System prompt: role, alert policy, tool manifest           │
│  ├── Planner: "what data, when, why?"                            │
│  ├── Tool calls (via MCP):                                        │
│  │   ├── glm_tool         — run GLM+AED2 given config            │
│  │   ├── era5_tool        — fetch/regrid ERA5 forcing            │
│  │   ├── gee_chla_tool    — Sentinel-3 OLCI time series          │
│  │   ├── gee_lst_tool     — MODIS/Landsat LST                    │
│  │   ├── kwater_tool      -- Mydam water level / inflow / outflow │
│  │   ├── nier_tool        -- water-quality network chl-a/T/TN/TP  │
│  │   ├── alert_tool       — KAAS status lookup + threshold  │
│  │   └── log_tool         — append to audit trail (required)     │
│  ├── Critic: "does forecast contradict observation or policy?"    │
│  └── Decision: no-op | advisory | Caution | Warning | Bloom             │
└────────────────────────────────────────────────────────────────┘
```

Each MCP tool is a FastMCP server under `src/mcp_tools/<tool>/server.py`. Codex CLI connects via `~/.codex/config.toml` with each tool registered.

## Agent Decision Protocol (for the paper + for implementation)

1. **Agent receives**: date `D`, lake `L`
2. **Agent plans**: what does recent state look like? Pull last 14 days of in-situ/sat via MCP calls.
3. **Agent decides observation need**: cloud-coverage on recent S3? gap in in-situ? → pull more
4. **Agent runs physics**: `glm_tool(lake=L, from=D-90, to=D+14, forcing=ERA5_latest)`
5. **Agent critiques**: does forecast chl-a diverge from observation by > X? retune? rerun?
6. **Agent classifies**: map forecast to KAAS level via `alert_tool`
7. **Agent issues**: decision + justification (natural language) + audit log
8. **Hindcast eval**: compare agent's D-day decision to actual D+7, D+14 observed

## Evaluation (paper's quantitative spine)

| Metric | Measures |
|--------|----------|
| Lead-time curve | How many days before actual Caution→Warning transition does the agent issue warning? |
| Alert-level F1 (per lake) | Agent's level prediction vs. actual |
| Calibration test | Does the agent's self-reported confidence match accuracy? |
| Ablation: LLM vs scripted | Replace LLM planner with fixed rule — does accuracy drop? |
| Transferability: Soyang → Yongdam | Agent moves from data-rich to data-sparse — does it adapt? |
| Audit trail completeness | % decisions with full trail (target: 100%) |

## Directory-of-work

```
dev_260414_reservoir/
├── README.md
├── SCOPE.md                        ← this doc (v3 locked)
├── data_sources.md
├── SCOPE_v2.md                     ← kept as history
├── PLAN.md                         ← v1, archived
├── configs/
│   └── lakes_tier_A.yaml           ← 5 lakes locked
├── src/
│   ├── mcp_tools/                  ← one MCP server per tool
│   │   ├── glm/
│   │   ├── era5/
│   │   ├── gee_chla/
│   │   ├── gee_lst/
│   │   ├── kwater/
│   │   ├── nier/
│   │   ├── alert/
│   │   └── log/
│   ├── agent/
│   │   ├── orchestrator.py         ← skeleton
│   │   ├── policies.py             ← KAAS thresholds
│   │   └── system_prompt.md
│   ├── io/                         ← common IO utils
│   ├── forcing/                    ← ERA5 builder
│   ├── glm_runner/                 ← glm-py wrapper
│   └── analysis/                   ← hindcast eval
├── data/
│   ├── raw/dam_hav/                ← bathymetry
│   ├── raw/era5/
│   ├── raw/gee/
│   └── processed/<lake>/
├── models/glm_aed/                 ← glmpy binary
├── output/
│   ├── figures/
│   ├── tables/
│   └── logs/                       ← audit trails
├── manuscript/                     ← MD → DOCX
└── refs/
```

## What Is NOT in scope (v3)

- 0_HAB companion discussion or citation
- Multi-lake joint BACI inference (that's 0_HAB's territory)
- DNN as primary prediction (only as helper if bottleneck hit)
- More than 5 lakes in v1 paper (Tier B can be follow-up paper)
- River weirs (out of scope — 0_HAB territory)

## 12-Week Timeline (continuous, watchdog-monitored)

| Week | Milestone | Gates |
|------|-----------|-------|
| W1 (this) | MCP tool scaffold, Soyang smoke test, ERA5+K-water+GEE loaders | Codex review ✓ |
| W2 | All 5 lakes forcing ready, first GLM run all 5 | |
| W3 | GLM thermal calibration all 5 | LST validation |
| W4 | AED2 biogeochem setup + Sentinel-3 extraction | |
| W5 | Biogeochem calibration | chl-a RMSE < 20 mg/m³ target |
| W6 | Agent orchestrator integration with MCP tools | |
| W7 | 2018-2022 hindcast run (all 5 lakes) | |
| W8 | 2023-2024 validation + KAAS mapping | F1, lead-time curves |
| W9 | Ablation (LLM vs scripted) + transferability | |
| W10 | Draft figures + Results | |
| W11 | Draft Intro/Methods/Discussion | Codex + Gemini review |
| W12 | De-AI, refs, submission | WR submission |
