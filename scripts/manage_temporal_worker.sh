#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${WORKER_LOG_DIR:-$ROOT_DIR/logs}"
RUN_DIR="${WORKER_RUN_DIR:-$ROOT_DIR/run}"
LOG_FILE="${WORKER_LOG_FILE:-$LOG_DIR/bukae-ai-temporal.log}"
PID_FILE="${WORKER_PID_FILE:-$RUN_DIR/bukae-ai-temporal.pid}"
RUN_SCRIPT="${ROOT_DIR}/scripts/run_temporal_worker.sh"
ENV_FILE="${ROOT_DIR}/.env"
COLORIZER="$ROOT_DIR/scripts/colorize_log_stream.awk"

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

should_colorize() {
  [[ "${BUKAE_LOG_COLOR:-auto}" == "always" ]] && return 0
  [[ "${BUKAE_LOG_COLOR:-auto}" == "never" ]] && return 1
  [[ -n "${NO_COLOR:-}" ]] && return 1
  [[ -t 1 ]] && [[ -f "$COLORIZER" ]]
}

tail_log_file() {
  if should_colorize; then
    tail "$@" -F "$LOG_FILE" | awk -f "$COLORIZER"
  else
    tail "$@" -F "$LOG_FILE"
  fi
}

pid_is_running() {
  local pid="${1:-}"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

worker_process_pids() {
  pgrep -f "python -m src.platform.temporal_worker" || true
}

process_command() {
  local pid="${1:-}"
  [[ -n "$pid" ]] || return 1
  ps -p "$pid" -o command= 2>/dev/null
}

load_env_defaults() {
  if [[ -f "$ENV_FILE" ]]; then
    set -a
    # shellcheck disable=SC1090
    source "$ENV_FILE"
    set +a
  fi
}

recover_worker_pidfile() {
  mapfile -t pids < <(worker_process_pids)

  if [[ "${#pids[@]}" -eq 1 ]] && pid_is_running "${pids[0]}"; then
    echo "${pids[0]}" >"$PID_FILE"
    log_warn "pid file was missing or stale; recovered running worker PID ${pids[0]}"
    return 0
  fi

  if [[ "${#pids[@]}" -gt 1 ]]; then
    log_error "multiple Temporal worker processes detected: ${pids[*]}"
    for pid in "${pids[@]}"; do
      log_error "pid=$pid command=$(process_command "$pid")"
    done
    return 1
  fi

  return 1
}

current_pid() {
  [[ -f "$PID_FILE" ]] || return 1
  cat "$PID_FILE"
}

start_worker() {
  load_env_defaults

  if [[ -f "$PID_FILE" ]] && pid_is_running "$(current_pid)"; then
    log_info "already running (PID $(current_pid))"
    return 0
  fi

  if recover_worker_pidfile; then
    log_info "already running (PID $(current_pid))"
    return 0
  fi

  if [[ ! -f "$RUN_SCRIPT" ]]; then
    log_error "run script not found: $RUN_SCRIPT"
    return 1
  fi

  cd "$ROOT_DIR"
  local effective_cuda_visible_devices="${CUDA_VISIBLE_DEVICES:-}"
  log_info "starting Temporal worker"
  log_info "root_dir=$ROOT_DIR log_file=$LOG_FILE pid_file=$PID_FILE"
  log_info "run_script=$RUN_SCRIPT conda_env=${CONDA_ENV_NAME:-bukae-ai} cuda_visible_devices=${effective_cuda_visible_devices:-unset}"
  if [[ -n "$effective_cuda_visible_devices" ]]; then
    CUDA_VISIBLE_DEVICES="$effective_cuda_visible_devices" \
    CONDA_ENV_NAME="${CONDA_ENV_NAME:-bukae-ai}" \
    PYTHONUNBUFFERED="${PYTHONUNBUFFERED:-1}" \
    nohup /bin/bash "$RUN_SCRIPT" </dev/null >"$LOG_FILE" 2>&1 &
  else
    env -u CUDA_VISIBLE_DEVICES \
    CONDA_ENV_NAME="${CONDA_ENV_NAME:-bukae-ai}" \
    PYTHONUNBUFFERED="${PYTHONUNBUFFERED:-1}" \
    nohup /bin/bash "$RUN_SCRIPT" </dev/null >"$LOG_FILE" 2>&1 &
  fi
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
  mapfile -t pids < <(worker_process_pids)

  if [[ -f "$PID_FILE" ]] && [[ "${#pids[@]}" -eq 0 ]]; then
    log_warn "pid file exists but Temporal worker is not running (PID $(cat "$PID_FILE"))"
    rm -f "$PID_FILE"
    return 0
  fi

  if [[ "${#pids[@]}" -eq 0 ]]; then
    log_warn "Temporal worker is not running"
    rm -f "$PID_FILE"
    return 0
  fi

  for pid in "${pids[@]}"; do
    if pid_is_running "$pid"; then
      log_info "stopping process (PID $pid)"
      kill "$pid" 2>/dev/null || true
    fi
  done

  for pid in "${pids[@]}"; do
    for _ in {1..10}; do
      pid_is_running "$pid" || break
      sleep 0.5
    done
    if pid_is_running "$pid"; then
      log_warn "graceful stop timed out; sending SIGKILL to PID $pid"
      kill -9 "$pid" 2>/dev/null || true
    fi
    log_info "stopped (PID $pid)"
  done

  if [[ "${#pids[@]}" -gt 1 ]]; then
    log_warn "duplicate worker processes were found and stopped together"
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
    mapfile -t pids < <(worker_process_pids)
    if [[ "${#pids[@]}" -gt 1 ]]; then
      log_warn "duplicate Temporal worker processes detected: ${pids[*]}"
    fi
    return 0
  fi

  if recover_worker_pidfile; then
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
    tail_log_file -n 100
  else
    log_info "tailing log file: $LOG_FILE (custom args: $*)"
    tail_log_file "$@"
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
