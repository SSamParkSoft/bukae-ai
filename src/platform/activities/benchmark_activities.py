from typing import Any

from temporalio import activity

from src.platform.runtime_logic import build_benchmark_analysis


@activity.defn
async def handle_benchmark_submission(context: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info("benchmark AI activity 실행", extra={"project_id": context.get("projectId")})
    result = build_benchmark_analysis(context)
    result["benchmarkSubmissionId"] = context["benchmarkSubmissionId"]
    return result


@activity.defn
async def handle_reference_selection(payload: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info("reference selection signal 수신", extra={"payload": payload})
    return {"accepted": True, "signal": "submitReferenceSelection"}
