from __future__ import annotations

from typing import Any

from src.platform.evaluation_policy import (
    EVALUATION_POLICY_VERSION,
    build_benchmark_evaluation_summary,
    build_generation_evaluation_summary,
    build_planning_evaluation_summary,
)
from src.utils.settings import settings

EVALUATION_TRACE_VERSION = "2026.04.eval.v1"


def build_benchmark_evaluation_trace(
    *,
    context: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    analysis_raw_payload = dict(result.get("analysisRawPayload") or {})
    validation_context = dict(analysis_raw_payload.get("generation_validation_context") or {})
    evaluation_summary = build_benchmark_evaluation_summary(
        total_cuts=int(validation_context.get("total_cuts", 0) or 0),
        adaptable_element_count=len(list(result.get("adaptableElements") or [])),
        requested_reference_point_count=len(list(context.get("requestedReferencePoints") or [])),
        claim_risk_level=_string_value((result.get("riskReport") or {}).get("claim_risk_level"), ""),
    )
    return {
        "traceVersion": EVALUATION_TRACE_VERSION,
        "evaluationPolicyVersion": EVALUATION_POLICY_VERSION,
        "stage": "benchmark",
        "promptBundleVersion": settings.prompt_bundle_version,
        "modelRouteVersion": settings.model_route_version,
        "benchmarkSubmissionId": _string_value(
            result.get("benchmarkSubmissionId"),
            _string_value(context.get("benchmarkSubmissionId"), ""),
        ),
        "benchmarkSourceKind": _benchmark_source_kind(context),
        "platformType": _string_value(context.get("platformType"), "OTHER"),
        "requestedReferencePoints": [str(item).strip() for item in list(context.get("requestedReferencePoints") or []) if str(item).strip()],
        "requestedReferencePointCount": len(list(context.get("requestedReferencePoints") or [])),
        "videoTypeGuess": _string_value(result.get("videoTypeGuess"), ""),
        "totalCuts": int(validation_context.get("total_cuts", 0) or 0),
        "claimRiskLevel": _string_value((result.get("riskReport") or {}).get("claim_risk_level"), ""),
        "adaptableElementCount": len(list(result.get("adaptableElements") or [])),
        "evaluationSummary": evaluation_summary,
    }


def build_planning_evaluation_trace(
    *,
    context: dict[str, Any],
    planning_mode: str,
    planning_status: str,
    ready_for_approval: bool,
    planning_artifacts: dict[str, Any],
    candidate_angles: list[dict[str, Any]],
) -> dict[str, Any]:
    approval_blockers = list(planning_artifacts.get("approval_blockers") or [])
    winning_angle = dict(planning_artifacts.get("winning_angle") or {})
    evaluation_summary = build_planning_evaluation_summary(
        dict(planning_artifacts.get("quality_scores") or {}),
        approval_blocker_count=len(approval_blockers),
    )
    return {
        "traceVersion": EVALUATION_TRACE_VERSION,
        "evaluationPolicyVersion": EVALUATION_POLICY_VERSION,
        "stage": "planning",
        "promptBundleVersion": settings.prompt_bundle_version,
        "modelRouteVersion": settings.model_route_version,
        "planningMode": planning_mode,
        "planningStatus": planning_status,
        "readyForApproval": ready_for_approval,
        "category": _string_value(context.get("category"), "PRODUCT_PROMOTION"),
        "benchmarkSourceKind": _benchmark_source_kind(context),
        "selectedDimensions": [str(item).strip() for item in list(context.get("selectedDimensions") or []) if str(item).strip()],
        "candidateAngleCount": len(candidate_angles),
        "winningAngleId": _string_value(winning_angle.get("angle_id"), ""),
        "qualityScores": dict(planning_artifacts.get("quality_scores") or {}),
        "approvalBlockerCount": len(approval_blockers),
        "approvalBlockers": approval_blockers[:5],
        "evaluationSummary": evaluation_summary,
    }


def build_generation_evaluation_trace(
    *,
    context: dict[str, Any],
    primary_candidate: dict[str, Any],
    ranked_candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    quality_review = dict(primary_candidate.get("quality_review") or {})
    guide_content = dict(primary_candidate.get("guide_content") or {})
    scorecard = dict(guide_content.get("generation_scorecard") or {})
    evaluation_summary = build_generation_evaluation_summary(
        quality_review=quality_review,
        scorecard=scorecard,
    )
    return {
        "traceVersion": EVALUATION_TRACE_VERSION,
        "evaluationPolicyVersion": EVALUATION_POLICY_VERSION,
        "stage": "generation",
        "promptBundleVersion": settings.prompt_bundle_version,
        "modelRouteVersion": settings.model_route_version,
        "generationMode": _string_value(context.get("generationMode"), "single"),
        "requestedVariantCount": max(1, int(context.get("variantCount") or 1)),
        "category": _string_value(context.get("category"), "PRODUCT_PROMOTION"),
        "benchmarkSourceKind": _benchmark_source_kind(context),
        "selectedVariantId": _string_value(primary_candidate.get("variant_id"), ""),
        "selectedVariantFocus": _string_value(primary_candidate.get("focus"), ""),
        "variantCount": max(1, len(ranked_candidates)),
        "approved": bool(quality_review.get("approved", False)),
        "reviewVerdict": _string_value(quality_review.get("verdict"), ""),
        "repairCount": int(quality_review.get("repair_count", 0) or 0),
        "overallScore": float(primary_candidate.get("overall_score", 0.0) or 0.0),
        "auditScore": float(scorecard.get("audit_score", 0.0) or 0.0),
        "traceability": dict(scorecard.get("traceability") or {}),
        "evaluationSummary": evaluation_summary,
    }


def _benchmark_source_kind(context: dict[str, Any]) -> str:
    source_url = _string_value(
        (context.get("analysisRawPayload") or {}).get("normalized_source_url"),
        _string_value(context.get("normalizedSourceUrl"), _string_value(context.get("sourceUrl"), "")),
    )
    if source_url.startswith("fixture://"):
        return "fixture"
    if source_url.startswith("http://") or source_url.startswith("https://"):
        return "downloaded"
    return "unknown"


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = str(value).strip()
    return normalized or fallback
