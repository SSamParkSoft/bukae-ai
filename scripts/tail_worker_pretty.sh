#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${WORKER_LOG_DIR:-$ROOT_DIR/logs}"
LOG_FILE="${WORKER_LOG_FILE:-$LOG_DIR/bukae-ai-temporal.log}"
if [[ -z "${PYTHON_BIN:-}" && -x "$ROOT_DIR/venv/bin/python" ]]; then
  PYTHON_BIN="$ROOT_DIR/venv/bin/python"
else
  PYTHON_BIN="${PYTHON_BIN:-python3}"
fi
PRETTY_STREAM="$ROOT_DIR/scripts/pretty_json_log_stream.py"

timestamp() {
  date '+%Y-%m-%d %H:%M:%S %Z'
}

log_info() {
  echo "[$(timestamp)] [worker-pretty-tail] $*"
}

mkdir -p "$LOG_DIR"
touch "$LOG_FILE"

if [[ ! -x "$PRETTY_STREAM" ]]; then
  chmod +x "$PRETTY_STREAM" 2>/dev/null || true
fi

if [[ $# -eq 0 ]]; then
  log_info "tailing pretty worker log: $LOG_FILE (default: -n 100 -F)"
  tail -n 100 -F "$LOG_FILE" | "$PYTHON_BIN" "$PRETTY_STREAM" --color "${BUKAE_LOG_COLOR:-always}"
else
  log_info "tailing pretty worker log: $LOG_FILE (custom args: $*)"
  tail "$@" -F "$LOG_FILE" | "$PYTHON_BIN" "$PRETTY_STREAM" --color "${BUKAE_LOG_COLOR:-always}"
fi
