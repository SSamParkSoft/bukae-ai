#!/usr/bin/env bash
set -euo pipefail
root="${TEMPORAL_ROOT:-/etc/bukae-temporal}"
compose=(docker compose --project-name bukae-temporal --file "$root/compose.yaml")

binding="$(docker inspect --format '{{range $p, $bindings := .HostConfig.PortBindings}}{{range $b := $bindings}}{{printf "%s:%s->%s" $b.HostIp $b.HostPort $p}}{{end}}{{end}}' bukae-temporal 2>/dev/null || true)"
[[ "$binding" == '127.0.0.1:7233->7233/tcp' ]] || { printf 'TEMPORAL_READINESS=BLOCKED:binding\n' >&2; exit 1; }
[[ "$(docker inspect --format '{{.State.Status}}' bukae-temporal)" == running ]] || { printf 'TEMPORAL_READINESS=BLOCKED:temporal_state\n' >&2; exit 1; }
[[ "$(docker inspect --format '{{.State.Status}}' bukae-temporal-postgres)" == running ]] || { printf 'TEMPORAL_READINESS=BLOCKED:postgres_state\n' >&2; exit 1; }

"${compose[@]}" run --rm --no-deps --entrypoint sh temporal-admin-tools -eu -c '
cli="$(command -v temporal || true)"
test -n "$cli"
export HOME=/tmp XDG_CONFIG_HOME=/tmp/temporal-config
mkdir -p "$XDG_CONFIG_HOME"
exec "$cli" operator cluster health --address temporal:7233 >/dev/null
' admin_temporal
namespace_ready="${TEMPORAL_NAMESPACE_READY_PATH:-/usr/local/sbin/bukae-temporal-namespace-ready}"
TEMPORAL_NAMESPACE=default TEMPORAL_RETENTION=168h "$namespace_ready" >/dev/null

if docker inspect bukae-ai-worker >/dev/null 2>&1; then
  [[ "$(docker inspect --format '{{.State.Status}} {{.RestartCount}} {{.State.OOMKilled}}' bukae-ai-worker)" == 'running 0 false' ]] || { printf 'TEMPORAL_READINESS=BLOCKED:ai_state\n' >&2; exit 1; }
  docker exec bukae-ai-worker python -c 'import urllib.request; s=urllib.request.urlopen("http://127.0.0.1:9808/metrics", timeout=2).read().decode(); raise SystemExit(0 if "bukae_worker_up 1" in s and "bukae_temporal_client_up 1" in s else 1)'
  docker logs bukae-ai-worker 2>&1 | grep -q 'Temporal client 연결 완료'
  docker logs bukae-ai-worker 2>&1 | grep -q 'ProjectWorkflow'
  docker logs bukae-ai-worker 2>&1 | grep -q 'ReferenceIntelligenceAiWorker 등록 완료'
  printf 'AI_READINESS=PASS\n'
else
  printf 'AI_READINESS=NOT_REQUESTED\n'
fi
printf 'TEMPORAL_READINESS=PASS\n'
