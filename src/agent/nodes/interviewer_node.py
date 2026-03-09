"""
Epic 4 Node: Interviewer Node (면접관 봇)
=======================================
Analyzer가 찾아낸 기획의 빈틈(Missing Gaps)을 바탕으로, 유저에게 실제로 던질
친절하고 전문적인 '질문 텍스트'를 생성합니다.

[고도화: Phase 기반 배치 인터뷰 v4]
- Phase 0 (조건부): video_type='미분류'인 경우 영상 목적 단독 질문
- Phase 1 (배치1): 기술(얼굴/나레이션/길이) + 타겟 시청자 질문
- Phase 2 (배치2): 콘텐츠 핵심 소구점(도메인 맞춤) + 레퍼런스 스타일 취향 질문
- Phase 3 (최종확인): 추가 내용 여부 마지막 확인
"""
from uuid import uuid4

from src.utils.status_logger import logger, status_logger
from src.agent.graph_state import AgentState
from src.agent.interview_slots import (
    build_interview_strategy_context,
    create_trace_entry,
    determine_question_slots,
    summarize_filled_slots,
)
from src.agent.llm_client import llm_client


async def interview_gap_node(state: AgentState) -> AgentState:
    """
    인터뷰 phase를 판단하여 적절한 질문 유형(단독/배치)을 생성합니다.
    """
    job_id = state.get("job_id", "unknown")
    gaps = state.get("missing_gaps", [])
    chat_history = state.get("chat_history", [])
    is_final_confirm_done = state.get("is_final_confirm_done", False)
    video_type = state.get("video_type", "미분류")
    is_batch_done = state.get("is_batch_done", False)
    is_content_batch_done = state.get("is_content_batch_done", False)
    face_appears_in_video = state.get("face_appears_in_video", False)
    required_slots = list(state.get("required_slots", []))
    filled_slots = dict(state.get("filled_slots", {}))
    skeleton_data = state.get("skeleton_data", {})
    benchmark_profile = skeleton_data.get("benchmark_profile", {})
    content_classification = skeleton_data.get("content_classification", {})

    # ---------------------------------------------------------------
    # 종료/스킵 조건
    # ---------------------------------------------------------------
    if not gaps or len(chat_history) >= 10 or is_final_confirm_done:
        logger.info(f"[{job_id}] 💬 [Interviewer Node] 인터뷰 종료 조건 충족. 질문 생략.")
        return {"current_question": None}

    # ---------------------------------------------------------------
    # Phase 판별
    # ---------------------------------------------------------------
    interview_mode, target_slots = determine_question_slots(
        video_type=video_type,
        required_slots=required_slots,
        filled_slots=filled_slots,
    )
    logger.info(f"[{job_id}] 💬 [Interviewer Node] {interview_mode} 질문 생성 target_slots={target_slots}")
    interview_strategy_context = build_interview_strategy_context(
        video_type=video_type,
        benchmark_profile=benchmark_profile,
        content_classification=content_classification,
        target_slots=target_slots,
    )

    # ---------------------------------------------------------------
    # 프롬프트 파일 로딩 및 질문 생성
    # ---------------------------------------------------------------
    prompt_data = llm_client.load_prompt("interviewer_prompt")
    system_instruction = prompt_data.get("system_instruction", "")

    if interview_mode == "phase0_purpose":
        prompt = prompt_data.get("phase0_template", "").strip()

    elif interview_mode == "phase1_batch":
        is_entertainment = (video_type == "엔터테인먼트")
        include_face = face_appears_in_video and not is_entertainment
        include_narration = not is_entertainment

        product_info = state.get("product_info", {})
        has_product_info = bool(product_info and any(v for v in product_info.values()))
        is_first_turn = len(chat_history) == 0

        prompt = prompt_data.get("phase1_batch_template", "").format(
            include_face=include_face,
            include_narration=include_narration,
            face_appears_in_video=face_appears_in_video,
            video_type=video_type,
            has_product_info=has_product_info,
            is_first_turn=is_first_turn,
            target_slots=", ".join(target_slots),
            filled_slots_summary=summarize_filled_slots(filled_slots),
            interview_strategy_context=interview_strategy_context,
        )
        
    elif interview_mode == "phase2_content":
        product_info = state.get("product_info", {})
        has_product_info = bool(product_info and any(v for v in product_info.values()))
        prompt = prompt_data.get("phase2_content_template", "").format(
            video_type=video_type,
            has_product_info=has_product_info,
            target_slots=", ".join(target_slots),
            filled_slots_summary=summarize_filled_slots(filled_slots),
            interview_strategy_context=interview_strategy_context,
        )

    else:
        prompt = prompt_data.get("phase3_template", "").strip()

    # LLM 호출
    try:
        question_text = await llm_client.generate_text_async(system_instruction, prompt)
        question_text = question_text.strip()
    except Exception as e:
        logger.error(f"[{job_id}] 질문 생성 실패: {e}")
        if interview_mode == "phase0_purpose":
            question_text = "어떤 종류의 숏츠 영상을 기획하고 계신가요?"
        elif interview_mode == "phase1_batch":
            question_text = "기획을 위해 몇 가지 여쭤볼게요 :) 몇 초짜리 숏츠를 목표로 하시나요? (15초~60초) 그리고 주로 어떤 분들이 보게 될까요?"
        elif interview_mode == "phase2_content":
            product_info = state.get("product_info", {})
            has_product_info = bool(product_info and any(v for v in product_info.values()))
            if video_type == "상품홍보" and not has_product_info:
                question_text = "기획을 위해 혹시 판매하실 상품의 이름과 상세페이지 URL을 알려주실 수 있을까요? 그리고 가장 강력한 소구점 1가지는 무엇인가요?"
            else:
                question_text = "이 영상의 가장 강력한 핵심 소구점은 무엇인가요? 그리고 참고하신 영상에서 살리거나 변형하고 싶은 스타일이 있다면 편하게 말씀해 주세요!"
        else:
            question_text = "네, 거의 다 됐어요! 영상에 더 강조하거나 추가하고 싶은 내용이 있으신가요? 없으시면 '없어요'라고 말씀해 주세요."

    logger.info(f"[{job_id}] 💬 [Interviewer Node] [{interview_mode}] 생성된 질문: {question_text}")
    question_id = str(uuid4())

    new_chat_history = list(chat_history)
    new_chat_history.append({"role": "assistant", "content": question_text})
    trace_entries = [
        create_trace_entry(
            "INTERVIEW_QUESTION",
            question_id=question_id,
            interview_mode=interview_mode,
            target_slots=target_slots,
            question=question_text,
            strategy_hint=interview_strategy_context.get("strategy_hint"),
        )
    ]

    # SSE Push
    status_logger.push_log(
        job_id=job_id,
        stage="INTERVIEW_PENDING",
        message=question_text,
        extra_data={
            "question": question_text,
            "state_snapshot": {
                "skeletonData": state.get("skeleton_data", {}),
                "productInfo": state.get("product_info", {}),
                "currentQuestion": question_text,
                "currentQuestionId": question_id,
                "currentTargetSlots": target_slots,
                "chatHistory": new_chat_history,
                "missingGaps": gaps,
                "faceAppearsInVideo": face_appears_in_video,
                "videoType": video_type,
                "benchmarkProfile": benchmark_profile,
                "analysisEvidenceSummary": state.get("analysis_evidence_summary"),
                "isBatchDone": interview_mode == "phase1_batch" or state.get("is_batch_done", False),
                "isContentBatchDone": interview_mode == "phase2_content" or state.get("is_content_batch_done", False),
                "isFinalConfirmDone": is_final_confirm_done,
                "requiredSlots": required_slots,
                "filledSlots": filled_slots,
                "interviewPlan": state.get("interview_plan"),
                "interviewStrategyContext": interview_strategy_context,
                "traceLog": list(state.get("trace_log", [])) + trace_entries,
            },
        },
    )
    logger.info(f"[{job_id}] ⏸️ [Interviewer Node] 유저 답변 대기 (interrupt_after).")

    # 상태 업데이트
    if interview_mode == "phase1_batch":
        return {
            "current_question": question_text,
            "current_question_id": question_id,
            "current_target_slots": target_slots,
            "chat_history": new_chat_history,
            "is_batch_done": True,
            "trace_log": trace_entries,
        }
    elif interview_mode == "phase2_content":
        return {
            "current_question": question_text,
            "current_question_id": question_id,
            "current_target_slots": target_slots,
            "chat_history": new_chat_history,
            "is_content_batch_done": True,
            "trace_log": trace_entries,
        }
    else:
        return {
            "current_question": question_text,
            "current_question_id": question_id,
            "current_target_slots": target_slots,
            "chat_history": new_chat_history,
            "trace_log": trace_entries,
        }
