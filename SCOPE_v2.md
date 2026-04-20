# Scope v2 — Agent-Forward Refinement

> v2 (2026-04-14 14:15)
> v1 PLAN.md is superseded. The hero is the **agent**, not GLM/DNN.

---

## 0. What Changed From v1

**v1 mistake**: GLM was framed as the hero ("multi-lake GLM calibration framework"). This is just another process-model paper. Reviewers would say "single-lake GLM papers exist" or "calibration isn't novel."

**v2 correction**: The **LLM-agent** that *orchestrates* physics + observation + policy rules IS the scientific contribution. GLM is a tool the agent calls. DNN (if used) is an optional helper. The paper answers: **"Can an autonomous agent actually manage reservoir HABs?"**

This aligns with:
- WildfireKR framing (same authoring team, same identity)
- Moat report's Option B (Headless Agentic Geoscience Pipeline)
- The gap identified in WebSearch: no LLM-agent paper exists for HAB operations

---

## 1. Wildfire Paper Template (for reference)

> **"WildfireKR: An LLM-Agent Decision Support Framework for Autonomous Wildfire Spread Simulation in South Korea"**

Formula: `{CatchyName}KR: An LLM-Agent {FrameworkType} for Autonomous {PhysicalProcess} {Verb} in South Korea`

Mirror for this paper:
`{CatchyName}KR: An LLM-Agent {DecisionSupport/Operational/Monitoring} Framework for Autonomous {HAB/Bloom/Cyanobacterial} {Forecast/Monitoring/Management} in {South Korean Reservoirs/Multi-Purpose Dams}`

---

## 2. Competitive Landscape (what exists, what we can claim)

### Existing LLM-water papers (2025-2026)
| System | Domain | What it does | Gap for us |
|--------|--------|-------------|-----------|
| **IWMS-LLM** | Water resources mgmt (general) | Workflow orchestration | Not HAB, not physics model |
| **WaterGPT** | Hydrology Q&A + images | Conversation + multimodal | Not autonomous ops, not process-model-in-loop |
| **LLM-EPANET** | Water pipe networks | NL → EPANET sim | Different system (not lakes) |
| **Multi-agent LLM wastewater** | WWTP operation | Real-time control | Different system (plants, not lakes) |

### Existing AI-HAB papers (2025-2026)
| Paper | Approach | Gap for us |
|-------|----------|-----------|
| Transformers for Lake Champlain CyanoHAB | Pure DL prediction | No physics, no agent, no management |
| BiLSTM/CNN CyanoHAB intensity | Pure DL classification | No physics, no agent |
| CyAN (EPA) satellite | Static data product | Not agentic, not predictive, no process integration |
| Frontiers Lake Erie autonomous monitoring | Robotic/buoy sensors | Hardware-focused, no LLM orchestration |
| Water Research Foundation AI-HAB | ML early warning | Closed-source, no physics-in-loop |

### Our unique claim space
> **No existing paper has an LLM-agent orchestrating physics (GLM+AED2) + satellite + in-situ + policy rules for autonomous HAB monitoring and early warning in reservoirs.**

This is defensible, narrow, and high-impact.

---

## 3. Title Candidates (4 final, agent-forward)

### Candidate A — "CyanoKR" (closest parallel to WildfireKR)
> **"CyanoKR: An LLM-Agent Decision Support Framework for Autonomous Cyanobacterial Bloom Early Warning in South Korean Multi-Purpose Reservoirs"**

- **Pros**: Direct sibling to WildfireKR. Brand continuity. "Autonomous early warning" = operational message.
- **Cons**: "Early warning" sounds like a system, not a paper

### Candidate B — "ReservoirGuardKR"
> **"ReservoirGuardKR: An LLM-Agent Framework Coupling Process Models, Satellite Observation, and Policy Rules for Autonomous Bloom Management in South Korean Reservoirs"**

- **Pros**: Explicit about coupling mechanism. "Management" >> "prediction."
- **Cons**: Longer; "Guard" metaphor may read as commercial

### Candidate C — "BloomSentinelKR"
> **"BloomSentinelKR: An Autonomous LLM-Agent for Coupled Physical–Biogeochemical Simulation and Cyanobacterial Bloom-Onset Alerting in South Korean Reservoirs"**

- **Pros**: "Sentinel" evokes Copernicus + watchman; conveys agent posture
- **Cons**: Could be confused with Sentinel satellite

### Candidate D — "HAB-AgentKR"
> **"HAB-AgentKR: An LLM-Agent Orchestrating GLM+AED2, Sentinel-3, and Operational Data for Autonomous Cyanobacterial Bloom Management in South Korean Reservoirs"**

- **Pros**: Name IS the claim (HAB + Agent). Lists what it orchestrates.
- **Cons**: "Orchestrating" may be too on-the-nose

**Recommended**: **A (CyanoKR)** for brand continuity with WildfireKR. Paper framing then stresses **management/warning**, not just prediction.

---

## 4. Revised Research Questions (agent-first)

**RQ1 (The Agent Question, primary)**: Can an LLM-agent autonomously orchestrate a coupled (physics + satellite + in-situ) workflow to produce **operational bloom-onset alerts** for multiple Korean reservoirs with skill comparable to or better than a human-curated pipeline?

**RQ2 (The Physics-In-Loop Question)**: Does coupling GLM+AED2 (physical process) *within* the agent loop add skill beyond pure ML prediction models (Transformer/BiLSTM baselines)?

**RQ3 (The Transferability Question)**: Can the agent self-adjust when moved from a well-instrumented reservoir (e.g., Soyang with in-situ chl-a hourly) to a data-sparse one (e.g., Namgang with monthly only)?

**RQ4 (The Decision Question)**: When the agent's alert diverges from the historical 조류경보제 (Korean algae alert system) decision, what drives the divergence, and is it defensible?

---

## 5. Paper Contribution (reviewer-proof framing)

**Methodological**:
- First LLM-agent paper where a physics model (GLM+AED2) is a *tool* the agent calls on demand, not a static pre-computed input
- Agent-driven data fusion loop: satellite ↔ in-situ ↔ model forecast, with the agent deciding what to pull, when, and how to reconcile

**Domain**:
- First multi-reservoir HAB management demonstration in Korea with publicly-available data only
- Operational-grade bloom-onset alerts with defensible lead time (reviewer test: 7-14 days?)

**Systems**:
- Reproducible, auditable pipeline (every decision logged) — answers "is this black box?" directly

## 6. Architecture Sketch (for Methods section)

```
┌─────────────────────────────────────────────────────────────────┐
│  LLM-Agent (Orchestrator)                                        │
│  ├── Planner: "what data, when, why?"                            │
│  ├── Tool caller: GLM, AED2, GEE, ERA5, NIER, K-water            │
│  ├── Critic: "does this forecast contradict observation?"         │
│  └── Action policy: alert / advisory / no-op                      │
└─────┬───────────────────────────────────────────────────────────┘
      │ calls
      ▼
┌─────────────────────────────────┐     ┌─────────────────────────┐
│ Physics Tools                    │     │ Observation Tools         │
│ - GLM+AED2 (thermal + biogeochem)│     │ - Sentinel-3 OLCI chl-a  │
│ - glm-py wrapper                 │     │ - MODIS LST              │
└─────────────────────────────────┘     │ - Landsat ST             │
                                         │ - NIER water quality     │
┌─────────────────────────────────┐     │ - K-water dam ops        │
│ (Optional) ML Surrogate          │     └─────────────────────────┘
│ - DNN for fast bloom-onset       │
│ - Only used if budget-limited    │
└─────────────────────────────────┘
```

**Key design decision**: GLM is called **per-request** by the agent when forecasts are needed, not as a static monthly batch. This is what makes the agent central.

## 7. Data Feasibility Check (what we can do TODAY)

| Data | Status | Blocker |
|------|--------|---------|
| ERA5 forcing | ✅ CDS API, user has account | None |
| Sentinel-3 chl-a | ✅ GEE `COPERNICUS/S3/OLCI/WFR/v2` | None |
| MODIS LST | ✅ GEE `MODIS/061/MOD11A1` | None |
| Landsat ST | ✅ GEE `LANDSAT/LC08/C02/T1_L2` | None |
| GLM+AED2 | ✅ `glmpy 0.5.0` installed, smoke test OK | None |
| NIER water quality | ⚠️ Public portal exists, API key nice-to-have | Scrapable if needed |
| K-water dam ops | ⚠️ 팀원 API key request sent | Scrapable from Mydam if needed |
| Dam bathymetry (H-A-V) | ⚠️ K-water published PDFs per dam | Workaround: Copernicus 30m DEM pre-impoundment + water level range |
| In-situ chl-a hourly | ⚠️ K-water 자동측정소 — 5-8 sites | Sufficient for Tier A calibration |
| KMA AWS stations | ✅ APIHub | None |
| 조류경보제 historical | ⚠️ algae.go.kr — 수동 scrape | Doable as one-time harvest |

**Verdict**: We can execute TODAY with conservative data. No blocking dependency on 팀원 keys.

## 8. Risks To Agent-Forward Framing

| Risk | Mitigation |
|------|-----------|
| Reviewer: "This is just LLM + prompt engineering" | Show ablation: agent-orchestrated workflow vs. scripted pipeline with same tools. Measure decision quality, not just accuracy. |
| Reviewer: "Why not just use an ML model?" | RQ2 answers this with explicit baseline (Transformer/BiLSTM) |
| Reviewer: "Physics model is a black box in this framing" | All GLM runs logged + reproducible; add appendix on GLM parameter settings |
| Reviewer: "Agents aren't reliable for operational decisions" | Show agent tends to be **conservative** (false-positive rate > false-negative); policy-aligned bias |
| Reviewer: "Sample size = 10 lakes is too small" | Frame as *case study + methodology paper*, not general-population inference |

## 9. Decision Points (need 박은규 교수 input)

1. **Title**: A (CyanoKR) recommended — OK?
2. **# reservoirs**: Keep at 10, or start with 5 Tier A to speed up?
3. **Alert policy**: Map to existing Korean 조류경보제 (단계 1/2/3)? Or define our own levels?
4. **Baseline ML**: Include Transformer baseline (significant work) or cite Lake Champlain Transformer paper and skip?
5. **Companion 0_HAB**: Cite as companion in intro? Or wait for 0_HAB acceptance first?
6. **Agent stack**: Use Codex CLI + MCP tools (matches WildfireKR approach) vs. raw GPT-4/Claude API?

## 10. Immediate Next Actions (this session)

1. ✅ This SCOPE_v2.md
2. Send summary to Telegram for 교수님 판단
3. Delete/archive v1 PLAN.md bias ("GLM is hero" framing)
4. Write agent architecture skeleton (`src/agent/orchestrator.py`)
5. Build first forcing loader (ERA5) so tomorrow we can drive Soyang smoke test
