"""
Epic 4: Agent Workflow Orchestrator
===================================
GPU 서버 로컬 checkpoint를 신뢰할 수 없으므로, Spring이 전달한 snapshot을 기준으로
각 노드를 stateless 하게 실행합니다.
"""
import os
import json
import asyncio
from typing import Any, Literal

from src.utils.status_logger import logger
from src.utils.settings import settings
from src.utils.artifact_validation import validate_final_artifacts, validate_generated_outputs
from src.utils.storage_paths import build_artifact_storage_key
from src.pipeline.storage import upload_to_supabase
from src.agent.interview_slots import (
    analyze_answer_signals,
    build_decision_cards,
    build_creative_brief,
    create_trace_entry,
    is_brief_confirmation_answer,
    is_confirmation_accept_answer,
    is_confirmation_reject_answer,
    is_final_confirmation_answer,
    looks_like_cta_intent,
    looks_like_problem_statement,
    looks_like_promotional_proof,
    slot_label,
    normalize_decision_cards,
    normalize_open_decisions,
)
from src.agent.nodes.claim_safety_node import resolve_claim_safety_answer
from src.agent.nodes.brand_persona_node import infer_brand_persona_node
from src.agent.nodes.product_collector_node import collect_product_facts_node
from src.agent.llm_client import llm_client

from src.agent.graph_state import AgentState


def route_after_analysis(state: AgentState) -> Literal["interviewer", "generator"]:
    gaps = state.get("missing_gaps", [])
    open_decisions = normalize_open_decisions(state.get("open_decisions", []))
    chat_history = state.get("chat_history", [])
    is_final_confirm_done = state.get("is_final_confirm_done", False)
    brief_review_done = state.get("brief_review_done", False)
    claim_safety_report = dict(state.get("claim_safety_report", {}) or {})

    if claim_safety_report.get("status") == "clarify" and len(chat_history) < 12 and not is_final_confirm_done:
        return "interviewer"

    if (open_decisions or (not brief_review_done and state.get("creative_brief"))) and len(chat_history) < 12 and not is_final_confirm_done:
        return "interviewer"

    if gaps and len(chat_history) < 12 and not is_final_confirm_done:
        return "interviewer"

    return "generator"


def start_agent_workflow(
    job_id: str,
    skeleton_data: dict,
    product_info: dict,
    state_version: int | None = None,
    workflow_version: str | None = None,
):
    asyncio.run(_start_agent_workflow_async(job_id, skeleton_data, product_info, state_version, workflow_version))


async def _start_agent_workflow_async(
    job_id: str,
    skeleton_data: dict,
    product_info: dict,
    state_version: int | None,
    workflow_version: str | None,
):
    logger.info(f"[{job_id}] 🌐 [Workflow] Stateless agent workflow 시작")
    initial_state = _build_initial_state(job_id, skeleton_data, product_info, state_version, workflow_version)
    await _execute_workflow(initial_state)


def resume_agent_workflow(
    job_id: str,
    user_answer: str,
    state_snapshot: dict | None = None,
    state_version: int | None = None,
    workflow_version: str | None = None,
):
    asyncio.run(_resume_agent_workflow_async(job_id, user_answer, state_snapshot, state_version, workflow_version))


async def _resume_agent_workflow_async(
    job_id: str,
    user_answer: str,
    state_snapshot: dict | None,
    state_version: int | None,
    workflow_version: str | None,
):
    logger.info(f"[{job_id}] ⏯️ [Workflow] Spring snapshot 기반 resume 시작")
    state = _hydrate_state(job_id, state_snapshot, state_version, workflow_version)
    chat_history = list(state.get("chat_history", []))
    chat_history.append({"role": "user", "content": str(user_answer)})
    state["chat_history"] = chat_history
    if state.get("current_interview_mode") == "answer_confirm":
        pending_confirmation = dict(state.get("pending_confirmation", {}) or {})
        pending_slots = dict(pending_confirmation.get("slots", {}) or {})
        pending_preferences = dict(pending_confirmation.get("slot_preferences", {}) or {})
        if is_confirmation_accept_answer(user_answer):
            state["filled_slots"] = _merge_dicts(state.get("filled_slots", {}), pending_slots)
            state["slot_preferences"] = _merge_dicts(state.get("slot_preferences", {}), pending_preferences)
            state["trace_log"] = list(state.get("trace_log", [])) + [
                create_trace_entry(
                    "INTERVIEW_CONFIRM_ACCEPTED",
                    question_id=state.get("current_question_id"),
                    confirmed_slots=pending_slots,
                    answer=str(user_answer),
                )
            ]
        elif is_confirmation_reject_answer(user_answer):
            state["trace_log"] = list(state.get("trace_log", [])) + [
                create_trace_entry(
                    "INTERVIEW_CONFIRM_REJECTED",
                    question_id=state.get("current_question_id"),
                    rejected_slots=list(pending_slots.keys()),
                    answer=str(user_answer),
                )
            ]
        else:
            state["filled_slots"] = _merge_dicts(state.get("filled_slots", {}), pending_slots)
            state["slot_preferences"] = _merge_dicts(state.get("slot_preferences", {}), pending_preferences)
            state["trace_log"] = list(state.get("trace_log", [])) + [
                create_trace_entry(
                    "INTERVIEW_CONFIRM_BYPASSED",
                    question_id=state.get("current_question_id"),
                    confirmed_slots=pending_slots,
                    answer=str(user_answer),
                )
            ]
        state["pending_confirmation"] = {}
        state["current_question"] = None
        state["current_question_id"] = None
        state["current_target_slots"] = []
        state["current_interview_mode"] = None
        await _execute_workflow(state)
        return
    prior_target_slots = list(state.get("current_target_slots", []))
    answer_signals = analyze_answer_signals(user_answer, prior_target_slots)
    if prior_target_slots and not answer_signals["extracted_slots"]:
        llm_interpreted = await _interpret_answer_with_llm(
            user_answer=user_answer,
            target_slots=prior_target_slots,
            current_question=state.get("current_question"),
            existing_extracted=answer_signals["extracted_slots"],
        )
        if llm_interpreted:
            answer_signals["extracted_slots"] = _merge_dicts(
                answer_signals.get("extracted_slots", {}),
                llm_interpreted,
            )
    extracted_slots = answer_signals["extracted_slots"]
    confirmation_prompt = _build_answer_confirmation_question(prior_target_slots, answer_signals)
    if confirmation_prompt:
        pending_confirmation = {
            "slots": extracted_slots,
            "slot_preferences": answer_signals["slot_preferences"],
        }
        state["pending_confirmation"] = pending_confirmation
        question_id = f"confirm-{state.get('current_question_id') or 'followup'}"
        state["current_question"] = confirmation_prompt
        state["current_question_id"] = question_id
        state["current_interview_mode"] = "answer_confirm"
        chat_history.append({"role": "assistant", "content": confirmation_prompt})
        state["chat_history"] = chat_history
        state["trace_log"] = list(state.get("trace_log", [])) + [
            create_trace_entry(
                "INTERVIEW_CONFIRM_REQUESTED",
                question_id=question_id,
                target_slots=prior_target_slots,
                answer=str(user_answer),
                extracted_slots=extracted_slots,
            )
        ]
        from src.utils.status_logger import status_logger
        status_logger.push_log(
            job_id=job_id,
            stage="INTERVIEW_PENDING",
            message=confirmation_prompt,
            extra_data={
                "question": confirmation_prompt,
                "state_snapshot": {
                    "skeletonData": state.get("skeleton_data", {}),
                    "productInfo": state.get("product_info", {}),
                    "currentQuestion": confirmation_prompt,
                    "currentQuestionId": question_id,
                    "currentTargetSlots": prior_target_slots,
                    "pendingConfirmation": pending_confirmation,
                    "chatHistory": chat_history,
                    "missingGaps": state.get("missing_gaps", []),
                    "faceAppearsInVideo": state.get("face_appears_in_video"),
                    "videoType": state.get("video_type"),
                    "analysisEvidenceSummary": state.get("analysis_evidence_summary"),
                    "benchmarkDna": state.get("benchmark_dna", {}),
                    "candidateAngles": state.get("candidate_angles", []),
                    "creativeBrief": state.get("creative_brief", {}),
                    "creativeBriefReview": state.get("creative_brief_review", {}),
                    "productFacts": state.get("product_facts", {}),
                    "sessionMemory": state.get("session_memory", {}),
                    "longTermMemory": state.get("long_term_memory", {}),
                    "brandPersona": state.get("brand_persona", {}),
                    "planningMode": state.get("planning_mode"),
                    "claimSafetyReport": state.get("claim_safety_report", {}),
                    "personIdentityHint": state.get("person_identity_hint", {}),
                    "shotStrategy": state.get("shot_strategy", {}),
                    "decisionCards": state.get("decision_cards", []),
                    "openDecisions": state.get("open_decisions", []),
                    "requiredSlots": state.get("required_slots", []),
                    "filledSlots": state.get("filled_slots", {}),
                    "slotPreferences": state.get("slot_preferences", {}),
                    "interviewPlan": state.get("interview_plan"),
                    "briefReviewDone": state.get("brief_review_done", False),
                    "briefReviewerDone": state.get("brief_reviewer_done", False),
                    "currentInterviewMode": "answer_confirm",
                    "traceLog": state.get("trace_log", []),
                },
            },
        )
        return
    state["filled_slots"] = _merge_dicts(state.get("filled_slots", {}), extracted_slots)
    state["slot_preferences"] = _merge_dicts(state.get("slot_preferences", {}), answer_signals["slot_preferences"])
    state["decision_cards"] = build_decision_cards(
        required_slots=state.get("required_slots", []),
        filled_slots=state.get("filled_slots", {}),
        open_decisions=state.get("open_decisions", []),
        slot_preferences=state.get("slot_preferences", {}),
    )
    state["trace_log"] = list(state.get("trace_log", [])) + [
        create_trace_entry(
            "INTERVIEW_ANSWER",
            question_id=state.get("current_question_id"),
            target_slots=list(state.get("current_target_slots", [])),
            answer=str(user_answer),
            extracted_slots=extracted_slots,
            answer_signals=answer_signals,
        )
    ]
    if state.get("current_interview_mode") == "claim_safety":
        resolved_report = resolve_claim_safety_answer(state.get("claim_safety_report"), user_answer)
        state["claim_safety_report"] = resolved_report
        state["trace_log"].append(
            create_trace_entry(
                "CLAIM_SAFETY_RESOLVED",
                status=resolved_report.get("status"),
                resolution=resolved_report.get("resolution"),
                risky_claims=resolved_report.get("risky_claims", []),
            )
        )
    if state.get("current_interview_mode") == "brief_review" and is_brief_confirmation_answer(user_answer):
        state["brief_review_done"] = True
    state["current_question"] = None
    state["current_question_id"] = None
    state["current_target_slots"] = []
    state["pending_confirmation"] = {}
    state["current_interview_mode"] = None
    if not prior_target_slots and is_final_confirmation_answer(user_answer):
        state["is_final_confirm_done"] = True

    await _execute_workflow(state)


async def _execute_workflow(state: AgentState) -> AgentState:
    job_id = state.get("job_id", "unknown")
    (
        analyze_gap_node,
        delta_plan_node,
        assess_claim_safety_node,
        infer_person_identity_hint_node,
        interview_gap_node,
        review_creative_brief_node,
        build_shot_strategy_node,
        generate_guide_node,
    ) = _get_node_functions()

    collector_updates = collect_product_facts_node(state)
    state = _merge_state(state, collector_updates)
    state = _apply_product_facts_to_state(state)
    state = _refresh_memory_and_persona(state)

    is_resume_turn = bool(state.get("chat_history"))
    if is_resume_turn:
        analyzed_updates = delta_plan_node(state)
    else:
        analyzed_updates = await analyze_gap_node(state)
    state = _merge_state(state, analyzed_updates)
    state["planning_mode"] = "delta" if is_resume_turn else "full"
    collector_updates = collect_product_facts_node(state)
    state = _merge_state(state, collector_updates)
    state = _apply_product_facts_to_state(state)
    state = _refresh_memory_and_persona(state)
    claim_updates = assess_claim_safety_node(state)
    state = _merge_state(state, claim_updates)
    identity_updates = infer_person_identity_hint_node(state)
    state = _merge_state(state, identity_updates)

    next_node = route_after_analysis(state)
    logger.info(f"[{job_id}] 🔀 [Workflow] 다음 노드 결정: {next_node}")

    if next_node == "interviewer":
        interview_updates = await interview_gap_node(state)
        return _merge_state(state, interview_updates)

    reviewed_updates = await review_creative_brief_node(state)
    state = _merge_state(state, reviewed_updates)
    shot_strategy_updates = await build_shot_strategy_node(state)
    state = _merge_state(state, shot_strategy_updates)

    generated_updates = await generate_guide_node(state)
    state = _merge_state(state, generated_updates)

    if state.get("final_filming_guide"):
        _finalize_epic4_workflow(job_id, state)

    return state


def _build_initial_state(
    job_id: str,
    skeleton_data: dict,
    product_info: dict,
    state_version: int | None = None,
    workflow_version: str | None = None,
) -> AgentState:
    return {
        "job_id": job_id,
        "state_version": state_version,
        "workflow_version": workflow_version,
        "skeleton_data": skeleton_data,
        "product_info": product_info,
        "chat_history": [],
        "missing_gaps": [],
        "face_appears_in_video": None,
        "video_type": "미분류",
        "is_batch_done": False,
        "is_content_batch_done": False,
        "current_question": None,
        "current_question_id": None,
        "current_target_slots": [],
        "pending_confirmation": {},
        "is_final_confirm_done": False,
        "video_analysis_summary": None,
        "analysis_evidence_summary": None,
        "benchmark_dna": {},
        "candidate_angles": [],
        "creative_brief": {},
        "creative_brief_review": {},
        "product_facts": {},
        "session_memory": {},
        "long_term_memory": _load_long_term_memory(product_info),
        "brand_persona": {},
        "planning_mode": None,
        "claim_safety_report": {},
        "person_identity_hint": {},
        "shot_strategy": {},
        "decision_cards": [],
        "open_decisions": [],
        "required_slots": [],
        "filled_slots": {},
        "slot_preferences": {},
        "interview_plan": None,
        "brief_review_done": False,
        "brief_reviewer_done": False,
        "current_interview_mode": None,
        "trace_log": [],
        "final_filming_guide": None,
        "final_script": None,
        "final_output_review": None,
        "generation_review_score": {},
        "has_error": False,
        "error_message": None,
    }


def _hydrate_state(
    job_id: str,
    state_snapshot: dict | None,
    state_version: int | None = None,
    workflow_version: str | None = None,
) -> AgentState:
    if not state_snapshot:
        raise ValueError(f"[{job_id}] resume requires state_snapshot")

    state = _build_initial_state(
        job_id,
        _read_snapshot(state_snapshot, "skeletonData", "skeleton_data", default={}),
        _read_snapshot(state_snapshot, "productInfo", "product_info", default={}),
        state_version if state_version is not None else _read_snapshot(state_snapshot, "stateVersion", "state_version"),
        workflow_version if workflow_version is not None else _read_snapshot(state_snapshot, "workflowVersion", "workflow_version"),
    )

    state["missing_gaps"] = list(_read_snapshot(state_snapshot, "missingGaps", "missing_gaps", default=[]))
    state["face_appears_in_video"] = _read_snapshot(state_snapshot, "faceAppearsInVideo", "face_appears_in_video")
    state["video_type"] = _read_snapshot(state_snapshot, "videoType", "video_type", default="미분류")
    state["is_batch_done"] = _read_snapshot(state_snapshot, "isBatchDone", "is_batch_done", default=False)
    state["is_content_batch_done"] = _read_snapshot(
        state_snapshot, "isContentBatchDone", "is_content_batch_done", default=False
    )
    state["current_question"] = _read_snapshot(state_snapshot, "currentQuestion", "current_question")
    state["current_question_id"] = _read_snapshot(state_snapshot, "currentQuestionId", "current_question_id")
    state["current_target_slots"] = list(_read_snapshot(state_snapshot, "currentTargetSlots", "current_target_slots", default=[]))
    state["pending_confirmation"] = dict(
        _read_snapshot(state_snapshot, "pendingConfirmation", "pending_confirmation", default={})
    )
    state["chat_history"] = list(_read_snapshot(state_snapshot, "chatHistory", "chat_history", default=[]))
    state["is_final_confirm_done"] = _read_snapshot(
        state_snapshot, "isFinalConfirmDone", "is_final_confirm_done", default=False
    )
    state["video_analysis_summary"] = _read_snapshot(
        state_snapshot, "videoAnalysisSummary", "video_analysis_summary"
    )
    state["analysis_evidence_summary"] = _read_snapshot(
        state_snapshot, "analysisEvidenceSummary", "analysis_evidence_summary"
    )
    state["benchmark_dna"] = dict(_read_snapshot(state_snapshot, "benchmarkDna", "benchmark_dna", default={}))
    state["candidate_angles"] = list(_read_snapshot(state_snapshot, "candidateAngles", "candidate_angles", default=[]))
    state["creative_brief"] = dict(_read_snapshot(state_snapshot, "creativeBrief", "creative_brief", default={}))
    state["creative_brief_review"] = dict(
        _read_snapshot(state_snapshot, "creativeBriefReview", "creative_brief_review", default={})
    )
    state["product_facts"] = dict(
        _read_snapshot(state_snapshot, "productFacts", "product_facts", default={})
    )
    state["session_memory"] = dict(
        _read_snapshot(state_snapshot, "sessionMemory", "session_memory", default={})
    )
    state["long_term_memory"] = dict(
        _read_snapshot(
            state_snapshot,
            "longTermMemory",
            "long_term_memory",
            default=_load_long_term_memory(state.get("product_info", {})),
        )
    )
    state["brand_persona"] = dict(
        _read_snapshot(state_snapshot, "brandPersona", "brand_persona", default={})
    )
    state["planning_mode"] = _read_snapshot(state_snapshot, "planningMode", "planning_mode")
    state["claim_safety_report"] = dict(
        _read_snapshot(state_snapshot, "claimSafetyReport", "claim_safety_report", default={})
    )
    state["person_identity_hint"] = dict(
        _read_snapshot(state_snapshot, "personIdentityHint", "person_identity_hint", default={})
    )
    state["shot_strategy"] = dict(
        _read_snapshot(state_snapshot, "shotStrategy", "shot_strategy", default={})
    )
    state["decision_cards"] = normalize_decision_cards(
        _read_snapshot(state_snapshot, "decisionCards", "decision_cards", default=[])
    )
    state["open_decisions"] = normalize_open_decisions(
        _read_snapshot(state_snapshot, "openDecisions", "open_decisions", default=[])
    )
    state["final_filming_guide"] = _read_snapshot(
        state_snapshot, "finalFilmingGuide", "final_filming_guide"
    )
    state["final_script"] = _read_snapshot(state_snapshot, "finalScript", "final_script")
    state["final_output_review"] = _read_snapshot(
        state_snapshot, "finalOutputReview", "final_output_review"
    )
    state["generation_review_score"] = dict(
        _read_snapshot(state_snapshot, "generationReviewScore", "generation_review_score", default={})
    )
    state["required_slots"] = list(_read_snapshot(state_snapshot, "requiredSlots", "required_slots", default=[]))
    state["filled_slots"] = dict(_read_snapshot(state_snapshot, "filledSlots", "filled_slots", default={}))
    state = _apply_product_facts_to_state(state)
    state = _refresh_memory_and_persona(state)
    state["slot_preferences"] = dict(_read_snapshot(state_snapshot, "slotPreferences", "slot_preferences", default={}))
    if not state.get("decision_cards") and state.get("open_decisions"):
        state["decision_cards"] = build_decision_cards(
            required_slots=state.get("required_slots", []),
            filled_slots=state.get("filled_slots", {}),
            open_decisions=state.get("open_decisions", []),
            slot_preferences=state.get("slot_preferences", {}),
        )
    state["interview_plan"] = _read_snapshot(state_snapshot, "interviewPlan", "interview_plan")
    state["brief_review_done"] = _read_snapshot(
        state_snapshot, "briefReviewDone", "brief_review_done", default=False
    )
    state["brief_reviewer_done"] = _read_snapshot(
        state_snapshot, "briefReviewerDone", "brief_reviewer_done", default=False
    )
    state["current_interview_mode"] = _read_snapshot(
        state_snapshot, "currentInterviewMode", "current_interview_mode"
    )
    state["trace_log"] = list(_read_snapshot(state_snapshot, "traceLog", "trace_log", default=[]))
    state["has_error"] = _read_snapshot(state_snapshot, "hasError", "has_error", default=False)
    state["error_message"] = _read_snapshot(state_snapshot, "errorMessage", "error_message")

    if not state.get("creative_brief"):
        state["creative_brief"] = build_creative_brief(
            video_type=state.get("video_type", "미분류"),
            filled_slots=state.get("filled_slots", {}),
            benchmark_dna=state.get("benchmark_dna", {}),
            product_info=state.get("product_info", {}),
            candidate_angles=state.get("candidate_angles", []),
        )

    return state


def _merge_state(state: AgentState, updates: dict[str, Any]) -> AgentState:
    merged = dict(state)
    for key, value in updates.items():
        if key in {"filled_slots", "slot_preferences"}:
            merged[key] = _merge_dicts(merged.get(key, {}), value or {})
        elif key in {"trace_log"}:
            merged[key] = list(merged.get(key, [])) + list(value or [])
        else:
            merged[key] = value
    return merged  # type: ignore[return-value]


def _merge_dicts(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base or {})
    merged.update({k: v for k, v in (incoming or {}).items() if v is not None})
    return merged


def _apply_product_facts_to_state(state: AgentState) -> AgentState:
    product_facts = dict(state.get("product_facts", {}) or {})
    if not product_facts:
        return state

    fact_slots = _filled_slots_from_product_facts(product_facts)
    if not fact_slots:
        return state

    merged = dict(state)
    merged["filled_slots"] = _merge_dicts(merged.get("filled_slots", {}), fact_slots)
    return merged  # type: ignore[return-value]


def _refresh_memory_and_persona(state: AgentState) -> AgentState:
    refreshed = dict(state)
    refreshed["long_term_memory"] = _merge_dicts(
        _load_long_term_memory(refreshed.get("product_info", {})),
        refreshed.get("long_term_memory", {}) or {},
    )
    refreshed["session_memory"] = _merge_dicts(
        _build_session_memory(refreshed),
        refreshed.get("session_memory", {}) or {},
    )
    persona_updates = infer_brand_persona_node(refreshed)
    refreshed["brand_persona"] = _merge_dicts(
        persona_updates.get("brand_persona", {}) or {},
        refreshed.get("brand_persona", {}) or {},
    )
    return refreshed  # type: ignore[return-value]


def _filled_slots_from_product_facts(product_facts: dict[str, Any]) -> dict[str, Any]:
    benefits = list(product_facts.get("primary_benefits", []) or [])
    proof_points = list(product_facts.get("proof_points", []) or [])

    return {
        "product_name": product_facts.get("product_name") or None,
        "product_url": product_facts.get("reference_url") or None,
        "core_message": (benefits[0] if benefits else product_facts.get("summary")) or None,
        "product_problem": product_facts.get("problem_statement") or None,
        "product_proof": (" / ".join(proof_points[:2]) if proof_points else None),
        "cta_intent": product_facts.get("cta_goal") or None,
        "target_audience": product_facts.get("target_audience_hint") or None,
    }


def _load_long_term_memory(product_info: dict[str, Any] | None) -> dict[str, Any]:
    product_info = dict(product_info or {})
    for key in ("long_term_memory", "longTermMemory", "brand_profile", "brandProfile", "brand_memory"):
        value = product_info.get(key)
        if isinstance(value, dict):
            return dict(value)
    return {}


def _build_session_memory(state: AgentState) -> dict[str, Any]:
    filled_slots = dict(state.get("filled_slots", {}) or {})
    product_facts = dict(state.get("product_facts", {}) or {})
    brand_persona = dict(state.get("brand_persona", {}) or {})
    decision_cards = list(state.get("decision_cards", []) or [])
    chat_history = list(state.get("chat_history", []) or [])
    return {
        "known_facts": {
            "video_type": state.get("video_type", "미분류"),
            "product_name": filled_slots.get("product_name") or product_facts.get("product_name") or "",
            "core_message": filled_slots.get("core_message") or "",
            "target_audience": filled_slots.get("target_audience") or "",
            "cta_intent": filled_slots.get("cta_intent") or "",
        },
        "recent_preferences": {
            "style_preference": filled_slots.get("style_preference") or "",
            "narration_type": filled_slots.get("narration_type") or "",
            "face_plan": filled_slots.get("face_plan") or "",
        },
        "pending_decisions": [card.get("goal", "") for card in decision_cards if card.get("status") != "confirmed"][:4],
        "assistant_persona": brand_persona.get("persona_summary", ""),
        "chat_turn_count": len(chat_history),
    }


def _read_snapshot(snapshot: dict, *keys: str, default=None):
    for key in keys:
        if key in snapshot:
            return snapshot[key]
    return default


def _get_node_functions():
    from src.agent.nodes.analyzer_node import analyze_gap_node
    from src.agent.nodes.analyzer_node import delta_plan_node
    from src.agent.nodes.brief_reviewer_node import review_creative_brief_node
    from src.agent.nodes.claim_safety_node import assess_claim_safety_node
    from src.agent.nodes.interviewer_node import interview_gap_node
    from src.agent.nodes.person_identity_hint_node import infer_person_identity_hint_node
    from src.agent.nodes.shot_strategist_node import build_shot_strategy_node
    from src.agent.nodes.generator_node import generate_guide_node

    return (
        analyze_gap_node,
        delta_plan_node,
        assess_claim_safety_node,
        infer_person_identity_hint_node,
        interview_gap_node,
        review_creative_brief_node,
        build_shot_strategy_node,
        generate_guide_node,
    )


def _build_answer_confirmation_question(target_slots: list[str], answer_signals: dict[str, Any]) -> str | None:
    if len(target_slots) != 1:
        return None

    slot = target_slots[0]
    extracted_slots = dict(answer_signals.get("extracted_slots", {}) or {})
    slot_preferences = dict(answer_signals.get("slot_preferences", {}) or {})
    if slot not in extracted_slots:
        return None

    raw_answer = str((slot_preferences.get(slot, {}) or {}).get("raw_answer", "")).strip()
    if not raw_answer or len(raw_answer) > 8:
        return None

    if slot not in {"face_plan", "narration_type"}:
        return None

    value = extracted_slots.get(slot)
    return (
        f"제가 이해한 건 {slot_label(slot)}이(가) '{value}'라는 뜻이에요. "
        "맞으면 '네'라고 답해 주세요. 아니면 바로 수정해 주세요."
    )


async def _interpret_answer_with_llm(
    *,
    user_answer: str,
    target_slots: list[str],
    current_question: str | None,
    existing_extracted: dict[str, Any],
) -> dict[str, Any]:
    supported_slots = {
        "core_message",
        "product_problem",
        "product_proof",
        "cta_intent",
        "target_audience",
        "style_preference",
    }
    if not target_slots or any(slot not in supported_slots for slot in target_slots):
        return {}

    prompt_data = llm_client.load_prompt("answer_interpreter_prompt")
    schema = {
        "type": "object",
        "properties": {
            "extracted_slots": {"type": "object"},
            "confidence": {"type": "number"},
            "rationale": {"type": "string"},
        },
        "required": ["extracted_slots", "confidence", "rationale"],
    }
    try:
        response = await llm_client.generate_json_structured_async(
            system_instruction=prompt_data.get("system_instruction", ""),
            prompt=prompt_data.get("prompt_template", "").format(
                target_slots_dump=json.dumps(target_slots, ensure_ascii=False),
                current_question=str(current_question or ""),
                user_answer=str(user_answer or ""),
                existing_extracted_dump=json.dumps(existing_extracted or {}, ensure_ascii=False),
            ),
            schema=schema,
        )
        confidence = float(response.get("confidence", 0.0) or 0.0)
        extracted = {
            key: value for key, value in dict(response.get("extracted_slots", {}) or {}).items()
            if key in target_slots and str(value).strip()
        }
        if confidence < 0.7:
            return {}
        return _sanitize_interpreted_slots(extracted)
    except Exception as exc:
        logger.warning(f"[Workflow] 답변 LLM 해석을 건너뜁니다: {exc}")
        return {}


def _sanitize_interpreted_slots(extracted: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for key, value in (extracted or {}).items():
        text = str(value or "").strip()
        if not text:
            continue
        lowered = text.lower()
        if key == "core_message":
            if looks_like_promotional_proof(text) or looks_like_problem_statement(text) or looks_like_cta_intent(text):
                continue
        elif key == "product_problem":
            if not looks_like_problem_statement(text):
                continue
        elif key == "product_proof":
            if not (looks_like_promotional_proof(text) or any(char.isdigit() for char in text) or any(token in lowered for token in ("기능", "인증", "정품", "보증", "후기", "리뷰", "평점", "kc"))):
                continue
        elif key == "cta_intent":
            if not looks_like_cta_intent(text):
                continue
        sanitized[key] = text
    return sanitized


def _finalize_epic4_workflow(job_id: str, final_state: dict):
    logger.info(f"[{job_id}] 🎉 [Workflow] 대장정 종료. 결과물 DB 업로드 및 최종 콜백 전송 시작")

    if final_state.get("has_error"):
        error_msg = final_state.get("error_message", "알 수 없는 AI 생성 에러가 발생했습니다.")
        logger.error(f"[{job_id}] ❌ [Workflow] 파이프라인 에러 감지. 작업을 FAILED 처리합니다: {error_msg}")
        _publish_failed_status(job_id, f"❌ AI 생성 중 오류 발생: {error_msg}")
        return

    filming_guide_json = final_state.get("final_filming_guide", {})
    script_markdown = final_state.get("final_script", "")

    try:
        validate_generated_outputs(filming_guide_json, script_markdown)

        guide_path = os.path.join(settings.temp_dir, f"{job_id}_guide.json")
        script_path = os.path.join(settings.temp_dir, f"{job_id}_script.md")

        with open(guide_path, "w", encoding="utf-8") as f:
            json.dump(filming_guide_json, f, ensure_ascii=False, indent=2)

        with open(script_path, "w", encoding="utf-8") as f:
            f.write(script_markdown)

        guide_url = upload_to_supabase(
            guide_path,
            build_artifact_storage_key(job_id, "guide.json"),
        )
        script_url = upload_to_supabase(
            script_path,
            build_artifact_storage_key(job_id, "script.md"),
        )

        validate_final_artifacts(guide_path, guide_url, script_path, script_url)

        from src.utils.status_logger import status_logger
        status_logger.push_log(
            job_id,
            "COMPLETED",
            "🎊 AI 제작 에이전시의 모든 업무가 완료되었습니다! (결과물 다운로드 가능)",
            extra_data={
                "guideUrl": guide_url,
                "scriptUrl": script_url,
                "state_snapshot": {
                    "skeletonData": final_state.get("skeleton_data", {}),
                    "productInfo": final_state.get("product_info", {}),
                    "chatHistory": final_state.get("chat_history", []),
                    "missingGaps": final_state.get("missing_gaps", []),
                    "videoType": final_state.get("video_type"),
                    "videoAnalysisSummary": final_state.get("video_analysis_summary"),
                    "analysisEvidenceSummary": final_state.get("analysis_evidence_summary"),
                    "benchmarkDna": final_state.get("benchmark_dna", {}),
                    "candidateAngles": final_state.get("candidate_angles", []),
                    "creativeBrief": final_state.get("creative_brief", {}),
                    "creativeBriefReview": final_state.get("creative_brief_review", {}),
                    "productFacts": final_state.get("product_facts", {}),
                    "sessionMemory": final_state.get("session_memory", {}),
                    "longTermMemory": final_state.get("long_term_memory", {}),
                    "brandPersona": final_state.get("brand_persona", {}),
                    "planningMode": final_state.get("planning_mode"),
                    "claimSafetyReport": final_state.get("claim_safety_report", {}),
                    "personIdentityHint": final_state.get("person_identity_hint", {}),
                    "shotStrategy": final_state.get("shot_strategy", {}),
                    "decisionCards": final_state.get("decision_cards", []),
                    "openDecisions": final_state.get("open_decisions", []),
                    "isFinalConfirmDone": final_state.get("is_final_confirm_done", False),
                    "briefReviewDone": final_state.get("brief_review_done", False),
                    "briefReviewerDone": final_state.get("brief_reviewer_done", False),
                    "pendingConfirmation": final_state.get("pending_confirmation", {}),
                    "requiredSlots": final_state.get("required_slots", []),
                    "filledSlots": final_state.get("filled_slots", {}),
                    "slotPreferences": final_state.get("slot_preferences", {}),
                    "interviewPlan": final_state.get("interview_plan"),
                    "traceLog": list(final_state.get("trace_log", []))
                    + [
                        create_trace_entry(
                            "FINAL_ARTIFACTS",
                            guide_url=guide_url,
                            script_url=script_url,
                        )
                    ],
                    "guideUrl": guide_url,
                    "scriptUrl": script_url,
                    "finalFilmingGuide": filming_guide_json,
                    "finalScript": script_markdown,
                    "finalOutputReview": final_state.get("final_output_review"),
                    "generationReviewScore": final_state.get("generation_review_score", {}),
                },
            }
        )
        logger.info(f"[{job_id}] ✅ 백엔드 최종 완료 콜백(RabbitMQ) 갱신 발송 성공!")
    except Exception as e:
        logger.error(f"[{job_id}] 최종 결과물 업로드/검증 또는 완료 콜백 발송 실패: {e}")
        _publish_failed_status(job_id, f"❌ 최종 결과물 업로드 또는 검증에 실패했습니다: {e}")


def _publish_failed_status(job_id: str, error_message: str) -> None:
    try:
        from src.utils.status_logger import status_logger
        status_logger.push_log(job_id, "FAILED", error_message, extra_data={"state_snapshot": {}})
    except Exception as publish_error:
        logger.error(f"[{job_id}] FAILED 상태 발행조차 실패했습니다: {publish_error}")
        raise
