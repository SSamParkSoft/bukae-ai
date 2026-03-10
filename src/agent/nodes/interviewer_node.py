"""
Epic 4 Node: Interviewer Node (면접관 봇)
=======================================
Analyzer가 찾아낸 기획의 빈틈(Missing Gaps)을 바탕으로, 유저에게 실제로 던질
친절하고 전문적인 '질문 텍스트'를 생성합니다.

[고도화: Phase 기반 배치 인터뷰 v4]
- Phase 0 (조건부): video_type='미분류'인 경우 영상 목적 단독 질문
- Phase 1 Product: 상품홍보에서 상품명/링크/핵심 장점 먼저 확보
- Phase 1 (배치1): 기술(얼굴/나레이션/길이) + 타겟 시청자 질문
- Phase 2 Product: 상품홍보에서 해결 문제/신뢰 근거/CTA 확보
- Phase 2 (배치2): 레퍼런스 스타일 취향 질문
- Phase 3 (최종확인): 추가 내용 여부 마지막 확인
"""
from uuid import uuid4

from src.utils.status_logger import logger, status_logger
from src.agent.graph_state import AgentState
from src.agent.interview_slots import (
    build_interview_strategy_context,
    create_trace_entry,
    determine_question_slots,
    normalize_open_decisions,
    summarize_creative_brief,
    summarize_filled_slots,
)
from src.agent.llm_client import llm_client

_PHASE3_CONFIRM_QUESTION = (
    "거의 다 왔어요. 마지막으로 꼭 넣고 싶은 내용이 있나요? "
    "없으면 '없어요'나 '충분해요'라고 답해 주세요."
)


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
    creative_brief = dict(state.get("creative_brief", {}))
    benchmark_dna = dict(state.get("benchmark_dna", {}))
    candidate_angles = list(state.get("candidate_angles", []))
    open_decisions = normalize_open_decisions(state.get("open_decisions", []))
    slot_preferences = dict(state.get("slot_preferences", {}))
    brief_review_done = state.get("brief_review_done", False)

    # ---------------------------------------------------------------
    # 종료/스킵 조건
    # ---------------------------------------------------------------
    if not gaps or len(chat_history) >= 10 or is_final_confirm_done:
        logger.info(f"[{job_id}] 💬 [Interviewer Node] 인터뷰 종료 조건 충족. 질문 생략.")
        return {"current_question": None}

    # ---------------------------------------------------------------
    # Phase 판별
    # ---------------------------------------------------------------
    interview_mode, target_slots = _determine_dialogue_step(
        video_type=video_type,
        required_slots=required_slots,
        filled_slots=filled_slots,
        open_decisions=open_decisions,
        creative_brief=creative_brief,
        brief_review_done=brief_review_done,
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
        product_info = state.get("product_info", {})
        has_product_info = bool(product_info and any(v for v in product_info.values()))
        is_first_turn = len(chat_history) == 0
        question_text = _build_phase1_batch_question(
            video_type=video_type,
            has_product_info=has_product_info,
            is_first_turn=is_first_turn,
            target_slots=target_slots,
        )
        prompt = None

    elif interview_mode == "phase1_product":
        question_text = _build_phase1_product_question()
        prompt = None

    elif interview_mode == "phase2_product_detail":
        question_text = _build_phase2_product_detail_question()
        prompt = None
        
    elif interview_mode == "phase2_content":
        product_info = state.get("product_info", {})
        has_product_info = bool(product_info and any(v for v in product_info.values()))
        prompt = prompt_data.get("phase2_content_template", "").format(
            video_type=video_type,
            has_product_info=has_product_info,
            target_slots=", ".join(target_slots),
            filled_slots_summary=summarize_filled_slots(filled_slots),
            interview_strategy_context=interview_strategy_context,
            candidate_angles_summary="\n".join(f"- {angle}" for angle in candidate_angles) or "- 아직 정리 전",
            benchmark_dna_summary=_summarize_benchmark_dna(benchmark_dna),
            creative_brief_summary=summarize_creative_brief(creative_brief),
        )

    elif interview_mode == "brief_review":
        question_text = _build_brief_review_question(
            creative_brief=creative_brief,
            candidate_angles=candidate_angles,
            open_decisions=open_decisions,
        )
        prompt = None

    else:
        question_text = _PHASE3_CONFIRM_QUESTION
        prompt = None

    # LLM 호출
    try:
        if prompt is not None:
            question_text = await llm_client.generate_text_async(system_instruction, prompt)
            question_text = question_text.strip()
    except Exception as e:
        logger.error(f"[{job_id}] 질문 생성 실패: {e}")
        if interview_mode == "phase0_purpose":
            question_text = "어떤 종류의 숏츠 영상을 기획하고 계신가요?"
        elif interview_mode == "phase1_product":
            question_text = _build_phase1_product_question()
        elif interview_mode == "phase1_batch":
            question_text = _build_phase1_batch_question(
                video_type=video_type,
                has_product_info=bool(state.get("product_info") and any(v for v in state.get("product_info", {}).values())),
                is_first_turn=len(chat_history) == 0,
                target_slots=target_slots,
            )
        elif interview_mode == "phase2_content":
            product_info = state.get("product_info", {})
            has_product_info = bool(product_info and any(v for v in product_info.values()))
            if video_type == "상품홍보" and not has_product_info:
                question_text = "기획을 위해 혹시 판매하실 상품의 이름과 상세페이지 URL을 알려주실 수 있을까요? 그리고 가장 강력한 소구점 1가지는 무엇인가요?"
            else:
                question_text = "이 영상의 가장 강력한 핵심 소구점은 무엇인가요? 그리고 참고하신 영상에서 살리거나 변형하고 싶은 스타일이 있다면 편하게 말씀해 주세요!"
        elif interview_mode == "brief_review":
            question_text = _build_brief_review_question(
                creative_brief=creative_brief,
                candidate_angles=candidate_angles,
                open_decisions=open_decisions,
            )
        else:
            question_text = _PHASE3_CONFIRM_QUESTION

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
                "benchmarkDna": benchmark_dna,
                "candidateAngles": candidate_angles,
                "creativeBrief": creative_brief,
                "openDecisions": open_decisions,
                "isBatchDone": interview_mode == "phase1_batch" or state.get("is_batch_done", False),
                "isContentBatchDone": interview_mode == "phase2_content" or state.get("is_content_batch_done", False),
                "isFinalConfirmDone": is_final_confirm_done,
                "briefReviewDone": interview_mode == "brief_review" or brief_review_done,
                "requiredSlots": required_slots,
                "filledSlots": filled_slots,
                "slotPreferences": slot_preferences,
                "interviewPlan": state.get("interview_plan"),
                "interviewStrategyContext": interview_strategy_context,
                "currentInterviewMode": interview_mode,
                "traceLog": list(state.get("trace_log", [])) + trace_entries,
            },
        },
    )
    logger.info(f"[{job_id}] ⏸️ [Interviewer Node] 유저 답변 대기 (interrupt_after).")

    # 상태 업데이트
    if interview_mode == "phase1_product":
        return {
            "current_question": question_text,
            "current_question_id": question_id,
            "current_target_slots": target_slots,
            "current_interview_mode": interview_mode,
            "chat_history": new_chat_history,
            "trace_log": trace_entries,
        }
    elif interview_mode == "phase2_product_detail":
        return {
            "current_question": question_text,
            "current_question_id": question_id,
            "current_target_slots": target_slots,
            "current_interview_mode": interview_mode,
            "chat_history": new_chat_history,
            "trace_log": trace_entries,
        }
    elif interview_mode == "phase1_batch":
        return {
            "current_question": question_text,
            "current_question_id": question_id,
            "current_target_slots": target_slots,
            "current_interview_mode": interview_mode,
            "chat_history": new_chat_history,
            "is_batch_done": True,
            "trace_log": trace_entries,
        }
    elif interview_mode == "phase2_content":
        return {
            "current_question": question_text,
            "current_question_id": question_id,
            "current_target_slots": target_slots,
            "current_interview_mode": interview_mode,
            "chat_history": new_chat_history,
            "is_content_batch_done": True,
            "trace_log": trace_entries,
        }
    else:
        return {
            "current_question": question_text,
            "current_question_id": question_id,
            "current_target_slots": target_slots,
            "current_interview_mode": interview_mode,
            "chat_history": new_chat_history,
            "trace_log": trace_entries,
        }


def _determine_dialogue_step(
    *,
    video_type: str,
    required_slots: list[str],
    filled_slots: dict,
    open_decisions: list[dict],
    creative_brief: dict,
    brief_review_done: bool,
) -> tuple[str, list[str]]:
    prioritized_slots = [decision.get("slot") for decision in open_decisions if decision.get("slot")]
    if video_type == "미분류":
        return "phase0_purpose", ["video_type"]

    if _should_request_brief_review(
        video_type=video_type,
        required_slots=required_slots,
        filled_slots=filled_slots,
        creative_brief=creative_brief,
        brief_review_done=brief_review_done,
        open_decisions=open_decisions,
    ):
        return "brief_review", []

    mode, slots = determine_question_slots(
        video_type=video_type,
        required_slots=required_slots,
        filled_slots=filled_slots,
    )
    if prioritized_slots:
        slot_set = set(slots)
        slots = [slot for slot in prioritized_slots if slot in slot_set] or slots
    return mode, slots


def _should_request_brief_review(
    *,
    video_type: str,
    required_slots: list[str],
    filled_slots: dict,
    creative_brief: dict,
    brief_review_done: bool,
    open_decisions: list[dict],
) -> bool:
    if brief_review_done or not creative_brief:
        return False

    core_slots = {"target_duration_sec", "target_audience", "core_message", "cta_intent", "style_preference"}
    filled_core_count = sum(1 for slot in core_slots if filled_slots.get(slot))
    if video_type == "상품홍보":
        has_product_foundation = bool(filled_slots.get("product_name") or filled_slots.get("product_url"))
        has_product_detail = bool(filled_slots.get("product_problem") or filled_slots.get("product_proof"))
        if not has_product_foundation or not filled_slots.get("core_message") or not filled_slots.get("target_audience") or not has_product_detail:
            return False

    remaining_required_slots = [slot for slot in required_slots if not filled_slots.get(slot)]
    top_priority_slots = {decision.get("slot") for decision in open_decisions[:2] if decision.get("slot")}
    if top_priority_slots.intersection({"product_name", "product_url", "core_message", "target_audience", "product_problem", "product_proof"}):
        return False

    return filled_core_count >= 3 and len(remaining_required_slots) <= 1


def _build_brief_review_question(
    *,
    creative_brief: dict,
    candidate_angles: list[str],
    open_decisions: list[dict],
) -> str:
    lines = [
        "지금까지 들은 내용을 바탕으로 이렇게 이해했어요.",
        summarize_creative_brief(creative_brief),
    ]
    if candidate_angles:
        lines.append("추천 기획 각도")
        lines.extend(f"- {angle}" for angle in candidate_angles[:2])
    if open_decisions:
        lines.append(
            f"아직 확정이 필요한 항목은 {', '.join(decision['slot'] for decision in open_decisions[:2])} 정도예요."
        )
    lines.append("맞으면 '이대로 진행'이라고 답해 주세요. 바꾸고 싶은 점이 있으면 바로 말해 주세요.")
    return "\n".join(lines)


def _summarize_benchmark_dna(benchmark_dna: dict) -> str:
    if not benchmark_dna:
        return "아직 정리된 benchmark DNA가 없습니다."
    lines = []
    for key in ["hook_model", "story_arc", "edit_rhythm", "subtitle_style", "voice_style", "visual_formula"]:
        value = benchmark_dna.get(key)
        if value:
            lines.append(f"- {key}: {value}")
    return "\n".join(lines) if lines else "아직 정리된 benchmark DNA가 없습니다."


def _build_phase1_batch_question(
    *,
    video_type: str,
    has_product_info: bool,
    is_first_turn: bool,
    target_slots: list[str],
) -> str:
    lines: list[str] = []

    if is_first_turn and has_product_info:
        if video_type == "상품홍보":
            lines.append("상품 정보 확인했어요. 이걸 바탕으로 방향을 빠르게 잡아볼게요.")
        elif video_type == "엔터테인먼트":
            lines.append("콘텐츠 정보 확인했어요. 이걸 바탕으로 방향을 빠르게 잡아볼게요.")
        else:
            lines.append("정보 확인했어요. 이걸 바탕으로 방향을 빠르게 잡아볼게요.")
        lines.append("시작 전에 필요한 것만 짧게 여쭐게요.")
    else:
        lines.append("시작 전에 필요한 것만 짧게 여쭐게요.")

    numbered_questions: list[str] = []
    question_map = {
        "face_plan": "얼굴을 직접 보여주실 건가요?",
        "narration_type": "나레이션은 직접 녹음할까요, AI 보이스(TTS)로 갈까요?",
        "target_duration_sec": "목표 길이는 몇 초로 할까요? (15~60초)",
        "target_audience": "이 영상은 어떤 분들에게 가장 잘 맞을까요?",
    }

    for index, slot in enumerate(target_slots, start=1):
        question = question_map.get(slot)
        if question:
            numbered_questions.append(f"{_to_circled_number(index)} {question}")

    return "\n\n".join(lines + numbered_questions)


def _build_phase1_product_question() -> str:
    return "\n\n".join(
        [
            "상품홍보로 방향을 잡았어요. 이제 상품 정보를 먼저 정확히 맞출게요.",
            "① 홍보할 상품이나 서비스 이름이 뭐예요?",
            "② 상세페이지나 참고 링크가 있나요? 없으면 '없어요'라고 답해 주세요.",
            "③ 이번 영상에서 가장 세게 밀고 싶은 핵심 장점은 뭐예요?",
        ]
    )


def _build_phase2_product_detail_question() -> str:
    return "\n\n".join(
        [
            "상품 이해를 더 정확히 하려고 해요. 두세 가지만 더 확인할게요.",
            "① 이 상품이 해결하는 가장 큰 불편이나 문제는 뭐예요?",
            "② 시청자가 바로 믿을 만한 근거는 뭐예요? 예: 숫자, 기능, 후기, 인증, 가격",
            "③ 영상 끝에서 유도하고 싶은 행동이 있나요? 없으면 '추천해줘'라고 답해 주세요.",
        ]
    )


def _to_circled_number(index: int) -> str:
    circled = {1: "①", 2: "②", 3: "③", 4: "④"}
    return circled.get(index, f"{index}.")
