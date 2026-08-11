#!/usr/bin/env bash
set -euo pipefail

temporal_stack_service="${TEMPORAL_STACK_SERVICE:-bukae-temporal-stack.service}"
temporal_readiness="${TEMPORAL_ONLY_READINESS_PATH:-/usr/local/sbin/bukae-temporal-only-readiness}"
docker_bin="${DOCKER_BIN:-/usr/bin/docker}"
temporal_compose_file="${TEMPORAL_COMPOSE_FILE:-/etc/bukae-temporal/compose.yaml}"
temporal_binding='127.0.0.1:7233->7233/tcp'
poll_attempts="${TEMPORAL_RECONCILE_POLL_ATTEMPTS:-60}"
poll_interval_seconds="${TEMPORAL_RECONCILE_POLL_INTERVAL_SECONDS:-5}"
host_probe_timeout_seconds="${TEMPORAL_HOST_PROBE_TIMEOUT_SECONDS:-2}"

[[ "$poll_attempts" =~ ^[1-9][0-9]*$ ]]
[[ "$poll_interval_seconds" =~ ^[1-9][0-9]*$ ]]
[[ "$host_probe_timeout_seconds" =~ ^[1-9][0-9]*$ ]]
test -x "$temporal_readiness"

emit_remote_marker() {
  local phase="$1"
  local gate="$2"
  local result="$3"
  local reason="$4"
  case "$phase" in
    artifact_stage|temporal_reconcile|ai_rollout|post_deploy_verify) ;;
    *) return 2 ;;
  esac
  case "$gate" in
    artifact_decode|artifact_checksum|secret_metadata|artifact_install|compose_contract|binding|host_listener|container_state|postgres_state|systemd_active|temporal_recreate|cluster_health|namespace|image_digest|worker_container|worker_metrics|worker_logs|rollback|remote_output) ;;
    *) return 2 ;;
  esac
  case "$result" in PASS|BLOCKED|SKIPPED|ROLLED_BACK) ;; *) return 2 ;; esac
  case "$reason" in
    none|decode|checksum|secret_metadata|install|compose_contract|binding|connection_refused|container_state|postgres_state|systemd_start|recreate|cluster_health|namespace|image_digest|worker_start|worker_metrics|worker_logs|restored_previous_image|no_previous_image|invalid_marker) ;;
    *) return 2 ;;
  esac
  printf 'REMOTE_PHASE=%s REMOTE_GATE=%s REMOTE_RESULT=%s REMOTE_REASON=%s\n' "$phase" "$gate" "$result" "$reason"
}

host_listener_ready() {
  timeout "$host_probe_timeout_seconds" bash -c 'exec 3<>/dev/tcp/127.0.0.1/7233' >/dev/null 2>&1
}

current_binding="$($docker_bin inspect --format '{{range $p, $bindings := .HostConfig.PortBindings}}{{range $b := $bindings}}{{printf "%s:%s->%s" $b.HostIp $b.HostPort $p}}{{end}}{{end}}' bukae-temporal 2>/dev/null || true)"
recreate_temporal=false
if [[ "$current_binding" != "$temporal_binding" ]]; then
  recreate_temporal=true
elif ! host_listener_ready; then
  recreate_temporal=true
fi

if [[ "$recreate_temporal" == true ]]; then
  if ! "$docker_bin" compose --project-name bukae-temporal --file "$temporal_compose_file" up -d --no-deps --force-recreate temporal >/dev/null 2>&1; then
    emit_remote_marker temporal_reconcile temporal_recreate BLOCKED recreate >&2
    printf 'TEMPORAL_AI_RECONCILE=BLOCKED:temporal_recreate\n' >&2
    exit 1
  fi
  emit_remote_marker temporal_reconcile temporal_recreate PASS recreate
fi

if ! systemctl start --no-block "$temporal_stack_service" >/dev/null 2>&1; then
  emit_remote_marker temporal_reconcile systemd_active BLOCKED systemd_start >&2
  printf 'TEMPORAL_AI_RECONCILE=BLOCKED:temporal_start\n' >&2
  exit 1
fi

ready=false
last_gate=""
first_readiness_marker=""
for _ in $(seq 1 "$poll_attempts"); do
  active="$(systemctl is-active "$temporal_stack_service" 2>/dev/null || true)"
  if [[ "$active" != active ]]; then
    last_gate=systemd_active
  else
    readiness_output=""
    if readiness_output="$("$temporal_readiness" 2>&1)"; then
      ready=true
      break
    fi
    while IFS= read -r line; do
      if [[ "$line" =~ ^REMOTE_PHASE=temporal_reconcile[[:space:]]REMOTE_GATE=(binding|host_listener|container_state|postgres_state|cluster_health|namespace)[[:space:]]REMOTE_RESULT=BLOCKED[[:space:]]REMOTE_REASON=(binding|connection_refused|container_state|postgres_state|cluster_health|namespace)$ ]]; then
        if [[ -z "$first_readiness_marker" ]]; then
          first_readiness_marker="$line"
        fi
        break
      fi
    done <<< "$readiness_output"
    [[ -n "$first_readiness_marker" ]] || last_gate=container_state
  fi
  sleep "$poll_interval_seconds"
done

if [[ "$ready" != true ]]; then
  if [[ -n "$first_readiness_marker" ]]; then
    printf '%s\n' "$first_readiness_marker" >&2
  else
    case "$last_gate" in
      systemd_active) reason=systemd_start ;;
      *) reason=container_state ;;
    esac
    emit_remote_marker temporal_reconcile "$last_gate" BLOCKED "$reason" >&2
  fi
  printf 'TEMPORAL_AI_RECONCILE=BLOCKED:temporal_not_ready\n' >&2
  exit 1
fi

emit_remote_marker temporal_reconcile systemd_active PASS none
emit_remote_marker temporal_reconcile container_state PASS none
emit_remote_marker temporal_reconcile cluster_health PASS none
emit_remote_marker temporal_reconcile namespace PASS none
emit_remote_marker temporal_reconcile host_listener PASS none
printf 'TEMPORAL_AI_RECONCILE=PASS\n'
