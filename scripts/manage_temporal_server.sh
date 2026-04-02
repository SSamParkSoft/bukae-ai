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

timestamp() {
  date '+%Y-%m-%d %H:%M:%S %Z'
}

log_info() {
  echo "[$(timestamp)] [temporal] $*"
}

log_warn() {
  echo "[$(timestamp)] [temporal][warn] $*" >&2
}

log_error() {
  echo "[$(timestamp)] [temporal][error] $*" >&2
}

pid_is_running() {
  local pid="${1:-}"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

frontend_port_pids() {
  ss -ltnp 2>/dev/null \
    | grep -F ":7233" \
    | grep -o 'pid=[0-9]\+' \
    | cut -d= -f2 \
    | sort -u
}

temporal_process_pids() {
  pgrep -f "$TEMPORAL_BIN server start-dev" || true
}

process_command() {
  local pid="${1:-}"
  [[ -n "$pid" ]] || return 1
  ps -p "$pid" -o command= 2>/dev/null
}

collect_known_temporal_pids() {
  {
    temporal_process_pids
    frontend_port_pids
  } | awk 'NF {print $1}' | sort -u
}

recover_temporal_pidfile() {
  mapfile -t pids < <(collect_known_temporal_pids)

  if [[ "${#pids[@]}" -eq 1 ]] && pid_is_running "${pids[0]}"; then
    echo "${pids[0]}" >"$PID_FILE"
    log_warn "pid file was missing or stale; recovered running Temporal server PID ${pids[0]}"
    return 0
  fi

  if [[ "${#pids[@]}" -gt 1 ]]; then
    log_error "multiple Temporal-related processes detected: ${pids[*]}"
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

start_temporal() {
  if [[ -f "$PID_FILE" ]] && pid_is_running "$(current_pid)"; then
    log_info "already running (PID $(current_pid))"
    return 0
  fi

  if recover_temporal_pidfile; then
    log_info "already running (PID $(current_pid))"
    return 0
  fi

  if [[ ! -x "$TEMPORAL_BIN" ]]; then
    log_error "temporal binary not found or not executable: $TEMPORAL_BIN"
    return 1
  fi

  cd "$TEMPORAL_HOME"
  log_info "starting Temporal dev server"
  log_info "home=$TEMPORAL_HOME log_file=$LOG_FILE pid_file=$PID_FILE db_file=$DB_FILE"
  log_info "command=$TEMPORAL_BIN server start-dev --ip 0.0.0.0 --headless --db-filename $DB_FILE"
  nohup "$TEMPORAL_BIN" server start-dev --ip 0.0.0.0 --headless --db-filename "$DB_FILE" </dev/null >"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  sleep 1
  if pid_is_running "$(current_pid)"; then
    log_info "started (PID $(current_pid))"
  else
    log_error "process exited right after start attempt; recent log tail:"
    tail -n 40 "$LOG_FILE" || true
    rm -f "$PID_FILE"
    return 1
  fi
}

stop_temporal() {
  mapfile -t pids < <(collect_known_temporal_pids)

  if [[ -f "$PID_FILE" ]] && [[ "${#pids[@]}" -eq 0 ]]; then
    log_warn "pid file exists but Temporal server is not running (PID $(cat "$PID_FILE"))"
    rm -f "$PID_FILE"
    return 0
  fi

  if [[ "${#pids[@]}" -eq 0 ]]; then
    log_warn "Temporal server is not running"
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

  rm -f "$PID_FILE"
}

restart_temporal() {
  stop_temporal
  start_temporal
}

status_temporal() {
  if [[ -f "$PID_FILE" ]] && pid_is_running "$(current_pid)"; then
    log_info "running (PID $(current_pid))"
    log_info "log_file=$LOG_FILE pid_file=$PID_FILE db_file=$DB_FILE"
    ps -p "$(current_pid)" -o pid=,stat=,etime=,command= || true
    return 0
  fi

  if recover_temporal_pidfile; then
    log_info "running (PID $(current_pid))"
    log_info "log_file=$LOG_FILE pid_file=$PID_FILE db_file=$DB_FILE"
    ps -p "$(current_pid)" -o pid=,stat=,etime=,command= || true
  else
    log_warn "not running"
    log_info "expected pid_file=$PID_FILE log_file=$LOG_FILE"
  fi
}

tail_temporal_log() {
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
  start) start_temporal ;;
  stop) stop_temporal ;;
  restart) restart_temporal ;;
  status) status_temporal ;;
  tail) shift; tail_temporal_log "$@" ;;
  *)
    echo "Usage: $(basename "$0") {start|stop|restart|status|tail}" >&2
    exit 1
    ;;
esac
