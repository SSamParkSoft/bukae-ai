#!/usr/bin/env bash
set -euo pipefail

temporal_stack_service="${TEMPORAL_STACK_SERVICE:-bukae-temporal-stack.service}"
temporal_readiness="${TEMPORAL_ONLY_READINESS_PATH:-/usr/local/sbin/bukae-temporal-only-readiness}"
docker_bin="${DOCKER_BIN:-/usr/bin/docker}"
temporal_compose_file="${TEMPORAL_COMPOSE_FILE:-/etc/bukae-temporal/compose.yaml}"
temporal_binding='127.0.0.1:7233->7233/tcp'
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
default_ai_worker_deploy="/usr/local/sbin/bukae-ai-worker-deploy"
if [[ ! -x "$default_ai_worker_deploy" ]]; then
  default_ai_worker_deploy="$(cd -- "${script_dir}/../../.." && pwd)/scripts/ai-worker-deploy.sh"
fi
ai_worker_deploy="${AI_WORKER_DEPLOY_SCRIPT:-${default_ai_worker_deploy}}"
poll_attempts="${TEMPORAL_RECONCILE_POLL_ATTEMPTS:-60}"
poll_interval_seconds="${TEMPORAL_RECONCILE_POLL_INTERVAL_SECONDS:-5}"
host_probe_timeout_seconds="${TEMPORAL_HOST_PROBE_TIMEOUT_SECONDS:-2}"

[[ "$poll_attempts" =~ ^[1-9][0-9]*$ ]]
[[ "$poll_interval_seconds" =~ ^[1-9][0-9]*$ ]]
[[ "$host_probe_timeout_seconds" =~ ^[1-9][0-9]*$ ]]
test -x "$temporal_readiness"
test -x "$ai_worker_deploy"

host_listener_ready() {
  timeout "$host_probe_timeout_seconds" bash -c 'exec 3<>/dev/tcp/127.0.0.1/7233' >/dev/null 2>&1
}

current_binding="$("$docker_bin" inspect --format '{{range $p, $bindings := .HostConfig.PortBindings}}{{range $b := $bindings}}{{printf "%s:%s->%s" $b.HostIp $b.HostPort $p}}{{end}}{{end}}' bukae-temporal 2>/dev/null || true)"
recreate_temporal=false
if [[ "$current_binding" != "$temporal_binding" ]]; then
  recreate_temporal=true
elif ! host_listener_ready; then
  recreate_temporal=true
fi

if [[ "$recreate_temporal" == true ]]; then
  if ! "$docker_bin" compose --project-name bukae-temporal --file "$temporal_compose_file" up -d --no-deps --force-recreate temporal; then
    printf 'TEMPORAL_AI_RECONCILE=BLOCKED:temporal_recreate\n' >&2
    exit 1
  fi
fi

if ! systemctl start --no-block "$temporal_stack_service"; then
  printf 'TEMPORAL_AI_RECONCILE=BLOCKED:temporal_start\n' >&2
  exit 1
fi

ready=false
for _ in $(seq 1 "$poll_attempts"); do
  active="$(systemctl is-active "$temporal_stack_service" 2>/dev/null || true)"
  if [[ "$active" == active ]] && "$temporal_readiness" >/dev/null; then
    ready=true
    break
  fi
  sleep "$poll_interval_seconds"
done

if [[ "$ready" != true ]]; then
  printf 'TEMPORAL_AI_RECONCILE=BLOCKED:temporal_not_ready\n' >&2
  exit 1
fi

if /usr/bin/env bash "$ai_worker_deploy"; then
  printf 'TEMPORAL_AI_RECONCILE=PASS\n'
else
  status=$?
  printf 'TEMPORAL_AI_RECONCILE=BLOCKED:ai_worker_deploy status=%s\n' "$status" >&2
  exit "$status"
fi
