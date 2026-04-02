#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${WORKER_LOG_DIR:-$ROOT_DIR/logs}"
RUN_DIR="${WORKER_RUN_DIR:-$ROOT_DIR/run}"
LOG_FILE="${WORKER_LOG_FILE:-$LOG_DIR/bukae-ai-temporal.log}"
PID_FILE="${WORKER_PID_FILE:-$RUN_DIR/bukae-ai-temporal.pid}"
RUN_SCRIPT="${ROOT_DIR}/scripts/run_temporal_worker.sh"

mkdir -p "$LOG_DIR" "$RUN_DIR"

timestamp() {
  date '+%Y-%m-%d %H:%M:%S %Z'
}

log_info() {
  echo "[$(timestamp)] [worker] $*"
}

log_warn() {
  echo "[$(timestamp)] [worker][warn] $*" >&2
}

log_error() {
  echo "[$(timestamp)] [worker][error] $*" >&2
}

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
    log_info "already running (PID $(current_pid))"
    return 0
  fi

  if [[ ! -f "$RUN_SCRIPT" ]]; then
    log_error "run script not found: $RUN_SCRIPT"
    return 1
  fi

  cd "$ROOT_DIR"
  log_info "starting Temporal worker"
  log_info "root_dir=$ROOT_DIR log_file=$LOG_FILE pid_file=$PID_FILE"
  log_info "run_script=$RUN_SCRIPT conda_env=${CONDA_ENV_NAME:-bukae-ai} cuda_visible_devices=${CUDA_VISIBLE_DEVICES:-0,1}"
  CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0,1}" \
  CONDA_ENV_NAME="${CONDA_ENV_NAME:-bukae-ai}" \
  PYTHONUNBUFFERED="${PYTHONUNBUFFERED:-1}" \
  nohup /bin/bash "$RUN_SCRIPT" </dev/null >"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  sleep 1
  if pid_is_running "$(current_pid)"; then
    log_info "started (PID $(current_pid))"
  else
    log_error "process exited right after start attempt; recent log tail:"
    tail -n 60 "$LOG_FILE" || true
    rm -f "$PID_FILE"
    return 1
  fi
}

stop_worker() {
  if [[ ! -f "$PID_FILE" ]]; then
    log_warn "pid file not found ($PID_FILE)"
    return 0
  fi

  local pid
  pid="$(cat "$PID_FILE")"
  if pid_is_running "$pid"; then
    log_info "stopping process (PID $pid)"
    kill "$pid" 2>/dev/null || true
    for _ in {1..10}; do
      pid_is_running "$pid" || break
      sleep 0.5
    done
    if pid_is_running "$pid"; then
      log_warn "graceful stop timed out; sending SIGKILL to PID $pid"
      kill -9 "$pid" 2>/dev/null || true
    fi
    log_info "stopped (PID $pid)"
  else
    log_warn "pid file exists but process is gone (PID $pid)"
  fi

  rm -f "$PID_FILE"
}

restart_worker() {
  stop_worker
  start_worker
}

status_worker() {
  if [[ -f "$PID_FILE" ]] && pid_is_running "$(current_pid)"; then
    log_info "running (PID $(current_pid))"
    log_info "log_file=$LOG_FILE pid_file=$PID_FILE run_script=$RUN_SCRIPT"
    ps -p "$(current_pid)" -o pid=,stat=,etime=,command= || true
  else
    log_warn "not running"
    log_info "expected pid_file=$PID_FILE log_file=$LOG_FILE"
  fi
}

tail_worker_log() {
  touch "$LOG_FILE"
  if [[ $# -eq 0 ]]; then
    log_info "tailing log file: $LOG_FILE (default: -n 100 -F)"
    tail -n 100 -F "$LOG_FILE"
  else
    log_info "tailing log file: $LOG_FILE (custom args: $*)"
    tail "$@" -F "$LOG_FILE"
  fi
}

case "${1:-}" in
  start) start_worker ;;
  stop) stop_worker ;;
  restart) restart_worker ;;
  status) status_worker ;;
  tail) shift; tail_worker_log "$@" ;;
  *)
    echo "Usage: $(basename "$0") {start|stop|restart|status|tail}" >&2
    exit 1
    ;;
esac
