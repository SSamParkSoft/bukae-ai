"""
Epic 4: Agent Workflow Orchestrator
===================================
GPU 서버 로컬 checkpoint를 신뢰할 수 없으므로, Spring이 전달한 snapshot을 기준으로
각 노드를 stateless 하게 실행합니다.
"""
import os
import json
import asyncio
import re
import time
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from src.utils.status_logger import logger, set_runtime_status_context
from src.utils.settings import settings
from src.utils.artifact_validation import validate_final_artifacts, validate_generated_outputs
from src.utils.storage_paths import build_artifact_storage_key
from src.utils.runtime_monitoring import start_span
from src.utils.control_logger import control_logger, control_heartbeat_guard
from src.pipeline.storage import upload_to_supabase
from src.agent.interview_slots import (
    analyze_answer_signals,
    build_decision_cards,
    build_creative_brief,
    count_substantive_interview_turns,
    create_trace_entry,
    determine_question_slots,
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
from src.agent.runtime_registry import mark_job_terminal

from src.agent.graph_state import AgentState

_NODE_EXECUTION_CONFIG = {
    "product_collector": {"route": "fast", "prompt_name": None},
    "analyzer": {"route": "quality", "prompt_name": "analyzer_prompt"},
    "delta_planner": {"route": "fast", "prompt_name": None},
    "claim_safety": {"route": "fast", "prompt_name": None},
    "identity_hint": {"route": "review", "prompt_name": None},
    "interviewer": {"route": "fast", "prompt_name": "interviewer_prompt"},
    "brief_reviewer": {"route": "quality", "prompt_name": "brief_reviewer_prompt"},
    "shot_strategist": {"route": "quality", "prompt_name": "shot_strategist_prompt"},
    "generator": {"route": "quality", "prompt_name": "generator_prompt"},
}
_MAX_INTERVIEW_TURNS = 10
_LLM_ONLY_SLOT_SET = {
    "product_name",
    "video_type",
    "core_message",
    "target_audience",
    "style_preference",
    "product_problem",
    "product_proof",
    "cta_intent",
}

_ALLOWED_VIDEO_TYPES = {
    "상품홍보",
    "개인브랜딩",
    "일상브이로그",
    "정보튜토리얼",
    "후기리뷰",
    "엔터테인먼트",
    "이벤트장소홍보",
    "미분류",
}

_ANSWER_CONFIRMATION_PATTERN = re.compile(
    r"제가 이해한 건\s+(.+?)이\(가\)\s+'([^']+)'\s*라는 뜻이에요\.",
)
_ANSWER_CONFIRMATION_SLOTS = (
    "product_name",
    "product_url",
    "core_message",
    "product_problem",
    "product_proof",
    "target_duration_sec",
    "target_audience",
    "narration_type",
    "face_plan",
    "style_preference",
    "cta_intent",
    "video_type",
)
_BARE_CONFIRMATION_REPLIES = {
    "네",
    "예",
    "응",
    "ㅇㅇ",
    "넵",
    "맞아",
    "맞아요",
    "좋아",
    "좋아요",
    "오케이",
    "okay",
    "ok",
    "yes",
    "y",
    "아니",
    "아니요",
    "아뇨",
    "노",
    "no",
    "n",
}


def route_after_analysis(state: AgentState) -> Literal["interviewer", "generator"]:
    gaps = state.get("missing_gaps", [])
    open_decisions = normalize_open_decisions(state.get("open_decisions", []))
    substantive_turns = count_substantive_interview_turns(state.get("trace_log", []))
    is_final_confirm_done = state.get("is_final_confirm_done", False)
    brief_review_done = state.get("brief_review_done", False)
    claim_safety_report = dict(state.get("claim_safety_report", {}) or {})

    if (
        claim_safety_report.get("status") == "clarify"
        and substantive_turns < _MAX_INTERVIEW_TURNS
        and not is_final_confirm_done
    ):
        return "interviewer"

    if (
        (open_decisions or (not brief_review_done and state.get("creative_brief")))
        and substantive_turns < _MAX_INTERVIEW_TURNS
        and not is_final_confirm_done
    ):
        return "interviewer"

    if gaps and substantive_turns < _MAX_INTERVIEW_TURNS and not is_final_confirm_done:
        return "interviewer"

    return "generator"


def start_agent_workflow(
    job_id: str,
    skeleton_data: dict,
    product_info: dict,
    state_version: int | None = None,
    command_version: int | None = None,
    workflow_version: str | None = None,
):
    asyncio.run(
        _start_agent_workflow_async(
            job_id,
            skeleton_data,
            product_info,
            state_version,
            command_version,
            workflow_version,
        )
    )


async def _start_agent_workflow_async(
    job_id: str,
    skeleton_data: dict,
    product_info: dict,
    state_version: int | None,
    command_version: int | None,
    workflow_version: str | None,
):
    logger.info(f"[{job_id}] 🌐 [Workflow] Stateless agent workflow 시작")
    initial_state = _build_initial_state(
        job_id,
        skeleton_data,
        product_info,
        state_version,
        command_version,
        workflow_version,
    )
    await _execute_workflow(initial_state)


def resume_agent_workflow(
    job_id: str,
    user_answer: str | None,
    state_snapshot: dict | None = None,
    state_version: int | None = None,
    command_version: int | None = None,
    workflow_version: str | None = None,
    *,
    trigger_type: str = "user_answer",
):
    asyncio.run(
        _resume_agent_workflow_async(
            job_id,
            user_answer,
            state_snapshot,
            state_version,
            command_version,
            workflow_version,
            trigger_type=trigger_type,
        )
    )


async def _resume_agent_workflow_async(
    job_id: str,
    user_answer: str | None,
    state_snapshot: dict | None,
    state_version: int | None = None,
    command_version: int | None | str = None,
    workflow_version: str | None = None,
    *,
    trigger_type: str = "user_answer",
):
    if isinstance(command_version, str) and workflow_version is None:
        workflow_version = command_version
        command_version = None
    logger.info(f"[{job_id}] ⏯️ [Workflow] Spring snapshot 기반 resume 시작")
    state = _hydrate_state(job_id, state_snapshot, state_version, command_version, workflow_version)
    if _is_terminal_state(state):
        mark_job_terminal(job_id, str(state.get("job_status") or _ensure_run_metadata(state).get("terminal_status") or "TERMINAL"))
        logger.info(f"[{job_id}] ⏹️ [Workflow] 이미 종료된 스냅샷입니다. 중복 resume 요청을 무시합니다.")
        return
    derived_interview_mode = _derive_interview_mode_from_question(str(state.get("current_question") or ""))
    if not state.get("current_interview_mode") and derived_interview_mode:
        state["current_interview_mode"] = derived_interview_mode
    chat_history = list(state.get("chat_history", []))
    if trigger_type == "user_answer" and user_answer is not None:
        chat_history.append({"role": "user", "content": str(user_answer)})
        state["chat_history"] = chat_history
    recovered_confirmation = _resolve_answer_confirmation_context(state)
    if recovered_confirmation:
        pending_confirmation = recovered_confirmation
        pending_slots = dict(pending_confirmation.get("slots", {}) or {})
        pending_preferences = dict(pending_confirmation.get("slot_preferences", {}) or {})
        confirmation_target_slots = [
            slot for slot in list(state.get("current_target_slots", []) or []) if slot
        ] or list(pending_slots.keys())
        normalized_answer = " ".join(str(user_answer or "").strip().split())
        corrected_answer_signals = None
        if (
            confirmation_target_slots
            and normalized_answer
            and (
                not is_confirmation_accept_answer(normalized_answer)
                and (normalized_answer.lower() not in _BARE_CONFIRMATION_REPLIES)
            )
        ):
            corrected_answer_signals = _build_answer_signals(
                answer=normalized_answer,
                target_slots=confirmation_target_slots,
                current_question=state.get("current_question"),
            )
            if _is_llm_only_slot_set(confirmation_target_slots):
                logger.info(
                    f"[{job_id}] 🧠 [Workflow] 자유서술 슬롯은 Flash-Lite 전용 해석으로 처리합니다: {confirmation_target_slots}"
                )
            if _should_prioritize_llm_answer_interpretation(confirmation_target_slots):
                llm_interpreted = await _interpret_answer_with_llm(
                    user_answer=normalized_answer,
                    target_slots=confirmation_target_slots,
                    current_question=state.get("current_question"),
                    existing_extracted=corrected_answer_signals["extracted_slots"],
                )
                if llm_interpreted:
                    corrected_answer_signals["extracted_slots"] = _merge_interpreted_slots(
                        corrected_answer_signals.get("extracted_slots", {}),
                        llm_interpreted,
                        prefer_interpreted=True,
                    )
                    corrected_answer_signals["slot_preferences"] = _merge_llm_slot_preferences(
                        corrected_answer_signals.get("slot_preferences", {}),
                        llm_interpreted,
                        raw_answer=normalized_answer,
                    )
            elif not corrected_answer_signals["extracted_slots"]:
                llm_interpreted = await _interpret_answer_with_llm(
                    user_answer=normalized_answer,
                    target_slots=confirmation_target_slots,
                    current_question=state.get("current_question"),
                    existing_extracted=corrected_answer_signals["extracted_slots"],
                )
                if llm_interpreted:
                    corrected_answer_signals["extracted_slots"] = _merge_interpreted_slots(
                        corrected_answer_signals.get("extracted_slots", {}),
                        llm_interpreted,
                        prefer_interpreted=False,
                    )
                    corrected_answer_signals["slot_preferences"] = _merge_llm_slot_preferences(
                        corrected_answer_signals.get("slot_preferences", {}),
                        llm_interpreted,
                        raw_answer=normalized_answer,
                    )
        if is_confirmation_accept_answer(normalized_answer):
            state["filled_slots"] = _merge_dicts(state.get("filled_slots", {}), pending_slots)
            state["slot_preferences"] = _merge_dicts(state.get("slot_preferences", {}), pending_preferences)
            _sync_state_from_extracted_slots(state, pending_slots)
            state["trace_log"] = list(state.get("trace_log", [])) + [
                create_trace_entry(
                    "INTERVIEW_CONFIRM_ACCEPTED",
                    question_id=state.get("current_question_id"),
                    confirmed_slots=pending_slots,
                    answer=str(normalized_answer),
                )
            ]
        elif corrected_answer_signals and corrected_answer_signals.get("extracted_slots"):
            corrected_confirmation_prompt = _build_answer_confirmation_question(
                confirmation_target_slots,
                corrected_answer_signals,
            )
            if corrected_confirmation_prompt:
                corrected_pending_confirmation = {
                    "slots": dict(corrected_answer_signals.get("extracted_slots", {}) or {}),
                    "slot_preferences": dict(corrected_answer_signals.get("slot_preferences", {}) or {}),
                }
                question_id = f"confirm-{state.get('current_question_id') or 'followup'}"
                state["pending_confirmation"] = corrected_pending_confirmation
                state["current_question"] = corrected_confirmation_prompt
                state["current_question_id"] = question_id
                state["current_target_slots"] = confirmation_target_slots
                state["current_interview_mode"] = "answer_confirm"
                chat_history.append({"role": "assistant", "content": corrected_confirmation_prompt})
                state["chat_history"] = chat_history
                state["trace_log"] = list(state.get("trace_log", [])) + [
                    create_trace_entry(
                        "INTERVIEW_CONFIRM_REQUESTED",
                        question_id=question_id,
                        target_slots=confirmation_target_slots,
                        answer=str(normalized_answer),
                        extracted_slots=corrected_pending_confirmation["slots"],
                    )
                ]
                from src.utils.status_logger import status_logger
                status_logger.push_log(
                    job_id=job_id,
                    stage="INTERVIEW_PENDING",
                    message=corrected_confirmation_prompt,
                    extra_data={
                        "question": corrected_confirmation_prompt,
                        "summary": "answer confirmation requested",
                        "state_snapshot": _build_state_snapshot(
                            {
                                **state,
                                "current_question": corrected_confirmation_prompt,
                                "current_question_id": question_id,
                                "current_target_slots": confirmation_target_slots,
                                "pending_confirmation": corrected_pending_confirmation,
                                "chat_history": chat_history,
                                "current_interview_mode": "answer_confirm",
                            },
                        ),
                    },
                )
                _publish_human_approval_required(
                    state,
                    reason="answer confirmation requested",
                )
                return
            state["filled_slots"] = _merge_dicts(
                state.get("filled_slots", {}),
                corrected_answer_signals.get("extracted_slots", {}),
            )
            state["slot_preferences"] = _merge_dicts(
                state.get("slot_preferences", {}),
                corrected_answer_signals.get("slot_preferences", {}),
            )
            _sync_state_from_extracted_slots(
                state,
                dict(corrected_answer_signals.get("extracted_slots", {}) or {}),
            )
            state["trace_log"] = list(state.get("trace_log", [])) + [
                create_trace_entry(
                    "INTERVIEW_CONFIRM_CORRECTED",
                    question_id=state.get("current_question_id"),
                    corrected_slots=dict(corrected_answer_signals.get("extracted_slots", {}) or {}),
                    answer=str(normalized_answer),
                )
            ]
        elif is_confirmation_reject_answer(normalized_answer):
            state["trace_log"] = list(state.get("trace_log", [])) + [
                create_trace_entry(
                    "INTERVIEW_CONFIRM_REJECTED",
                    question_id=state.get("current_question_id"),
                    rejected_slots=list(pending_slots.keys()),
                    answer=str(normalized_answer),
                )
            ]
        else:
            state["trace_log"] = list(state.get("trace_log", [])) + [
                create_trace_entry(
                    "INTERVIEW_CONFIRM_UNRESOLVED",
                    question_id=state.get("current_question_id"),
                    pending_slots=pending_slots,
                    answer=str(normalized_answer),
                )
            ]
        state["pending_confirmation"] = {}
        state["current_question"] = None
        state["current_question_id"] = None
        state["current_target_slots"] = []
        state["current_interview_mode"] = None
        await _execute_workflow(state)
        return
    if trigger_type != "user_answer":
        await _execute_workflow(
            state,
            resume_from_stage=_next_stage_after_checkpoint(state.get("last_checkpoint_stage")),
        )
        return
    prior_target_slots = _resolve_resume_target_slots(state)
    if prior_target_slots and not state.get("current_target_slots"):
        logger.info(f"[{job_id}] 🧩 [Workflow] 누락된 currentTargetSlots를 복원했습니다: {prior_target_slots}")
        state["current_target_slots"] = prior_target_slots
    answer_signals = _build_answer_signals(
        answer=user_answer or "",
        target_slots=prior_target_slots,
        current_question=state.get("current_question"),
    )
    if _is_llm_only_slot_set(prior_target_slots):
        logger.info(
            f"[{job_id}] 🧠 [Workflow] 자유서술 슬롯은 Flash-Lite 전용 해석으로 처리합니다: {prior_target_slots}"
        )
    if prior_target_slots and _should_prioritize_llm_answer_interpretation(prior_target_slots):
        llm_interpreted = await _interpret_answer_with_llm(
            user_answer=user_answer or "",
            target_slots=prior_target_slots,
            current_question=state.get("current_question"),
            existing_extracted=answer_signals["extracted_slots"],
        )
        if llm_interpreted:
            answer_signals["extracted_slots"] = _merge_interpreted_slots(
                answer_signals.get("extracted_slots", {}),
                llm_interpreted,
                prefer_interpreted=True,
            )
            answer_signals["slot_preferences"] = _merge_llm_slot_preferences(
                answer_signals.get("slot_preferences", {}),
                llm_interpreted,
                raw_answer=user_answer or "",
            )
    elif prior_target_slots and not answer_signals["extracted_slots"]:
        llm_interpreted = await _interpret_answer_with_llm(
            user_answer=user_answer or "",
            target_slots=prior_target_slots,
            current_question=state.get("current_question"),
            existing_extracted=answer_signals["extracted_slots"],
        )
        if llm_interpreted:
            answer_signals["extracted_slots"] = _merge_interpreted_slots(
                answer_signals.get("extracted_slots", {}),
                llm_interpreted,
                prefer_interpreted=False,
            )
            answer_signals["slot_preferences"] = _merge_llm_slot_preferences(
                answer_signals.get("slot_preferences", {}),
                llm_interpreted,
                raw_answer=user_answer or "",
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
                "summary": "answer confirmation requested",
                "state_snapshot": _build_state_snapshot(
                    {
                        **state,
                        "current_question": confirmation_prompt,
                        "current_question_id": question_id,
                        "current_target_slots": prior_target_slots,
                        "pending_confirmation": pending_confirmation,
                        "chat_history": chat_history,
                        "current_interview_mode": "answer_confirm",
                    },
                ),
            },
        )
        _publish_human_approval_required(
            state,
            reason="answer confirmation requested",
        )
        return
    state["filled_slots"] = _merge_dicts(state.get("filled_slots", {}), extracted_slots)
    state["slot_preferences"] = _merge_dicts(state.get("slot_preferences", {}), answer_signals["slot_preferences"])
    _sync_state_from_extracted_slots(state, extracted_slots)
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
    effective_interview_mode = str(state.get("current_interview_mode") or derived_interview_mode or "").strip()
    if effective_interview_mode == "claim_safety":
        resolved_report = resolve_claim_safety_answer(state.get("claim_safety_report"), user_answer or "")
        state["claim_safety_report"] = resolved_report
        state["trace_log"].append(
            create_trace_entry(
                "CLAIM_SAFETY_RESOLVED",
                status=resolved_report.get("status"),
                resolution=resolved_report.get("resolution"),
                risky_claims=resolved_report.get("risky_claims", []),
            )
        )
    if effective_interview_mode == "brief_review" and is_brief_confirmation_answer(user_answer or ""):
        state["brief_review_done"] = True
    state["current_question"] = None
    state["current_question_id"] = None
    state["current_target_slots"] = []
    state["pending_confirmation"] = {}
    state["current_interview_mode"] = None
    if effective_interview_mode == "phase3_confirm" and is_final_confirmation_answer(user_answer or ""):
        state["is_final_confirm_done"] = True

    await _execute_workflow(state)


async def _execute_workflow(state: AgentState, *, resume_from_stage: str | None = None) -> AgentState:
    job_id = state.get("job_id", "unknown")
    run_id = _ensure_run_metadata(state).get("run_id")
    command_version = _ensure_command_version(state)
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

    with control_heartbeat_guard(
        job_id=job_id,
        run_id=run_id,
        command_version=command_version,
        payload_supplier=lambda: _build_control_runtime_payload(state),
    ):
        _publish_control_event(
            state,
            event_type="RUN_STARTED",
            extra_data=_build_control_runtime_payload(state),
        )
        with start_span(
            "agent.workflow.execute",
            attributes={
                "agent.job_id": job_id,
                "agent.run_id": run_id,
                "agent.command_version": command_version,
                "agent.state_version": state.get("state_version"),
                "agent.workflow_version": state.get("workflow_version"),
            },
        ):
            collector_updates = _execute_node_sync(
                state,
                "product_collector",
                lambda current_state: collect_product_facts_node(current_state),
                route="fast",
                prompt_name=None,
            )
            state = _merge_state(state, collector_updates)
            state = _apply_product_facts_to_state(state)
            state = _refresh_memory_and_persona(state)
            _publish_checkpoint(state, "product_collector")

            is_resume_turn = bool(state.get("chat_history"))
            if resume_from_stage is None:
                if is_resume_turn:
                    analyzed_updates = _execute_node_sync(
                        state,
                        "delta_planner",
                        lambda current_state: delta_plan_node(current_state),
                        route="fast",
                        prompt_name=None,
                    )
                else:
                    analyzed_updates = await _execute_node_async(
                        state,
                        "analyzer",
                        lambda current_state: analyze_gap_node(current_state),
                        route="quality",
                        prompt_name="analyzer_prompt",
                    )
                state = _merge_state(state, analyzed_updates)
                state["planning_mode"] = "delta" if is_resume_turn else "full"
                _update_run_metadata(state, planning_mode=state["planning_mode"])
                _publish_checkpoint(state, "delta_planner" if is_resume_turn else "analyzer")
                collector_updates = _execute_node_sync(
                    state,
                    "product_collector",
                    lambda current_state: collect_product_facts_node(current_state),
                    route="fast",
                    prompt_name=None,
                )
                state = _merge_state(state, collector_updates)
                state = _apply_product_facts_to_state(state)
                state = _refresh_memory_and_persona(state)
                _publish_checkpoint(state, "product_collector")
                claim_updates = _execute_node_sync(
                    state,
                    "claim_safety",
                    lambda current_state: assess_claim_safety_node(current_state),
                    route="fast",
                    prompt_name=None,
                )
                state = _merge_state(state, claim_updates)
                _publish_checkpoint(state, "claim_safety")
                identity_updates = _execute_node_sync(
                    state,
                    "identity_hint",
                    lambda current_state: infer_person_identity_hint_node(current_state),
                    route="review",
                    prompt_name=None,
                )
                state = _merge_state(state, identity_updates)
                _publish_checkpoint(state, "identity_hint")
                state["fact_graph"] = _build_fact_graph(state)
                state["review_reports"] = _build_review_reports(state)

                next_node = route_after_analysis(state)
                logger.info(f"[{job_id}] 🔀 [Workflow] 다음 노드 결정: {next_node}")

                if next_node == "interviewer":
                    interview_updates = await _execute_node_async(
                        state,
                        "interviewer",
                        lambda current_state: interview_gap_node(current_state),
                        route="fast",
                        prompt_name="interviewer_prompt",
                    )
                    merged_state = _merge_state(state, interview_updates)
                    if merged_state.get("current_question"):
                        _publish_checkpoint(merged_state, "interviewer")
                        _publish_human_approval_required(
                            merged_state,
                            reason=str(merged_state.get("current_question") or "human approval required"),
                        )
                        return merged_state
                    logger.info(f"[{job_id}] 🔀 [Workflow] interviewer 질문 생략 -> 생성 단계로 계속 진행합니다.")
                    state = merged_state
            else:
                logger.info(f"[{job_id}] ♻️ checkpoint 기반 재개: {resume_from_stage}")

            if resume_from_stage in {None, "brief_reviewer"}:
                reviewed_updates = await _execute_node_async(
                    state,
                    "brief_reviewer",
                    lambda current_state: review_creative_brief_node(current_state),
                    route="quality",
                    prompt_name="brief_reviewer_prompt",
                )
                state = _merge_state(state, reviewed_updates)
                state["review_reports"] = _build_review_reports(state)
                _publish_checkpoint(state, "brief_reviewer")

            if resume_from_stage in {None, "brief_reviewer", "shot_strategist"}:
                shot_strategy_updates = await _execute_node_async(
                    state,
                    "shot_strategist",
                    lambda current_state: build_shot_strategy_node(current_state),
                    route="quality",
                    prompt_name="shot_strategist_prompt",
                )
                state = _merge_state(state, shot_strategy_updates)
                _publish_checkpoint(state, "shot_strategist")

            generated_updates = await _execute_node_async(
                state,
                "generator",
                lambda current_state: generate_guide_node(current_state),
                route="quality",
                prompt_name="generator_prompt",
            )
            state = _merge_state(state, generated_updates)
            state["fact_graph"] = _build_fact_graph(state)
            state["review_reports"] = _build_review_reports(state)
            _update_run_metadata(
                state,
                terminal_status="FAILED" if state.get("has_error") else "COMPLETED" if state.get("final_filming_guide") else None,
            )
            _publish_checkpoint(state, "generator")

            if state.get("final_filming_guide") or state.get("has_error"):
                _finalize_epic4_workflow(job_id, state)

            _publish_control_event(
                state,
                event_type="RUN_RELEASED",
                extra_data=_build_control_runtime_payload(state),
            )
            return state


def _build_initial_state(
    job_id: str,
    skeleton_data: dict,
    product_info: dict,
    state_version: int | None = None,
    command_version: int | None = None,
    workflow_version: str | None = None,
) -> AgentState:
    run_metadata = _initialize_run_metadata(
        job_id=job_id,
        state_version=state_version,
        command_version=command_version,
        workflow_version=workflow_version,
    )
    return {
        "job_id": job_id,
        "state_version": state_version,
        "command_version": command_version,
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
        "run_metadata": run_metadata,
        "fact_graph": {},
        "node_reports": [],
        "review_reports": [],
        "product_facts": {},
        "session_memory": {},
        "long_term_memory": _load_long_term_memory(product_info),
        "brand_persona": {},
        "planning_mode": None,
        "prompt_bundle_version": settings.prompt_bundle_version,
        "model_route_version": settings.model_route_version,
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
        "last_checkpoint_stage": None,
        "has_error": False,
        "error_message": None,
    }


def _hydrate_state(
    job_id: str,
    state_snapshot: dict | None,
    state_version: int | None = None,
    command_version: int | None | str = None,
    workflow_version: str | None = None,
) -> AgentState:
    if not state_snapshot:
        raise ValueError(f"[{job_id}] resume requires state_snapshot")

    if isinstance(command_version, str) and workflow_version is None:
        workflow_version = command_version
        command_version = None

    state = _build_initial_state(
        job_id,
        _read_snapshot(state_snapshot, "skeletonData", "skeleton_data", default={}),
        _read_snapshot(state_snapshot, "productInfo", "product_info", default={}),
        state_version if state_version is not None else _read_snapshot(state_snapshot, "stateVersion", "state_version"),
        command_version if command_version is not None else _read_snapshot(state_snapshot, "commandVersion", "command_version", "activeCommandVersion"),
        workflow_version if workflow_version is not None else _read_snapshot(state_snapshot, "workflowVersion", "workflow_version"),
    )
    state["command_version"] = command_version if command_version is not None else _read_snapshot(
        state_snapshot, "commandVersion", "command_version", "activeCommandVersion"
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
    state["run_metadata"] = dict(
        _read_snapshot(
            state_snapshot,
            "runMetadata",
            "run_metadata",
            default=state.get("run_metadata", {}),
        )
    )
    state["fact_graph"] = dict(
        _read_snapshot(state_snapshot, "factGraph", "fact_graph", default={})
    )
    state["node_reports"] = list(
        _read_snapshot(state_snapshot, "nodeReports", "node_reports", default=[])
    )
    state["review_reports"] = list(
        _read_snapshot(state_snapshot, "reviewReports", "review_reports", default=[])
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
    state["prompt_bundle_version"] = _read_snapshot(
        state_snapshot,
        "promptBundleVersion",
        "prompt_bundle_version",
        default=settings.prompt_bundle_version,
    )
    state["model_route_version"] = _read_snapshot(
        state_snapshot,
        "modelRouteVersion",
        "model_route_version",
        default=settings.model_route_version,
    )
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
    state["last_checkpoint_stage"] = _read_snapshot(
        state_snapshot, "lastCheckpointStage", "last_checkpoint_stage"
    )
    state["current_stage"] = _read_snapshot(state_snapshot, "currentStage", "current_stage")
    state["job_status"] = _read_snapshot(state_snapshot, "jobStatus", "job_status")
    state["guide_url"] = _read_snapshot(state_snapshot, "guideUrl", "guide_url")
    state["script_url"] = _read_snapshot(state_snapshot, "scriptUrl", "script_url")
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

    state["run_metadata"] = _ensure_run_metadata(state)
    state["fact_graph"] = dict(state.get("fact_graph", {}) or _build_fact_graph(state))
    state["review_reports"] = list(state.get("review_reports", []) or _build_review_reports(state))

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


def _is_terminal_state(state: AgentState) -> bool:
    run_metadata = dict(state.get("run_metadata", {}) or {})
    terminal_status = str(run_metadata.get("terminal_status", "")).strip().upper()
    if terminal_status in {"COMPLETED", "FAILED"}:
        return True
    job_status = str(state.get("job_status", "") or "").strip().upper()
    if job_status in {"COMPLETED", "FAILED"}:
        return True
    current_stage = str(state.get("current_stage", "") or "").strip().upper()
    if current_stage in {"COMPLETED", "FAILED"}:
        return True
    if state.get("has_error"):
        return True
    if state.get("guide_url") and state.get("script_url"):
        return True
    return bool(state.get("final_filming_guide") and state.get("final_script"))


def _merge_dicts(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base or {})
    merged.update({k: v for k, v in (incoming or {}).items() if v is not None})
    return merged


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _initialize_run_metadata(
    *,
    job_id: str,
    state_version: int | None,
    command_version: int | None,
    workflow_version: str | None,
) -> dict[str, Any]:
    now = _utc_now_iso()
    return {
        "run_id": str(uuid4()),
        "job_id": job_id,
        "state_version": state_version,
        "command_version": command_version,
        "workflow_version": workflow_version,
        "prompt_bundle_version": settings.prompt_bundle_version,
        "model_route_version": settings.model_route_version,
        "started_at": now,
        "updated_at": now,
        "ended_at": None,
        "terminal_status": None,
        "planning_mode": None,
    }


def _ensure_command_version(state: AgentState) -> int:
    command_version = state.get("command_version")
    if command_version is None:
        return 0
    return int(command_version)


def _ensure_run_metadata(state: AgentState) -> dict[str, Any]:
    existing = dict(state.get("run_metadata", {}) or {})
    if existing.get("run_id"):
        existing.setdefault("job_id", state.get("job_id"))
        existing["state_version"] = state.get("state_version")
        existing["command_version"] = _ensure_command_version(state)
        existing["workflow_version"] = state.get("workflow_version")
        existing.setdefault("prompt_bundle_version", state.get("prompt_bundle_version") or settings.prompt_bundle_version)
        existing.setdefault("model_route_version", state.get("model_route_version") or settings.model_route_version)
        existing["updated_at"] = _utc_now_iso()
        return existing
    return _initialize_run_metadata(
        job_id=state.get("job_id", "unknown"),
        state_version=state.get("state_version"),
        command_version=state.get("command_version"),
        workflow_version=state.get("workflow_version"),
    )


def _next_stage_after_checkpoint(last_checkpoint_stage: str | None) -> str | None:
    if not last_checkpoint_stage:
        return None
    return {
        "brief_reviewer": "shot_strategist",
        "shot_strategist": "generator",
        "generator": "generator",
    }.get(last_checkpoint_stage)


def _update_run_metadata(
    state: AgentState,
    *,
    terminal_status: str | None = None,
    planning_mode: str | None = None,
) -> None:
    run_metadata = _ensure_run_metadata(state)
    if terminal_status:
        run_metadata["terminal_status"] = terminal_status
        run_metadata["ended_at"] = _utc_now_iso()
    if planning_mode:
        run_metadata["planning_mode"] = planning_mode
    state["run_metadata"] = run_metadata


def _build_fact_graph(state: AgentState) -> dict[str, Any]:
    product_facts = dict(state.get("product_facts", {}) or {})
    benchmark_breakdown = dict(((state.get("skeleton_data", {}) or {}).get("benchmark_breakdown", {})) or {})
    benchmark_overview = dict(benchmark_breakdown.get("overview", {}) or {})
    benchmark_scenes = list(benchmark_breakdown.get("scenes", []) or [])
    return {
        "product": {
            "product_name": product_facts.get("product_name", ""),
            "reference_url": product_facts.get("reference_url", ""),
            "primary_benefits": list(product_facts.get("primary_benefits", []) or []),
            "proof_points": list(product_facts.get("proof_points", []) or []),
            "spec_points": list(product_facts.get("spec_points", []) or []),
            "price_points": list(product_facts.get("price_points", []) or []),
            "review_signals": list(product_facts.get("review_signals", []) or []),
            "target_audience_hint": product_facts.get("target_audience_hint", ""),
            "source_summary": product_facts.get("source_summary", ""),
        },
        "benchmark": {
            "core_summary": benchmark_overview.get("core_summary", ""),
            "hook_strategy": benchmark_overview.get("hook_strategy", ""),
            "scene_count": len(benchmark_scenes),
            "top_roles": [scene.get("scene_role", "") for scene in benchmark_scenes[:5] if scene.get("scene_role")],
        },
        "risk": {
            "claim_safety": dict(state.get("claim_safety_report", {}) or {}),
            "person_identity_hint": dict(state.get("person_identity_hint", {}) or {}),
        },
        "decisions": {
            "open_count": len([card for card in state.get("decision_cards", []) if card.get("status") != "confirmed"]),
            "confirmed_count": len([card for card in state.get("decision_cards", []) if card.get("status") == "confirmed"]),
            "pending_goals": [card.get("goal", "") for card in state.get("decision_cards", []) if card.get("status") != "confirmed"][:5],
        },
    }


def _build_review_reports(state: AgentState) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    creative_brief_review = dict(state.get("creative_brief_review", {}) or {})
    if creative_brief_review:
        reports.append(
            {
                "review_type": "brief",
                "status": "completed",
                "summary": creative_brief_review.get("final_angle", ""),
                "risk_checks": list(creative_brief_review.get("risk_checks", []) or []),
            }
        )
    final_output_review = dict(state.get("final_output_review", {}) or {})
    if final_output_review:
        reports.append(
            {
                "review_type": "output",
                "status": "completed",
                "summary": final_output_review.get("verdict", ""),
                "approved": bool(final_output_review.get("approved", False)),
                "scores": dict(state.get("generation_review_score", {}) or {}),
            }
        )
    claim_safety_report = dict(state.get("claim_safety_report", {}) or {})
    if claim_safety_report:
        reports.append(
            {
                "review_type": "claim_safety",
                "status": claim_safety_report.get("status", ""),
                "summary": claim_safety_report.get("reviewer_instruction", ""),
                "risk_level": claim_safety_report.get("risk_level", ""),
            }
        )
    return reports


def _build_state_snapshot(state: AgentState, *, extra_trace_entries: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    trace_log = list(state.get("trace_log", []))
    if extra_trace_entries:
        trace_log.extend(extra_trace_entries)
    return {
        "skeletonData": state.get("skeleton_data", {}),
        "productInfo": state.get("product_info", {}),
        "chatHistory": state.get("chat_history", []),
        "currentQuestion": state.get("current_question"),
        "currentQuestionId": state.get("current_question_id"),
        "currentTargetSlots": state.get("current_target_slots", []),
        "pendingConfirmation": state.get("pending_confirmation", {}),
        "missingGaps": state.get("missing_gaps", []),
        "faceAppearsInVideo": state.get("face_appears_in_video"),
        "videoType": state.get("video_type"),
        "videoAnalysisSummary": state.get("video_analysis_summary"),
        "analysisEvidenceSummary": state.get("analysis_evidence_summary"),
        "benchmarkDna": state.get("benchmark_dna", {}),
        "candidateAngles": state.get("candidate_angles", []),
        "creativeBrief": state.get("creative_brief", {}),
        "creativeBriefReview": state.get("creative_brief_review", {}),
        "runMetadata": state.get("run_metadata", {}),
        "commandVersion": _ensure_command_version(state),
        "factGraph": state.get("fact_graph", {}),
        "nodeReports": state.get("node_reports", []),
        "reviewReports": state.get("review_reports", []),
        "productFacts": state.get("product_facts", {}),
        "sessionMemory": state.get("session_memory", {}),
        "longTermMemory": state.get("long_term_memory", {}),
        "brandPersona": state.get("brand_persona", {}),
        "planningMode": state.get("planning_mode"),
        "promptBundleVersion": state.get("prompt_bundle_version"),
        "modelRouteVersion": state.get("model_route_version"),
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
        "currentInterviewMode": state.get("current_interview_mode"),
        "traceLog": trace_log,
        "isFinalConfirmDone": state.get("is_final_confirm_done", False),
        "finalFilmingGuide": state.get("final_filming_guide"),
        "finalScript": state.get("final_script"),
        "finalOutputReview": state.get("final_output_review", {}),
        "generationReviewScore": state.get("generation_review_score", {}),
        "lastCheckpointStage": state.get("last_checkpoint_stage"),
        "hasError": state.get("has_error", False),
        "errorMessage": state.get("error_message"),
    }


def _build_control_runtime_payload(state: AgentState) -> dict[str, Any]:
    run_metadata = _ensure_run_metadata(state)
    return {
        "run_id": run_metadata.get("run_id"),
        "state_version": state.get("state_version"),
        "workflow_version": state.get("workflow_version"),
        "planning_mode": state.get("planning_mode"),
        "lease_ttl_seconds": settings.control_lease_ttl_seconds,
        "last_checkpoint_stage": state.get("last_checkpoint_stage"),
        "summary": run_metadata.get("terminal_status", "workflow running"),
    }


def _publish_control_event(
    state: AgentState,
    *,
    event_type: str,
    extra_data: dict[str, Any] | None = None,
) -> None:
    run_metadata = _ensure_run_metadata(state)
    run_id = run_metadata.get("run_id")
    if not run_id:
        return

    try:
        control_logger.push_event(
            event_type=event_type,
            job_id=state.get("job_id", "unknown"),
            run_id=run_id,
            command_version=_ensure_command_version(state),
            extra_data=extra_data or {},
        )
    except Exception as exc:
        logger.warning(
            f"[{state.get('job_id', 'unknown')}] control event 발행을 건너뜁니다. "
            f"event_type={event_type}, reason={exc}"
        )


def _publish_checkpoint(state: AgentState, stage_name: str) -> None:
    state["last_checkpoint_stage"] = stage_name
    run_metadata = _ensure_run_metadata(state)
    run_metadata["updated_at"] = _utc_now_iso()
    state["run_metadata"] = run_metadata
    _publish_control_event(
        state,
        event_type="CHECKPOINT",
        extra_data={
            "state_version": state.get("state_version"),
            "workflow_version": state.get("workflow_version"),
            "planning_mode": state.get("planning_mode"),
            "lease_ttl_seconds": settings.control_lease_ttl_seconds,
            "last_checkpoint_stage": stage_name,
            "payload_ref": "state_snapshot",
            "summary": f"{stage_name} checkpoint",
            "state_snapshot": _build_state_snapshot(state),
        },
    )


def _publish_human_approval_required(
    state: AgentState,
    *,
    approval_type: str | None = None,
    reason: str | None = None,
) -> None:
    current_question = state.get("current_question")
    if not current_question:
        return

    _publish_control_event(
        state,
        event_type="HUMAN_APPROVAL_REQUIRED",
        extra_data={
            "node_name": approval_type or _derive_human_approval_type(state),
            "state_version": state.get("state_version"),
            "workflow_version": state.get("workflow_version"),
            "planning_mode": state.get("planning_mode"),
            "lease_ttl_seconds": settings.control_lease_ttl_seconds,
            "last_checkpoint_stage": state.get("last_checkpoint_stage"),
            "payload_ref": "state_snapshot",
            "summary": reason or str(current_question),
            "state_snapshot": _build_state_snapshot(state),
        },
    )


def _derive_human_approval_type(state: AgentState) -> str:
    mode = str(state.get("current_interview_mode") or "").strip()
    target_slots = list(state.get("current_target_slots", []) or [])
    primary_slot = str(target_slots[0]).strip() if target_slots else ""

    if mode == "claim_safety":
        return "claim_safety_clarification"
    if mode == "brief_review":
        return "brief_review_confirmation"
    if mode == "phase3_confirm":
        return "final_confirmation"
    if mode == "answer_confirm":
        return f"answer_confirmation.{primary_slot}" if primary_slot else "answer_confirmation"
    if mode in {"phase0_purpose", "phase1_product", "phase2_product_detail", "phase1_batch", "phase2_content"}:
        return f"slot_collection.{primary_slot}" if primary_slot else "slot_collection"
    return mode or "human_approval"


def _append_node_report(
    state: AgentState,
    *,
    node_name: str,
    status: str,
    route: str,
    prompt_name: str | None,
    latency_ms: int,
    attempt: int = 1,
    error_code: str | None = None,
) -> None:
    prompt_version = llm_client.resolve_prompt_version(prompt_name) if prompt_name else None
    model_name = llm_client._resolve_model_name(route=route)  # noqa: SLF001 - internal routing helper intentionally reused
    report = {
        "run_id": _ensure_run_metadata(state).get("run_id"),
        "command_version": _ensure_command_version(state),
        "node_name": node_name,
        "attempt": attempt,
        "route": route,
        "model_name": model_name,
        "prompt_name": prompt_name,
        "prompt_version": prompt_version,
        "latency_ms": latency_ms,
        "status": status,
        "error_code": error_code,
        "timestamp": _utc_now_iso(),
    }
    node_reports = list(state.get("node_reports", []) or [])
    node_reports.append(report)
    state["node_reports"] = node_reports
    run_metadata = _ensure_run_metadata(state)
    run_metadata["updated_at"] = _utc_now_iso()
    state["run_metadata"] = run_metadata
    event_type = "NODE_COMPLETED" if status == "completed" else "NODE_FAILED"
    _publish_control_event(
        state,
        event_type=event_type,
        extra_data={
            "node_name": node_name,
            "attempt": attempt,
            "node_status": status,
            "model_name": model_name,
            "prompt_version": prompt_version,
            "latency_ms": latency_ms,
            "error_code": error_code,
            "state_version": state.get("state_version"),
            "workflow_version": state.get("workflow_version"),
            "planning_mode": state.get("planning_mode"),
            "lease_ttl_seconds": settings.control_lease_ttl_seconds,
            "summary": f"{node_name} {status}",
        },
    )


async def _execute_node_async(
    state: AgentState,
    node_name: str,
    node_fn,
    *,
    route: str,
    prompt_name: str | None,
):
    start = time.perf_counter()
    model_name = llm_client._resolve_model_name(route=route)  # noqa: SLF001
    set_runtime_status_context(
        run_id=_ensure_run_metadata(state).get("run_id"),
        command_version=_ensure_command_version(state),
        node_name=node_name,
        attempt=1,
        prompt_bundle_version=state.get("prompt_bundle_version"),
        model_route_version=state.get("model_route_version"),
    )
    with start_span(
        f"agent.node.{node_name}",
        attributes={
            "agent.run_id": _ensure_run_metadata(state).get("run_id"),
            "agent.job_id": state.get("job_id"),
            "agent.node_name": node_name,
            "agent.model_route": route,
            "agent.model_name": model_name,
            "agent.prompt_name": prompt_name,
        },
    ):
        try:
            _publish_control_event(
                state,
                event_type="NODE_STARTED",
                extra_data={
                    "node_name": node_name,
                    "attempt": 1,
                    "node_status": "started",
                    "model_name": model_name,
                    "prompt_version": llm_client.resolve_prompt_version(prompt_name) if prompt_name else None,
                    "state_version": state.get("state_version"),
                    "workflow_version": state.get("workflow_version"),
                    "planning_mode": state.get("planning_mode"),
                    "lease_ttl_seconds": settings.control_lease_ttl_seconds,
                    "summary": f"{node_name} started",
                },
            )
            result = await node_fn(state)
            _append_node_report(
                state,
                node_name=node_name,
                status="completed",
                route=route,
                prompt_name=prompt_name,
                latency_ms=int((time.perf_counter() - start) * 1000),
            )
            return result
        except Exception as exc:
            _append_node_report(
                state,
                node_name=node_name,
                status="failed",
                route=route,
                prompt_name=prompt_name,
                latency_ms=int((time.perf_counter() - start) * 1000),
                error_code=exc.__class__.__name__,
            )
            raise


def _execute_node_sync(
    state: AgentState,
    node_name: str,
    node_fn,
    *,
    route: str,
    prompt_name: str | None,
):
    start = time.perf_counter()
    model_name = llm_client._resolve_model_name(route=route)  # noqa: SLF001
    set_runtime_status_context(
        run_id=_ensure_run_metadata(state).get("run_id"),
        command_version=_ensure_command_version(state),
        node_name=node_name,
        attempt=1,
        prompt_bundle_version=state.get("prompt_bundle_version"),
        model_route_version=state.get("model_route_version"),
    )
    with start_span(
        f"agent.node.{node_name}",
        attributes={
            "agent.run_id": _ensure_run_metadata(state).get("run_id"),
            "agent.job_id": state.get("job_id"),
            "agent.node_name": node_name,
            "agent.model_route": route,
            "agent.model_name": model_name,
            "agent.prompt_name": prompt_name,
        },
    ):
        try:
            _publish_control_event(
                state,
                event_type="NODE_STARTED",
                extra_data={
                    "node_name": node_name,
                    "attempt": 1,
                    "node_status": "started",
                    "model_name": model_name,
                    "prompt_version": llm_client.resolve_prompt_version(prompt_name) if prompt_name else None,
                    "state_version": state.get("state_version"),
                    "workflow_version": state.get("workflow_version"),
                    "planning_mode": state.get("planning_mode"),
                    "lease_ttl_seconds": settings.control_lease_ttl_seconds,
                    "summary": f"{node_name} started",
                },
            )
            result = node_fn(state)
            _append_node_report(
                state,
                node_name=node_name,
                status="completed",
                route=route,
                prompt_name=prompt_name,
                latency_ms=int((time.perf_counter() - start) * 1000),
            )
            return result
        except Exception as exc:
            _append_node_report(
                state,
                node_name=node_name,
                status="failed",
                route=route,
                prompt_name=prompt_name,
                latency_ms=int((time.perf_counter() - start) * 1000),
                error_code=exc.__class__.__name__,
            )
            raise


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


def _resolve_answer_confirmation_context(state: AgentState) -> dict[str, Any]:
    current_question = str(state.get("current_question") or "").strip()
    pending_confirmation = dict(state.get("pending_confirmation", {}) or {})
    pending_slots = dict(pending_confirmation.get("slots", {}) or {})
    if pending_slots:
        return pending_confirmation

    recovered_confirmation = _recover_pending_confirmation_from_question(
        current_question=current_question,
        target_slots=[slot for slot in list(state.get("current_target_slots", []) or []) if slot],
    )
    if not recovered_confirmation:
        return {}

    logger.info(
        f"[{state.get('job_id', 'unknown')}] 🧩 [Workflow] 누락된 pendingConfirmation을 현재 질문에서 복원했습니다: "
        f"{list(recovered_confirmation.get('slots', {}).keys())}"
    )
    return recovered_confirmation


def _recover_pending_confirmation_from_question(
    *,
    current_question: str,
    target_slots: list[str],
) -> dict[str, Any]:
    match = _ANSWER_CONFIRMATION_PATTERN.search(str(current_question or "").strip())
    if not match:
        return {}

    slot_label_text = str(match.group(1) or "").strip()
    raw_value = str(match.group(2) or "").strip()
    if not raw_value:
        return {}

    slot = target_slots[0] if len(target_slots) == 1 else None
    if slot is None:
        for candidate in _ANSWER_CONFIRMATION_SLOTS:
            if slot_label(candidate) == slot_label_text:
                slot = candidate
                break
    if not slot:
        return {}

    normalized_value = _normalize_interpreted_slot_value(slot, raw_value)
    if normalized_value is None:
        return {}

    return {
        "slots": {slot: normalized_value},
        "slot_preferences": {
            slot: {
                "decision_mode": "user_provided",
                "confidence": 0.95,
                "raw_answer": raw_value,
                "value": normalized_value,
            }
        },
    }


def _resolve_resume_target_slots(state: AgentState) -> list[str]:
    current_target_slots = [slot for slot in list(state.get("current_target_slots", []) or []) if slot]
    if current_target_slots:
        return current_target_slots

    current_question = str(state.get("current_question") or "")
    current_interview_mode = _derive_interview_mode_from_question(current_question) or str(state.get("current_interview_mode") or "").strip()
    derived_from_question = _derive_target_slots_from_question(current_question)
    if derived_from_question:
        return derived_from_question

    slot_collection_modes = {"phase0_purpose", "phase1_product", "phase2_product_detail", "phase1_batch", "phase2_content"}
    if current_interview_mode in {"claim_safety", "brief_review", "phase3_confirm", "answer_confirm"}:
        return []
    if current_interview_mode not in slot_collection_modes:
        return []

    derived_mode, derived_slots = determine_question_slots(
        video_type=state.get("video_type", "미분류"),
        required_slots=list(state.get("required_slots", []) or []),
        filled_slots=dict(state.get("filled_slots", {}) or {}),
    )
    if current_interview_mode and derived_mode != current_interview_mode:
        logger.info(
            f"[{state.get('job_id', 'unknown')}] 🧩 [Workflow] resume target slot 재계산 결과가 mode와 달라 복원을 건너뜁니다. "
            f"current_mode={current_interview_mode}, derived_mode={derived_mode}"
        )
        return []
    return derived_slots


def _derive_target_slots_from_question(current_question: str) -> list[str]:
    normalized = " ".join(str(current_question or "").strip().split())
    lowered = normalized.lower()
    if not normalized:
        return []
    if _derive_interview_mode_from_question(normalized) in {"brief_review", "phase3_confirm", "answer_confirm", "claim_safety"}:
        return []

    question_slot_rules = (
        (("어떤 유형의 영상을 만들고 싶은지", "상품 홍보, 브이로그, 리뷰", "이번엔 어떤 유형의 영상을 만들 건지"), ["video_type"]),
        (("핵심 메시지", "한 문장으로 무엇을 말해야", "머리에 남겨야 할 핵심 메시지"), ["core_message"]),
        (("얼굴이 나와도 괜찮은지", "얼굴 노출 여부", "얼굴 노출 방식"), ["face_plan"]),
        (("직접 녹음", "ai 보이스", "ai tts", "나레이션 방식"), ["narration_type"]),
        (("몇 초 길이", "초 단위", "원하는 길이"), ["target_duration_sec"]),
        (("타겟 시청자", "누가 봐야", "어떤 시청자"), ["target_audience"]),
    )
    for fragments, slots in question_slot_rules:
        if any(fragment in normalized or fragment in lowered for fragment in fragments):
            return list(slots)
    return []


def _normalize_legacy_phase0_answer(answer_signals: dict[str, Any], target_slots: list[str]) -> dict[str, Any]:
    if target_slots != ["video_type"]:
        return answer_signals

    extracted_slots = dict(answer_signals.get("extracted_slots", {}) or {})
    slot_preferences = dict(answer_signals.get("slot_preferences", {}) or {})
    legacy_value = str(extracted_slots.get("video_type") or "").strip()
    if not legacy_value or legacy_value in _ALLOWED_VIDEO_TYPES:
        return answer_signals

    style_preference = slot_preferences.get("style_preference")
    if not style_preference:
        legacy_preference = dict(slot_preferences.get("video_type", {}) or {})
        if legacy_preference:
            slot_preferences["style_preference"] = {
                **legacy_preference,
                "value": legacy_value,
            }
        else:
            slot_preferences["style_preference"] = {
                "decision_mode": "user_provided",
                "confidence": 0.95,
                "raw_answer": legacy_value,
                "value": legacy_value,
            }

    extracted_slots.pop("video_type", None)
    extracted_slots.setdefault("style_preference", legacy_value)
    slot_preferences.pop("video_type", None)

    normalized = dict(answer_signals)
    normalized["extracted_slots"] = extracted_slots
    normalized["slot_preferences"] = slot_preferences
    normalized["delegated_slots"] = [
        slot for slot, meta in slot_preferences.items()
        if (meta or {}).get("decision_mode") == "agent_suggested"
    ]
    return normalized


def _derive_interview_mode_from_question(current_question: str) -> str:
    normalized = " ".join(str(current_question or "").strip().split())
    lowered = normalized.lower()
    if not normalized:
        return ""
    if _ANSWER_CONFIRMATION_PATTERN.search(normalized):
        return "answer_confirm"
    if "실제 기능인지" in normalized and "콘셉트인지" in normalized:
        return "claim_safety"
    if "맞으면 '이대로 진행'" in normalized or "맞으면 '이대로 진행'이라고 답해 주세요" in normalized:
        return "brief_review"
    if (
        ("꼭 넣고 싶은 내용" in normalized and ("없으면 '없어요'" in normalized or "충분해요" in normalized))
        or "추가로 더 강조할 내용이 있나요" in normalized
    ):
        return "phase3_confirm"
    if any(fragment in normalized or fragment in lowered for fragment in ("어떤 유형의 영상을 만들고 싶은지", "상품 홍보, 브이로그, 리뷰")):
        return "phase0_purpose"
    return ""


def _should_prioritize_llm_answer_interpretation(target_slots: list[str]) -> bool:
    return _is_llm_only_slot_set(target_slots)


def _is_llm_only_slot_set(target_slots: list[str]) -> bool:
    return bool(target_slots) and all(slot in _LLM_ONLY_SLOT_SET for slot in target_slots)


def _build_answer_signals(
    *,
    answer: str,
    target_slots: list[str],
    current_question: str | None,
) -> dict[str, Any]:
    if _is_llm_only_slot_set(target_slots):
        return {
            "extracted_slots": {},
            "slot_preferences": {},
            "delegated_slots": [],
        }
    answer_signals = analyze_answer_signals(answer, target_slots)
    return _normalize_legacy_phase0_answer(answer_signals, target_slots)


def _merge_interpreted_slots(
    parsed_slots: dict[str, Any],
    interpreted_slots: dict[str, Any],
    *,
    prefer_interpreted: bool,
) -> dict[str, Any]:
    if not prefer_interpreted:
        return _merge_dicts(parsed_slots, interpreted_slots)
    merged = dict(parsed_slots or {})
    for key, value in dict(interpreted_slots or {}).items():
        if value is not None and str(value).strip():
            merged[key] = value
    return merged


def _merge_llm_slot_preferences(
    slot_preferences: dict[str, Any],
    interpreted_slots: dict[str, Any],
    *,
    raw_answer: str,
) -> dict[str, Any]:
    merged = dict(slot_preferences or {})
    for key, value in dict(interpreted_slots or {}).items():
        if key not in merged and value is not None and str(value).strip():
            merged[key] = {
                "decision_mode": "user_provided",
                "confidence": 0.88,
                "raw_answer": str(raw_answer or "").strip(),
                "value": value,
            }
    return merged


def _sync_state_from_extracted_slots(state: AgentState, extracted_slots: dict[str, Any]) -> None:
    video_type = str((extracted_slots or {}).get("video_type") or "").strip()
    if video_type in _ALLOWED_VIDEO_TYPES:
        state["video_type"] = video_type


async def _interpret_answer_with_llm(
    *,
    user_answer: str,
    target_slots: list[str],
    current_question: str | None,
    existing_extracted: dict[str, Any],
) -> dict[str, Any]:
    if target_slots == ["video_type"]:
        return await _classify_video_type_with_llm(
            user_answer=user_answer,
            current_question=current_question,
        )

    supported_slots = {
        "product_name",
        "video_type",
        "core_message",
        "product_problem",
        "product_proof",
        "cta_intent",
        "target_audience",
        "target_duration_sec",
        "style_preference",
        "narration_type",
        "face_plan",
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
            route="fast",
        )
        confidence = float(response.get("confidence", 0.0) or 0.0)
        raw_extracted = _canonicalize_interpreted_slot_keys(
            dict(response.get("extracted_slots", {}) or {})
        )
        extracted = {
            key: value for key, value in raw_extracted.items()
            if key in target_slots and str(value).strip()
        }
        min_confidence = _min_llm_confidence_for_slots(target_slots)
        if confidence < min_confidence:
            logger.info(
                "[Workflow] 답변 LLM 해석을 confidence 부족으로 무시합니다: "
                f"target_slots={target_slots}, confidence={confidence:.2f}, "
                f"min_confidence={min_confidence:.2f}, extracted={extracted or '-'}"
            )
            return {}
        sanitized = _sanitize_interpreted_slots(extracted)
        if not sanitized and extracted:
            logger.info(
                "[Workflow] 답변 LLM 해석 결과가 정규화 과정에서 비워졌습니다: "
                f"target_slots={target_slots}, extracted={extracted}"
            )
        elif sanitized:
            logger.info(
                "[Workflow] 답변 LLM 해석 성공: "
                f"target_slots={target_slots}, confidence={confidence:.2f}, sanitized={sanitized}"
            )
        return sanitized
    except Exception as exc:
        logger.warning(f"[Workflow] 답변 LLM 해석을 건너뜁니다: {exc}")
        return {}


async def _classify_video_type_with_llm(
    *,
    user_answer: str,
    current_question: str | None,
) -> dict[str, Any]:
    schema = {
        "type": "object",
        "properties": {
            "video_type": {
                "type": "string",
                "enum": [
                    "상품홍보",
                    "개인브랜딩",
                    "일상브이로그",
                    "정보튜토리얼",
                    "후기리뷰",
                    "엔터테인먼트",
                    "이벤트장소홍보",
                    "미분류",
                ],
            },
            "confidence": {"type": "number"},
            "rationale": {"type": "string"},
        },
        "required": ["video_type", "confidence", "rationale"],
    }
    prompt = (
        "너는 숏폼 제작 인터뷰의 첫 질문 답변을 분류하는 분류기다.\n"
        "유저가 만들고 싶은 영상 유형을 아래 라벨 중 하나로 반드시 고른다.\n"
        "가능한 라벨: 상품홍보, 개인브랜딩, 일상브이로그, 정보튜토리얼, 후기리뷰, 엔터테인먼트, 이벤트장소홍보, 미분류\n"
        "규칙:\n"
        "- '상품 홍보', '홍보 영상', '광고', '내 상품', '제품 소개', '팔고 싶어'는 상품홍보\n"
        "- '브이로그', '일상', '하루', '데일리'는 일상브이로그\n"
        "- '리뷰', '후기', '써봤는데'는 후기리뷰\n"
        "- '정보', '방법', '가이드', '설명', '튜토리얼'은 정보튜토리얼\n"
        "- '브랜딩', '자기소개', '회사 소개', '포트폴리오'는 개인브랜딩\n"
        "- '웃긴', '예능', '밈', '재미'는 엔터테인먼트\n"
        "- '행사', '매장', '공간', '장소', '오픈'은 이벤트장소홍보\n"
        "- 정말 불가능할 때만 미분류를 고른다.\n"
        "- confidence는 참고용이며 낮아도 가장 가까운 라벨은 반드시 고른다.\n\n"
        f"직전 질문:\n{str(current_question or '')}\n\n"
        f"유저 답변:\n{str(user_answer or '')}\n"
    )
    try:
        response = await llm_client.generate_json_structured_async(
            system_instruction="짧은 한국어 답변을 영상 유형 라벨 하나로 분류한다.",
            prompt=prompt,
            schema=schema,
            route="fast",
        )
        video_type = _normalize_interpreted_slot_value("video_type", response.get("video_type"))
        confidence = float(response.get("confidence", 0.0) or 0.0)
        if video_type and video_type != "미분류":
            logger.info(
                "[Workflow] video_type 분류 성공: "
                f"confidence={confidence:.2f}, video_type={video_type}, "
                f"rationale={str(response.get('rationale') or '').strip()}"
            )
            return {"video_type": video_type}
        logger.info(
            "[Workflow] video_type 분류를 유지하지 않습니다: "
            f"confidence={confidence:.2f}, raw_video_type={response.get('video_type')}, "
            f"rationale={str(response.get('rationale') or '').strip()}"
        )
        return {}
    except Exception as exc:
        logger.warning(f"[Workflow] video_type 전용 LLM 분류를 건너뜁니다: {exc}")
        return {}


def _canonicalize_interpreted_slot_keys(extracted: dict[str, Any]) -> dict[str, Any]:
    alias_map = {
        "videoType": "video_type",
        "productName": "product_name",
        "productProblem": "product_problem",
        "productProof": "product_proof",
        "ctaIntent": "cta_intent",
        "targetAudience": "target_audience",
        "targetDurationSec": "target_duration_sec",
        "stylePreference": "style_preference",
        "narrationType": "narration_type",
        "facePlan": "face_plan",
    }
    normalized: dict[str, Any] = {}
    for key, value in dict(extracted or {}).items():
        normalized[alias_map.get(str(key), str(key))] = value
    return normalized


def _min_llm_confidence_for_slots(target_slots: list[str]) -> float:
    slot_set = set(target_slots or [])
    if slot_set.intersection({"narration_type", "face_plan"}):
        return 0.8
    if slot_set.intersection({"video_type", "product_name"}):
        return 0.55
    return 0.65


def _sanitize_interpreted_slots(extracted: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for key, value in (extracted or {}).items():
        normalized_value = _normalize_interpreted_slot_value(key, value)
        if normalized_value is not None:
            sanitized[key] = normalized_value
    return sanitized


def _normalize_interpreted_slot_value(key: str, value: Any) -> Any | None:
    text = str(value or "").strip()
    if not text:
        return None

    lowered = text.lower()
    normalized_ascii = lowered.replace("_", " ").replace("-", " ")

    if key == "core_message":
        if (
            looks_like_promotional_proof(text)
            or looks_like_problem_statement(text)
            or looks_like_cta_intent(text)
            or is_brief_confirmation_answer(text)
            or is_final_confirmation_answer(text)
        ):
            return None
        return text
    if key == "product_name":
        cleaned = re.sub(r"(?:라고|이라도|이라고|라서|인데|입니다|이에요|예요|이야|야)\b.*$", "", text).strip(" ,.!?~")
        cleaned = re.sub(r"^(?:내|저희|우리)\s+", "", cleaned).strip()
        if not cleaned or is_brief_confirmation_answer(cleaned) or is_final_confirmation_answer(cleaned):
            return None
        if len(cleaned) <= 1:
            return None
        return cleaned
    if key == "video_type":
        if text in _ALLOWED_VIDEO_TYPES:
            return text
        if any(keyword in lowered for keyword in ("홍보", "광고", "프로모션", "판매")):
            return "상품홍보"
        if any(keyword in lowered for keyword in ("브이로그", "vlog")):
            return "일상브이로그"
        if any(keyword in lowered for keyword in ("리뷰", "후기")):
            return "후기리뷰"
        if any(keyword in lowered for keyword in ("튜토리얼", "정보", "가이드", "방법", "설명")):
            return "정보튜토리얼"
        if any(keyword in lowered for keyword in ("브랜딩", "자기소개", "포트폴리오")):
            return "개인브랜딩"
        if any(keyword in lowered for keyword in ("예능", "재미", "밈", "웃긴", "엔터")):
            return "엔터테인먼트"
        if any(keyword in lowered for keyword in ("행사", "이벤트", "장소", "매장")):
            return "이벤트장소홍보"
        return None
    if key == "product_problem":
        return text if looks_like_problem_statement(text) else None
    if key == "product_proof":
        if looks_like_promotional_proof(text) or any(char.isdigit() for char in text) or any(
            token in lowered for token in ("기능", "인증", "정품", "보증", "후기", "리뷰", "평점", "kc")
        ):
            return text
        return None
    if key == "cta_intent":
        return text if looks_like_cta_intent(text) else None
    if key == "target_duration_sec":
        try:
            if isinstance(value, (int, float)) or text.isdigit():
                return max(15, min(60, int(float(value))))
        except (TypeError, ValueError):
            return None
        duration_value = _extract_duration_from_text(text)
        if duration_value is not None:
            return duration_value
        return None
    if key == "narration_type":
        if text == "AI_TTS" or any(
            keyword in normalized_ascii for keyword in ("tts", "ai 보이스", "ai voice", "ai 목소리", "ai목소리", "보이스", "ai tts")
        ):
            return "AI_TTS"
        if text == "직접녹음" or any(
            keyword in text for keyword in ("직접", "녹음", "제 목소리", "내 목소리", "제가 말", "직접 말", "self")
        ):
            return "직접녹음"
        return None
    if key == "face_plan":
        if text in {"얼굴 노출", "얼굴 미노출"}:
            return text
        if any(keyword in normalized_ascii for keyword in ("no", "hide face")) or any(
            keyword in text for keyword in ("안 보여", "안보여", "안 나와", "안나와", "미노출", "노출 안", "안 비출")
        ):
            return "얼굴 미노출"
        if any(keyword in normalized_ascii for keyword in ("yes", "show face")) or any(
            keyword in text for keyword in ("보여", "출연", "등장", "나와", "나올", "보일")
        ):
            return "얼굴 노출"
        return None
    if key == "target_audience":
        if is_brief_confirmation_answer(text) or is_final_confirmation_answer(text):
            return None
        if re.fullmatch(r"\d+[가-힣]+", text) and "대" not in text and "세" not in text:
            return None
        return text
    if key == "style_preference":
        return None if is_brief_confirmation_answer(text) else text
    return text


def _extract_duration_from_text(text: str) -> int | None:
    normalized = " ".join(str(text or "").strip().split()).lower()
    explicit_match = re.search(
        r"(\d{1,3})\s*(?:~|-|에서|내외)?\s*(\d{1,3})?\s*초(?:\s*(?:정도|쯤|내외))?(?:로|로해|로 해|으로)?",
        normalized,
    )
    if explicit_match:
        first_value = int(explicit_match.group(1))
        second_value = int(explicit_match.group(2)) if explicit_match.group(2) else first_value
        return max(15, min(60, int(round((first_value + second_value) / 2))))
    return None


def _finalize_epic4_workflow(job_id: str, final_state: dict):
    logger.info(f"[{job_id}] 🎉 [Workflow] 대장정 종료. 결과물 DB 업로드 및 최종 콜백 전송 시작")

    if final_state.get("has_error"):
        error_msg = final_state.get("error_message", "알 수 없는 AI 생성 에러가 발생했습니다.")
        _update_run_metadata(final_state, terminal_status="FAILED")
        mark_job_terminal(job_id, "FAILED")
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
        mark_job_terminal(job_id, "COMPLETED")

        from src.utils.status_logger import status_logger
        status_logger.push_log(
            job_id,
            "COMPLETED",
            "🎊 AI 제작 에이전시의 모든 업무가 완료되었습니다! (결과물 다운로드 가능)",
            extra_data={
                "guideUrl": guide_url,
                "scriptUrl": script_url,
                "summary": "workflow completed",
                "state_snapshot": _build_state_snapshot(
                    {
                        **final_state,
                        "final_filming_guide": filming_guide_json,
                        "final_script": script_markdown,
                    },
                    extra_trace_entries=[
                        create_trace_entry(
                            "FINAL_ARTIFACTS",
                            guide_url=guide_url,
                            script_url=script_url,
                        )
                    ],
                ),
            }
        )
        logger.info(f"[{job_id}] ✅ 백엔드 최종 완료 콜백(RabbitMQ) 갱신 발송 성공!")
    except Exception as e:
        _update_run_metadata(final_state, terminal_status="FAILED")
        mark_job_terminal(job_id, "FAILED")
        logger.error(f"[{job_id}] 최종 결과물 업로드/검증 또는 완료 콜백 발송 실패: {e}")
        _publish_failed_status(job_id, f"❌ 최종 결과물 업로드 또는 검증에 실패했습니다: {e}")


def _publish_failed_status(job_id: str, error_message: str) -> None:
    try:
        from src.utils.status_logger import status_logger
        mark_job_terminal(job_id, "FAILED")
        status_logger.push_log(job_id, "FAILED", error_message, extra_data={"summary": "workflow failed", "state_snapshot": {}})
    except Exception as publish_error:
        logger.error(f"[{job_id}] FAILED 상태 발행조차 실패했습니다: {publish_error}")
        raise
