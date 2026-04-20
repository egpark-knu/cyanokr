#!/usr/bin/env bash
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "${REPO}"
PY="${REPO}/.venv/bin/python"

LAKE="${1:-soyang}"
START="${2:-2024-06-01}"
STOP="${3:-2024-09-30}"
TOOL_BUDGET="${TOOL_BUDGET:-10}"
MAX_RETRIES="${MAX_RETRIES:-20}"
SEED="${SEED:-42}"

echo ">>> Gate 2 BOA matched-pair"
echo "    lake=${LAKE} start=${START} stop=${STOP} budget=${TOOL_BUDGET} retries=${MAX_RETRIES} seed=${SEED}"

"${PY}" -m src.analysis.gate2_runner \
  --lake "${LAKE}" \
  --start "${START}" \
  --stop "${STOP}" \
  --tool-budget "${TOOL_BUDGET}" \
  --max-retries "${MAX_RETRIES}" \
  --seed "${SEED}"
