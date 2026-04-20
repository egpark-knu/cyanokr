# CyanoKR W1 Artifacts (Inventory)

> Generated 2026-04-14. This is a checklist of what W1 delivered.

## Design docs

| File | Purpose |
|------|---------|
| `README.md` | Top-level project description + dir structure |
| `SCOPE.md` | **Locked v3** scope — title, Tier A lakes, alert taxonomy, architecture |
| `SCOPE_v2.md` | History (agent-forward refinement) |
| `PLAN.md` | v1 (archived — superseded by SCOPE.md) |
| `data_sources.md` | All APIs + access methods |
| `docs/W1_ARTIFACTS.md` | This file |

## Working code (all import-verified)

| Module | Role |
|--------|------|
| `src/agent/policies.py` | KAAS thresholds + 2-consecutive rule classifier |
| `src/agent/orchestrator.py` | Decision dataclass + scripted baseline (ablation target) + audit log |
| `src/agent/system_prompt.md` | LLM agent role specification |
| `src/io/gee_client.py` | GEE init (project=mas-gmail-agent) |
| `src/io/gee_chla.py` | S-2 NDCI → chl-a (Mishra 2012) |
| `src/io/gee_lst.py` | Landsat ST, MODIS LST |
| `src/io/era5.py` | CDS client + ERA5 → GLM met.csv |
| `src/io/kwater.py` | WAMIS + data.go.kr K-water Mydam API |
| `src/io/nier.py` | NIER water quality API stub |
| `src/io/algae_alert.py` | Historical alert seed + scraper stubs |
| `src/glm_runner/build_sim.py` | Tier A lake config → GLMSim with adjusted morph/layers/outflow |
| `src/glm_runner/wrapper.py` | Full run + netCDF archive + summary (tchla + T) |

## MCP servers (FastMCP)

- `src/mcp_tools/gee_chla/server.py` — chl-a time series tool
- `src/mcp_tools/gee_lst/server.py` — Landsat + MODIS LST
- `src/mcp_tools/alert/server.py` — thresholds + classify + transition
- `src/mcp_tools/log/server.py` — audit trail append + tail
- `src/mcp_tools/glm/server.py` — GLM forecast runner

## Configs

- `configs/lakes_tier_A.yaml` — 5 lakes locked: Soyang, Chungju, Daecheong, Andong, Yongdam

## Smoke tests (notebooks/)

- `01_smoke_test_glm.py` — bundle-archive + raw GLM binary
- `02_end_to_end_smoke.py` — GEE chl-a + LST → classify → log (no GLM)
- `03_probe_auto_station_coverage.py` -- algae-alert automated-station seed coverage
- `04_full_agent_loop_demo.py` — **6-step full pipeline incl. GLM+AED2**

## Validated runs

- Soyang 30-day GLM+AED2: T_surf 21.6 → 26.1°C ✅, PHY_tchla trajectory ✅
- All 5 Tier A lakes: individual GLM runs pass, per-lake thermal profiles differ as expected

## Known blockers (resolve W2)

- `~/.cdsapirc` — ERA5 CDS API credentials
- data.go.kr API key for K-water multi-purpose dam operations (teammate)
- data.go.kr API key for NIER Water Environment Information System (teammate)
- NIER automated-station codes (unlock after keys)
- KAAS ground-truth historical CSV (Playwright scrape + MOE press releases)

## Ablation framework (paper's quantitative spine)

- `scripted_baseline_decision()` is the **ablation target** for LLM vs scripted comparison
- All decisions go to a single JSONL audit log with `agent_variant` field (`llm` | `scripted`)
- Metrics: lead-time curve, alert-level F1, calibration test, divergence flags
