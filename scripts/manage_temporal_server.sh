#!/usr/bin/env bash

set -euo pipefail

TEMPORAL_HOME="${TEMPORAL_HOME:-$HOME/temporal}"
TEMPORAL_BIN="${TEMPORAL_BIN:-$HOME/.temporalio/bin/temporal}"
LOG_DIR="${TEMPORAL_LOG_DIR:-$TEMPORAL_HOME/logs}"
RUN_DIR="${TEMPORAL_RUN_DIR:-$TEMPORAL_HOME/run}"
LOG_FILE="${TEMPORAL_LOG_FILE:-$LOG_DIR/temporal.log}"
PID_FILE="${TEMPORAL_PID_FILE:-$RUN_DIR/temporal.pid}"
DB_FILE="${TEMPORAL_DB_FILE:-$TEMPORAL_HOME/temporal.db}"

mkdir -p "$LOG_DIR" "$RUN_DIR"

pid_is_running() {
  local pid="${1:-}"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

current_pid() {
  [[ -f "$PID_FILE" ]] || return 1
  cat "$PID_FILE"
}

start_temporal() {
  if [[ -f "$PID_FILE" ]] && pid_is_running "$(current_pid)"; then
    echo "[temporal] already running (PID $(current_pid))"
    return 0
  fi

  cd "$TEMPORAL_HOME"
  nohup "$TEMPORAL_BIN" server start-dev --ip 0.0.0.0 --headless --db-filename "$DB_FILE" </dev/null >"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  echo "[temporal] started (PID $(cat "$PID_FILE"))"
}

stop_temporal() {
  if [[ ! -f "$PID_FILE" ]]; then
    echo "[temporal] pid file not found"
    return 0
  fi

  local pid
  pid="$(cat "$PID_FILE")"
  if pid_is_running "$pid"; then
    kill "$pid" 2>/dev/null || true
    for _ in {1..10}; do
      pid_is_running "$pid" || break
      sleep 0.5
    done
    if pid_is_running "$pid"; then
      kill -9 "$pid" 2>/dev/null || true
    fi
    echo "[temporal] stopped (PID $pid)"
  else
    echo "[temporal] pid file exists but process is gone (PID $pid)"
  fi

  rm -f "$PID_FILE"
}

restart_temporal() {
  stop_temporal
  start_temporal
}

status_temporal() {
  if [[ -f "$PID_FILE" ]] && pid_is_running "$(current_pid)"; then
    echo "[temporal] running (PID $(current_pid))"
  else
    echo "[temporal] not running"
  fi
}

tail_temporal_log() {
  touch "$LOG_FILE"
  tail -n 100 -F "$LOG_FILE"
}

case "${1:-}" in
  start) start_temporal ;;
  stop) stop_temporal ;;
  restart) restart_temporal ;;
  status) status_temporal ;;
  tail) tail_temporal_log ;;
  *)
    echo "Usage: $(basename "$0") {start|stop|restart|status|tail}" >&2
    exit 1
    ;;
esac
