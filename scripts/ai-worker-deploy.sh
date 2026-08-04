#!/usr/bin/env bash
set -euo pipefail
umask 077

: "${AI_IMAGE_REPOSITORY:?AI_IMAGE_REPOSITORY is required}"
: "${AI_IMAGE_TAG:?AI_IMAGE_TAG is required}"
: "${AI_IMAGE_DIGEST:?AI_IMAGE_DIGEST is required}"
: "${DEPLOY_RUN_ID:?DEPLOY_RUN_ID is required}"

lock_path="/var/lock/bukae-deploy.lock"
gate_path="/etc/bukae-ai-worker/idle-approved-until"
runtime_env="/etc/bukae-ai-worker/runtime.env"
rollback_dir="/var/lib/bukae-ai-worker/rollback"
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
test -n "${old_container_id}"
old_image_id="$(docker inspect --format '{{.Image}}' "${container_name}")"
old_restart="$(docker inspect --format '{{.RestartCount}}' "${container_name}")"
old_oom="$(docker inspect --format '{{.State.OOMKilled}}' "${container_name}")"
old_env_file="$(mktemp "${rollback_dir}/previous-env.XXXXXX")"
chmod 600 "${old_env_file}"
docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "${container_name}" >"${old_env_file}"
consumed_gate="${rollback_dir}/idle-gate-${DEPLOY_RUN_ID}"
mv "${gate_path}" "${consumed_gate}"
trap 'rm -f "${old_env_file}"' EXIT

docker pull "${image}"
test "$(docker image inspect --format '{{.Architecture}}' "${image}")" = "amd64"

docker stop --time 60 "${container_name}"
docker rm "${container_name}"

docker run --detach   --name "${container_name}"   --network host   --init   --read-only   --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,size=512m   --stop-timeout 60   --restart on-failure:3   --pids-limit 256   --cpus 1.0   --memory 512m   --memory-swap 768m   --log-opt max-size=50m   --log-opt max-file=5   --env-file "${runtime_env}"   --label com.bukae.service=bukae-ai-worker   --label com.bukae.owner=ai   --label com.bukae.slot=active   --label "com.bukae.version=${AI_IMAGE_TAG}"   "${image}"

ready=false
for _ in $(seq 1 24); do
  if docker inspect --format '{{.State.Running}} {{.RestartCount}} {{.State.OOMKilled}}' "${container_name}" 2>/dev/null | grep -q '^true 0 false$'     && curl --fail --silent --show-error --max-time 2 http://127.0.0.1:9808/metrics >/tmp/bukae-ai-metrics     && grep -q '^bukae_worker_up 1' /tmp/bukae-ai-metrics     && grep -q '^bukae_temporal_client_up 1' /tmp/bukae-ai-metrics     && docker logs --since 30s "${container_name}" 2>&1 | grep -q 'Temporal client 연결 완료'     && docker logs --since 30s "${container_name}" 2>&1 | grep -q 'ReferenceIntelligenceAiWorker 등록 완료'; then
    ready=true
    break
  fi
  sleep 5
done
rm -f /tmp/bukae-ai-metrics

write_diag() {
  local filename="$1"
  local result="$2"
  printf '{"result":"%s","image":"%s","digest":"%s","approval_id":"%s","old_restart":"%s","old_oom":"%s"}
'     "${result}" "${image}" "${AI_IMAGE_DIGEST}" "${approval_id}" "${old_restart}" "${old_oom}"     >"${rollback_dir}/${filename}-${DEPLOY_RUN_ID}.json"
  chmod 600 "${rollback_dir}/${filename}-${DEPLOY_RUN_ID}.json"
}

if [ "${ready}" != true ]; then
  write_diag failed ROLLBACK_ATTEMPTED
  docker stop --time 60 "${container_name}" || true
  docker rm "${container_name}" || true
  docker run --detach     --name "${container_name}"     --network host     --init     --read-only     --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,size=512m     --stop-timeout 60     --restart on-failure:3     --pids-limit 256     --cpus 1.0     --memory 512m     --memory-swap 768m     --log-opt max-size=50m     --log-opt max-file=5     --env-file "${old_env_file}"     --label com.bukae.service=bukae-ai-worker     --label com.bukae.owner=ai     --label com.bukae.slot=active     --label "com.bukae.version=rollback-${DEPLOY_RUN_ID}"     "${old_image_id}"
  write_diag rollback RESTORED_PREVIOUS_IMAGE
  exit 1
fi

write_diag success APPLIED
rm -f "${consumed_gate}"

