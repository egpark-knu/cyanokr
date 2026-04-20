# Data Sources — Access Manifest

> Central reference for all APIs and data endpoints used in this project.
> **팀원 (data.go.kr)** can provide API keys — request format at bottom.

---

## 1. Meteorological Forcing

### 1.1 ERA5 (Primary)
- **Endpoint**: https://cds.climate.copernicus.eu
- **Access**: CDS API with `~/.cdsapirc` credentials
- **Package**: `cdsapi`
- **Variables needed**: `2m_temperature`, `10m_u_component_of_wind`, `10m_v_component_of_wind`, `surface_solar_radiation_downwards`, `surface_thermal_radiation_downwards`, `2m_dewpoint_temperature`, `total_precipitation`, `surface_pressure`
- **Spatial**: 0.25° × 0.25°
- **Temporal**: Hourly, 1950-present (roughly 5-7 day delay)
- **Role**: GLM primary forcing input

### 1.2 KMA AWS (Cross-validation)
- **Endpoint**: https://apihub.kma.go.kr
- **Access**: KMA API hub account (free)
- **Variables**: T, wind, humidity at AWS stations near reservoirs
- **Role**: Validate ERA5 downscaling; identify stations within 20 km of each dam

### 1.3 NASA POWER (Backup)
- **Endpoint**: https://power.larc.nasa.gov/api/temporal/daily/point
- **Access**: No key, public REST
- **Role**: Backup daily forcing if ERA5 CDS queue is slow

## 2. Hydrology / Reservoir State

### 2.1 K-water Mydam (Primary)
- **Portal**: https://www.kwater.or.kr/mydam
- **API**: Requires registered key (agency user)
- **Variables**: 저수량, 저수위, 유입량, 방류량, 발전방류량
- **Temporal**: Daily (hourly available for select dams)
- **Role**: GLM `inflow.csv` + `outflow.csv`; water-level → layer top constraint

### 2.2 WAMIS (Water Resources Management Info System)
- **Portal**: http://wamis.go.kr
- **API**: http://www.wamis.go.kr/wamis/openapi/
- **Variables**: 유량(하천), 수질, 보 유량
- **Role**: Inflow nutrient load estimation (load = Q × C)

### 2.3 K-water Real-Time Water Quality
- **Portal**: https://water.nier.go.kr
- **API**: https://opendata.kwater.or.kr / data.go.kr Open API
- **Variables**: T, DO, pH, 전기전도도, 탁도, **chl-a (at 자동측정소)**
- **Temporal**: Hourly at 자동측정소
- **Role**: In-situ calibration target

## 3. Satellite Validation

### 3.1 Sentinel-3 OLCI (L2 chl-a)
- **Access**: Copernicus Data Space, or GEE `COPERNICUS/S3/OLCI/WFR/v2` (preferred)
- **Variables**: `chl_nn` (neural-net chl-a), `TSM`, `CDOM`
- **Temporal**: 1-2 days (combined A+B)
- **Spatial**: 300 m
- **Use case**: Reservoirs >1 km diameter (all Tier A/B)

### 3.2 MODIS Terra/Aqua LST
- **GEE**: `MODIS/061/MOD11A1` (Terra), `MODIS/061/MYD11A1` (Aqua)
- **Variables**: Day LST, Night LST
- **Temporal**: Daily
- **Spatial**: 1 km
- **Use case**: Surface water temperature validation

### 3.3 Landsat 8/9 Thermal
- **GEE**: `LANDSAT/LC08/C02/T1_L2`, `LANDSAT/LC09/C02/T1_L2`
- **Variable**: `ST_B10` (surface temperature Kelvin ×0.00341802 + 149)
- **Temporal**: 16-day revisit (8-day combined)
- **Spatial**: 100 m (30 m resampled)
- **Use case**: Finer-scale temp patterns

### 3.4 Sentinel-2 MSI (NDCI cross-check)
- **GEE**: `COPERNICUS/S2_SR_HARMONIZED`
- **Variable**: `B5` (705 nm red-edge) → NDCI
- **Role**: Cross-validation with Sentinel-3 NN chl-a

## 4. GIS / Morphology

### 4.1 Copernicus 30m DEM
- **Local**: `~/Dropbox/GeoAI/07_geodata/dem_30m_copernicus/`
- **Tiles**: N33-N39, E124-E131 (Korea coverage)
- **Use case**: Watershed delineation, catchment slope, pre-impoundment topography

### 4.2 dev_gis_korea Geodata (local, curated)
- **Root**: `/Users/eungyupark/Dropbox/GeoAI/01_2026_project/00_demo/dev_gis_korea/geodata/`
- **Key files**:
  - `Major_River_Basin.gpkg` (4대강 유역)
  - `Medium_Scale_Basin.gpkg` (117 중권역)
  - `standard_watershed.gpkg` (표준유역)
  - `river.gpkg` (하천망)
  - `dem_90.tif` (90m, fast)
  - `slope_all.tif` (전국 경사)
  - `sigungu_all.gpkg` (시군구)
  - `geology.gpkg`, `landuse.gpkg`

### 4.3 Dam H-A-V (Height-Area-Volume) Curves
- **Source**: K-water published per dam
- **Storage**: `data/raw/dam_hav/<dam_name>.csv`
- **Role**: Initialize GLM bathymetry

## 5. Water Quality / Nutrients

### 5.1 NIER 물환경정보시스템
- **Portal**: https://water.nier.go.kr
- **API**: data.go.kr `NIER-*` 시리즈
- **Variables**: TN, TP, BOD, COD, SS, 클로로필-a (monthly-weekly at 관측지점)
- **Role**: AED2 calibration (TN, TP, chl-a) + inflow load

### 5.2 Algae Alert System
- **Portal**: https://www.algae.go.kr
- **Variables**: Cyanobacteria cell counts at 상수원호수 관리지점
- **Role**: Bloom-onset ground truth (>1000 cells/mL = 조류경보 단계 진입)

## 6. data.go.kr APIs (팀원 key access)

### Known available (from user context)
- **산림청_과거산사태 정보** (for companion landslide work — **NOT used here**)

### Needed for this project (request 팀원 to add)
1. **K-water 다목적댐 수문 정보** (일단위 유입/방류/저수)
2. **NIER 물환경정보시스템** (수질 측정 데이터)
3. **K-water 실시간 수질자동측정소 정보** (hourly chl-a)
4. **기상청 ASOS/AWS** (if KMA hub slow)

### Key Storage Convention
- Location: `~/.mas/datagokr_keys.json`
- Format:
  ```json
  {
    "kwater_dam_hydro": {"enc": "...", "dec": "..."},
    "nier_water_quality": {"enc": "...", "dec": "..."}
  }
  ```
- ⚠️ **DO NOT commit to git**. Add to `.gitignore`.

## 7. Request to 팀원 (copy-paste template)

> 교수님 프로젝트에서 아래 data.go.kr API 키가 추가로 필요합니다. 계정에 이미 등록되어 있으면 Encoding/Decoding 키를 공유 부탁드립니다:
>
> 1. K-water 다목적댐 수문 정보 (일단위 유입/방류)
> 2. NIER 물환경정보시스템 (수질 측정)
> 3. K-water 실시간 수질자동측정소 정보 (시단위 chl-a)
>
> (이미 받은 산림청 과거산사태 키는 다른 프로젝트용으로 사용 중입니다.)
