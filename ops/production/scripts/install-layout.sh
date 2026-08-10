#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ "$(id -u)" == 0 ]] || { printf 'INSTALL=BLOCKED:root_required\n' >&2; exit 1; }
source_dir="$(cd "$(dirname "$0")/.." && pwd)"
state_root=/var/lib/bukae-temporal
pgdata="$state_root/postgres"
install -d -o root -g root -m 700 /etc/bukae-temporal /etc/bukae-temporal/config /etc/bukae-temporal/scripts /etc/bukae-temporal/secrets "$state_root"
if [[ -e "$pgdata" && ! -d "$pgdata" ]]; then
  printf 'INSTALL=BLOCKED:postgres_data_path_not_directory\n' >&2
  exit 1
fi
# Never chmod/chown an existing PGDATA directory or anything below it. The
# official Postgres entrypoint owns initialization and preserves its UID/GID.
if [[ ! -e "$pgdata" ]]; then
  install -d -m 700 "$pgdata"
fi
install -o root -g root -m 644 "$source_dir/compose.yaml" /etc/bukae-temporal/compose.yaml
install -o root -g root -m 644 "$source_dir/temporal-static-config.yaml" /etc/bukae-temporal/config/production.yaml
install -o root -g root -m 644 "$source_dir/dynamic.yaml" /etc/bukae-temporal/config/dynamic.yaml
install -o root -g root -m 644 "$source_dir/role-grant-contract.sql" /etc/bukae-temporal/role-grant-contract.sql
install -o root -g root -m 700 "$source_dir/scripts/role-bootstrap.sh" /usr/local/sbin/bukae-temporal-role-bootstrap
install -o root -g root -m 700 "$source_dir/scripts/schema-bootstrap.sh" /etc/bukae-temporal/scripts/schema-bootstrap.sh
install -o root -g root -m 700 "$source_dir/scripts/namespace-ready.sh" /usr/local/sbin/bukae-temporal-namespace-ready
install -o root -g root -m 700 "$source_dir/scripts/readiness.sh" /usr/local/sbin/bukae-temporal-readiness
install -o root -g root -m 700 "$source_dir/scripts/temporal-only-readiness.sh" /usr/local/sbin/bukae-temporal-only-readiness
install -o root -g root -m 644 "$source_dir/systemd/bukae-temporal-stack.service" /etc/systemd/system/bukae-temporal-stack.service
printf 'INSTALL=PASS START_NOT_PERFORMED\n'
