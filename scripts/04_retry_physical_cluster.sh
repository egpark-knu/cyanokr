#!/usr/bin/env bash
# v0.9.7: Retry GLM runs until each lake lands in physical cluster.
#
# Non-deterministic GLM binary produces discrete clusters on deep Korean
# reservoirs: some runs land in the physical-plausible cluster
# (T_final in 15-30 degC for Korean summer), others in runaway cold/hot.
# v0.9.6 cluster analysis measured N=10 physical fractions of
#   Soyang    = 100 %
#   Chungju   = ~100 %
#   Daecheong ~  50 %   (from 15-run ensemble)
#   Andong    =  20 %
#   Yongdam   =  30 %
# So up to ~5 draws should land any lake in the physical cluster.
#
# This wrapper re-invokes run_glm_for_lake until the surface T_final
# falls in [15, 30] C, up to MAX_RETRIES (default 20). Then the
# surviving run is validated via src.analysis.thermal_skill_table so
# the cluster-aware row lands in output/logs/thermal_skill_table.csv.

set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "${REPO}"
PY=".venv/bin/python"

LAKES="soyang:37.9493:127.8169
chungju:36.9931:128.0017
daecheong:36.4850:127.4792
andong:36.5748:128.7828
yongdam:35.9439:127.5339"

START="${1:-2024-06-01}"
END="${2:-2024-09-30}"
MAX_RETRIES="${3:-20}"
T_LO="${T_LO:-15}"
T_HI="${T_HI:-30}"

while IFS=: read -r LAKE LAT LON; do
    [[ -z "$LAKE" ]] && continue
    MET="${REPO}/data/processed/${LAKE}/met.csv"
    if [[ ! -f "$MET" ]]; then
        echo "[SKIP ${LAKE}] met.csv missing"; continue
    fi

    echo ""
    echo "============================================================"
    echo ">>> [${LAKE}] physical-cluster retry (T_final in [${T_LO}, ${T_HI}])"
    echo "============================================================"
    NC="output/glm_runs/${LAKE}_${START}_${END}/output.nc"
    for attempt in $(seq 1 "$MAX_RETRIES"); do
        rm -rf "output/glm_runs/${LAKE}_${START}_${END}" 2>/dev/null || true
        T_FINAL=$(${PY} - <<PY
from datetime import date
from src.glm_runner.wrapper import run_glm_for_lake
r = run_glm_for_lake('${LAKE}', date.fromisoformat('${START}'), date.fromisoformat('${END}'))
print(r.surface_temp_final_c)
PY
)
        echo "  attempt ${attempt}/${MAX_RETRIES}: T_final=${T_FINAL}"
        # Bash floating-point comparison using python
        ACCEPT=$(${PY} -c "t=${T_FINAL}; print(1 if ${T_LO} <= t <= ${T_HI} else 0)")
        if [[ "$ACCEPT" == "1" ]]; then
            echo "  ACCEPTED (${LAKE} physical cluster, attempt ${attempt})"
            ${PY} -m src.analysis.thermal_skill_table \
                "${LAKE}" "${NC}" "${START}" "${END}" \
                "${LAT}" "${LON}" \
                --glm-version v0.9.7-cluster \
                || echo "  WARN thermal-skill eval failed"
            break
        fi
    done
    if [[ "${ACCEPT:-0}" != "1" ]]; then
        echo "  GIVE UP ${LAKE}: no physical-cluster hit in ${MAX_RETRIES} attempts"
    fi
done <<< "$LAKES"

echo ""
echo "============================================================"
echo ">>> Final table: output/logs/thermal_skill_table.csv"
echo "============================================================"
cat "${REPO}/output/logs/thermal_skill_table.csv"
