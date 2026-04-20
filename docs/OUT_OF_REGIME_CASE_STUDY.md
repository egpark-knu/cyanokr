# Out-of-Regime Case Study — Defense #3 scoping

> 2026-04-14. Reviewer defense #3 claims genuine transferability will be
> demonstrated on one reservoir outside Korea's temperate East-Asian monsoon
> regime. This file scopes how that will be done.

## Candidate lakes

| Candidate | Location | Why suitable | Public data availability |
|-----------|----------|--------------|--------------------------|
| **Lake Erie** (US/Canada) | Great Lakes | Well-documented HAB record (2011 Toledo event), different climate (cold-continental), CyAN data public | **NOAA CO-OPS** water level, **USGS** inflow, **EPA CyAN** chl-a, **MODIS LST via GEE** ✅ |
| **Lake Taihu** (China) | Yangtze plain | Frequent Microcystis blooms, tropical-subtropical, published meteorology | **ERA5** forcing, **NSOAS** chl-a or MODIS, inflow/outflow limited |
| Lake Okeechobee (US) | Florida | Warm subtropical, famous 2018 bloom | NOAA + USGS data available |
| Lake Winnipeg (Canada) | Boreal | Different climate entirely | Data sparser |
| Lake Victoria (Africa) | Tropical | Very different regime | Limited public data |

**Recommendation: Lake Erie** — highest-quality public data, well-documented protocol (CyAN), best for a defensible demonstration.

## Framework port

The CyanoKR codebase already works with any (lat, lon, max_depth, surface_area_km2).
The *only* changes required for Lake Erie:

1. `configs/lakes_out_of_regime.yaml` — new config:
   ```yaml
   lakes:
     erie:
       name_en_local: Lake Erie
       name_en: Lake Erie
       lat: 41.8  # centroid of western basin
       lon: -83.0
       basin: Great Lakes
       capacity_Mm3: 484000     # 484 km³ total
       surface_area_km2: 25821
       max_depth_m: 64
       dam_crest_elev_m: 174.0  # IGLD85 reference
   ```

2. `src/io/era5.py` — already works globally (CDS covers world)
3. `src/io/gee_chla.py` — already works globally (S2 covers world)
4. `src/io/gee_lst.py` — already works globally (MODIS/Landsat cover world)
5. `src/io/kwater.py` — NOT used; replace with `src/io/usgs_noaa.py` (TODO)
6. `src/agent/policies.py` — swap taxonomy from KAAS to **CyAN tiers**
   (Low / Moderate / High / Very High cyanobacteria WHO-aligned)

## Minimal viable Erie experiment (for Discussion section)

**Period**: Jun – Oct 2019 (well-documented bloom, EPA CyAN active)
**Tools wired**:
- ERA5 for meteorology
- GEE Sentinel-2 NDCI for chl-a proxy
- MODIS LST for surface T validation
- EPA CyAN weekly composites for ground truth chl-a tier

**Expected output**: One figure showing
(a) CyAN tier timeline 2019,
(b) agent-predicted tier (scripted_v2_sop with CyAN-aligned thresholds),
(c) lead-time distribution for transitions to "High" and "Very High".

**This is NOT a calibration run** — it is a framework-applies-unchanged
feasibility demonstration. Only scripted_v2_sop (with CyAN taxonomy) and
scripted_v1 are in scope; LLM agent is optional for the Discussion figure.

## CyAN-aligned taxonomy (for transliteration)

| CyAN Tier | Cyano cell-equivalent (CI) | Rough chl-a equivalent | Closest KAAS match |
|-----------|---------------------------|-----------------------|-------------------------|
| None / Low    | < 10^4 cells/mL (CI < 0.25) | < 10 mg/m^3    | none |
| Moderate      | 10^4 -- 10^5 (CI 0.25 -- 1) | 10 -- 25 mg/m^3 | Caution |
| High          | 10^5 -- 10^6 (CI 1 -- 4)    | 25 -- 100       | Warning |
| Very High     | > 10^6 (CI > 4)             | > 100           | Bloom |

This mapping is standard in the WHO-aligned cyanotoxin literature. The
framework's taxonomy module (`policies.py`) would accept a different
threshold dict to run the CyAN version — no code change, just config.

## Implementation effort

- `src/io/usgs_noaa.py` Lake Erie I/O loaders: **1 day**
- `configs/lakes_out_of_regime.yaml`: **1 hour**
- `src/agent/policies_cyan.py` CyAN taxonomy module: **2 hours**
- Erie 2019 bloom-season hindcast run: **1 day** (including debugging bathymetry differences — Erie is shallow and very large)
- Discussion figure: **1 hour**

Total: ~3 days of focused work. This is a low-cost, high-defensibility move.
