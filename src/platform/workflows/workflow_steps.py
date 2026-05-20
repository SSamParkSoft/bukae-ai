from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any


class PlanningPersistenceResultError(RuntimeError):
    pass


async def handle_submit_benchmark_step(
    *,
    state: Any,
    project_id: str,
    benchmark_submission_id: str,
    fetch_benchmark_context: Callable[[], Awaitable[dict[str, Any]]],
    run_benchmark: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
    persist_benchmark_result: Callable[[dict[str, Any]], Awaitable[Any]],
) -> None:
    state.status = "BENCHMARK_ANALYZING"
    state.current_step = "BENCHMARK_ANALYSIS"
    benchmark_context = await fetch_benchmark_context()
    benchmark_result = await run_benchmark(benchmark_context)
    await persist_benchmark_result(benchmark_result)
    state.status = "INTAKE_READY"
    state.current_step = "INTAKE_FORM"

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
    persistence_result = await persist_planning_result(planning_result)
    if not _planning_persistence_applied(state, persistence_result):
        return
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


def _planning_persistence_applied(state: Any, persistence_result: Any) -> bool:
    if persistence_result is None:
        return True
    if not isinstance(persistence_result, dict):
        raise PlanningPersistenceResultError(
            f"planning persistence response must be an object or null: {type(persistence_result).__name__}"
        )

    applied = persistence_result.get("applied")
    ignored = persistence_result.get("ignored")
    if applied is True and ignored is not True:
        return True
    if ignored is True or applied is False:
        state.status = _string_value(persistence_result.get("projectStatus"), "PLANNING_IN_PROGRESS")
        state.current_step = _string_value(persistence_result.get("currentStep"), "PLANNING")
        return False
    raise PlanningPersistenceResultError("planning persistence response must include applied=true or ignored=true")


def _string_value(value: Any, fallback: str) -> str:
    text = str(value or "").strip()
    return text or fallback
