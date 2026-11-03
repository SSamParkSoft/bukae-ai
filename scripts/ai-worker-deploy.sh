#!/usr/bin/env bash
set -euo pipefail
umask 077

: "${AI_IMAGE_REPOSITORY:?AI_IMAGE_REPOSITORY is required}"
: "${AI_IMAGE_TAG:?AI_IMAGE_TAG is required}"
: "${AI_IMAGE_DIGEST:?AI_IMAGE_DIGEST is required}"
: "${DEPLOY_RUN_ID:?DEPLOY_RUN_ID is required}"
: "${DOCKER_USERNAME:?DOCKER_USERNAME is required}"
: "${DOCKERHUB_TOKEN:?DOCKERHUB_TOKEN is required}"

lock_path="${AI_DEPLOY_LOCK_PATH:-/run/lock/bukae-production-deploy.lock}"
runtime_env="${AI_DEPLOY_RUNTIME_ENV:-/etc/bukae-ai-worker/runtime.env}"
rollback_dir="${AI_DEPLOY_ROLLBACK_DIR:-/var/lib/bukae-ai-worker/rollback}"
temporal_network="${AI_TEMPORAL_NETWORK:-bukae-temporal-net}"
egress_network="${AI_EGRESS_NETWORK:-bukae-ai-egress}"
temporal_target="${AI_TEMPORAL_TARGET_HOST:-temporal:7233}"
metrics_host="127.0.0.1"
metrics_port="9808"
container_name="bukae-ai-worker"
video_host_root="/var/lib/bukae-ai-worker/video-tmp"
video_container_root="/var/lib/bukae-video-tmp"
launch_memory="1g"
launch_memory_swap="1280m"
launch_video_source=""
old_video_source=""
image="${AI_IMAGE_REPOSITORY}:${AI_IMAGE_TAG}"
resolved_image="${AI_IMAGE_REPOSITORY}@${AI_IMAGE_DIGEST}"
pull_timeout_seconds=210
status_file="${rollback_dir}/status-${DEPLOY_RUN_ID}.json"

started_status_recorded=false
terminal_outcome_recorded=false

render_runtime_env() {
  local required_name temporary runtime_dir runtime_variables_file
  for required_name in SUPABASE_URL BUKAE_API_INTERNAL_BASE_URL SUPABASE_KEY GEMINI_API_KEY OPENAI_API_KEY REFERENCE_IDEATION_MODEL REFERENCE_IDEATION_REASONING_EFFORT YOUTUBE_DATA_API_KEY APIFY_TOKEN APIFY_TIKTOK_TOKEN BUKAE_API_INTERNAL_TOKEN; do
    [ -n "${!required_name:-}" ] || return 1
  done
  for required_name in OPENAI_API_KEY REFERENCE_IDEATION_MODEL REFERENCE_IDEATION_REASONING_EFFORT APIFY_TIKTOK_TOKEN; do
    case "${!required_name}" in *$'\n'*|*$'\r'*) return 1 ;; esac
  done
  runtime_dir="$(dirname "${runtime_env}")"
  install -d -o root -g root -m 700 "${runtime_dir}"
  temporary="$(mktemp "${runtime_dir}/runtime.env.XXXXXX")"
  chmod 600 "${temporary}"
  {
    printf 'SUPABASE_URL=%s\n' "${SUPABASE_URL}"
    printf 'BUKAE_API_INTERNAL_BASE_URL=%s\n' "${BUKAE_API_INTERNAL_BASE_URL}"
    printf 'SUPABASE_KEY=%s\n' "${SUPABASE_KEY}"
    printf 'GEMINI_API_KEY=%s\n' "${GEMINI_API_KEY}"
    printf 'OPENAI_API_KEY=%s\n' "${OPENAI_API_KEY}"
    printf 'REFERENCE_IDEATION_MODEL=%s\n' "${REFERENCE_IDEATION_MODEL}"
    printf 'REFERENCE_IDEATION_REASONING_EFFORT=%s\n' "${REFERENCE_IDEATION_REASONING_EFFORT}"
    printf 'YOUTUBE_DATA_API_KEY=%s\n' "${YOUTUBE_DATA_API_KEY}"
    printf 'APIFY_TOKEN=%s\n' "${APIFY_TOKEN}"
    printf 'APIFY_TIKTOK_TOKEN=%s\n' "${APIFY_TIKTOK_TOKEN}"
    printf 'BUKAE_API_INTERNAL_TOKEN=%s\n' "${BUKAE_API_INTERNAL_TOKEN}"
    runtime_variables_file="${AI_RUNTIME_VARIABLES_FILE:-}"
    if [ -n "${runtime_variables_file}" ]; then
      test -f "${runtime_variables_file}"
      while IFS= read -r line || [ -n "${line}" ]; do
        case "${line}" in
          TEMP_DIR=*|LOG_LEVEL=*|LOG_COLOR=*|TEMPORAL_ENABLED=*|TEMPORAL_TARGET_HOST=*|TEMPORAL_NAMESPACE=*|TEMPORAL_MAX_CONCURRENT_ACTIVITIES=*|TEMPORAL_MAX_CONCURRENT_ACTIVITY_TASK_POLLS=*|BUKAE_WORKER_THREAD_POOL_MAX_WORKERS=*|BENCHMARK_ANALYSIS_ENGINE=*|BENCHMARK_ANALYSIS_MODEL_NAME=*|BENCHMARK_ANALYSIS_MAX_OUTPUT_TOKENS=*|BENCHMARK_ANALYSIS_THINKING_LEVEL=*|BENCHMARK_ANALYSIS_GENERATE_MAX_ATTEMPTS=*|BENCHMARK_ANALYSIS_GENERATE_RETRY_DELAY_SECONDS=*|BENCHMARK_SOURCE_MAX_DURATION_SECONDS=*|BENCHMARK_SOURCE_DURATION_PROBE_TIMEOUT_SECONDS=*|BENCHMARK_THUMBNAIL_EXTRACT_TIMEOUT_SECONDS=*|BENCHMARK_SOURCE_VIDEO_ASSET_ENABLED=*|SOURCE_MATERIALIZATION_CONCURRENCY=*|SOURCE_MATERIALIZATION_INSTAGRAM_CONCURRENCY=*|SOURCE_MATERIALIZATION_TIKTOK_CONCURRENCY=*|INSTAGRAM_SOURCE_PROVIDER=*|APIFY_INSTAGRAM_INCLUDE_TRANSCRIPT=*|APIFY_INSTAGRAM_INCLUDE_DOWNLOADED_VIDEO=*|SOCIAL_EXTERNAL_URI_INSTAGRAM_ENABLED=*|SOCIAL_EXTERNAL_URI_TIKTOK_ENABLED=*|GEMINI_BENCHMARK_CONCURRENCY=*|GEMINI_FILES_FALLBACK_CONCURRENCY=*|GEMINI_MODEL_NAME=*|GEMINI_QUALITY_MODEL_NAME=*|GEMINI_SIGNED_URL_INPUT_ENABLED=*|GEMINI_YOUTUBE_URL_INPUT_ENABLED=*|GEMINI_INLINE_VIDEO_INPUT_ENABLED=*|GEMINI_INLINE_VIDEO_MAX_BYTES=*|METRICS_ENABLED=*|METRICS_HOST=*|METRICS_PORT=*|SUPABASE_BUCKET_NAME=*) printf '%s\n' "${line}" ;;
          '') ;;
          *) printf 'invalid AI runtime variable: %s\n' "${line%%=*}" >&2; return 1 ;;
        esac
      done <"${runtime_variables_file}"
    fi
  } >"${temporary}"
  chown root:root "${temporary}"
  chmod 600 "${temporary}"
  mv -f "${temporary}" "${runtime_env}"
  test "$(stat -c '%u:%a' "${runtime_env}")" = "0:600"
}

mkdir -p "${rollback_dir}"
chmod 700 "${rollback_dir}"
test "$(stat -c '%u:%g:%a' "${rollback_dir}")" = '0:0:700'
write_status() {
  local gate="$1"
  local reason="$2"
  local temporary
  case "${gate}:${reason}" in
    started:none|image_pull:image_pull|image_digest:image_digest|existing_worker_stop:existing_worker_stop|helper_exit:unhandled_exit|video_storage:video_storage) ;;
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

render_runtime_env
docker network inspect "${temporal_network}" >/dev/null
docker network inspect "${egress_network}" >/dev/null
docker inspect bukae-temporal >/dev/null
test "$(docker inspect --format '{{.State.Running}}' bukae-temporal)" = true

old_container_id="$(docker ps -aq -f "name=^${container_name}$")"
has_previous=false
old_image_id=""
old_restart=""
old_oom=""
old_network_mode=""
old_memory=""
old_memory_swap=""
old_env_file=""
old_networks_file=""
docker_config=""
if [ -n "${old_container_id}" ]; then
  has_previous=true
  old_image_id="$(docker inspect --format '{{.Image}}' "${container_name}")"
  old_restart="$(docker inspect --format '{{.RestartCount}}' "${container_name}")"
  old_oom="$(docker inspect --format '{{.State.OOMKilled}}' "${container_name}")"
  old_network_mode="$(docker inspect --format '{{.HostConfig.NetworkMode}}' "${container_name}")"
  old_memory="$(docker inspect --format '{{.HostConfig.Memory}}' "${container_name}")"
  old_memory_swap="$(docker inspect --format '{{.HostConfig.MemorySwap}}' "${container_name}")"
  [[ "${old_memory}" =~ ^[0-9]+$ && "${old_memory_swap}" =~ ^-?[0-9]+$ ]]
  # Snapshot only the supported dedicated bind. No video bind means legacy tmpfs.
  old_video_mount="$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/var/lib/bukae-video-tmp"}}{{.Type}}|{{.Source}}|{{.RW}}{{end}}{{end}}' "${container_name}")"
  if [ -n "${old_video_mount}" ]; then
    case "${old_video_mount}" in
      'bind|'*'|true') old_video_source="${old_video_mount#bind|}"; old_video_source="${old_video_source%|true}" ;;
      *) printf 'unsupported previous video storage configuration\n' >&2; exit 1 ;;
    esac
    [[ "${old_video_source}" = /* && "${old_video_source}" != *','* ]]
    test -d "${old_video_source}" && test ! -L "${old_video_source}"
  fi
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
  [ -z "${docker_config}" ] || rm -rf "${docker_config}"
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

configure_docker_hub_auth() {
  docker_config="$(mktemp -d "${rollback_dir}/docker-config.XXXXXX")"
  chmod 700 "${docker_config}"
  export DOCKER_CONFIG="${docker_config}"
  if ! printf '%s' "${DOCKERHUB_TOKEN}" | docker login --username "${DOCKER_USERNAME}" --password-stdin >/dev/null 2>&1; then
    unset DOCKERHUB_TOKEN
    return 1
  fi
  unset DOCKERHUB_TOKEN
}

write_status started none
started_status_recorded=true
if ! configure_docker_hub_auth; then
  emit_failure_marker image_pull
  exit 1
fi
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
  test "${#networks[@]}" -gt 0 || return 1
  create_args=(
    create --name "${container_name}" --network "${networks[0]}" --init --read-only
    --add-host host.docker.internal:host-gateway
    --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,uid=10001,gid=10001,mode=0750,size=512m --stop-timeout 60
    --restart unless-stopped --pids-limit 256 --cpus 1.0 --memory "${launch_memory}" --memory-swap "${launch_memory_swap}"
    --log-opt max-size=50m --log-opt max-file=5 --env-file "${run_env_file}"
    --env TEMPORAL_ENABLED=true --env "TEMPORAL_TARGET_HOST=${temporal_target}"
    --env TEMPORAL_NAMESPACE=default
    --env METRICS_ENABLED=true --env "METRICS_HOST=${metrics_host}" --env "METRICS_PORT=${metrics_port}"
  )
  if [ -n "${launch_video_source}" ]; then
    create_args+=(--mount "type=bind,src=${launch_video_source},dst=${video_container_root}")
  fi
  if [ "${run_image}" = "${resolved_image}" ]; then
    create_args+=(--env "VIDEO_TRANSFER_TMP_DIR=${video_container_root}" --env VIDEO_TRANSFER_CONCURRENCY=10)
  fi
  create_args+=(
    --label com.bukae.service=bukae-ai-worker --label com.bukae.owner=ai
    --label com.bukae.slot=active --label "com.bukae.version=${run_version}" "${run_image}"
  )
  docker "${create_args[@]}" >/dev/null || return 1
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
  run_args=(
    run --detach --name "${container_name}" --network host --init --read-only
    --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,uid=10001,gid=10001,mode=0750,size=512m --stop-timeout 60
    --restart unless-stopped --pids-limit 256 --cpus 1.0 --memory "${launch_memory}" --memory-swap "${launch_memory_swap}"
    --log-opt max-size=50m --log-opt max-file=5 --env-file "${run_env_file}"
    --env METRICS_ENABLED=true --env "METRICS_HOST=${metrics_host}" --env "METRICS_PORT=${metrics_port}"
  )
  if [ -n "${launch_video_source}" ]; then
    run_args+=(--mount "type=bind,src=${launch_video_source},dst=${video_container_root}")
  fi
  if [ "${run_image}" = "${resolved_image}" ]; then
    run_args+=(--env "VIDEO_TRANSFER_TMP_DIR=${video_container_root}" --env VIDEO_TRANSFER_CONCURRENCY=10)
  fi
  run_args+=(
    --label com.bukae.service=bukae-ai-worker --label com.bukae.owner=ai
    --label com.bukae.slot=active --label "com.bukae.version=${run_version}" "${run_image}"
  )
  docker "${run_args[@]}"
}

restore_previous() {
  # Stop the candidate before reaping all ten slots with its own image. Legacy
  # two-slot images cannot recover slot-2..9; never restart one over dirty data.
  if [ -n "$(docker ps -aq -f "name=^${container_name}$")" ]; then
    docker stop --time 60 "${container_name}" >/dev/null 2>&1 || return 1
    docker rm "${container_name}" >/dev/null 2>&1 || return 1
  fi
  cleanup_candidate_slots || return 1
  launch_video_source="${old_video_source}"
  launch_memory="${old_memory}"
  launch_memory_swap="${old_memory_swap}"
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

wait_ready() {
  ready=false
  for _ in $(seq 1 24); do
    docker logs "${container_name}" >"${startup_log}" 2>&1 || true
    if docker inspect --format '{{.State.Running}} {{.RestartCount}} {{.State.OOMKilled}}' "${container_name}" 2>/dev/null | grep -q '^true 0 false$' \
      && docker exec "${container_name}" python -c 'import urllib.request; s=urllib.request.urlopen("http://127.0.0.1:9808/metrics", timeout=2).read().decode(); raise SystemExit(0 if "bukae_worker_up 1" in s and "bukae_temporal_client_up 1" in s else 1)' \
      && grep -q 'Temporal client 연결 완료' "${startup_log}" \
      && grep -q 'ReferenceIntelligenceAiWorker 등록 완료' "${startup_log}" \
      && effective_files_concurrency="$(docker exec "${container_name}" python -c 'from src.utils.settings import settings; print(settings.gemini_files_fallback_concurrency)' 2>/dev/null)" \
      && [[ "${effective_files_concurrency}" =~ ^-?[0-9]+$ ]]; then
      printf 'GEMINI_FILES_FALLBACK_CONCURRENCY_EFFECTIVE=%s\n' "${effective_files_concurrency}"
      ready=true
      break
    fi
    sleep 5
  done

  [ "${ready}" = true ]
}

preflight_video_storage() {
  # Reject symlinked/untrusted ancestors before creating a UID-owned writable leaf.
  python3 - "${video_host_root}" <<'PYHOST' || return 1
import os, pathlib, stat, sys
root = pathlib.Path(sys.argv[1])
for path in list(reversed(root.parents)) + [root]:
    if path.exists() or path.is_symlink():
        info = path.lstat()
        assert stat.S_ISDIR(info.st_mode) and not path.is_symlink(), "unsafe video root"
        if path != root:
            assert info.st_uid == 0 and not info.st_mode & 0o022, "untrusted video parent"
if root.exists():
    info = root.stat()
    assert (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (10001, 10001, 0o700), "unexpected video root ownership or mode"
else:
    root.mkdir(mode=0o700, parents=True)
    os.chown(root, 10001, 10001)
    os.chmod(root, 0o700)
# Host swap capacity is an observation only: deployment never creates/enables it.
meminfo = pathlib.Path("/proc/meminfo").read_text().splitlines()
swap_kib = int(next(line.split()[1] for line in meminfo if line.startswith("SwapTotal:")))
print(f"HOST_SWAP_TOTAL_BYTES={swap_kib * 1024}")
PYHOST
  docker run --rm -i --network none --read-only --user 10001:10001 \
    --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,uid=10001,gid=10001,mode=0750,size=512m \
    --mount "type=bind,src=${video_host_root},dst=${video_container_root}" \
    --env-file "${runtime_env}" --env "VIDEO_TRANSFER_TMP_DIR=${video_container_root}" \
    --env VIDEO_TRANSFER_CONCURRENCY=10 --entrypoint python "${resolved_image}" - <<'PYPREFLIGHT'
import os, pathlib, tempfile
from src.utils.settings import settings
from src.platform.benchmark.video_transfer_storage import _validate_disk_mount, reap_video_transfer_slots
root = pathlib.Path(settings.video_transfer_tmp_dir)
assert str(root) == "/var/lib/bukae-video-tmp" and settings.video_transfer_concurrency == 10
assert os.getuid() == 10001 and root.stat().st_uid == 10001 and root.stat().st_mode & 0o777 == 0o700
_validate_disk_mount(root)
# Flock-protected reaping recovers stale data without disturbing active old work.
assert reap_video_transfer_slots()["errors"] == 0, "video slot recovery failed"
space = os.statvfs(root)
assert space.f_bavail * space.f_frsize >= 5 * 1024**3 + 10 * 45 * 1024**2, "video disk space below reserve"
assert space.f_favail >= 20, "video disk inodes below reserve"
with tempfile.NamedTemporaryFile(dir=root, prefix=".deploy-probe-") as probe:
    probe.write(b"disk probe"); probe.flush()
    name = probe.name
assert not os.path.exists(name)
print(f"VIDEO_STORAGE_PREFLIGHT=PASS FREE_BYTES={space.f_bavail * space.f_frsize} FREE_INODES={space.f_favail} SLOTS=10 CLEANUP=PASS")
PYPREFLIGHT
}

cleanup_candidate_slots() {
  docker run --rm -i --network none --read-only --user 10001:10001 \
    --mount "type=bind,src=${video_host_root},dst=${video_container_root}" \
    --env-file "${runtime_env}" --env "VIDEO_TRANSFER_TMP_DIR=${video_container_root}" \
    --env VIDEO_TRANSFER_CONCURRENCY=10 --entrypoint python "${resolved_image}" - <<'PYCLEANUP'
from src.platform.benchmark.video_transfer_storage import reap_video_transfer_slots
counts = reap_video_transfer_slots()
# Nonblocking flock retains active data. A skipped or failed slot prevents the
# legacy worker from starting because it cannot later recover all ten slots.
assert counts["errors"] == 0 and counts["skipped"] == 0, "candidate video recovery failed"
print("VIDEO_STORAGE_ROLLBACK_CLEANUP=PASS SLOTS=10")
PYCLEANUP
}

verify_video_storage() {
  test "$(docker inspect --format '{{.HostConfig.Memory}}' "${container_name}")" = 1073741824 || return 1
  test "$(docker inspect --format '{{.HostConfig.MemorySwap}}' "${container_name}")" = 1342177280 || return 1
  test "$(docker inspect --format '{{.HostConfig.ReadonlyRootfs}}' "${container_name}")" = true || return 1
  test "$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/var/lib/bukae-video-tmp"}}{{.Type}}|{{.Source}}|{{.RW}}{{end}}{{end}}' "${container_name}")" = "bind|${video_host_root}|true" || return 1
  docker exec -i "${container_name}" python - <<'PYVERIFY'
import os, pathlib, tempfile
from src.utils.settings import settings
from src.platform.benchmark.video_transfer_storage import _validate_disk_mount
# Docker's total memory-swap limit is RAM plus allowance; cgroup v2 exposes
# the allowance alone. Check enforced kernel limits, not only launch flags.
cgroup = pathlib.Path("/sys/fs/cgroup")
if (cgroup / "memory.max").exists():
    assert (cgroup / "memory.max").read_text().strip() == "1073741824"
    assert (cgroup / "memory.swap.max").read_text().strip() == "268435456"
else:
    memory = cgroup / "memory"
    assert (memory / "memory.limit_in_bytes").read_text().strip() == "1073741824"
    assert (memory / "memory.memsw.limit_in_bytes").read_text().strip() == "1342177280"
print("AI_MEMORY_RUNTIME=PASS MEMORY_MAX_BYTES=1073741824 SWAP_MAX_BYTES=268435456 SLOTS=10")
root = pathlib.Path(settings.video_transfer_tmp_dir)
assert str(root) == "/var/lib/bukae-video-tmp" and settings.video_transfer_concurrency == 10
assert os.getuid() == 10001
mounts = [line.split() for line in pathlib.Path("/proc/mounts").read_text().splitlines()]
_validate_disk_mount(root)
assert any(row[1] == "/tmp/bukae-ai" and row[2] == "tmpfs" for row in mounts)
with tempfile.NamedTemporaryFile(dir=root, prefix=".deploy-probe-") as probe:
    name = probe.name; probe.write(b"disk probe"); probe.flush()
assert not os.path.exists(name)
space = os.statvfs(root)
print(f"VIDEO_STORAGE_RUNTIME=PASS BIND=PASS READONLY=PASS TMPFS=PASS UID=10001 SLOTS={settings.video_transfer_concurrency} FREE_BYTES={space.f_bavail * space.f_frsize} FREE_INODES={space.f_favail} CLEANUP=PASS")
PYVERIFY
}

cleanup_new_on_abort=false
if ! preflight_video_storage; then
  emit_failure_marker video_storage
  exit 1
fi
launch_video_source="${video_host_root}"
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
ready=false
if run_worker_networks "${resolved_image}" "${AI_IMAGE_TAG}" "${runtime_env}" "${temporal_network}" "${egress_network}"; then
  if wait_ready; then
    verify_video_storage || ready=false
  fi
fi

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
  if restore_previous && wait_ready; then
    cleanup_new_on_abort=false
    write_diag rollback RESTORED_PREVIOUS_IMAGE
    printf 'VIDEO_STORAGE_ROLLBACK=PASS READINESS=PASS\n'
  else
    cleanup_new_on_abort=false
    write_diag rollback RESTORE_FAILED
    printf 'VIDEO_STORAGE_ROLLBACK=FAIL READINESS=FAIL\n'
  fi
  terminal_outcome_recorded=true
  exit 1
fi

cleanup_new_on_abort=false
write_diag success APPLIED
terminal_outcome_recorded=true
