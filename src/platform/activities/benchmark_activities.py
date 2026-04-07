from typing import Any
from time import perf_counter

from temporalio import activity
from temporalio.exceptions import ApplicationError

from src.platform.benchmark_runtime import build_benchmark_analysis_async
from src.pipeline.downloader import DownloadAuthenticationRequiredError
from src.utils.json_safety import make_json_safe


def _payload_summary(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "project_id": payload.get("projectId"),
        "benchmark_submission_id": payload.get("benchmarkSubmissionId"),
        "platform_type": payload.get("platformType"),
        "keys": sorted(payload.keys()),
    }


@activity.defn
async def handle_benchmark_submission(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _payload_summary(context)
    activity.logger.info("benchmark AI activity 시작", extra=summary)
    try:
        result = await build_benchmark_analysis_async(context)
    except DownloadAuthenticationRequiredError as exc:
        activity.logger.warning(
            "benchmark 다운로드 인증 필요로 non-retryable 처리",
            extra={**summary, "error": str(exc)},
        )
        raise ApplicationError(
            str(exc),
            type="DownloadAuthenticationRequiredError",
            non_retryable=True,
        ) from exc
    result["benchmarkSubmissionId"] = context["benchmarkSubmissionId"]
    activity.logger.info(
        "benchmark AI activity 완료",
        extra={
            **summary,
            "duration_ms": round((perf_counter() - started_at) * 1000, 2),
            "result_keys": sorted(result.keys()),
        },
    )
    return make_json_safe(result)


@activity.defn
async def handle_reference_selection(payload: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info(
        "reference selection signal 수신",
        extra={
            "project_id": payload.get("projectId"),
            "reference_selection_id": payload.get("referenceSelectionId"),
            "benchmark_analysis_id": payload.get("benchmarkAnalysisId"),
            "selected_dimension_count": len(list(payload.get("selectedDimensions") or [])),
        },
    )
    return {"accepted": True, "signal": "submitReferenceSelection"}
