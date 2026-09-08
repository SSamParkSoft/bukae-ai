#!/usr/bin/env bash
set -euo pipefail

image_ref="${1:?image reference is required}"

docker run --rm --network none --read-only \
  --tmpfs /tmp/bukae-ai:rw,nosuid,nodev,uid=10001,gid=10001,mode=0750,size=64m \
  --entrypoint /bin/sh "${image_ref}" -ceu '
  test "$(id -u)" = 10001
  test "$(id -g)" = 10001
  test -w "${TMPDIR}"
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
