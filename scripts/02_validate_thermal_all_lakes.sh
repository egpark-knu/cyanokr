#!/usr/bin/env bash
# Thermal validation: run GLM with real forcing (if available) for every Tier A lake,
# pull MODIS + Landsat LST, compute skill metrics, emit a CSV report.
#
# Requires step 01_fetch_real_forcing.sh to have completed successfully (or
# falls back to the bundled BC dataset limited to 2015-07-08 .. 2020-12-31).
#
# NOTE: With placeholder BC, only the template's time window (2015-07-08 .. 2020-12-31)
# is simulatable. Real-forcing W2 will extend this to 2018-2024.

set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "${REPO}"
export REPO
OUT_CSV="output/logs/thermal_validation_2024_bloomseason.csv"
export OUT_CSV
mkdir -p "$(dirname "${OUT_CSV}")"

.venv/bin/python - <<'PY'
import os
os.chdir(os.environ['REPO'])
import pandas as pd
from datetime import date
from pathlib import Path
from src.glm_runner.wrapper import run_glm_for_lake
from src.io.gee_lst import fetch_modis_lst_timeseries, fetch_landsat_lst_timeseries
from src.analysis.thermal_validation import validate_thermal
import yaml

lakes = ['soyang','chungju','daecheong','andong','yongdam']
cfg = yaml.safe_load(Path('configs/lakes_tier_A.yaml').read_text())['lakes']
rows = []
for lake in lakes:
    print(f'--- {lake} ---')
    L = cfg[lake]
    try:
        res = run_glm_for_lake(lake, date(2018,6,1), date(2018,9,30))
    except Exception as e:
        print(f'{lake} GLM failed: {e}')
        continue
    mod = fetch_modis_lst_timeseries(lat=L['lat'], lon=L['lon'], start='2018-06-01', end='2018-09-30', radius_m=2000.0)
    l8 = fetch_landsat_lst_timeseries(lat=L['lat'], lon=L['lon'], start='2018-06-01', end='2018-09-30', radius_m=1000.0)
    frames = [mod[['date','lst_c']]]
    if len(l8) > 0:
        frames.append(l8[['date','lst_c']])
    sat = pd.concat(frames, ignore_index=True)
    r = validate_thermal(lake, res.output_nc, sat)
    print(r.summary())
    rows.append({'lake': lake, 'n_matched': r.n_matched, 'rmse_c': r.rmse_c, 'bias_c': r.bias_c, 'r': r.pearson_r, 'nse': r.nse, 'kge': r.kge})

df = pd.DataFrame(rows)
df.to_csv(os.environ['OUT_CSV'], index=False)
print(df)
PY
echo ">>> wrote ${OUT_CSV}"
