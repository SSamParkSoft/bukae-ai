#!/usr/bin/env bash
set -euo pipefail
umask 077

root="${TEMPORAL_ROOT:-/etc/bukae-temporal}"
compose=(docker compose --project-name bukae-temporal --file "$root/compose.yaml")
secret_gid=1000
for path in "$root/secrets/postgres_superuser_password" \
            "$root/secrets/temporal_schema_admin_db_password" \
            "$root/secrets/temporal_runtime_db_password"; do
  [[ -r "$path" && -s "$path" && "$(stat -c '%u:%g:%a' "$path")" == "0:${secret_gid}:640" ]] \
    || { printf 'ROLE_BOOTSTRAP=BLOCKED:secret_file\n' >&2; exit 1; }
done

"${compose[@]}" run --rm --no-deps --entrypoint sh temporal-postgres -eu -s <<'INNER'
test -r /run/secrets/postgres_superuser_password
test -r /run/secrets/temporal_schema_admin_db_password
test -r /run/secrets/temporal_runtime_db_password
export PGPASSWORD="$(cat /run/secrets/postgres_superuser_password)"
trap 'unset PGPASSWORD' EXIT
psql -X -v ON_ERROR_STOP=1 -h temporal-postgres -U postgres -d postgres <<'SQL'
\set schema_password `cat /run/secrets/temporal_schema_admin_db_password`
\set runtime_password `cat /run/secrets/temporal_runtime_db_password`
DO $do$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'temporal_schema_admin') THEN
    CREATE ROLE temporal_schema_admin LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'temporal_runtime') THEN
    CREATE ROLE temporal_runtime LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
END
$do$;
ALTER ROLE temporal_schema_admin LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'schema_password';
ALTER ROLE temporal_runtime LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'runtime_password';
SELECT 'CREATE DATABASE temporal OWNER temporal_schema_admin' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'temporal')\gexec
SELECT 'CREATE DATABASE temporal_visibility OWNER temporal_schema_admin' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'temporal_visibility')\gexec
DO $check$
BEGIN
  IF (SELECT datdba FROM pg_database WHERE datname = 'temporal') <> 'temporal_schema_admin'::regrole
     OR (SELECT datdba FROM pg_database WHERE datname = 'temporal_visibility') <> 'temporal_schema_admin'::regrole THEN
    RAISE EXCEPTION 'Temporal database owner mismatch';
  END IF;
END
$check$;
GRANT CONNECT ON DATABASE temporal, temporal_visibility TO temporal_runtime;
REVOKE CREATE ON DATABASE temporal, temporal_visibility FROM PUBLIC;
REVOKE CREATE ON DATABASE temporal, temporal_visibility FROM temporal_runtime;
SQL
psql -X -v ON_ERROR_STOP=1 -h temporal-postgres -U postgres -d temporal -f /run/role-grant-contract.sql
psql -X -v ON_ERROR_STOP=1 -h temporal-postgres -U postgres -d temporal_visibility -f /run/role-grant-contract.sql
INNER
printf 'ROLE_BOOTSTRAP=PASS\n'
