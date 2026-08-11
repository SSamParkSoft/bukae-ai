#!/usr/bin/env bash
set -euo pipefail

root="${TEMPORAL_ROOT:-/etc/bukae-temporal}"
compose=(docker compose --project-name bukae-temporal --file "$root/compose.yaml")
host_probe_timeout_seconds="${TEMPORAL_HOST_PROBE_TIMEOUT_SECONDS:-2}"
[[ "$host_probe_timeout_seconds" =~ ^[1-9][0-9]*$ ]]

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

blocked() {
  local gate="$1"
  local reason="$2"
  emit_remote_marker temporal_reconcile "$gate" BLOCKED "$reason" >&2
  printf 'TEMPORAL_ONLY_READINESS=BLOCKED:%s\n' "$reason" >&2
  exit 1
}

binding="$(docker inspect --format '{{range $p, $bindings := .HostConfig.PortBindings}}{{range $b := $bindings}}{{printf "%s:%s->%s" $b.HostIp $b.HostPort $p}}{{end}}{{end}}' bukae-temporal 2>/dev/null || true)"
[[ "$binding" == '127.0.0.1:7233->7233/tcp' ]] || blocked binding binding

if ! timeout "$host_probe_timeout_seconds" bash -c 'exec 3<>/dev/tcp/127.0.0.1/7233' >/dev/null 2>&1; then
  blocked host_listener connection_refused
fi
exec 3>&-
exec 3<&-
emit_remote_marker temporal_reconcile host_listener PASS none

temporal_state="$(docker inspect --format '{{.State.Status}}' bukae-temporal 2>/dev/null || true)"
[[ "$temporal_state" == running ]] || blocked container_state container_state
emit_remote_marker temporal_reconcile container_state PASS none

postgres_state="$(docker inspect --format '{{.State.Status}}' bukae-temporal-postgres 2>/dev/null || true)"
[[ "$postgres_state" == running ]] || blocked postgres_state postgres_state
emit_remote_marker temporal_reconcile postgres_state PASS none

if ! "${compose[@]}" run --rm --no-deps --entrypoint sh temporal-admin-tools -eu -c '
cli="$(command -v temporal || true)"
test -n "$cli"
export HOME=/tmp XDG_CONFIG_HOME=/tmp/temporal-config
mkdir -p "$XDG_CONFIG_HOME"
exec "$cli" operator cluster health --address temporal:7233 >/dev/null
' admin_temporal >/dev/null 2>&1; then
  blocked cluster_health cluster_health
fi
emit_remote_marker temporal_reconcile cluster_health PASS none

namespace_ready="${TEMPORAL_NAMESPACE_READY_PATH:-/usr/local/sbin/bukae-temporal-namespace-ready}"
if ! TEMPORAL_NAMESPACE=default TEMPORAL_RETENTION=168h "$namespace_ready" >/dev/null 2>&1; then
  blocked namespace namespace
fi
emit_remote_marker temporal_reconcile namespace PASS none

printf 'TEMPORAL_ONLY_READINESS=PASS\n'
