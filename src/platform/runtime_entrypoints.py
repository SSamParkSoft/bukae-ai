"""
Temporal project activity에서 사용하는 실행 로직.
"""
from __future__ import annotations

from typing import Any

from src.domain.category_profiles import (
    build_category_profile,
)
from src.platform.benchmark.benchmark_runtime import build_benchmark_analysis
from src.platform.evaluation.evaluation_trace import build_planning_evaluation_trace
from src.platform.generation.generation_llm_engine import maybe_run_generation_quality_loop
from src.platform.generation.generation_runtime import (
    render_generation_result as _render_generation_result,
    render_generation_result_async as _render_generation_result_async,
)
from src.platform.planning.planning_llm_engine import maybe_run_llm_planning_pipeline
from src.platform.planning.pt2_detail_gap_engine import build_pt2_detail_gap_state
from src.platform.planning.planning_state_payload import build_planning_state_payload
from src.platform.planning.planning_runtime_bridge import (
    build_planning_assistant_message,
    build_planning_bridge_state,
    merge_planning_state,
)
from src.platform.runtime_surfaces import (
    build_planning_surface,
)
from src.platform.planning.slot_readiness import evaluate_product_promotion_readiness


def build_planning_result(context: dict[str, Any], planning_mode: str, force_ready: bool = False) -> dict[str, Any]:
    state = build_planning_bridge_state(context, planning_mode=planning_mode, force_ready=force_ready)
    return _render_planning_result(context, planning_mode=planning_mode, state=state)


async def build_planning_result_async(
    context: dict[str, Any],
    planning_mode: str,
    force_ready: bool = False,
) -> dict[str, Any]:
    state = build_planning_bridge_state(context, planning_mode=planning_mode, force_ready=force_ready)
    llm_updates = await maybe_run_llm_planning_pipeline(state)
    if llm_updates:
        state = merge_planning_state(state, llm_updates)
    state = await _attach_llm_slot_readiness(state, context=context)
    return _render_planning_result(context, planning_mode=planning_mode, state=state)


async def build_planning_detail_result_async(
    context: dict[str, Any],
    planning_mode: str,
) -> dict[str, Any]:
    state = build_planning_bridge_state(context, planning_mode=planning_mode, force_ready=False)
    state = await _attach_llm_slot_readiness(state, context=context)
    canonical_slot_state = dict(state.get("canonical_slot_state") or {})
    detail_gap_state = build_pt2_detail_gap_state(
        canonical_slot_state=canonical_slot_state,
        slot_readiness=dict(state.get("slot_readiness") or {}),
        planning_readiness=dict(state.get("planning_readiness") or {}),
    )
    next_question = dict(detail_gap_state.get("next_question") or {})
    updated_state = {
        **state,
        "candidate_angles": [],
        "decision_cards": [],
        "detail_gap_state": detail_gap_state,
        "open_decisions": [next_question] if next_question else [],
        "current_question": next_question.get("question") if next_question else None,
        "current_target_slots": [next_question.get("slot")] if next_question else [],
        "max_clarifying_questions": 1,
        "ready_for_approval": False,
        "planning_status": "WAITING_FOR_USER",
    }
    return _render_planning_result(context, planning_mode=planning_mode, state=updated_state)


async def _attach_llm_slot_readiness(state: dict[str, Any], *, context: dict[str, Any]) -> dict[str, Any]:
    readiness_report = await evaluate_product_promotion_readiness(
        dict(state.get("filled_slots") or {}),
        context_summary={
            "category": context.get("category"),
            "planning_mode": state.get("planning_mode"),
            "product_info": state.get("product_info"),
            "creative_brief": state.get("creative_brief"),
            "benchmark_dna": state.get("benchmark_dna"),
        },
    )
    canonical_slot_state = dict(state.get("canonical_slot_state") or {})
    canonical_slot_state["slot_readiness"] = dict(readiness_report["slot_readiness"])
    canonical_slot_state["planning_readiness"] = dict(readiness_report["planning_readiness"])
    return {
        **state,
        "slot_readiness": readiness_report["slot_readiness"],
        "planning_readiness": readiness_report["planning_readiness"],
        "canonical_slot_state": canonical_slot_state,
    }


def _render_planning_result(
    context: dict[str, Any],
    *,
    planning_mode: str,
    state: dict[str, Any],
) -> dict[str, Any]:
    payload = build_planning_state_payload(state)
    output = dict(payload.get("planning_output_payload") or {})
    detail_gap_mode = bool(state.get("detail_gap_state")) and str(planning_mode or "").strip().lower() != "finalize"
    if detail_gap_mode:
        output["candidate_angles"] = []
        output["decision_cards"] = []
        output["planning_status"] = "WAITING_FOR_USER"
        output["ready_for_approval"] = False
    planning_artifacts = dict(output.get("planning_artifacts") or {})
    project_brief = dict(output.get("updated_brief_draft") or {})
    adaptation_rules = dict(output.get("updated_adaptation_rules") or {})
    risk_report = dict(output.get("updated_risk_report") or {})
    if detail_gap_mode:
        planning_artifacts = {}
        project_brief = {}
        adaptation_rules = {}
        risk_report = {}

    if planning_artifacts:
        project_brief["winning_angle"] = dict(planning_artifacts.get("winning_angle") or {})
        project_brief["storyboard_rewrite_plan"] = list(planning_artifacts.get("storyboard_rewrite_plan") or [])
        project_brief["filming_guide_blueprint"] = dict(planning_artifacts.get("filming_guide_blueprint") or {})
        project_brief["script_blueprint"] = dict(planning_artifacts.get("script_blueprint") or {})
        project_brief["quality_scores"] = dict(planning_artifacts.get("quality_scores") or {})
        project_brief["approval_blockers"] = list(planning_artifacts.get("approval_blockers") or [])
        adaptation_rules["selection_policy"] = dict(planning_artifacts.get("selection_policy") or {})
        adaptation_rules["reference_dimension_cards"] = list(planning_artifacts.get("reference_dimension_cards") or [])
        adaptation_rules["evidence_pack"] = list(planning_artifacts.get("evidence_pack") or [])
        adaptation_rules["angle_scorecard"] = list(planning_artifacts.get("angle_scorecard") or [])
        risk_report["approval_blockers"] = list(planning_artifacts.get("approval_blockers") or [])
        risk_report["quality_scores"] = dict(planning_artifacts.get("quality_scores") or {})

    source_prefill = _extract_source_prefill(context)
    product_name = _string_value(
        (context.get("productFactSheet") or {}).get("product_name"),
        _string_value(source_prefill.get("product_name"), "상품"),
    )
    planning_status = _string_value(output.get("planning_status"), "WAITING_FOR_USER")
    ready_for_approval = bool(output.get("ready_for_approval"))
    planning_summary = _string_value(output.get("planning_summary"), f"{product_name} planning 초안이 준비되었습니다.")
    category = _string_value(context.get("category"), "PRODUCT_PROMOTION")
    evaluation_trace = build_planning_evaluation_trace(
        context=context,
        planning_mode=planning_mode,
        planning_status=planning_status,
        ready_for_approval=ready_for_approval,
        planning_artifacts=planning_artifacts,
        candidate_angles=list(output.get("candidate_angles") or []),
    )
    planning_surface = build_planning_surface(
        category=category,
        project_brief=project_brief,
        adaptation_rules=adaptation_rules,
        planning_artifacts=planning_artifacts,
        planning_summary=planning_summary,
        ready_for_approval=ready_for_approval,
        canonical_slot_state=dict(output.get("canonical_slot_state") or {}),
    )
    if state.get("slot_readiness"):
        planning_artifacts["slot_readiness"] = dict(state.get("slot_readiness") or {})
        planning_surface["slot_readiness"] = dict(state.get("slot_readiness") or {})
    if state.get("planning_readiness"):
        planning_artifacts["planning_readiness"] = dict(state.get("planning_readiness") or {})
        planning_surface["planning_readiness"] = dict(state.get("planning_readiness") or {})
    if state.get("detail_gap_state"):
        planning_artifacts["detail_gap_state"] = dict(state.get("detail_gap_state") or {})
        planning_surface["detail_gap_state"] = dict(state.get("detail_gap_state") or {})
    planning_artifacts["planning_surface"] = planning_surface
    planning_artifacts["evaluation_trace"] = evaluation_trace

    return {
        "planningSessionId": context.get("planningSessionId"),
        "planningMode": planning_mode,
        "planningStatus": planning_status,
        "latestSummary": planning_summary,
        "candidateAngles": list(output.get("candidate_angles") or []),
        "decisionCards": list(output.get("decision_cards") or []),
        "clarifyingQuestions": list(output.get("clarifying_questions") or []),
        "canonicalSlotState": dict(output.get("canonical_slot_state") or {}),
        "planningArtifacts": planning_artifacts,
        "briefTitle": f"{product_name} 브리프",
        "projectBrief": project_brief,
        "adaptationRules": adaptation_rules,
        "riskReport": risk_report,
        "planningSummary": planning_summary,
        "readyForApproval": ready_for_approval,
        "sourceType": "planning_state_payload_bridge",
        "assistantMessage": build_planning_assistant_message(planning_status, ready_for_approval, planning_summary),
        "categoryProfile": build_category_profile(category),
        "planningSurface": planning_surface,
        "evaluationTrace": evaluation_trace,
    }


def build_generation_result(context: dict[str, Any]) -> dict[str, Any]:
    return _render_generation_result(context)


async def build_generation_result_async(context: dict[str, Any]) -> dict[str, Any]:
    return await _render_generation_result_async(
        context,
        quality_loop_runner=maybe_run_generation_quality_loop,
    )

def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = str(value).strip()
    return normalized or fallback


def _extract_source_prefill(context: dict[str, Any]) -> dict[str, Any]:
    canonical_slot_state = dict(context.get("canonicalSlotState") or {})
    source_prefill = dict(canonical_slot_state.get("source_prefill") or {})
    subject_card = dict(source_prefill.get("subject_card") or source_prefill.get("subjectCard") or {})
    return {
        "product_name": _string_value(subject_card.get("product_name"), ""),
        "product_url": _string_value(subject_card.get("product_url"), ""),
    }
