#!/usr/bin/env bash
set -euo pipefail
umask 077

root="${TEMPORAL_ROOT:-/etc/bukae-temporal}"
compose=(docker compose --project-name bukae-temporal --file "$root/compose.yaml")
admin_shell() {
  local db="$1"; shift
  "${compose[@]}" run --rm --no-deps --entrypoint sh temporal-admin-tools -eu -c '
test -r /run/secrets/temporal_schema_admin_db_password
test -s /run/secrets/temporal_schema_admin_db_password
printf "temporal-postgres:5432:%s:temporal_schema_admin:%s\\n" "$1" "$(cat /run/secrets/temporal_schema_admin_db_password)" > /tmp/.pgpass
chmod 600 /tmp/.pgpass
trap "rm -f /tmp/.pgpass" EXIT
export PGPASSFILE=/tmp/.pgpass
shift
"$@"
' admin_shell "$db" "$@"
}

db_query() {
  local db="$1"; local sql="$2"
  "${compose[@]}" run --rm --no-deps --entrypoint sh temporal-postgres -eu -c '
export PGPASSWORD="$(cat /run/secrets/postgres_superuser_password)"
trap "unset PGPASSWORD" EXIT
psql -X -At -v ON_ERROR_STOP=1 -h temporal-postgres -U postgres -d "$1" -c "$2"
' db_query "$db" "$sql"
}

schema_state() {
  local db="$1"; local relation version
  relation="$(db_query "$db" "SELECT to_regclass('public.schema_version')")"
  if [[ -z "$relation" ]]; then
    printf 'ABSENT\n'
    return
  fi
  version="$(db_query "$db" "SELECT curr_version::text FROM public.schema_version ORDER BY version_partition DESC, db_name LIMIT 1")"
  [[ -n "$version" ]] || { printf 'UNKNOWN\n'; return; }
  printf '%s\n' "$version"
}

schema_tool() {
  local db="$1"; shift
  admin_shell "$db" temporal-sql-tool --plugin=postgres12_pgx --ep=temporal-postgres -p 5432 -u temporal_schema_admin --db="$db" "$@"
}

ensure_schema() {
  local db="$1" path="$2" target="$3" prior="$4" state
  state="$(schema_state "$db")"
  case "$state" in
    ABSENT)
      schema_tool "$db" setup-schema -v 0.0
      schema_tool "$db" update-schema -d "$path"
      ;;
    "$target")
      ;;
    "$prior")
      schema_tool "$db" update-schema -d "$path"
      ;;
    *)
      printf 'SCHEMA_BOOTSTRAP=BLOCKED:%s_state_%s\n' "$db" "$state" >&2
      exit 1
      ;;
  esac
  [[ "$(schema_state "$db")" == "$target" ]] || { printf 'SCHEMA_BOOTSTRAP=FAIL:%s_version\n' "$db" >&2; exit 1; }
}

ensure_schema temporal /etc/temporal/schema/postgresql/v12/temporal/versioned 1.19 1.18
ensure_schema temporal_visibility /etc/temporal/schema/postgresql/v12/visibility/versioned 1.14 1.13
printf 'SCHEMA_BOOTSTRAP=PASS\n'
