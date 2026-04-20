#!/usr/bin/env bash
# v0.9.5: all-Tier-A per-lake thermal-skill scale-out.
#
# For each lake in Soyang/Chungju/Daecheong/Andong/Yongdam:
#   (1) ensure forcing CSVs exist (calls 01_fetch_real_forcing.sh if absent)
#   (2) run the calibrated GLM for 2024-06-01..2024-09-30
#   (3) upsert the thermal-skill table row via src.analysis.thermal_skill_table
# Skips any lake whose ERA5 met.csv is absent (so CDS-slow runs can continue
# in background while this loop processes completed lakes).

set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "${REPO}"
PY=".venv/bin/python"

# Lake centroids as space-separated triplets (name, lat, lon); macOS default
# bash 3.x does not support associative arrays, so use a positional list.
LAKES="soyang:37.9493:127.8169
chungju:36.9931:128.0017
daecheong:36.4850:127.4792
andong:36.5748:128.7828
yongdam:35.9439:127.5339"

START="${1:-2024-06-01}"
END="${2:-2024-09-30}"

while IFS=: read -r LAKE LAT LON; do
    [[ -z "$LAKE" ]] && continue
    MET="${REPO}/data/processed/${LAKE}/met.csv"
    OPS="${REPO}/data/processed/${LAKE}/dam_ops.csv"
    NIER="${REPO}/data/processed/${LAKE}/nier_wq.csv"

    echo ""
    echo "============================================================"
    echo ">>> [${LAKE}] thermal-skill run ${START}..${END}"
    echo "============================================================"

    if [[ ! -f "$MET" || ! -f "$OPS" || ! -f "$NIER" ]]; then
        echo "  SKIP ${LAKE}: forcing CSVs missing; run 'bash scripts/01_fetch_real_forcing.sh ${LAKE} ${START} ${END}' first"
        continue
    fi

    # Run calibrated GLM (wrapper applies v0.9.4 heat-flux coefficients).
    NC="output/glm_runs/${LAKE}_${START}_${END}/output.nc"
    rm -rf "output/glm_runs/${LAKE}_${START}_${END}"
    if ! ${PY} - <<PY
from datetime import date
from src.glm_runner.wrapper import run_glm_for_lake
r = run_glm_for_lake('${LAKE}', date.fromisoformat('${START}'), date.fromisoformat('${END}'))
print(f'  OK ${LAKE} n_ts={r.n_timesteps} T_init={r.surface_temp_init_c:.2f} T_final={r.surface_temp_final_c:.2f}')
PY
    then
        echo "  WARN ${LAKE} GLM run failed; continuing"
        continue
    fi

    # Upsert thermal-skill row.
    ${PY} -m src.analysis.thermal_skill_table \
        "${LAKE}" "${NC}" "${START}" "${END}" \
        "${LAT}" "${LON}" \
        --glm-version v0.9.4 \
        || echo "  WARN ${LAKE} thermal-skill evaluation failed"
done <<< "$LAKES"

echo ""
echo "============================================================"
echo ">>> Final table: output/logs/thermal_skill_table.csv"
echo "============================================================"
cat "${REPO}/output/logs/thermal_skill_table.csv"
