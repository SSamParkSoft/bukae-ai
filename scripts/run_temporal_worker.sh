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

echo "[temporal-worker] env=$TARGET_ENV"
exec python -m src.platform.temporal_worker
