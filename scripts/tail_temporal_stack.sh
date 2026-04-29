#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPORAL_LOG_FILE="${TEMPORAL_LOG_FILE:-$HOME/temporal/logs/temporal.log}"
WORKER_LOG_FILE="${WORKER_LOG_FILE:-$ROOT_DIR/logs/bukae-ai-temporal.log}"
COLORIZER="$ROOT_DIR/scripts/colorize_log_stream.awk"

timestamp() {
  date '+%Y-%m-%d %H:%M:%S %Z'
}

log_info() {
  echo "[$(timestamp)] [stack-tail] $*"
}

should_colorize() {
  [[ "${BUKAE_LOG_COLOR:-auto}" == "always" ]] && return 0
  [[ "${BUKAE_LOG_COLOR:-auto}" == "never" ]] && return 1
  [[ -n "${NO_COLOR:-}" ]] && return 1
  [[ -t 1 ]] && [[ -f "$COLORIZER" ]]
}

tail_logs() {
  if should_colorize; then
    tail "$@" -F "$TEMPORAL_LOG_FILE" "$WORKER_LOG_FILE" | awk -f "$COLORIZER"
  else
    tail "$@" -F "$TEMPORAL_LOG_FILE" "$WORKER_LOG_FILE"
  fi
}

mkdir -p "$(dirname "$TEMPORAL_LOG_FILE")" "$(dirname "$WORKER_LOG_FILE")"
touch "$TEMPORAL_LOG_FILE" "$WORKER_LOG_FILE"

if [[ $# -eq 0 ]]; then
  log_info "tailing Temporal stack logs"
  log_info "temporal_log=$TEMPORAL_LOG_FILE"
  log_info "worker_log=$WORKER_LOG_FILE"
  tail_logs -n 100
else
  log_info "tailing Temporal stack logs with custom args: $*"
  log_info "temporal_log=$TEMPORAL_LOG_FILE"
  log_info "worker_log=$WORKER_LOG_FILE"
  tail_logs "$@"
fi
