#!/bin/bash

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_ROOT"

if [ -f "$HOME/anaconda3/etc/profile.d/conda.sh" ]; then
  . "$HOME/anaconda3/etc/profile.d/conda.sh"
elif [ -f "$HOME/miniconda3/etc/profile.d/conda.sh" ]; then
  . "$HOME/miniconda3/etc/profile.d/conda.sh"
elif [ -f "/opt/conda/etc/profile.d/conda.sh" ]; then
  . "/opt/conda/etc/profile.d/conda.sh"
fi

eval "$(conda shell.bash hook)"
TARGET_ENV="${CONDA_ENV_NAME:-${CONDA_DEFAULT_ENV:-bukae-ai}}"
conda activate "$TARGET_ENV"

export ANALYSIS_WORKER_MODE="${ANALYSIS_WORKER_MODE:-production}"

echo "[analysis-worker] env=$TARGET_ENV mode=$ANALYSIS_WORKER_MODE profile=${AI_GPU_TOPOLOGY_PROFILE:-balanced}"
echo "[analysis-worker] production_gpus=${AI_GPU_IDS:-0,1,2} experiment_gpus=${AI_EXPERIMENT_GPU_IDS:-3}"
exec python -m src.worker.analysis_worker
