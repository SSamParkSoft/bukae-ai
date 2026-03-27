#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${WORKER_LOG_DIR:-$ROOT_DIR/logs}"
RUN_DIR="${WORKER_RUN_DIR:-$ROOT_DIR/run}"
LOG_FILE="${WORKER_LOG_FILE:-$LOG_DIR/bukae-ai-temporal.log}"
PID_FILE="${WORKER_PID_FILE:-$RUN_DIR/bukae-ai-temporal.pid}"

mkdir -p "$LOG_DIR" "$RUN_DIR"

pid_is_running() {
  local pid="${1:-}"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

current_pid() {
  [[ -f "$PID_FILE" ]] || return 1
  cat "$PID_FILE"
}

start_worker() {
  if [[ -f "$PID_FILE" ]] && pid_is_running "$(current_pid)"; then
    echo "[worker] already running (PID $(current_pid))"
    return 0
  fi

  cd "$ROOT_DIR"
  CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0,1}" \
  CONDA_ENV_NAME="${CONDA_ENV_NAME:-bukae-ai}" \
  PYTHONUNBUFFERED="${PYTHONUNBUFFERED:-1}" \
  nohup /bin/bash "$ROOT_DIR/scripts/run_temporal_worker.sh" </dev/null >"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  echo "[worker] started (PID $(cat "$PID_FILE"))"
}

stop_worker() {
  if [[ ! -f "$PID_FILE" ]]; then
    echo "[worker] pid file not found"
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
    echo "[worker] stopped (PID $pid)"
  else
    echo "[worker] pid file exists but process is gone (PID $pid)"
  fi

  rm -f "$PID_FILE"
}

restart_worker() {
  stop_worker
  start_worker
}

status_worker() {
  if [[ -f "$PID_FILE" ]] && pid_is_running "$(current_pid)"; then
    echo "[worker] running (PID $(current_pid))"
  else
    echo "[worker] not running"
  fi
}

tail_worker_log() {
  touch "$LOG_FILE"
  tail -n 100 -F "$LOG_FILE"
}

case "${1:-}" in
  start) start_worker ;;
  stop) stop_worker ;;
  restart) restart_worker ;;
  status) status_worker ;;
  tail) tail_worker_log ;;
  *)
    echo "Usage: $(basename "$0") {start|stop|restart|status|tail}" >&2
    exit 1
    ;;
esac
