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
    build_creative_brief,
    create_trace_entry,
    is_brief_confirmation_answer,
    is_final_confirmation_answer,
    normalize_open_decisions,
)

from src.agent.graph_state import AgentState


def route_after_analysis(state: AgentState) -> Literal["interviewer", "generator"]:
    gaps = state.get("missing_gaps", [])
    open_decisions = normalize_open_decisions(state.get("open_decisions", []))
    chat_history = state.get("chat_history", [])
    is_final_confirm_done = state.get("is_final_confirm_done", False)
    brief_review_done = state.get("brief_review_done", False)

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
    prior_target_slots = list(state.get("current_target_slots", []))
    answer_signals = analyze_answer_signals(user_answer, prior_target_slots)
    extracted_slots = answer_signals["extracted_slots"]
    state["filled_slots"] = _merge_dicts(state.get("filled_slots", {}), extracted_slots)
    state["slot_preferences"] = _merge_dicts(state.get("slot_preferences", {}), answer_signals["slot_preferences"])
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
    if state.get("current_interview_mode") == "brief_review" and is_brief_confirmation_answer(user_answer):
        state["brief_review_done"] = True
    state["current_question"] = None
    state["current_question_id"] = None
    state["current_target_slots"] = []
    state["current_interview_mode"] = None
    if not prior_target_slots and is_final_confirmation_answer(user_answer):
        state["is_final_confirm_done"] = True

    await _execute_workflow(state)


async def _execute_workflow(state: AgentState) -> AgentState:
    job_id = state.get("job_id", "unknown")
    analyze_gap_node, interview_gap_node, review_creative_brief_node, generate_guide_node = _get_node_functions()

    analyzed_updates = await analyze_gap_node(state)
    state = _merge_state(state, analyzed_updates)

    next_node = route_after_analysis(state)
    logger.info(f"[{job_id}] 🔀 [Workflow] 다음 노드 결정: {next_node}")

    if next_node == "interviewer":
        interview_updates = await interview_gap_node(state)
        return _merge_state(state, interview_updates)

    reviewed_updates = await review_creative_brief_node(state)
    state = _merge_state(state, reviewed_updates)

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
        "is_final_confirm_done": False,
        "video_analysis_summary": None,
        "analysis_evidence_summary": None,
        "benchmark_dna": {},
        "candidate_angles": [],
        "creative_brief": {},
        "creative_brief_review": {},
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
    state["required_slots"] = list(_read_snapshot(state_snapshot, "requiredSlots", "required_slots", default=[]))
    state["filled_slots"] = dict(_read_snapshot(state_snapshot, "filledSlots", "filled_slots", default={}))
    state["slot_preferences"] = dict(_read_snapshot(state_snapshot, "slotPreferences", "slot_preferences", default={}))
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


def _read_snapshot(snapshot: dict, *keys: str, default=None):
    for key in keys:
        if key in snapshot:
            return snapshot[key]
    return default


def _get_node_functions():
    from src.agent.nodes.analyzer_node import analyze_gap_node
    from src.agent.nodes.brief_reviewer_node import review_creative_brief_node
    from src.agent.nodes.interviewer_node import interview_gap_node
    from src.agent.nodes.generator_node import generate_guide_node

    return analyze_gap_node, interview_gap_node, review_creative_brief_node, generate_guide_node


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
                    "openDecisions": final_state.get("open_decisions", []),
                    "isFinalConfirmDone": final_state.get("is_final_confirm_done", False),
                    "briefReviewDone": final_state.get("brief_review_done", False),
                    "briefReviewerDone": final_state.get("brief_reviewer_done", False),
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
