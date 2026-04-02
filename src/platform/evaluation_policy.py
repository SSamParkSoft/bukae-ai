from __future__ import annotations

from typing import Any

EVALUATION_POLICY_VERSION = "2026.04.eval-policy.v1"

BENCHMARK_EVALUATION_FOCUS = [
    "hook_signal",
    "structure",
    "proof_signal",
    "cta_signal",
    "risk_signal",
]

PLANNING_EVALUATION_THRESHOLDS = {
    "overall": 0.88,
    "selection_fidelity": 0.9,
    "script_readiness": 0.88,
    "evidence_coverage": 0.85,
    "hook_strength": 0.84,
    "proof_clarity": 0.86,
    "cta_force": 0.84,
    "brand_voice_fit": 0.82,
}

PLANNING_EVALUATION_FOCUS = [
    "selection_fidelity",
    "evidence_coverage",
    "persuasion_potential",
    "production_feasibility",
    "originality",
    "script_readiness",
    "hook_strength",
    "proof_clarity",
    "cta_force",
    "brand_voice_fit",
]

GENERATION_EVALUATION_FOCUS = [
    "benchmark_fit_score",
    "claim_safety_score",
    "shootability_score",
    "script_alignment_score",
    "cta_clarity_score",
    "audit_score",
    "traceability",
]


def build_benchmark_evaluation_summary(
    *,
    total_cuts: int,
    adaptable_element_count: int,
    requested_reference_point_count: int,
    claim_risk_level: str,
) -> dict[str, Any]:
    return {
        "policy_version": EVALUATION_POLICY_VERSION,
        "focus": list(BENCHMARK_EVALUATION_FOCUS),
        "analysis_depth": {
            "total_cuts": int(total_cuts or 0),
            "requested_reference_point_count": int(requested_reference_point_count or 0),
            "adaptable_element_count": int(adaptable_element_count or 0),
        },
        "risk_gate": {
            "claim_risk_level": str(claim_risk_level or "").strip(),
        },
    }


def build_planning_evaluation_summary(
    quality_scores: dict[str, Any] | None,
    *,
    approval_blocker_count: int,
) -> dict[str, Any]:
    quality_scores = dict(quality_scores or {})
    scored_dimensions = [key for key in PLANNING_EVALUATION_FOCUS if key in quality_scores]
    passing_dimensions = [
        key
        for key in scored_dimensions
        if float(quality_scores.get(key, 0.0) or 0.0) >= PLANNING_EVALUATION_THRESHOLDS.get(key, 0.0)
    ]
    return {
        "policy_version": EVALUATION_POLICY_VERSION,
        "focus": list(PLANNING_EVALUATION_FOCUS),
        "thresholds": dict(PLANNING_EVALUATION_THRESHOLDS),
        "scored_dimensions": scored_dimensions,
        "quality_score_count": len(scored_dimensions),
        "passing_threshold_count": len(passing_dimensions),
        "approval_blocker_count": int(approval_blocker_count or 0),
    }


def build_generation_evaluation_summary(
    *,
    quality_review: dict[str, Any] | None,
    scorecard: dict[str, Any] | None,
) -> dict[str, Any]:
    quality_review = dict(quality_review or {})
    scorecard = dict(scorecard or {})
    metric_scores = dict(scorecard.get("metric_scores") or {})
    passing_metric_count = sum(
        1
        for value in metric_scores.values()
        if _safe_int(value) >= 4
    )
    return {
        "policy_version": EVALUATION_POLICY_VERSION,
        "focus": list(GENERATION_EVALUATION_FOCUS),
        "metric_scores": metric_scores,
        "metric_score_count": len(metric_scores),
        "passing_metric_count": passing_metric_count,
        "approved": bool(quality_review.get("approved", False)),
        "repair_count": int(quality_review.get("repair_count", 0) or 0),
        "audit_score": _safe_float(scorecard.get("audit_score")),
        "traceability": dict(scorecard.get("traceability") or {}),
    }


def _safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
