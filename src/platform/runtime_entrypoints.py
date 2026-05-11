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
from src.platform.generation.generation_runtime import (
    render_generation_result as _render_generation_result,
)
from src.platform.generation.generation_runtime import (
    render_generation_result_async as _render_generation_result_async,
)
from src.platform.planning.planning_llm_engine import maybe_run_llm_planning_pipeline
from src.platform.planning.planning_runtime_bridge import (
    build_planning_assistant_message,
    build_planning_bridge_state,
    merge_planning_state,
)
from src.platform.planning.planning_state_payload import build_planning_state_payload
from src.platform.planning.pt2_detail_gap_engine import build_pt2_detail_gap_state
from src.platform.planning.pt2_question_rewriter import rewrite_pt2_detail_question
from src.platform.planning.slot_readiness import evaluate_product_promotion_readiness
from src.platform.runtime_surfaces import (
    build_planning_surface,
)
from src.utils.runtime_logger import logger
from src.utils.settings import settings

__all__ = [
    "build_benchmark_analysis",
    "build_generation_result",
    "build_generation_result_async",
    "build_planning_detail_result_async",
    "build_planning_result",
    "build_planning_result_async",
]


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
    if str(planning_mode or "").strip().lower() == "finalize" and not bool(
        getattr(settings, "planning_llm_finalize_readiness_enabled", False)
    ):
        return _render_planning_result(context, planning_mode=planning_mode, state=state)
    state = await _attach_llm_slot_readiness(state, context=context)
    return _render_planning_result(context, planning_mode=planning_mode, state=state)


async def build_planning_detail_result_async(
    context: dict[str, Any],
    planning_mode: str,
) -> dict[str, Any]:
    state = build_planning_bridge_state(context, planning_mode=planning_mode, force_ready=False)
    state = await _attach_llm_slot_readiness(state, context=context)
    canonical_slot_state = dict(state.get("canonical_slot_state") or {})
    logger.info(
        "[PT2DetailGap] readiness input: %s",
        _compact_json({
            "project_id": context.get("projectId"),
            "planning_session_id": context.get("planningSessionId"),
            "planning_mode": planning_mode,
            "filled_slots": _compact_filled_slots(dict(state.get("filled_slots") or {})),
            "pt2_answer_counts": dict(state.get("pt2_answer_counts") or {}),
            "missing_slots": list(canonical_slot_state.get("missing_slots") or []),
            "slot_readiness": _compact_slot_readiness(dict(state.get("slot_readiness") or {})),
            "planning_readiness": _compact_planning_readiness(dict(state.get("planning_readiness") or {})),
        }),
    )
    detail_gap_state = build_pt2_detail_gap_state(
        canonical_slot_state=canonical_slot_state,
        slot_readiness=dict(state.get("slot_readiness") or {}),
        planning_readiness=dict(state.get("planning_readiness") or {}),
        pt2_answer_counts=dict(state.get("pt2_answer_counts") or {}),
    )
    next_question = dict(detail_gap_state.get("next_question") or {})
    logger.info(
        "[PT2DetailGap] LLM decision output: %s",
        _compact_json({
            "project_id": context.get("projectId"),
            "planning_session_id": context.get("planningSessionId"),
            "is_sufficient": detail_gap_state.get("is_sufficient"),
            "remaining_gap_count": detail_gap_state.get("remaining_gap_count"),
            "answered_counts": dict(detail_gap_state.get("answered_counts") or {}),
            "exhausted_slots": list(detail_gap_state.get("exhausted_slots") or []),
            "next_question": _compact_question(next_question),
            "gaps": [_compact_question(gap) for gap in list(detail_gap_state.get("gaps") or [])[:5]],
        }),
    )
    if next_question:
        before_rewrite_question = dict(next_question)
        next_question = await rewrite_pt2_detail_question(
            context=context,
            state=state,
            detail_gap_state=detail_gap_state,
            next_question=next_question,
        )
        logger.info(
            "[PT2DetailGap] question rewrite result: %s",
            _compact_json({
                "project_id": context.get("projectId"),
                "planning_session_id": context.get("planningSessionId"),
                "before": _compact_question(before_rewrite_question),
                "after": _compact_question(next_question),
            }),
        )
        detail_gap_state = {**detail_gap_state, "next_question": next_question}
    updated_state = {
        **state,
        "candidate_angles": [],
        "decision_cards": [],
        "detail_gap_state": detail_gap_state,
        "open_decisions": [next_question] if next_question else [],
        "clarifying_question_overrides": [next_question] if next_question else [],
        "current_question": next_question.get("question") if next_question else None,
        "current_target_slots": [next_question.get("slot")] if next_question else [],
        "max_clarifying_questions": 1,
        "ready_for_approval": False,
        "planning_status": "WAITING_FOR_USER",
    }
    return _render_planning_result(context, planning_mode=planning_mode, state=updated_state)


def _compact_text(value: Any, *, limit: int = 220) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit].rstrip()}..."


def _compact_json(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, default=str)


def _compact_filled_slots(filled_slots: dict[str, Any]) -> dict[str, str]:
    return {
        str(slot): _compact_text(value, limit=260)
        for slot, value in sorted(filled_slots.items())
        if _compact_text(value)
    }


def _compact_slot_readiness(slot_readiness: dict[str, Any]) -> dict[str, dict[str, Any]]:
    compact: dict[str, dict[str, Any]] = {}
    for slot, item in sorted(slot_readiness.items()):
        if not isinstance(item, dict):
            continue
        compact[str(slot)] = {
            "score": item.get("score"),
            "level": item.get("level"),
            "reason": _compact_text(item.get("reason"), limit=180),
        }
    return compact


def _compact_planning_readiness(planning_readiness: dict[str, Any]) -> dict[str, Any]:
    return {
        "can_generate_filming_guide": planning_readiness.get("can_generate_filming_guide"),
        "can_generate_script": planning_readiness.get("can_generate_script"),
        "finalize_ready": planning_readiness.get("finalize_ready"),
        "next_action": planning_readiness.get("next_action"),
        "blocking_slots": list(planning_readiness.get("blocking_slots") or []),
        "weak_slots": list(planning_readiness.get("weak_slots") or []),
        "highest_value_question_slot": planning_readiness.get("highest_value_question_slot"),
        "next_question": _compact_question(dict(planning_readiness.get("next_question") or {})),
        "reason": _compact_text(planning_readiness.get("reason"), limit=240),
    }


def _compact_question(question: dict[str, Any]) -> dict[str, Any]:
    if not question:
        return {}
    return {
        "slot": _compact_text(question.get("slot") or question.get("slot_key") or question.get("slotKey"), limit=80),
        "severity": _compact_text(question.get("severity"), limit=60),
        "score": question.get("score"),
        "answer_count": question.get("answer_count"),
        "question": _compact_text(question.get("question"), limit=300),
        "reference_insight": _compact_text(
            question.get("reference_insight") or question.get("referenceInsight"),
            limit=220,
        ),
        "reason": _compact_text(question.get("reason") or question.get("reason_why_asked"), limit=220),
        "question_source": _compact_text(question.get("question_source"), limit=80),
    }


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
    finalize_mode = str(planning_mode or "").strip().lower() == "finalize"
    detail_gap_mode = bool(state.get("detail_gap_state")) and str(planning_mode or "").strip().lower() != "finalize"
    if detail_gap_mode:
        output["candidate_angles"] = []
        output["decision_cards"] = []
        output["planning_status"] = "WAITING_FOR_USER"
        output["ready_for_approval"] = False
    elif finalize_mode and output.get("planning_status") != "FAILED":
        output["candidate_angles"] = []
        output["decision_cards"] = []
        output["clarifying_questions"] = []
        output["planning_status"] = "READY_FOR_APPROVAL"
        output["ready_for_approval"] = True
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
    clarifying_questions = _normalize_clarifying_questions_for_api(output.get("clarifying_questions") or [])
    ready_to_finalize = bool(
        detail_gap_mode
        and not clarifying_questions
        and dict(state.get("detail_gap_state") or {}).get("is_sufficient") is True
    )
    if detail_gap_mode:
        planning_artifacts["ready_to_finalize"] = ready_to_finalize
        planning_surface["ready_to_finalize"] = ready_to_finalize
    planning_artifacts["planning_surface"] = planning_surface
    planning_artifacts["evaluation_trace"] = evaluation_trace
    assistant_message = _build_detail_gap_assistant_message(
        detail_gap_mode=detail_gap_mode,
        ready_to_finalize=ready_to_finalize,
        clarifying_questions=clarifying_questions,
        planning_summary=planning_summary,
        planning_status=planning_status,
        ready_for_approval=ready_for_approval,
    )

    return {
        "planningSessionId": context.get("planningSessionId"),
        "planningMode": planning_mode,
        "planningStatus": planning_status,
        "latestSummary": planning_summary,
        "candidateAngles": list(output.get("candidate_angles") or []),
        "decisionCards": list(output.get("decision_cards") or []),
        "clarifyingQuestions": clarifying_questions,
        "canonicalSlotState": dict(output.get("canonical_slot_state") or {}),
        "planningArtifacts": planning_artifacts,
        "briefTitle": f"{product_name} 브리프",
        "projectBrief": project_brief,
        "adaptationRules": adaptation_rules,
        "riskReport": risk_report,
        "planningSummary": planning_summary,
        "readyForApproval": ready_for_approval,
        "sourceType": "planning_state_payload_bridge",
        "assistantMessage": assistant_message,
        "categoryProfile": build_category_profile(category),
        "planningSurface": planning_surface,
        "evaluationTrace": evaluation_trace,
    }


def _build_detail_gap_assistant_message(
    *,
    detail_gap_mode: bool,
    ready_to_finalize: bool,
    clarifying_questions: list[dict[str, Any]],
    planning_summary: str,
    planning_status: str,
    ready_for_approval: bool,
) -> str:
    if detail_gap_mode and clarifying_questions:
        question = dict(clarifying_questions[0] or {})
        return _string_value(question.get("question"), planning_summary)
    if detail_gap_mode and ready_to_finalize:
        return "추가 질문 없이 최종 기획안 생성을 시작할 수 있습니다."
    return build_planning_assistant_message(planning_status, ready_for_approval, planning_summary)


def _normalize_clarifying_questions_for_api(raw_questions: list[Any]) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    for raw in raw_questions:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        normalized = {
            "questionId": _string_value(item.get("questionId") or item.get("question_id"), ""),
            "slotKey": _string_value(item.get("slotKey") or item.get("slot_key"), ""),
            "title": _string_value(item.get("title"), ""),
            "question": _string_value(item.get("question"), ""),
            "referenceInsight": _string_value(item.get("referenceInsight") or item.get("reference_insight"), ""),
            "referenceApplication": _string_value(
                item.get("referenceApplication") or item.get("reference_application"),
                "",
            ),
            "questionAxis": _string_value(item.get("questionAxis") or item.get("question_axis"), ""),
            "reasonWhyAsked": _string_value(item.get("reasonWhyAsked") or item.get("reason_why_asked"), ""),
            "responseType": _string_value(
                item.get("responseType") or item.get("response_type") or item.get("question_type"),
                "short_text",
            ),
            "options": _normalize_question_options_for_api(item.get("options") or []),
            "allowCustom": bool(item.get("allowCustom", item.get("allow_custom", False))),
            "customPlaceholder": _string_value(item.get("customPlaceholder") or item.get("custom_placeholder"), ""),
            "required": item.get("required", True) is not False,
        }
        if item.get("priority") is not None:
            normalized["priority"] = item.get("priority")
        questions.append(normalized)
    return questions


def _normalize_question_options_for_api(raw_options: list[Any]) -> list[dict[str, Any]]:
    options: list[dict[str, Any]] = []
    for raw in raw_options:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        options.append(
            {
                "optionId": _string_value(item.get("optionId") or item.get("option_id") or item.get("id"), ""),
                "label": _string_value(item.get("label"), ""),
                "value": _string_value(item.get("value"), ""),
                "description": _string_value(item.get("description"), ""),
            }
        )
    return options


def build_generation_result(context: dict[str, Any]) -> dict[str, Any]:
    return _render_generation_result(context)


async def build_generation_result_async(context: dict[str, Any]) -> dict[str, Any]:
    return await _render_generation_result_async(context)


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
        "promotion_subject_type": _string_value(subject_card.get("promotion_subject_type"), ""),
        "promotion_subject_reason": _string_value(subject_card.get("promotion_subject_reason"), ""),
        "product_category": _string_value(subject_card.get("product_category"), ""),
        "product_name": _string_value(subject_card.get("product_name"), ""),
        "product_url": _string_value(subject_card.get("product_url"), ""),
    }
