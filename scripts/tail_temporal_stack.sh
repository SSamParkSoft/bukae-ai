#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPORAL_LOG_FILE="${TEMPORAL_LOG_FILE:-$HOME/temporal/logs/temporal.log}"
WORKER_LOG_FILE="${WORKER_LOG_FILE:-$ROOT_DIR/logs/bukae-ai-temporal.log}"

timestamp() {
  date '+%Y-%m-%d %H:%M:%S %Z'
}

log_info() {
  echo "[$(timestamp)] [stack-tail] $*"
}

mkdir -p "$(dirname "$TEMPORAL_LOG_FILE")" "$(dirname "$WORKER_LOG_FILE")"
touch "$TEMPORAL_LOG_FILE" "$WORKER_LOG_FILE"

if [[ $# -eq 0 ]]; then
  log_info "tailing Temporal stack logs"
  log_info "temporal_log=$TEMPORAL_LOG_FILE"
  log_info "worker_log=$WORKER_LOG_FILE"
  tail -n 100 -F "$TEMPORAL_LOG_FILE" "$WORKER_LOG_FILE"
else
  log_info "tailing Temporal stack logs with custom args: $*"
  log_info "temporal_log=$TEMPORAL_LOG_FILE"
  log_info "worker_log=$WORKER_LOG_FILE"
  tail "$@" -F "$TEMPORAL_LOG_FILE" "$WORKER_LOG_FILE"
fi
