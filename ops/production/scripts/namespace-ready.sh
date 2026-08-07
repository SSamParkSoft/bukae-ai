#!/usr/bin/env bash
set -euo pipefail
root="${TEMPORAL_ROOT:-/etc/bukae-temporal}"
compose=(docker compose --project-name bukae-temporal --file "$root/compose.yaml")
namespace="${TEMPORAL_NAMESPACE:-default}"
retention="${TEMPORAL_RETENTION:-168h}"
[[ "$namespace" == default ]] || { printf 'NAMESPACE=BLOCKED:non_default\n' >&2; exit 1; }
[[ "$retention" == 168h ]] || { printf 'NAMESPACE=BLOCKED:retention\n' >&2; exit 1; }

admin_temporal() {
  "${compose[@]}" run --rm --no-deps --entrypoint sh temporal-admin-tools -eu -c '
cli="$(command -v temporal || true)"
test -n "$cli"
export HOME=/tmp XDG_CONFIG_HOME=/tmp/temporal-config
mkdir -p "$XDG_CONFIG_HOME"
exec "$cli" "$@"
' admin_temporal "$@"
}

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
if admin_temporal operator namespace describe --address temporal:7233 --namespace "$namespace" >"$tmp/describe" 2>"$tmp/error"; then
  grep -Eq '168h|7 days|604800' "$tmp/describe" || { printf 'NAMESPACE=BLOCKED:retention_mismatch\n' >&2; exit 1; }
else
  grep -qi 'not found\|does not exist' "$tmp/error" || { printf 'NAMESPACE=BLOCKED:describe_failed\n' >&2; exit 1; }
  admin_temporal operator namespace create --address temporal:7233 --namespace "$namespace" --retention "$retention" >/dev/null
  admin_temporal operator namespace describe --address temporal:7233 --namespace "$namespace" >"$tmp/describe" 2>"$tmp/error"
  grep -Eq '168h|7 days|604800' "$tmp/describe" || { printf 'NAMESPACE=BLOCKED:retention_mismatch\n' >&2; exit 1; }
fi
printf 'NAMESPACE=PASS\n'
