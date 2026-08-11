#!/usr/bin/env bash
set -euo pipefail

root="${TEMPORAL_ROOT:-/etc/bukae-temporal}"
compose=(docker compose --project-name bukae-temporal --file "$root/compose.yaml")
host_probe_timeout_seconds="${TEMPORAL_HOST_PROBE_TIMEOUT_SECONDS:-2}"
[[ "$host_probe_timeout_seconds" =~ ^[1-9][0-9]*$ ]]

binding="$(docker inspect --format '{{range $p, $bindings := .HostConfig.PortBindings}}{{range $b := $bindings}}{{printf "%s:%s->%s" $b.HostIp $b.HostPort $p}}{{end}}{{end}}' bukae-temporal 2>/dev/null || true)"
[[ "$binding" == '127.0.0.1:7233->7233/tcp' ]] || {
  printf 'TEMPORAL_ONLY_READINESS=BLOCKED:binding\n' >&2
  exit 1
}

if ! timeout "$host_probe_timeout_seconds" bash -c 'exec 3<>/dev/tcp/127.0.0.1/7233' >/dev/null 2>&1; then
  printf 'TEMPORAL_ONLY_READINESS=BLOCKED:host_listener\n' >&2
  exit 1
fi
exec 3>&-
exec 3<&-

temporal_state="$(docker inspect --format '{{.State.Status}}' bukae-temporal 2>/dev/null || true)"
[[ "$temporal_state" == running ]] || {
  printf 'TEMPORAL_ONLY_READINESS=BLOCKED:temporal_state\n' >&2
  exit 1
}
postgres_state="$(docker inspect --format '{{.State.Status}}' bukae-temporal-postgres 2>/dev/null || true)"
[[ "$postgres_state" == running ]] || {
  printf 'TEMPORAL_ONLY_READINESS=BLOCKED:postgres_state\n' >&2
  exit 1
}

"${compose[@]}" run --rm --no-deps --entrypoint sh temporal-admin-tools -eu -c '
cli="$(command -v temporal || true)"
test -n "$cli"
export HOME=/tmp XDG_CONFIG_HOME=/tmp/temporal-config
mkdir -p "$XDG_CONFIG_HOME"
exec "$cli" operator cluster health --address temporal:7233 >/dev/null
' admin_temporal

namespace_ready="${TEMPORAL_NAMESPACE_READY_PATH:-/usr/local/sbin/bukae-temporal-namespace-ready}"
TEMPORAL_NAMESPACE=default TEMPORAL_RETENTION=168h "$namespace_ready" >/dev/null

printf 'TEMPORAL_ONLY_READINESS=PASS\n'
