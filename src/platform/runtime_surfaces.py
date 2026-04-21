from __future__ import annotations

from typing import Any

from src.domain.category_profiles import build_category_profile
from src.platform.evaluation.evaluation_policy import (
    build_generation_evaluation_summary,
    build_planning_evaluation_summary,
)


def build_planning_surface(
    *,
    category: str,
    project_brief: dict[str, Any],
    adaptation_rules: dict[str, Any],
    planning_artifacts: dict[str, Any],
    planning_summary: str,
    ready_for_approval: bool,
    canonical_slot_state: dict[str, Any],
) -> dict[str, Any]:
    selection_policy = dict(
        planning_artifacts.get("selection_policy")
        or adaptation_rules.get("selection_policy")
        or {}
    )
    winning_angle = dict(planning_artifacts.get("winning_angle") or project_brief.get("winning_angle") or {})
    return {
        "summary": planning_summary,
        "ready_for_approval": ready_for_approval,
        "category_profile": build_category_profile(category),
        "evaluation_summary": build_planning_evaluation_summary(
            dict(planning_artifacts.get("quality_scores") or {}),
            approval_blocker_count=len(list(planning_artifacts.get("approval_blockers") or [])),
        ),
        "selection_profile": {
            "priority_dimensions": list(selection_policy.get("priority_dimensions") or []),
            "preferred_dimensions": list(selection_policy.get("preferred_dimensions") or []),
            "avoided_dimensions": list(selection_policy.get("avoided_dimensions") or []),
            "dimension_strengths": dict(selection_policy.get("dimension_strengths") or {}),
        },
        "winning_angle": {
            "title": _string_value(winning_angle.get("title"), ""),
            "summary": _string_value(winning_angle.get("summary"), ""),
        },
        "quality_gate": {
            "quality_scores": dict(planning_artifacts.get("quality_scores") or {}),
            "approval_blockers": list(planning_artifacts.get("approval_blockers") or []),
        },
        "canonical_slot_state": canonical_slot_state,
        "planning_trace": dict(planning_artifacts.get("planning_trace") or {}),
    }


def build_generation_production_surface(candidate: dict[str, Any]) -> dict[str, Any]:
    guide_content = dict(candidate.get("guide_content") or {})
    guide = dict(guide_content.get("filming_guide") or {})
    strategy_context = dict(guide_content.get("generation_strategy_context") or {})
    revision_hints = dict(strategy_context.get("revision_hints") or {})
    quality_review = dict(candidate.get("quality_review") or {})
    audit_report = dict(guide_content.get("output_audit_report") or {})
    scorecard = build_variant_scorecard({**candidate, "guide_content": guide_content})
    return {
        "variant": {
            "variant_id": candidate.get("variant_id"),
            "title": candidate.get("title"),
            "focus": candidate.get("focus"),
            "overall_score": round(float(candidate.get("overall_score", 0.0) or 0.0), 3),
        },
        "selection_trace": {
            "priority_dimensions": list(
                (strategy_context.get("selection_policy") or {}).get("priority_dimensions") or []
            ),
            "winning_angle": _string_value((strategy_context.get("winning_angle") or {}).get("title"), ""),
        },
        "polish_trace": list(quality_review.get("polish_trace") or []),
        "quality_review": {
            "approved": bool(quality_review.get("approved", False)),
            "verdict": _string_value(quality_review.get("verdict"), ""),
            "repair_count": int(quality_review.get("repair_count", 0) or 0),
        },
        "output_audit": audit_report,
        "delivery_summary": {
            "visual_motif": _string_value((guide.get("delivery_strategy") or {}).get("visual_motif"), ""),
            "retention_devices": list((guide.get("delivery_strategy") or {}).get("retention_devices") or []),
            "execution_guardrails": list((guide.get("delivery_strategy") or {}).get("execution_guardrails") or []),
        },
        "revision_focus": {
            "summary": _string_value(revision_hints.get("revision_summary"), ""),
            "reopened_slots": list(revision_hints.get("reopened_slots") or []),
            "scene_rewrite_targets": list(revision_hints.get("scene_rewrite_targets") or []),
            "script_rewrite_targets": list(revision_hints.get("script_rewrite_targets") or []),
        },
        "scorecard_preview": {
            "audit_score": scorecard.get("audit_score"),
            "strengths": list(scorecard.get("strengths") or []),
            "weaknesses": list(scorecard.get("weaknesses") or []),
        },
    }


def build_variant_scorecard(candidate: dict[str, Any]) -> dict[str, Any]:
    guide_content = dict(candidate.get("guide_content") or {})
    filming_guide = dict(guide_content.get("filming_guide") or {})
    strategy_context = dict(guide_content.get("generation_strategy_context") or {})
    quality_review = dict(candidate.get("quality_review") or {})
    output_audit_report = dict(guide_content.get("output_audit_report") or {})
    selection_policy = dict(strategy_context.get("selection_policy") or {})
    winning_angle = dict(strategy_context.get("winning_angle") or {})
    scenes = list(filming_guide.get("scenes") or [])
    metric_scores = {
        "benchmark_fit_score": int(quality_review.get("benchmark_fit_score", 0) or 0),
        "claim_safety_score": int(quality_review.get("claim_safety_score", 0) or 0),
        "shootability_score": int(quality_review.get("shootability_score", 0) or 0),
        "script_alignment_score": int(quality_review.get("script_alignment_score", 0) or 0),
        "cta_clarity_score": int(quality_review.get("cta_clarity_score", 0) or 0),
    }
    selected_reference_dimensions = _dedupe(
        [
            *[
                str(item).strip()
                for scene in scenes
                for item in scene.get("reference_dimensions", []) or []
                if str(item).strip()
            ],
            *[str(item).strip() for item in selection_policy.get("priority_dimensions", []) or [] if str(item).strip()],
        ]
    )
    proof_scene_count = sum(
        1 for scene in scenes
        if _string_value(scene.get("scene_role"), "") == "proof" or _string_value(scene.get("proof_insertion"), "")
    )
    strengths = _dedupe(
        [
            f"{candidate.get('focus')} 중심 전략이 분명합니다." if candidate.get("focus") else "",
            "레퍼런스 적합도가 높습니다." if metric_scores["benchmark_fit_score"] >= 4 else "",
            "촬영 지시가 비교적 선명합니다." if metric_scores["shootability_score"] >= 4 else "",
            "CTA가 명확합니다." if metric_scores["cta_clarity_score"] >= 4 else "",
            (
                "proof가 앞쪽에 충분히 배치됐습니다."
                if proof_scene_count >= 1 and "proof" in selected_reference_dimensions
                else ""
            ),
        ]
    )[:4]
    weaknesses = _dedupe(
        [
            *[str(item).strip() for item in quality_review.get("corrective_actions", []) or [] if str(item).strip()],
            "레퍼런스 적합도 보강 필요" if 0 < metric_scores["benchmark_fit_score"] <= 2 else "",
            "촬영성 보강 필요" if 0 < metric_scores["shootability_score"] <= 2 else "",
            "CTA 선명도 보강 필요" if 0 < metric_scores["cta_clarity_score"] <= 2 else "",
        ]
    )[:4]
    return {
        "variant_id": candidate.get("variant_id"),
        "title": candidate.get("title"),
        "focus": candidate.get("focus"),
        "overall_score": round(float(candidate.get("overall_score", 0.0) or 0.0), 3),
        "audit_score": round(float(output_audit_report.get("audit_score", 0.0) or 0.0), 3),
        "approved": bool(quality_review.get("approved", False)),
        "verdict": _string_value(quality_review.get("verdict"), ""),
        "metric_scores": metric_scores,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "audit_summary": {
            "passed_checks": list(output_audit_report.get("passed_checks") or []),
            "failed_checks": list(output_audit_report.get("failed_checks") or []),
            "warnings": list(output_audit_report.get("warnings") or []),
        },
        "traceability": {
            "priority_dimensions": list(selection_policy.get("priority_dimensions") or []),
            "selected_reference_dimensions": selected_reference_dimensions,
            "winning_angle": _string_value(winning_angle.get("title"), ""),
            "hook_line": _string_value((scenes[0] if scenes else {}).get("narration"), ""),
            "cta_line": _string_value((scenes[-1] if scenes else {}).get("narration"), ""),
            "proof_scene_count": proof_scene_count,
        },
    }


def build_variant_comparison_summary(ranked_candidates: list[dict[str, Any]]) -> str:
    if not ranked_candidates:
        return ""
    primary = ranked_candidates[0]
    primary_score = build_variant_scorecard(primary)
    summary = (
        f"대표안은 {primary.get('title')}({primary.get('variant_id')})로, "
        f"{primary.get('focus')} 방향을 가장 안정적으로 살렸습니다."
    )
    weaknesses = list(primary_score.get("weaknesses") or [])
    if weaknesses:
        summary += f" 남은 보완 포인트는 {weaknesses[0]}입니다."
    if len(ranked_candidates) > 1:
        runner_up = ranked_candidates[1]
        summary += f" 차선안은 {runner_up.get('title')}({runner_up.get('variant_id')})였습니다."
    return summary


def build_generation_qa_surface(
    *,
    category: str,
    guide_content: dict[str, Any],
    primary_candidate: dict[str, Any],
    ranked_candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    quality_review = dict(primary_candidate.get("quality_review") or {})
    scorecard = build_variant_scorecard(primary_candidate)
    variant_bundle = dict(guide_content.get("variant_bundle") or {})
    revision_hints = dict((guide_content.get("generation_strategy_context") or {}).get("revision_hints") or {})
    return {
        "category_profile": build_category_profile(category),
        "evaluation_summary": build_generation_evaluation_summary(
            quality_review=quality_review,
            scorecard=scorecard,
        ),
        "selected_variant": {
            "variant_id": primary_candidate.get("variant_id"),
            "title": primary_candidate.get("title"),
            "focus": primary_candidate.get("focus"),
        },
        "quality_gate": {
            "approved": bool(quality_review.get("approved", False)),
            "verdict": _string_value(quality_review.get("verdict"), ""),
            "repair_count": int(quality_review.get("repair_count", 0) or 0),
        },
        "scorecard_preview": {
            "overall_score": scorecard.get("overall_score"),
            "audit_score": scorecard.get("audit_score"),
            "strengths": list(scorecard.get("strengths") or []),
            "weaknesses": list(scorecard.get("weaknesses") or []),
        },
        "variant_overview": {
            "selected_variant_id": variant_bundle.get("selected_variant_id") or primary_candidate.get("variant_id"),
            "variant_count": max(1, len(ranked_candidates)),
        },
        "revision_focus": {
            "reopened_slot_count": len(list(revision_hints.get("reopened_slots") or [])),
            "scene_target_count": len(list(revision_hints.get("scene_rewrite_targets") or [])),
            "script_target_count": len(list(revision_hints.get("script_rewrite_targets") or [])),
        },
    }


def _string_value(value: Any, default: str) -> str:
    if value is None:
        return default
    stringified = str(value).strip()
    return stringified or default


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        normalized = str(value or "").strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        ordered.append(normalized)
    return ordered
