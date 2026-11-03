#!/usr/bin/env bash
set -euo pipefail

image_ref="${1:?image reference is required}"

video_probe="$(mktemp -d)"
video_probe_owner="$(python3 -c 'import os, sys; info = os.stat(sys.argv[1]); print(f"{info.st_uid}:{info.st_gid}")' "${video_probe}")"
cleanup_video_probe() {
  # The validator creates permanent lock files. Remove exactly those owned test
  # artifacts via the image UID override; never sweep an arbitrary host path.
  # Restore the creator before rmdir: Linux sticky /tmp rejects deletion of a
  # UID-10001 leaf by the runner even when the directory is empty.
  docker run --rm --network none --read-only --user 0:0 \
    --mount "type=bind,src=${video_probe},dst=/var/lib/bukae-video-tmp" \
    --env "VIDEO_PROBE_OWNER=${video_probe_owner}" \
    --entrypoint /bin/sh "${image_ref}" -ceu 'rm -f /var/lib/bukae-video-tmp/slot-0.lock /var/lib/bukae-video-tmp/slot-1.lock /var/lib/bukae-video-tmp/slot-2.lock /var/lib/bukae-video-tmp/slot-3.lock /var/lib/bukae-video-tmp/slot-4.lock /var/lib/bukae-video-tmp/slot-5.lock /var/lib/bukae-video-tmp/slot-6.lock /var/lib/bukae-video-tmp/slot-7.lock /var/lib/bukae-video-tmp/slot-8.lock /var/lib/bukae-video-tmp/slot-9.lock; chown "${VIDEO_PROBE_OWNER}" /var/lib/bukae-video-tmp' >/dev/null
  rmdir "${video_probe}"
}
trap cleanup_video_probe EXIT
# Prepare only the disposable dedicated bind; existing temp/cache paths stay tmpfs.
docker run --rm --network none --read-only --user 0:0 \
  --mount "type=bind,src=${video_probe},dst=/var/lib/bukae-video-tmp" \
  --entrypoint /bin/sh "${image_ref}" -ceu 'chown 10001:10001 /var/lib/bukae-video-tmp; chmod 700 /var/lib/bukae-video-tmp'

docker run --rm --network none --read-only \
  --mount "type=bind,src=${video_probe},dst=/var/lib/bukae-video-tmp" \
  --env VIDEO_TRANSFER_TMP_DIR=/var/lib/bukae-video-tmp --env VIDEO_TRANSFER_CONCURRENCY=10 \
  --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,uid=10001,gid=10001,mode=0750,size=64m \
  --entrypoint /bin/sh "${image_ref}" -ceu '
  test "$(id -u)" = 10001
  test "$(id -g)" = 10001
  test -w "${TMPDIR}"
  test "${TMPDIR}" = /tmp/bukae-ai
  python -c "from src.utils.settings import settings; assert settings.video_transfer_tmp_dir == \"/var/lib/bukae-video-tmp\"; assert settings.video_transfer_concurrency == 10"
  python -c "from src.platform.benchmark.video_transfer_storage import validate_video_transfer_storage; validate_video_transfer_storage()"
  python -c "import pathlib,tempfile; root=pathlib.Path(\"/var/lib/bukae-video-tmp\"); f=tempfile.NamedTemporaryFile(dir=root); name=f.name; f.write(b\"disk probe\"); f.close(); assert not pathlib.Path(name).exists(); print(\"VIDEO_STORAGE_IMAGE_RUNTIME=PASS CLEANUP=PASS SLOTS=10\")"
  mkdir -p "${DENO_DIR}" "${XDG_CACHE_HOME}"
  test -w "${DENO_DIR}"
  test -w "${XDG_CACHE_HOME}"
  deno --version | head -n 1 | grep -Eq "^deno 2.4.0( |$)"
  test "$(yt-dlp --version)" = "2026.07.04"
  python -c "import importlib.metadata as m, yt_dlp_ejs; assert m.version(\"yt-dlp-ejs\") == \"0.8.0\""
  python -c "from openai import AsyncOpenAI; from src.platform.reference_ideation.runtime import reference_ideation_response_schema; assert reference_ideation_response_schema()"
  python -c "from src.platform.temporal_worker import analyze_reference_ideation; assert callable(analyze_reference_ideation)"
  yt-dlp --js-runtimes deno --version >/dev/null
'
