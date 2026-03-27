#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPORAL_LOG_FILE="${TEMPORAL_LOG_FILE:-$HOME/temporal/logs/temporal.log}"
WORKER_LOG_FILE="${WORKER_LOG_FILE:-$ROOT_DIR/logs/bukae-ai-temporal.log}"

mkdir -p "$(dirname "$TEMPORAL_LOG_FILE")" "$(dirname "$WORKER_LOG_FILE")"
touch "$TEMPORAL_LOG_FILE" "$WORKER_LOG_FILE"

tail -n 100 -F "$TEMPORAL_LOG_FILE" "$WORKER_LOG_FILE"
