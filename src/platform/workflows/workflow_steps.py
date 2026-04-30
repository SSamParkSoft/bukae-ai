from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any


async def handle_submit_benchmark_step(
    *,
    state: Any,
    project_id: str,
    benchmark_submission_id: str,
    fetch_benchmark_context: Callable[[], Awaitable[dict[str, Any]]],
    run_benchmark: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
    persist_benchmark_result: Callable[[dict[str, Any]], Awaitable[Any]],
    update_benchmark_progress: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
) -> None:
    state.status = "BENCHMARK_ANALYZING"
    state.current_step = "BENCHMARK_ANALYSIS"
    await _maybe_update_benchmark_progress(
        update_benchmark_progress,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        stage="context_fetching",
        stage_label="벤치마크 분석 정보를 불러오고 있습니다.",
        stage_index=1,
        percent=5,
    )
    benchmark_context = await fetch_benchmark_context()
    await _maybe_update_benchmark_progress(
        update_benchmark_progress,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        stage="analysis_running",
        stage_label="벤치마크 영상을 분석하고 있습니다.",
        stage_index=2,
        percent=10,
    )
    benchmark_result = await run_benchmark(benchmark_context)
    await _maybe_update_benchmark_progress(
        update_benchmark_progress,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        stage="analysis_persisting",
        stage_label="분석 결과를 저장하고 있습니다.",
        stage_index=13,
        percent=95,
    )
    await persist_benchmark_result(benchmark_result)
    await _maybe_update_benchmark_progress(
        update_benchmark_progress,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        stage="analysis_completed",
        stage_label="벤치마크 분석이 완료되었습니다.",
        stage_index=14,
        percent=100,
    )
    state.status = "INTAKE_READY"
    state.current_step = "INTAKE_FORM"


async def _maybe_update_benchmark_progress(
    update_benchmark_progress: Callable[[dict[str, Any]], Awaitable[Any]] | None,
    *,
    project_id: str,
    benchmark_submission_id: str,
    stage: str,
    stage_label: str,
    stage_index: int,
    percent: int,
) -> None:
    if update_benchmark_progress is None:
        return
    await update_benchmark_progress(
        {
            "projectId": project_id,
            "benchmarkSubmissionId": benchmark_submission_id,
            "progress": {
                "stage": stage,
                "stageLabel": stage_label,
                "stageIndex": stage_index,
                "stageTotal": 14,
                "percent": percent,
            },
        }
    )

async def handle_planning_step(
    *,
    state: Any,
    pre_status: str,
    fetch_planning_context: Callable[[], Awaitable[dict[str, Any]]],
    run_planning: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
    persist_planning_result: Callable[[dict[str, Any]], Awaitable[Any]],
    apply_planning_state: Callable[[Any, dict[str, Any]], None],
) -> None:
    state.status = pre_status
    state.current_step = "PLANNING"
    planning_context = await fetch_planning_context()
    planning_result = await run_planning(planning_context)
    await persist_planning_result(planning_result)
    apply_planning_state(state, planning_result)


async def handle_brief_approval_step(
    *,
    state: Any,
    approve_brief: Callable[[], Awaitable[Any]],
) -> None:
    state.status = "BRIEF_APPROVED"
    state.current_step = "GENERATION"
    await approve_brief()


async def handle_generation_request_step(
    *,
    state: Any,
    fetch_generation_context: Callable[[], Awaitable[dict[str, Any]]],
    run_generation: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
    persist_generation_result: Callable[[dict[str, Any]], Awaitable[Any]],
) -> None:
    state.status = "GENERATION_IN_PROGRESS"
    state.current_step = "GENERATION"
    generation_context = await fetch_generation_context()
    generation_result = await run_generation(generation_context)
    await persist_generation_result(generation_result)
    state.status = "COMPLETED"
    state.current_step = "RESULT"


def apply_planning_state_transition(state: Any, planning_result: dict[str, Any]) -> None:
    planning_mode = str(planning_result.get("planningMode") or planning_result.get("planning_mode") or "").strip().lower()
    if planning_mode == "finalize" and planning_result.get("readyForApproval"):
        state.status = "BRIEF_APPROVED"
        state.current_step = "GENERATION"
        return
    state.status = "PLANNING_IN_PROGRESS"
    state.current_step = "PLANNING"
