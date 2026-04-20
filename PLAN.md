# Research Plan v1 — Korean Multi-Reservoir GLM Paper

> Version: v1 (2026-04-14)
> Status: DRAFT — requires Codex + Gemini dual review per MAS RULE #11
> Target: Water Research (IF ~12.8), full-length research article
> Companion paper: 0_HAB (submitted, river weirs, BACI)

---

## 1. Working Title (3 candidates, to test)

1. **"Multi-lake process-based forecasting of bloom onset in Korean multi-purpose reservoirs using public-data-only GLM+AED2"**
2. **"A headless agentic pipeline for reservoir thermal stratification and cyanobacterial bloom prediction: application to 10 Korean reservoirs"**
3. **"Operational prediction of reservoir cyanobacterial blooms with satellite-constrained GLM+AED2: a multi-lake Korean benchmark"**

Tentative: **Option 2** — emphasises the novel pipeline contribution.

## 2. Research Questions

**RQ1 (primary)**: Can a single calibration framework, driven only by public-API forcing (ERA5/KMA + satellite LST + K-water levels), reproduce observed thermal stratification and chl-a dynamics across 10+ Korean multi-purpose reservoirs with consistent skill?

**RQ2**: Which physical/biogeochemical parameters are **transferable** across reservoirs vs. **site-specific**?

**RQ3**: How many days of **bloom-onset lead time** (chl-a > 25 mg/m³ cyanobacteria alert level) is achievable with operational forcing, and does it depend on thermal structure metrics (Schmidt stability, thermocline depth)?

**RQ4 (methodological)**: How does a pure-API workflow compare to a traditional station-based forcing workflow in terms of skill, reproducibility, and operational cost?

## 3. Scientific Contribution (novelty)

| Contribution | Novelty basis |
|--------------|---------------|
| **Multi-lake joint calibration** (10+ reservoirs) | Most GLM studies are single-lake; multi-lake generalization is rare at this scale |
| **API-only forcing** (ERA5 + KMA + satellite + K-water) | Bypasses station-based forcing; reproducible anywhere in Korea |
| **Satellite-constrained calibration** (Sentinel-3 chl-a, MODIS LST) | Operational-grade without in-situ |
| **Transferability analysis** | Identifies which params are universal vs. site-specific |
| **Bloom-onset lead time map** for Korean dams | Policy-relevant, first at this scale |
| **Headless agentic pipeline** | Demonstrates Codex CLI + MCP-style reproducibility (fits moat report's Option B) |

## 4. Target Reservoirs (N=10-12)

Selection per README.md. Stratification logic:
- **Tier A** (must include, N=5): Soyang, Chungju, Daecheong, Andong, Yongdam (largest, best data)
- **Tier B** (should include, N=3-5): Imha, Juam, Hapcheon, Namgang
- **Tier C** (for transferability test, N=2): Seomjin, Boryeong (or similar smaller reservoir)

## 5. Data Plan (minimum viable dataset)

### 5.1 Meteorological Forcing (daily / 3-hourly)
| Source | Variables | Role | Access |
|--------|-----------|------|--------|
| ERA5 | 2m T, 10m wind, SW/LW rad, dewpoint, total precip | Primary forcing | CDS API |
| KMA AWS | Near-dam station temps, wind | Cross-check, 보정 | apihub.kma.go.kr |
| NASA POWER | Daily T, rad | Backup | power.larc.nasa.gov |

### 5.2 Hydrology Forcing
| Source | Variables | Role |
|--------|-----------|------|
| K-water Mydam | Water level, inflow, outflow, 저수량 | GLM `inflow.csv`, `outflow.csv`, 수위→층두께 보정 |
| WAMIS | 유량 보정, 수질 | 수질 관측지점의 chl-a |

### 5.3 Validation Targets
| Source | Variable | Frequency |
|--------|----------|-----------|
| Sentinel-3 OLCI (L2) | chl-a NN | 1-3 days |
| MODIS Terra/Aqua | LST day/night | 1-2 days |
| Landsat 8/9 ST_B10 | Surface T | 16 days |
| 수질측정망 (NIER) | In-situ chl-a, DO, T profile | Monthly-weekly |
| K-water 수질자동측정소 | Hourly chl-a at select sites | Hourly |

### 5.4 Bathymetry / Morphology
| Source | Detail |
|--------|--------|
| K-water published H-A-V curves | Depth-area-volume per dam |
| Copernicus 30m DEM | Pre-impoundment if needed |
| `dev_gis_korea/geodata/Major_River_Basin.gpkg` | Watershed delineation |

### 5.5 Nutrients (for AED2 biogeochem)
| Source | Variable |
|--------|----------|
| NIER 물환경정보시스템 | TN, TP, inflow nutrient loads at dam inflow stations |
| Literature/4대강 monitoring | Seasonal nutrient load patterns |

## 6. Methodology

### 6.1 GLM Setup
- **Mixing model**: Default GLM 3.x (K-profile parameterization by Hamilton & Schladow 1997)
- **Vertical layers**: Min 10 cm, max 1.0 m, adaptive
- **AED2 modules**: Oxygen, carbon, nitrogen, phosphorus, organic matter, phytoplankton (cyanobacteria + greens + diatoms)

### 6.2 Calibration Framework
- **Stage 1**: Thermal calibration (wind factor `wind_factor`, shortwave `sw_factor`) vs. MODIS/Landsat LST + surface temperature profiles where available
- **Stage 2**: Biogeochem calibration (phyto growth rate, light limitation, sedimentation) vs. Sentinel-3 chl-a + in-situ
- **Optimizer**: PEST++ (IES) or CMA-ES via `glm-py` Python hooks (candidate); fallback = bounded Nelder-Mead
- **Cross-validation**: Leave-one-year-out (LOYO) per lake + leave-one-lake-out (LOLO) for transferability

### 6.3 Metrics
- **Thermal**: NSE, KGE, RMSE on surface T + thermocline depth
- **Bloom**: ROC-AUC for bloom-onset detection (chl-a > 25 mg/m³), F1, lead time
- **Parameter transferability**: Universal vs. site-specific parameter identifiability via GSA (Sobol)

### 6.4 Uncertainty
- **Forcing**: ERA5 ensemble spread as input uncertainty
- **Parametric**: Posterior param samples via IES
- **Propagation**: Monte Carlo (N=100-200) per reservoir-year

### 6.5 Headless Agentic Pipeline
- **Orchestrator**: Python driver with config-per-reservoir
- **Audit trail**: Each run logs commit SHA, config hash, forcing dataset version, metric outputs
- **Reproducibility**: `make reproduce LAKE=Soyang YEAR=2023`

## 7. Figure Plan (target 8-10 main figures)

| # | Figure | Deliverable |
|---|--------|-------------|
| 1 | Study area map (10 reservoirs, basins, monitoring stations) | Mandatory |
| 2 | Schematic pipeline (forcing APIs → GLM+AED2 → validation → metrics) | Mandatory |
| 3 | Thermal structure examples — 3 representative lakes × 3 years | Key |
| 4 | Pareto-front plot of parameter transferability (universal vs. site-specific) | Novel |
| 5 | Chl-a simulation vs Sentinel-3 panel (multi-lake scatter + time series inset) | Key |
| 6 | Bloom-onset ROC + lead-time distribution per lake | Key |
| 7 | GSA Sobol heatmap — which parameters matter where | Novel |
| 8 | Cross-validation results (LOLO transferability map) | Mandatory |
| 9 | Case study: operational forecast during 2024 Nakdong bloom event | Policy hook |
| 10 | Uncertainty bands example (Monte Carlo ensemble) | Robust |

## 8. Timeline (aggressive, agentic)

| Week | Milestone |
|------|-----------|
| **W1 (now)** | Infrastructure: GLM install + smoke test Soyang + ERA5/K-water loaders |
| **W2** | Forcing pipeline complete for all 10 lakes + bathymetry |
| **W3** | Thermal calibration all lakes (single-config parallel); MODIS LST validation |
| **W4** | Biogeochem setup + Sentinel-3 chl-a extraction |
| **W5** | Biogeochem calibration + GSA (Sobol) |
| **W6** | LOYO + LOLO transferability tests |
| **W7** | Draft figures + Results v1 |
| **W8** | Draft Intro + Methods |
| **W9** | Discussion + polish |
| **W10** | Codex/Gemini review round 1 |
| **W11** | Revision round 1 |
| **W12** | De-AI + reference check + submission |

## 9. Risks & Mitigation

| Risk | Mitigation |
|------|-----------|
| In-situ chl-a data insufficient for calibration | Lean on Sentinel-3 + Landsat ST_B10 surface T; cite proxy limitations transparently |
| GLM+AED2 non-convergence on some lakes | Start with Tier A (best-data); use adaptive layer scheme; log failures as negative results (transparency) |
| AED2 parameter explosion | Bayesian prior from literature; GSA to prune; fix globally-insensitive params |
| 팀원 access to data.go.kr API keys required | Inventory APIs, request explicit key share from 팀원 in bundled format |
| Reviewer: "single-lake GLM papers already exist" | **Multi-lake transferability + API-only + agentic pipeline is the novelty** — frame explicitly |
| Companion 0_HAB paper overlap in framing | Clear delineation in Introduction: observational vs mechanistic; cite companion |
| Compute for N=10 × Monte Carlo 200 runs × 10 years | Parallelization via Codex/Gemini CLI batch; ~2000 GLM runs are minutes each, tractable |

## 10. Tier Classification (Quality Gates per MAS RULE #3)

| Artifact | Tier | Required Reviews |
|----------|------|------------------|
| Research plan (this doc) | W3 + Research planning | Codex + Gemini dual APPROVED |
| Forcing pipeline code | T3 | Codex + Gemini |
| GLM wrapper code | T3 | Codex + Gemini |
| Calibration code | T3 | Codex + Gemini |
| Manuscript | W3 | Codex + Gemini full review |
| Figures | W3 | Must have 2+ PaperBanana variants |

## 11. Companion Paper Delineation (critical for WR editors)

The 0_HAB submission is a **causal inference / observational** paper on river **weirs** (Four Major Rivers dammed reaches). This new paper is a **mechanistic forecasting / process modeling** paper on **reservoirs** (multi-purpose dams in headwater basins).

No overlap in:
- Systems (river weir pools vs deep stratified reservoirs)
- Methods (satellite BACI vs GLM+AED2 process)
- Contribution (causal effect of impoundment vs. predictive skill of process model)

Should 0_HAB paper be accepted by the time we submit, cite as companion and leverage.

## 12. Questions for Sponsor (박은규 교수) — BEFORE Codex/Gemini Review

1. **Reservoir selection**: OK with tier A/B/C as listed? Any lake must-include/must-exclude?
2. **Data keys**: Can 팀원 share K-water Mydam API key + NIER water quality API key (similar to 산림청 example)?
3. **Timeline**: 12-week plan OK, or tighter/looser?
4. **Journal fallback**: If Water Research rejects, fallback to RSE or Hydrology & Earth System Sciences?
5. **Companion framing**: In intro, cite 0_HAB as companion work (still in review) or wait for its decision?

---

## Next Actions (immediate)

1. Write `data_sources.md` with API detail + access methods
2. Copy reusable utilities from `dev_gis_korea/tools/common/` and `tools/hydro/`
3. `pip install glm-py` + smoke test
4. Document what `data.go.kr` APIs we need (for 팀원 request)
5. Send plan to Codex + Gemini for independent review (per MAS RULE #11 research planning protocol)
