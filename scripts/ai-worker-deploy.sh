#!/usr/bin/env bash
set -euo pipefail
umask 077

: "${AI_IMAGE_REPOSITORY:?AI_IMAGE_REPOSITORY is required}"
: "${AI_IMAGE_TAG:?AI_IMAGE_TAG is required}"
: "${AI_IMAGE_DIGEST:?AI_IMAGE_DIGEST is required}"
: "${DEPLOY_RUN_ID:?DEPLOY_RUN_ID is required}"

lock_path="${AI_DEPLOY_LOCK_PATH:-/var/lock/bukae-deploy.lock}"
runtime_env="${AI_DEPLOY_RUNTIME_ENV:-/etc/bukae-ai-worker/runtime.env}"
rollback_dir="${AI_DEPLOY_ROLLBACK_DIR:-/var/lib/bukae-ai-worker/rollback}"
temporal_network="${AI_TEMPORAL_NETWORK:-bukae-temporal-net}"
egress_network="${AI_EGRESS_NETWORK:-bukae-ai-egress}"
temporal_target="${AI_TEMPORAL_TARGET_HOST:-temporal:7233}"
tiktok_cookie_host_path="${AI_TIKTOK_COOKIES_HOST_PATH:-/etc/bukae-ai-worker/secrets/tiktok_cookies.txt}"
tiktok_cookie_container_path="${AI_TIKTOK_COOKIES_CONTAINER_PATH:-/run/secrets/bukae/tiktok_cookies.txt}"
container_name="bukae-ai-worker"
image="${AI_IMAGE_REPOSITORY}:${AI_IMAGE_TAG}"
resolved_image="${AI_IMAGE_REPOSITORY}@${AI_IMAGE_DIGEST}"
pull_timeout_seconds=210
status_file="${rollback_dir}/status-${DEPLOY_RUN_ID}.json"

tiktok_cookie_enabled=false
started_status_recorded=false
terminal_outcome_recorded=false

prepare_tiktok_cookie_mount() {
  local run_env_file="$1"
  local configured_lines

  tiktok_cookie_enabled=false
  configured_lines="$(grep -c '^TIKTOK_COOKIES_FILE=' "${run_env_file}" || true)"
  case "${configured_lines}" in
    0) return 0 ;;
    1) ;;
    *) return 1 ;;
  esac

  grep -qx "TIKTOK_COOKIES_FILE=${tiktok_cookie_container_path}" "${run_env_file}"
  test -d "$(dirname "${tiktok_cookie_host_path}")"
  test "$(stat -c '%u:%g:%a' "$(dirname "${tiktok_cookie_host_path}")")" = '0:10001:750'
  test -f "${tiktok_cookie_host_path}"
  test -s "${tiktok_cookie_host_path}"
  test "$(stat -c '%u:%g:%a' "${tiktok_cookie_host_path}")" = '0:10001:640'

  tiktok_cookie_enabled=true
}

verify_tiktok_cookie_mount() {
  [ "${tiktok_cookie_enabled}" = true ] || return 0
  docker inspect --format "{{range .Mounts}}{{if eq .Destination \"${tiktok_cookie_container_path}\"}}{{.RW}}{{end}}{{end}}" "${container_name}" | grep -qx false
}

verify_tiktok_cookie_readable() {
  [ "${tiktok_cookie_enabled}" = true ] || return 0
  docker exec "${container_name}" test -r "${tiktok_cookie_container_path}"
}

mkdir -p "${rollback_dir}"
chmod 700 "${rollback_dir}"
test "$(stat -c '%u:%g:%a' "${rollback_dir}")" = '0:0:700'
write_status() {
  local gate="$1"
  local reason="$2"
  local temporary
  case "${gate}:${reason}" in
    started:none|image_pull:image_pull|image_digest:image_digest|existing_worker_stop:existing_worker_stop|helper_exit:unhandled_exit) ;;
    *) return 2 ;;
  esac
  temporary="$(mktemp "${rollback_dir}/status-${DEPLOY_RUN_ID}.XXXXXX")"
  printf '{"phase":"ai_rollout","gate":"%s","reason":"%s"}\n' "${gate}" "${reason}" >"${temporary}"
  chmod 600 "${temporary}"
  mv -f "${temporary}" "${status_file}"
}

emit_failure_marker() {
  local gate="$1"
  write_status "${gate}" "${gate}"
  terminal_outcome_recorded=true
  printf 'REMOTE_PHASE=ai_rollout REMOTE_GATE=%s REMOTE_RESULT=BLOCKED REMOTE_REASON=%s\n' "${gate}" "${gate}"
}
exec 9>"${lock_path}"
flock -w 900 9

test -r "${runtime_env}"
test "$(stat -c '%u:%a' "${runtime_env}")" = "0:600"
grep -qx 'TEMPORAL_ENABLED=true' "${runtime_env}"
grep -qx 'TEMPORAL_NAMESPACE=default' "${runtime_env}"
grep -qx 'TEMPORAL_MAX_CONCURRENT_WORKFLOW_TASK_POLLS=2' "${runtime_env}"
docker network inspect "${temporal_network}" >/dev/null
docker network inspect "${egress_network}" >/dev/null
docker inspect bukae-temporal >/dev/null
test "$(docker inspect --format '{{.State.Running}}' bukae-temporal)" = true
prepare_tiktok_cookie_mount "${runtime_env}"

old_container_id="$(docker ps -aq -f "name=^${container_name}$")"
has_previous=false
old_image_id=""
old_restart=""
old_oom=""
old_network_mode=""
old_env_file=""
old_networks_file=""
if [ -n "${old_container_id}" ]; then
  has_previous=true
  old_image_id="$(docker inspect --format '{{.Image}}' "${container_name}")"
  old_restart="$(docker inspect --format '{{.RestartCount}}' "${container_name}")"
  old_oom="$(docker inspect --format '{{.State.OOMKilled}}' "${container_name}")"
  old_network_mode="$(docker inspect --format '{{.HostConfig.NetworkMode}}' "${container_name}")"
  old_env_file="$(mktemp "${rollback_dir}/previous-env.XXXXXX")"
  old_networks_file="$(mktemp "${rollback_dir}/previous-networks.XXXXXX")"
  chmod 600 "${old_env_file}"
  chmod 600 "${old_networks_file}"
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "${container_name}" >"${old_env_file}"
  docker inspect --format '{{range $name, $cfg := .NetworkSettings.Networks}}{{println $name}}{{end}}' "${container_name}" >"${old_networks_file}"
fi

startup_log="$(mktemp "${rollback_dir}/startup-log.XXXXXX")"
chmod 600 "${startup_log}"

cleanup_files() {
  if [ "${cleanup_new_on_abort:-false}" = true ]; then
    docker rm -f "${container_name}" >/dev/null 2>&1 || true
  fi
  [ -z "${old_env_file}" ] || rm -f "${old_env_file}"
  [ -z "${old_networks_file}" ] || rm -f "${old_networks_file}"
  [ -z "${startup_log}" ] || rm -f "${startup_log}"
}
on_exit() {
  local exit_status="$?"
  trap - EXIT
  set +e
  if [ "${exit_status}" -ne 0 ] && [ "${started_status_recorded}" = true ] && [ "${terminal_outcome_recorded}" != true ]; then
    if write_status helper_exit unhandled_exit; then
      printf 'REMOTE_PHASE=ai_rollout REMOTE_GATE=helper_exit REMOTE_RESULT=BLOCKED REMOTE_REASON=unhandled_exit\n'
    fi
  fi
  cleanup_files
  exit "${exit_status}"
}
trap on_exit EXIT

pull_verified_image() {
  timeout "${pull_timeout_seconds}" docker pull "${image}" >/dev/null 2>&1
}

write_status started none
started_status_recorded=true
if ! pull_verified_image; then
  emit_failure_marker image_pull
  exit 1
fi
if ! test "$(docker image inspect --format '{{.Architecture}}' "${image}")" = "amd64"; then
  emit_failure_marker image_digest
  exit 1
fi
canonical_repo() {
  local repo="$1"
  repo="${repo#docker.io/}"
  repo="${repo#registry-1.docker.io/}"
  repo="${repo#library/}"
  printf '%s\n' "${repo}"
}
expected_repo="$(canonical_repo "${AI_IMAGE_REPOSITORY}")"
pulled_repo_digest=""
while IFS= read -r repo_digest; do
  candidate_repo="${repo_digest%@*}"
  candidate_digest="${repo_digest##*@}"
  if [ "$(canonical_repo "${candidate_repo}")" = "${expected_repo}" ] && [ "${candidate_digest}" = "${AI_IMAGE_DIGEST}" ]; then
    pulled_repo_digest="${repo_digest}"
    break
  fi
done < <(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "${image}")
if [ -z "${pulled_repo_digest}" ]; then
  emit_failure_marker image_digest
  exit 1
fi

run_worker_networks() {
  local run_image="$1"
  local run_version="$2"
  local run_env_file="$3"
  shift 3
  local -a networks=("$@")
  local -a create_args
  test "${#networks[@]}" -gt 0
  prepare_tiktok_cookie_mount "${run_env_file}"
  create_args=(
    create --name "${container_name}" --network "${networks[0]}" --init --read-only
    --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,uid=10001,gid=10001,mode=0750,size=512m --stop-timeout 60
    --restart unless-stopped --pids-limit 256 --cpus 1.0 --memory 512m --memory-swap 768m
    --log-opt max-size=50m --log-opt max-file=5 --env-file "${run_env_file}"
    --env TEMPORAL_ENABLED=true --env "TEMPORAL_TARGET_HOST=${temporal_target}"
    --env TEMPORAL_NAMESPACE=default --env TEMPORAL_MAX_CONCURRENT_WORKFLOW_TASK_POLLS=2
  )
  if [ "${tiktok_cookie_enabled}" = true ]; then
    create_args+=(--mount "type=bind,src=${tiktok_cookie_host_path},dst=${tiktok_cookie_container_path},readonly")
  fi
  create_args+=(
    --label com.bukae.service=bukae-ai-worker --label com.bukae.owner=ai
    --label com.bukae.slot=active --label "com.bukae.version=${run_version}" "${run_image}"
  )
  docker "${create_args[@]}" >/dev/null
  if ! verify_tiktok_cookie_mount; then
    docker rm -f "${container_name}" >/dev/null 2>&1 || true
    return 1
  fi
  for network in "${networks[@]:1}"; do
    if ! docker network connect "${network}" "${container_name}"; then
      docker rm -f "${container_name}" >/dev/null 2>&1 || true
      return 1
    fi
  done
  if ! docker start "${container_name}" >/dev/null; then
    docker rm -f "${container_name}" >/dev/null 2>&1 || true
    return 1
  fi
}

run_worker_host() {
  local run_image="$1"
  local run_version="$2"
  local run_env_file="$3"
  local -a run_args
  prepare_tiktok_cookie_mount "${run_env_file}"
  run_args=(
    run --detach --name "${container_name}" --network host --init --read-only
    --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,uid=10001,gid=10001,mode=0750,size=512m --stop-timeout 60
    --restart unless-stopped --pids-limit 256 --cpus 1.0 --memory 512m --memory-swap 768m
    --log-opt max-size=50m --log-opt max-file=5 --env-file "${run_env_file}"
  )
  if [ "${tiktok_cookie_enabled}" = true ]; then
    run_args+=(--mount "type=bind,src=${tiktok_cookie_host_path},dst=${tiktok_cookie_container_path},readonly")
  fi
  run_args+=(
    --label com.bukae.service=bukae-ai-worker --label com.bukae.owner=ai
    --label com.bukae.slot=active --label "com.bukae.version=${run_version}" "${run_image}"
  )
  docker "${run_args[@]}"
  if ! verify_tiktok_cookie_mount; then
    docker rm -f "${container_name}" >/dev/null 2>&1 || true
    return 1
  fi
}

restore_previous() {
  docker stop --time 60 "${container_name}" >/dev/null 2>&1 || true
  docker rm "${container_name}" >/dev/null 2>&1 || true
  if [ "${old_network_mode}" = host ]; then
    run_worker_host "${old_image_id}" "rollback-${DEPLOY_RUN_ID}" "${old_env_file}"
  else
    old_networks=()
    while IFS= read -r network; do
      [ -n "${network}" ] && old_networks+=("${network}")
    done <"${old_networks_file}"
    run_worker_networks "${old_image_id}" "rollback-${DEPLOY_RUN_ID}" "${old_env_file}" "${old_networks[@]}"
  fi
}

cleanup_new_on_abort=false

if [ "${has_previous}" = true ]; then
  if ! docker stop --time 60 "${container_name}" >/dev/null 2>&1; then
    emit_failure_marker existing_worker_stop
    docker start "${container_name}" >/dev/null 2>&1 || true
    exit 1
  fi
  if ! docker rm "${container_name}" >/dev/null 2>&1; then
    emit_failure_marker existing_worker_stop
    docker start "${container_name}" >/dev/null 2>&1 || true
    exit 1
  fi
fi
cleanup_new_on_abort=true
run_worker_networks "${resolved_image}" "${AI_IMAGE_TAG}" "${runtime_env}" "${temporal_network}" "${egress_network}"

ready=false
for _ in $(seq 1 24); do
  docker logs "${container_name}" >"${startup_log}" 2>&1 || true
  if docker inspect --format '{{.State.Running}} {{.RestartCount}} {{.State.OOMKilled}}' "${container_name}" 2>/dev/null | grep -q '^true 0 false$' \
    && verify_tiktok_cookie_readable \
    && docker exec "${container_name}" python -c 'import urllib.request; s=urllib.request.urlopen("http://127.0.0.1:9808/metrics", timeout=2).read().decode(); raise SystemExit(0 if "bukae_worker_up 1" in s and "bukae_temporal_client_up 1" in s else 1)' \
    && grep -q 'Temporal client 연결 완료' "${startup_log}" \
    && grep -q 'Temporal worker 등록 완료:.*ProjectWorkflow' "${startup_log}" \
    && grep -q 'ReferenceIntelligenceAiWorker 등록 완료' "${startup_log}"; then
    ready=true
    break
  fi
  sleep 5
done

write_diag() {
  local filename="$1"
  local result="$2"
  printf '{"result":"%s","image":"%s","digest":"%s","temporal_target":"%s","temporal_network":"%s","egress_network":"%s","old_restart":"%s","old_oom":"%s","old_network_mode":"%s"}\n' \
    "${result}" "${resolved_image}" "${AI_IMAGE_DIGEST}" "${temporal_target}" \
    "${temporal_network}" "${egress_network}" "${old_restart}" "${old_oom}" "${old_network_mode}" \
    >"${rollback_dir}/${filename}-${DEPLOY_RUN_ID}.json"
  chmod 600 "${rollback_dir}/${filename}-${DEPLOY_RUN_ID}.json"
}

if [ "${ready}" != true ]; then
  if [ "${has_previous}" != true ]; then
    write_diag failed FIRST_DEPLOY_NO_PREVIOUS_IMAGE
    docker stop --time 60 "${container_name}" || true
    docker rm "${container_name}" || true
    terminal_outcome_recorded=true
    exit 1
  fi

  write_diag failed ROLLBACK_ATTEMPTED
  restore_previous
  cleanup_new_on_abort=false
  write_diag rollback RESTORED_PREVIOUS_IMAGE
  terminal_outcome_recorded=true
  exit 1
fi

cleanup_new_on_abort=false
write_diag success APPLIED
terminal_outcome_recorded=true
