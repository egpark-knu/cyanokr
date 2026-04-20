#!/usr/bin/env bash
# Fetch real forcing for all 5 Tier A lakes -- runs as soon as blockers are resolved.
#
# Prerequisites:
#   - ~/.cdsapirc                       CDS ERA5 credentials (FREE registration at cds.climate.copernicus.eu)
#   - K-water:                          keyless WAMIS public API (PRIMARY since v0.7.5).
#                                       data.go.kr key (~/.mas/datagokr_keys.json) used only as fallback.
#   - NIER:                             data.go.kr dataset 15118794 subscription approval.
#                                       Time-boxed Playwright fallback at
#                                       src/io/nier_water_quality_playwright.py activates 2026-04-19
#                                       if approval delayed (--allow-playwright-fallback).
#
# Usage:
#   bash scripts/01_fetch_real_forcing.sh                            # all 5 lakes, default period
#   bash scripts/01_fetch_real_forcing.sh soyang 2018-01-01 2024-12-31
#   bash scripts/01_fetch_real_forcing.sh --allow-playwright-fallback  # opens NIER fallback
#
# Exit codes:
#   0 -- all blocks succeeded
#   2 -- ERA5 credentials missing; fix ~/.cdsapirc and re-run
#   3 -- K-water WAMIS unreachable AND data.go.kr fallback also failed
#   4 -- NIER both data.go.kr key and Playwright contingency unavailable
#   5 -- one or more lakes returned partial data; inspect log

set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "${REPO}"

DEFAULT_LAKES=(soyang chungju daecheong andong yongdam)
DEFAULT_START="2018-01-01"
DEFAULT_END="2024-12-31"

ALLOW_PLAYWRIGHT_FALLBACK=0
POSITIONAL=()
for arg in "$@"; do
    case "$arg" in
        --allow-playwright-fallback) ALLOW_PLAYWRIGHT_FALLBACK=1 ;;
        *)                           POSITIONAL+=("$arg") ;;
    esac
done

if [[ ${#POSITIONAL[@]} -ge 1 ]]; then
    LAKES=("${POSITIONAL[0]}")
else
    LAKES=("${DEFAULT_LAKES[@]}")
fi
START="${POSITIONAL[1]:-$DEFAULT_START}"
END="${POSITIONAL[2]:-$DEFAULT_END}"

PY=".venv/bin/python"
PARTIAL_FAILURE=0

for LAKE in "${LAKES[@]}"; do
    echo ""
    echo "============================================================"
    echo ">>> [${LAKE}] ${START}..${END}"
    echo "============================================================"

    # --- (1) ERA5 met forcing (skippable when CDS creds absent) ------------
    # Multi-month ranges use fetch_era5_range() which chunks month-by-month
    # to stay under the CDS cost limit (~120k items per single request).
    echo ">>> [${LAKE}] (1/3) ERA5 met forcing"
    if ! ${PY} - <<PY
from datetime import date
from pathlib import Path
import sys, yaml
from src.io.era5 import (
    fetch_era5_hourly, fetch_era5_range, era5_nc_to_glm_met,
    check_credentials, credentials_setup_instructions,
)

if not check_credentials():
    print('  WARN: missing CDS credentials; ERA5 block skipped for ${LAKE}.', file=sys.stderr)
    print(credentials_setup_instructions(), file=sys.stderr)
    sys.exit(2)

cfg = yaml.safe_load(Path('configs/lakes_tier_A.yaml').read_text())
lake_cfg = cfg['lakes']['${LAKE}']
start = date.fromisoformat('${START}')
end   = date.fromisoformat('${END}')
nc_out  = Path('data/raw/era5/${LAKE}_${START}_${END}.nc')
csv_out = Path('data/processed/${LAKE}/met.csv')

# Pick chunk strategy. Single-month ranges fit in one request; anything
# longer iterates month-by-month via fetch_era5_range.
span_days = (end - start).days + 1
if not nc_out.exists():
    if span_days <= 35 and start.month == end.month:
        fetch_era5_hourly(
            lat=lake_cfg['lat'], lon=lake_cfg['lon'],
            start=start, end=end, out_nc=nc_out,
        )
    else:
        fetch_era5_range(
            lat=lake_cfg['lat'], lon=lake_cfg['lon'],
            start=start, end=end, out_nc=nc_out,
            chunk_strategy='monthly',
        )
era5_nc_to_glm_met(nc_out, lake_cfg['lat'], lake_cfg['lon'], csv_out)
print('  OK ${LAKE} ERA5 -> ' + str(csv_out))
PY
    then
        echo "  WARN ${LAKE} ERA5 block failed (likely missing CDS creds); continuing K-water + NIER blocks"
        PARTIAL_FAILURE=1
    fi

    # --- (2) K-water dam ops (WAMIS keyless primary) ------------------------
    echo ">>> [${LAKE}] (2/3) K-water dam ops (WAMIS keyless primary)"
    if ! ${PY} - <<PY
from datetime import date
from pathlib import Path
import sys
from src.io.kwater import fetch_dam_ops_wamis, fetch_dam_ops_datagokr, load_service_key, TIER_A_DAMCD

damcd = TIER_A_DAMCD['${LAKE}']

# Primary path: keyless WAMIS (validated 2026-04-14 commit a54ef7b).
df = fetch_dam_ops_wamis(damcd, date.fromisoformat('${START}'), date.fromisoformat('${END}'))
source = 'wamis_keyless'

# Fallback: data.go.kr K-water Mydam if WAMIS returned empty.
if df.empty:
    print('  WAMIS empty; attempting data.go.kr fallback', file=sys.stderr)
    key = load_service_key('kwater_dam_ops') or load_service_key()
    if not key:
        print('ERROR: WAMIS empty and no data.go.kr key available.', file=sys.stderr)
        sys.exit(3)
    df = fetch_dam_ops_datagokr(damcd, date.fromisoformat('${START}'), date.fromisoformat('${END}'), key)
    source = 'datagokr'

if df.empty:
    print('ERROR: both WAMIS and data.go.kr returned empty for ${LAKE}.', file=sys.stderr)
    sys.exit(3)

# Stamp provenance into the CSV (separate file so dam_ops.csv stays GLM-friendly).
out = Path('data/processed/${LAKE}/dam_ops.csv')
out.parent.mkdir(parents=True, exist_ok=True)
df.to_csv(out, index=False)
prov = Path('data/processed/${LAKE}/dam_ops.provenance.txt')
prov.write_text(f'kwater_source: {source}\\n')
print(f'  OK ${LAKE} ops rows={len(df)} source={source}')
PY
    then
        echo "  WARN ${LAKE} K-water block failed; continuing other lakes"
        PARTIAL_FAILURE=1
    fi

    # --- (3) NIER water quality (data.go.kr primary; Playwright optional) ---
    echo ">>> [${LAKE}] (3/3) NIER water quality"
    if ! ${PY} - <<PY
from datetime import date
from pathlib import Path
import os, sys, yaml
from src.io.kwater import load_service_key
from src.io.nier import fetch_water_quality

key = load_service_key('nier') or load_service_key('kwater_dam_ops') or load_service_key()
if not key:
    print('  data.go.kr NIER key not found; checking Playwright fallback opt-in', file=sys.stderr)
    if not int(os.environ.get('CYANOKR_ALLOW_PLAYWRIGHT_FALLBACK', '0')):
        print('  -> NIER skipped (PI must approve data.go.kr 15118794, OR pass --allow-playwright-fallback after 2026-04-19).', file=sys.stderr)
        sys.exit(4)
    from src.io.nier_water_quality_playwright import scrape_nier_water_quality
    df = scrape_nier_water_quality('${LAKE}', date.fromisoformat('${START}'), date.fromisoformat('${END}'))
else:
    cfg = yaml.safe_load(Path('configs/nier_stations.yaml').read_text())
    stations = cfg.get('${LAKE}', [])
    if not stations:
        print('  no nier_stations entries for ${LAKE}; skipping', file=sys.stderr)
        sys.exit(4)
    import pandas as pd
    frames = []
    for st in stations:
        code = st.get('station_code')
        st_name = st.get('station_name') or '(unnamed)'
        if not code or code == 'PENDING_VERIFICATION':
            print('  station_code PENDING for ' + st_name + '; skipping until live discovery', file=sys.stderr)
            continue
        df_st = fetch_water_quality(code, date.fromisoformat('${START}'), date.fromisoformat('${END}'), key)
        df_st['_station_name'] = st_name
        frames.append(df_st)
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

if df.empty:
    print('ERROR: NIER block yielded zero rows for ${LAKE}.', file=sys.stderr)
    sys.exit(4)

out = Path('data/processed/${LAKE}/nier_wq.csv')
out.parent.mkdir(parents=True, exist_ok=True)
df.to_csv(out, index=False)
print(f'  OK ${LAKE} NIER rows={len(df)}')
PY
    then
        echo "  WARN ${LAKE} NIER block failed; continuing"
        PARTIAL_FAILURE=1
    fi
done

echo ""
echo "============================================================"
if [[ $PARTIAL_FAILURE -eq 1 ]]; then
    echo ">>> Forcing fetch finished WITH partial failures (exit 5)."
    exit 5
fi
echo ">>> All forcing fetched cleanly."
