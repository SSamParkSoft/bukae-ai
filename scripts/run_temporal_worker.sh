#!/bin/bash

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_ROOT"

timestamp() {
  date '+%Y-%m-%d %H:%M:%S %Z'
}

log_info() {
  echo "[$(timestamp)] [temporal-worker] $*"
}

log_warn() {
  echo "[$(timestamp)] [temporal-worker][warn] $*" >&2
}

if [ -f "$HOME/anaconda3/etc/profile.d/conda.sh" ]; then
  log_info "using conda profile: $HOME/anaconda3/etc/profile.d/conda.sh"
  . "$HOME/anaconda3/etc/profile.d/conda.sh"
elif [ -f "$HOME/miniconda3/etc/profile.d/conda.sh" ]; then
  log_info "using conda profile: $HOME/miniconda3/etc/profile.d/conda.sh"
  . "$HOME/miniconda3/etc/profile.d/conda.sh"
elif [ -f "/opt/conda/etc/profile.d/conda.sh" ]; then
  log_info "using conda profile: /opt/conda/etc/profile.d/conda.sh"
  . "/opt/conda/etc/profile.d/conda.sh"
else
  log_warn "conda profile script not found; continuing with current shell environment"
fi

eval "$(conda shell.bash hook)"
TARGET_ENV="${CONDA_ENV_NAME:-${CONDA_DEFAULT_ENV:-bukae-ai}}"
conda activate "$TARGET_ENV"

if [ -f "$PROJECT_ROOT/.env" ]; then
  log_info "loading environment file: $PROJECT_ROOT/.env"
  set -a
  # shellcheck disable=SC1091
  source "$PROJECT_ROOT/.env"
  set +a
else
  log_warn ".env file not found under $PROJECT_ROOT"
fi

log_info "cwd=$PROJECT_ROOT"
log_info "env=$TARGET_ENV python=$(command -v python)"
log_info "python_version=$(python --version 2>&1)"
log_info "TEMPORAL_ENABLED=${TEMPORAL_ENABLED:-unset} TEMPORAL_TARGET_HOST=${TEMPORAL_TARGET_HOST:-unset} TEMPORAL_NAMESPACE=${TEMPORAL_NAMESPACE:-unset}"
log_info "TEMPORAL_PROJECT_TASK_QUEUE=${TEMPORAL_PROJECT_TASK_QUEUE:-unset} TEMPORAL_PROJECT_PERSISTENCE_TASK_QUEUE=${TEMPORAL_PROJECT_PERSISTENCE_TASK_QUEUE:-unset}"
log_info "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset} LOG_LEVEL=${LOG_LEVEL:-unset} ANALYSIS_WORKER_MODE=${ANALYSIS_WORKER_MODE:-unset}"
log_info "executing python -m src.platform.temporal_worker"
exec python -m src.platform.temporal_worker
