#!/usr/bin/env python3
"""Render JSON log lines as compact colored console lines."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

RESET = "\033[0m"
FAINT = "\033[2m"
RED = "\033[1;31m"
YELLOW = "\033[1;33m"
BLUE = "\033[34m"
CYAN = "\033[36m"
MAGENTA = "\033[35m"
GREEN = "\033[1;32m"


LEVEL_COLORS = {
    "ERROR": RED,
    "CRITICAL": RED,
    "WARNING": YELLOW,
    "WARN": YELLOW,
    "DEBUG": BLUE,
    "INFO": "",
}


CONTEXT_KEYS = (
    "project_id",
    "projectId",
    "benchmark_submission_id",
    "benchmarkSubmissionId",
    "generation_request_id",
    "generationRequestId",
    "workflow_id",
    "workflowId",
    "workflow_run_id",
    "runId",
    "activity_name",
    "activity_type",
    "failure_category",
    "failureCategory",
    "trace_id",
    "traceId",
    "benchmark_step",
    "pipeline_route",
    "primary_field",
    "route_decision",
    "segment_count",
    "scene_count",
    "unassigned_count",
)


def _color_enabled(mode: str) -> bool:
    if mode == "always":
        return True
    if mode == "never" or os.environ.get("NO_COLOR"):
        return False
    return sys.stdout.isatty()


def _paint(text: str, color: str, enabled: bool) -> str:
    if not enabled or not color:
        return text
    return f"{color}{text}{RESET}"


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def _context(payload: dict[str, Any]) -> str:
    pairs: list[str] = []
    for key in CONTEXT_KEYS:
        value = payload.get(key)
        if value in (None, ""):
            continue
        pairs.append(f"{key}={_stringify(value)}")
    return " ".join(pairs)


def _render_json_line(line: str, color: bool) -> str:
    payload = json.loads(line)
    if not isinstance(payload, dict):
        return line

    timestamp = _stringify(payload.get("timestamp"))
    level = _stringify(payload.get("level") or payload.get("levelname") or "INFO").upper()
    logger = _stringify(payload.get("logger") or payload.get("name") or "log")
    message = _stringify(payload.get("message") or payload.get("msg"))
    context = _context(payload)

    color_code = LEVEL_COLORS.get(level, "")
    rendered = " ".join(part for part in (timestamp, level, logger, message) if part)
    if context:
        rendered = f"{rendered} {_paint(context, FAINT, color)}"

    if payload.get("exception"):
        rendered = f"{rendered}\n{_paint(_stringify(payload['exception']), RED, color)}"
    if payload.get("stack_info"):
        rendered = f"{rendered}\n{_paint(_stringify(payload['stack_info']), RED, color)}"

    if payload.get("benchmark_workflow") is True or "[BenchmarkWorkflow]" in rendered:
        color_code = GREEN
    if "[GeminiClient]" in rendered:
        rendered = rendered.replace("[GeminiClient]", _paint("[GeminiClient]", MAGENTA, color))
    if "Project workflow signal 처리 실패" in rendered:
        color_code = RED
    elif "Project workflow signal 처리 완료" in rendered:
        color_code = CYAN

    return _paint(rendered, color_code, color)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default=os.environ.get("BUKAE_LOG_COLOR", "auto"),
    )
    args = parser.parse_args()
    color = _color_enabled(args.color)

    for raw_line in sys.stdin:
        line = raw_line.rstrip("\n")
        if not line:
            print()
            continue
        try:
            print(_render_json_line(line, color), flush=True)
        except json.JSONDecodeError:
            if "[BenchmarkWorkflow]" in line:
                print(_paint(line, GREEN, color), flush=True)
            else:
                print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
