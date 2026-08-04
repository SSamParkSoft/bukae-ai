#!/usr/bin/env bash
set -euo pipefail
umask 077

: "${AI_IMAGE_REPOSITORY:?AI_IMAGE_REPOSITORY is required}"
: "${AI_IMAGE_TAG:?AI_IMAGE_TAG is required}"
: "${AI_IMAGE_DIGEST:?AI_IMAGE_DIGEST is required}"
: "${DEPLOY_RUN_ID:?DEPLOY_RUN_ID is required}"

lock_path="${AI_DEPLOY_LOCK_PATH:-/var/lock/bukae-deploy.lock}"
gate_path="${AI_DEPLOY_GATE_PATH:-/etc/bukae-ai-worker/idle-approved-until}"
runtime_env="${AI_DEPLOY_RUNTIME_ENV:-/etc/bukae-ai-worker/runtime.env}"
rollback_dir="${AI_DEPLOY_ROLLBACK_DIR:-/var/lib/bukae-ai-worker/rollback}"
container_name="bukae-ai-worker"
image="${AI_IMAGE_REPOSITORY}:${AI_IMAGE_TAG}"

mkdir -p "${rollback_dir}"
chmod 700 "${rollback_dir}"
exec 9>"${lock_path}"
flock -w 900 9

test -r "${runtime_env}"
test "$(stat -c '%u:%a' "${runtime_env}")" = "0:600"
test -s "${gate_path}"
test "$(stat -c '%u:%a' "${gate_path}")" = "0:600"
approved_until="$(awk -F= '$1 == "approved_until" {print $2}' "${gate_path}")"
approval_id="$(awk -F= '$1 == "approval_id" {print $2}' "${gate_path}")"
test -n "${approved_until}"
test -n "${approval_id}"
test "$(date -u -d "${approved_until}" +%s)" -gt "$(date -u +%s)"

old_container_id="$(docker ps -aq -f "name=^${container_name}$")"
has_previous=false
old_image_id=""
old_restart=""
old_oom=""
old_env_file=""
if [ -n "${old_container_id}" ]; then
  has_previous=true
  old_image_id="$(docker inspect --format '{{.Image}}' "${container_name}")"
  old_restart="$(docker inspect --format '{{.RestartCount}}' "${container_name}")"
  old_oom="$(docker inspect --format '{{.State.OOMKilled}}' "${container_name}")"
  old_env_file="$(mktemp "${rollback_dir}/previous-env.XXXXXX")"
  chmod 600 "${old_env_file}"
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "${container_name}" >"${old_env_file}"
fi

startup_log="$(mktemp "${rollback_dir}/startup-log.XXXXXX")"
chmod 600 "${startup_log}"
consumed_gate="${rollback_dir}/idle-gate-${DEPLOY_RUN_ID}"

cleanup_files() {
  [ -z "${old_env_file}" ] || rm -f "${old_env_file}"
  [ -z "${startup_log}" ] || rm -f "${startup_log}"
}
trap cleanup_files EXIT

docker pull "${image}"
test "$(docker image inspect --format '{{.Architecture}}' "${image}")" = "amd64"
pulled_repo_digest=""
while IFS= read -r repo_digest; do
  if [ "${repo_digest}" = "${AI_IMAGE_REPOSITORY}@${AI_IMAGE_DIGEST}" ]; then
    pulled_repo_digest="${repo_digest}"
    break
  fi
done < <(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "${image}")
test "${pulled_repo_digest}" = "${AI_IMAGE_REPOSITORY}@${AI_IMAGE_DIGEST}"

mv "${gate_path}" "${consumed_gate}"

run_worker() {
  local run_image="$1"
  local run_version="$2"
  local run_env_file="$3"
  docker run --detach --name "${container_name}" --network host --init --read-only \
    --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,size=512m --stop-timeout 60 \
    --restart on-failure:3 --pids-limit 256 --cpus 1.0 --memory 512m --memory-swap 768m \
    --log-opt max-size=50m --log-opt max-file=5 --env-file "${run_env_file}" \
    --label com.bukae.service=bukae-ai-worker --label com.bukae.owner=ai \
    --label com.bukae.slot=active --label "com.bukae.version=${run_version}" "${run_image}"
}

if [ "${has_previous}" = true ]; then
  docker stop --time 60 "${container_name}"
  docker rm "${container_name}"
fi
run_worker "${image}" "${AI_IMAGE_TAG}" "${runtime_env}"

ready=false
for _ in $(seq 1 24); do
  docker logs "${container_name}" >"${startup_log}" 2>&1 || true
  if docker inspect --format '{{.State.Running}} {{.RestartCount}} {{.State.OOMKilled}}' "${container_name}" 2>/dev/null | grep -q '^true 0 false$' \
    && curl --fail --silent --show-error --max-time 2 http://127.0.0.1:9808/metrics >/tmp/bukae-ai-metrics \
    && grep -q '^bukae_worker_up 1' /tmp/bukae-ai-metrics \
    && grep -q '^bukae_temporal_client_up 1' /tmp/bukae-ai-metrics \
    && grep -q 'Temporal client 연결 완료' "${startup_log}" \
    && grep -q 'Temporal worker 등록 완료:.*ProjectWorkflow' "${startup_log}" \
    && grep -q 'ReferenceIntelligenceAiWorker 등록 완료' "${startup_log}"; then
    ready=true
    break
  fi
  sleep 5
done
rm -f /tmp/bukae-ai-metrics

write_diag() {
  local filename="$1"
  local result="$2"
  printf '{"result":"%s","image":"%s","digest":"%s","approval_id":"%s","old_restart":"%s","old_oom":"%s"}\n' \
    "${result}" "${image}" "${AI_IMAGE_DIGEST}" "${approval_id}" "${old_restart}" "${old_oom}" \
    >"${rollback_dir}/${filename}-${DEPLOY_RUN_ID}.json"
  chmod 600 "${rollback_dir}/${filename}-${DEPLOY_RUN_ID}.json"
}

if [ "${ready}" != true ]; then
  if [ "${has_previous}" != true ]; then
    write_diag failed FIRST_DEPLOY_NO_PREVIOUS_IMAGE
    docker stop --time 60 "${container_name}" || true
    docker rm "${container_name}" || true
    exit 1
  fi

  write_diag failed ROLLBACK_ATTEMPTED
  docker stop --time 60 "${container_name}" || true
  docker rm "${container_name}" || true
  run_worker "${old_image_id}" "rollback-${DEPLOY_RUN_ID}" "${old_env_file}"
  write_diag rollback RESTORED_PREVIOUS_IMAGE
  exit 1
fi

write_diag success APPLIED
rm -f "${consumed_gate}"
