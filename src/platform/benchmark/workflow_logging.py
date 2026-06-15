from __future__ import annotations

from typing import Any


def log_benchmark_workflow(
    logger: Any,
    *,
    message: str,
    step: str,
    project_id: str = "",
    benchmark_submission_id: str = "",
    **metadata: Any,
) -> None:
    extra = {
        "benchmark_workflow": True,
        "benchmark_step": step,
    }
    if project_id:
        extra["project_id"] = project_id
    if benchmark_submission_id:
        extra["benchmark_submission_id"] = benchmark_submission_id
    for key, value in metadata.items():
        if value is not None:
            extra[key] = value
    logger.info(f"[BenchmarkWorkflow] {message}", extra=extra)
