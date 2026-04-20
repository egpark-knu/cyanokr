# CyanoKR

An open-source LLM-agent framework coupling process-based lake simulation with regulatory bloom alert taxonomy.

## Overview

CyanoKR is a decision-support framework in which an LLM agent orchestrates GLM+AED2 simulation against multi-source satellite and in-situ observations through a Model Context Protocol (MCP) interface. The framework re-runs the physics model when forecast and observation disagree while keeping meteorological forcing fixed.

## Key Features

- **MCP-based modular tool interface**: Separates orchestration logic from domain components
- **Regulatory alert taxonomy**: Korean Algae Alert System (KAAS) with swap-compatible design
- **Multi-source observation integration**: Sentinel-2 NDCI, Landsat/MODIS LST, NIER water quality
- **Cross-continental portability**: Validated at 5 Korean reservoirs + Milford Lake (Kansas, USA)

## Results

- Aggregate Landsat thermal RMSE: 3.91°C across five Korean reservoirs (Jun-Sep 2024)
- Per-lake chl-a RMSE: 1.0-20.3 mg/m³
- 3-day Warning lead time at Daecheong ahead of documented KAAS upgrade
- Milford Lake (USA) thermal RMSE: 2.92°C (Landsat), 3.13°C (MODIS)

## Structure

```
src/                    # Framework source code
├── agent/              # LLM agent orchestration
├── analysis/           # LLM-vs-BOA comparison
├── baselines/          # Scripted and SOP baselines
├── forcing/            # ERA5 and dam operations
├── glm_runner/         # GLM+AED2 wrapper
├── io/                 # Data I/O (NIER, KMA, K-water)
└── mcp_tools/          # MCP tool definitions
configs/                # GLM/AED2 configuration files
scripts/                # Reproducibility scripts
output/logs/            # Decision audit logs (CSV/JSONL)
data/milford/           # Milford Lake input data
```

## Requirements

- Python 3.11+
- GLM 3.3.3 via glmpy
- Google Earth Engine access
- ERA5 via CDS API

## Citation

Park, E., Kim, T., Park, J., Jin, A. (2026). CyanoKR: An open-source LLM-agent framework coupling process-based lake simulation with regulatory bloom alert taxonomy. *Ecological Informatics* (submitted).

## License

CC BY-NC 4.0 (Creative Commons Attribution-NonCommercial 4.0 International)

For commercial licensing inquiries, contact egpark@knu.ac.kr.
