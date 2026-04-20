# W1 Update — DEM-derived Hypsography (2026-04-14)

> Post-Codex-review improvement. Resolves the "synthetic parabolic hypsography"
> killer concern by replacing the parabola with a DEM-derived H-A-V curve
> anchored to the published K-water dam crest elevation.

## What changed

| Before | After |
|--------|-------|
| `_synthetic_hypsograph()` — parabolic A(h) ∝ (h/hmax)² | `dem_derived_hypsograph()` — slice Copernicus 30 m DEM around dam centroid |
| Surface area = target (direct), profile shape = math only | Surface area = target (rescaled), profile shape = **actual valley topography** |
| No reviewer defense | Reproducible from public DEM; cite Harrington & Hamilton 2005; Soulignac et al. 2017 |

Source flag `"dem_derived_copernicus_30m"` appears in the morphometry
metadata and is preserved in run logs for traceability.

## Verification

All 5 Tier A lakes now build + run with DEM hypsography:

| Lake | crest_elev (m EL) | 30-day T_surf result |
|------|-------------------|----------------------|
| Soyang    | 198 (published)     | 21.3 → 25.5 °C |
| Chungju   | 145 (published)     | 21.6 → 25.7 °C |
| Daecheong |  80 (published)     | 20.7 → 24.3 °C |
| Andong    | 161 (published)     | 21.8 → 31.9 °C ⚠ |
| Yongdam   | 266 (published)     | 21.4 → 25.7 °C |

Andong's 31.9 °C final surface T is high — likely due to placeholder
Falling-Creek forcing being too warm for shallower Andong bathymetry. Will
correct once real ERA5 forcing is wired (W2 task 1–2).

## Remaining divergence flags to mark in decisions

- `aed2_us_defaults_inherited` — biogeochem parameters still from Falling Creek
- `placeholder_falling_creek_forcing` — BCs not yet Korean ERA5
- `hypsography_source=dem_derived_copernicus_30m`

The first two must be cleared before any paper result can be quoted; the
third is acceptable if cited properly.
