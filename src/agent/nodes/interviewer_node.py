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
import hashlib
from uuid import uuid4

from src.utils.status_logger import logger, status_logger
from src.agent.graph_state import AgentState
from src.agent.interview_engine import is_slot_collection_mode
from src.agent.interview_slots import (
    build_question_bundle,
    build_interview_strategy_context,
    count_slot_question_turns,
    count_substantive_interview_turns,
    create_trace_entry,
    determine_question_slots,
    normalize_decision_cards,
    normalize_open_decisions,
    slot_label,
    summarize_creative_brief,
    summarize_filled_slots,
)

_PHASE3_CONFIRM_QUESTION = (
    "거의 다 왔어요. 꼭 넣고 싶은 내용이 있으면 말해 주세요. "
    "없으면 '없어요'나 '충분해요'라고 답해 주세요."
)


async def interview_gap_node(state: AgentState) -> AgentState:
    """
    인터뷰 phase를 판단하여 적절한 질문 유형(단독/배치)을 생성합니다.
    """
    job_id = state.get("job_id", "unknown")
    gaps = state.get("missing_gaps", [])
    chat_history = state.get("chat_history", [])
    trace_log = list(state.get("trace_log", []))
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
    decision_cards = normalize_decision_cards(state.get("decision_cards", []))
    open_decisions = normalize_open_decisions(state.get("open_decisions", []))
    slot_preferences = dict(state.get("slot_preferences", {}))
    brief_review_done = state.get("brief_review_done", False)
    claim_safety_report = dict(state.get("claim_safety_report", {}))
    needs_claim_clarification = claim_safety_report.get("status") == "clarify"

    # ---------------------------------------------------------------
    # 종료/스킵 조건
    # ---------------------------------------------------------------
    substantive_turns = count_substantive_interview_turns(trace_log)
    should_request_brief_review = _should_request_brief_review(
        video_type=video_type,
        required_slots=required_slots,
        filled_slots=filled_slots,
        creative_brief=creative_brief,
        brief_review_done=brief_review_done,
        decision_cards=decision_cards,
        open_decisions=open_decisions,
    )
    has_pending_questions = bool(gaps or open_decisions or needs_claim_clarification or should_request_brief_review)
    if not has_pending_questions or substantive_turns >= 10 or is_final_confirm_done:
        logger.info(f"[{job_id}] 💬 [Interviewer Node] 인터뷰 종료 조건 충족. 질문 생략.")
        return {"current_question": None}

    # ---------------------------------------------------------------
    # Phase 판별
    # ---------------------------------------------------------------
    interview_mode, target_slots = _determine_dialogue_step(
        video_type=video_type,
        required_slots=required_slots,
        filled_slots=filled_slots,
        decision_cards=decision_cards,
        open_decisions=open_decisions,
        creative_brief=creative_brief,
        brief_review_done=brief_review_done,
        claim_safety_report=claim_safety_report,
        trace_log=trace_log,
    )
    logger.info(f"[{job_id}] 💬 [Interviewer Node] {interview_mode} 질문 생성 target_slots={target_slots}")
    interview_strategy_context = build_interview_strategy_context(
        video_type=video_type,
        benchmark_profile=benchmark_profile,
        content_classification=content_classification,
        target_slots=target_slots,
    )

    if interview_mode == "claim_safety":
        question_text = _build_claim_safety_question(claim_safety_report)

    elif interview_mode == "phase0_purpose":
        question_text = _build_phase0_purpose_question(
            benchmark_dna=benchmark_dna,
            person_identity_hint=state.get("person_identity_hint", {}),
        )

    elif interview_mode == "phase1_batch":
        product_info = state.get("product_info", {})
        has_product_info = bool(product_info and any(v for v in product_info.values()))
        is_first_turn = len(chat_history) == 0
        question_text = _build_phase1_batch_question(
            video_type=video_type,
            has_product_info=has_product_info,
            is_first_turn=is_first_turn,
            target_slots=target_slots,
            decision_cards=decision_cards,
            filled_slots=filled_slots,
            product_facts=state.get("product_facts", {}),
        )

    elif interview_mode == "phase1_product":
        question_text = _build_phase1_product_question(target_slots, decision_cards)

    elif interview_mode == "phase2_product_detail":
        question_text = _build_phase2_product_detail_question(target_slots, decision_cards)
        
    elif interview_mode == "phase2_content":
        question_text = _build_phase2_content_question(
            video_type=video_type,
            target_slots=target_slots,
            filled_slots_summary=summarize_filled_slots(filled_slots),
            decision_cards=decision_cards,
            filled_slots=filled_slots,
            product_facts=state.get("product_facts", {}),
        )

    elif interview_mode == "brief_review":
        question_text = _build_brief_review_question(
            creative_brief=creative_brief,
            creative_brief_review=state.get("creative_brief_review", {}),
            candidate_angles=candidate_angles,
            decision_cards=decision_cards,
            open_decisions=open_decisions,
            product_facts=state.get("product_facts", {}),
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
            text_hash=_trace_text_hash(question_text),
            strategy_hint=interview_strategy_context.get("strategy_hint"),
        )
    ]
    interview_turn_index = count_substantive_interview_turns(list(state.get("trace_log", []))) + 1
    logger.info(
        f"[{job_id}] 🗂️ [Interview] question_issued mode={interview_mode} "
        f"slots={target_slots} turn={interview_turn_index} question_id={question_id}"
    )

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
                "targetSlots": target_slots,
                "chatHistory": new_chat_history,
                "missingGaps": gaps,
                "faceAppearsInVideo": face_appears_in_video,
                "videoType": video_type,
                "benchmarkProfile": benchmark_profile,
                "analysisEvidenceSummary": state.get("analysis_evidence_summary"),
                "benchmarkDna": benchmark_dna,
                "candidateAngles": candidate_angles,
                "creativeBrief": creative_brief,
                "runMetadata": state.get("run_metadata", {}),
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
                "personIdentityHint": state.get("person_identity_hint", {}),
                "decisionCards": decision_cards,
                "claimSafetyReport": claim_safety_report,
                "openDecisions": open_decisions,
                "isBatchDone": interview_mode == "phase1_batch" or state.get("is_batch_done", False),
                "isContentBatchDone": interview_mode == "phase2_content" or state.get("is_content_batch_done", False),
                "isFinalConfirmDone": is_final_confirm_done,
                "briefReviewDone": interview_mode == "brief_review" or brief_review_done,
                "approvedBrief": interview_mode == "brief_review" or brief_review_done,
                "requiredSlots": required_slots,
                "filledSlots": filled_slots,
                "slotPreferences": slot_preferences,
                "interviewPlan": state.get("interview_plan"),
                "interviewStrategyContext": interview_strategy_context,
                "currentInterviewMode": interview_mode,
                "conversationMode": interview_mode,
                "questionType": interview_mode,
                "interviewTurnIndex": interview_turn_index,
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
    elif is_slot_collection_mode(interview_mode):
        return {
            "current_question": question_text,
            "current_question_id": question_id,
            "current_target_slots": target_slots,
            "current_interview_mode": interview_mode,
            "chat_history": new_chat_history,
            "trace_log": trace_entries,
        }
    return {
        "current_question": question_text,
        "current_question_id": question_id,
        "current_target_slots": [],
        "current_interview_mode": interview_mode,
        "chat_history": new_chat_history,
        "trace_log": trace_entries,
    }


def _trace_text_hash(text: str | None) -> str:
    normalized = " ".join(str(text or "").strip().split())
    if not normalized:
        return ""
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


def _determine_dialogue_step(
    *,
    video_type: str,
    required_slots: list[str],
    filled_slots: dict,
    decision_cards: list[dict],
    open_decisions: list[dict],
    creative_brief: dict,
    brief_review_done: bool,
    claim_safety_report: dict,
    trace_log: list[dict] | None = None,
) -> tuple[str, list[str]]:
    if claim_safety_report.get("status") == "clarify":
        return "claim_safety", []

    pending_cards = [card for card in decision_cards if card.get("status") != "confirmed"]
    prioritized_slots = [card.get("slot") for card in pending_cards if card.get("slot")]
    if not prioritized_slots:
        prioritized_slots = [decision.get("slot") for decision in open_decisions if decision.get("slot")]
    prioritized_slots = [slot for slot in prioritized_slots if count_slot_question_turns(trace_log, slot) < 2]
    if video_type == "미분류":
        return "phase0_purpose", ["video_type"]

    if _should_request_brief_review(
        video_type=video_type,
        required_slots=required_slots,
        filled_slots=filled_slots,
        creative_brief=creative_brief,
        brief_review_done=brief_review_done,
        decision_cards=decision_cards,
        open_decisions=open_decisions,
    ):
        return "brief_review", []

    priority_mode, priority_slots = _select_mode_from_prioritized_slots(
        video_type=video_type,
        prioritized_slots=prioritized_slots,
        required_slots=required_slots,
        filled_slots=filled_slots,
        trace_log=trace_log,
    )
    if priority_mode and priority_slots:
        return priority_mode, priority_slots

    mode, slots = determine_question_slots(
        video_type=video_type,
        required_slots=required_slots,
        filled_slots=filled_slots,
        trace_log=trace_log,
    )
    if prioritized_slots:
        prioritized_bundle = [slot for slot in prioritized_slots if slot in slots]
        if prioritized_bundle:
            slots = prioritized_bundle + [slot for slot in slots if slot not in prioritized_bundle]
    return mode, slots


def _select_mode_from_prioritized_slots(
    *,
    video_type: str,
    prioritized_slots: list[str],
    required_slots: list[str],
    filled_slots: dict,
    trace_log: list[dict] | None = None,
) -> tuple[str, list[str]]:
    unfilled_required = {slot for slot in required_slots if not filled_slots.get(slot)}
    unfilled_required.update(slot for slot in prioritized_slots if slot and count_slot_question_turns(trace_log, slot) < 2)
    if not prioritized_slots or not unfilled_required:
        return "", []

    product_foundation_group = {"product_name", "core_message", "product_url"}
    product_detail_group = {"product_problem", "product_proof", "cta_intent"}
    canonical_group = {"hook_point", "story_direction", "core_message", "target_reaction", "cta_goal"}
    phase1_group = {"core_message", "face_plan", "narration_type", "target_duration_sec", "target_audience"}
    phase2_group = {"style_preference", "cta_intent"}

    foundation_missing = bool(unfilled_required.intersection(product_foundation_group))
    foundation_ready = bool(filled_slots.get("product_name") or filled_slots.get("core_message"))

    for slot in prioritized_slots:
        if count_slot_question_turns(trace_log, slot) >= 2:
            continue
        if slot not in unfilled_required:
            continue
        if video_type == "상품홍보" and slot in product_foundation_group and foundation_missing:
            return "phase1_product", [slot]
        if video_type == "상품홍보" and slot in product_detail_group and foundation_ready:
            return "phase2_product_detail", [slot]
        if slot in canonical_group:
            return "phase2_content", [slot]
        if slot in phase1_group:
            return "phase1_batch", build_question_bundle(
                mode="phase1_batch",
                required_slots=required_slots,
                filled_slots=filled_slots,
                anchor_slot=slot,
            )
        if slot in phase2_group:
            return "phase2_content", build_question_bundle(
                mode="phase2_content",
                required_slots=required_slots,
                filled_slots=filled_slots,
                anchor_slot=slot,
            )

    return "", []


def _should_request_brief_review(
    *,
    video_type: str,
    required_slots: list[str],
    filled_slots: dict,
    creative_brief: dict,
    brief_review_done: bool,
    decision_cards: list[dict],
    open_decisions: list[dict],
) -> bool:
    if brief_review_done or not creative_brief:
        return False

    core_slots = {"target_duration_sec", "target_audience", "core_message", "cta_intent", "style_preference"}
    filled_core_count = sum(1 for slot in core_slots if filled_slots.get(slot))
    if video_type == "상품홍보":
        has_product_foundation = bool(filled_slots.get("product_name"))
        has_product_detail = bool(filled_slots.get("product_problem") or filled_slots.get("product_proof"))
        if not has_product_foundation or not filled_slots.get("core_message") or not filled_slots.get("target_audience") or not has_product_detail:
            return False

    remaining_required_slots = [slot for slot in required_slots if not filled_slots.get(slot)]
    pending_cards = [card for card in decision_cards if card.get("status") != "confirmed"]
    top_priority_slots = {card.get("slot") for card in pending_cards[:2] if card.get("slot")}
    if not top_priority_slots:
        top_priority_slots = {decision.get("slot") for decision in open_decisions[:2] if decision.get("slot")}
    if top_priority_slots.intersection({"product_name", "product_url", "core_message", "target_audience", "product_problem", "product_proof"}):
        return False

    return filled_core_count >= 3 and len(remaining_required_slots) <= 1


def _build_claim_safety_question(claim_safety_report: dict) -> str:
    return (
        claim_safety_report.get("question")
        or "지금 상품 설명에 사실 여부가 애매한 표현이 있어요. 실제 기능인지, 콘셉트/과장 표현인지 먼저 알려주세요."
    )


def _build_brief_review_question(
    *,
    creative_brief: dict,
    creative_brief_review: dict | None = None,
    candidate_angles: list[str],
    decision_cards: list[dict],
    open_decisions: list[dict],
    product_facts: dict | None = None,
) -> str:
    creative_brief_review = creative_brief_review or {}
    product_facts = product_facts or {}
    pending_cards = [card for card in decision_cards if card.get("status") != "confirmed"]
    confirmed_summary = str(creative_brief_review.get("confirmed_summary", "")).strip()
    proposed_summary = str(creative_brief_review.get("proposed_summary", "")).strip()
    pending_summary = str(creative_brief_review.get("pending_summary", "")).strip()
    product_fact_summary = _summarize_product_facts_for_review(product_facts)
    intro = _build_brief_review_intro(creative_brief=creative_brief, product_facts=product_facts)
    strategy_lines = _build_brief_review_strategy_lines(
        creative_brief_review=creative_brief_review,
        candidate_angles=candidate_angles,
    )
    risk_line = _build_brief_review_risk_line(creative_brief_review)

    if confirmed_summary or proposed_summary:
        lines = [intro, "", "지금까지 들은 내용을 이렇게 정리했어요."]
        if product_fact_summary:
            lines.append(product_fact_summary)
            lines.append("")
        lines.append(confirmed_summary or summarize_creative_brief(creative_brief))
        if proposed_summary:
            lines.append("")
            lines.append(f"제가 추천하는 방향은 {proposed_summary}")
        if strategy_lines:
            lines.append("")
            lines.extend(strategy_lines)
        if pending_summary:
            lines.append("")
            lines.append(f"아직 확인이 필요한 건 {pending_summary}")
        elif pending_cards:
            pending_labels = ", ".join(card["goal"].replace("을(를) 확정한다.", "").replace("을 확정한다.", "").replace("를 확정한다.", "") for card in pending_cards[:2])
            lines.append("")
            lines.append(f"아직 확인이 필요한 건 {pending_labels} 정도예요.")
        elif open_decisions:
            pending_labels = ", ".join(slot_label(decision["slot"]) for decision in open_decisions[:2])
            lines.append("")
            lines.append(f"아직 확인이 필요한 건 {pending_labels} 정도예요.")
        if risk_line:
            lines.append("")
            lines.append(risk_line)
        lines.append("")
        lines.append("맞으면 '이대로 진행'이라고 답해 주세요. 그러면 바로 다음 제작 단계로 넘어갈게요.")
        lines.append("바꾸고 싶은 점이 있으면 편하게 바로 말해 주세요.")
        return "\n".join(lines)

    lines = [
        intro,
        "",
        "지금까지 들은 내용을 바탕으로 이렇게 이해했어요.",
    ]
    if product_fact_summary:
        lines.append(product_fact_summary)
        lines.append("")
    lines.append(summarize_creative_brief(creative_brief))
    if strategy_lines:
        lines.append("")
        lines.extend(strategy_lines)
    if pending_cards:
        lines.append(
            f"아직 확정이 필요한 항목은 {', '.join(card['goal'].replace('을(를) 확정한다.', '').replace('을 확정한다.', '').replace('를 확정한다.', '') for card in pending_cards[:2])} 정도예요."
        )
    elif open_decisions:
        lines.append(
            f"아직 확정이 필요한 항목은 {', '.join(slot_label(decision['slot']) for decision in open_decisions[:2])} 정도예요."
        )
    if risk_line:
        lines.append(risk_line)
    lines.append("맞으면 '이대로 진행'이라고 답해 주세요. 그러면 바로 다음 제작 단계로 넘어갈게요.")
    lines.append("바꾸고 싶은 점이 있으면 편하게 바로 말해 주세요.")
    return "\n".join(lines)


def _summarize_product_facts_for_review(product_facts: dict) -> str:
    if not product_facts:
        return ""

    lines: list[str] = []
    product_name = str(product_facts.get("product_name", "")).strip()
    if product_name:
        lines.append(f"- 상품: {product_name}")

    benefits = [str(item).strip() for item in product_facts.get("primary_benefits", []) or [] if str(item).strip()]
    if benefits:
        lines.append(f"- 핵심 장점: {benefits[0]}")

    problem_statement = str(product_facts.get("problem_statement", "")).strip()
    if problem_statement:
        lines.append(f"- 해결하는 문제: {problem_statement}")

    proof_points = [str(item).strip() for item in product_facts.get("proof_points", []) or [] if str(item).strip()]
    if proof_points:
        lines.append(f"- 믿을 근거: {proof_points[0]}")

    spec_points = [str(item).strip() for item in product_facts.get("spec_points", []) or [] if str(item).strip()]
    if spec_points:
        lines.append(f"- 핵심 스펙: {spec_points[0]}")

    price_points = [str(item).strip() for item in product_facts.get("price_points", []) or [] if str(item).strip()]
    if price_points:
        lines.append(f"- 가격/혜택: {price_points[0]}")

    cta_goal = str(product_facts.get("cta_goal", "")).strip()
    if cta_goal:
        lines.append(f"- 유도할 행동: {cta_goal}")

    return "\n".join(lines)


def _build_brief_review_intro(*, creative_brief: dict, product_facts: dict) -> str:
    product_name = _shorten_context_value(
        str(
            creative_brief.get("product_name")
            or product_facts.get("product_name")
            or ""
        ).strip(),
        limit=24,
    )
    if product_name:
        return f"좋아요. {product_name} 기준으로 지금까지 받은 내용을 제작 브리프로 묶어봤어요."
    return "좋아요. 지금까지 받은 내용을 제작 브리프로 묶어봤어요."


def _build_brief_review_strategy_lines(
    *,
    creative_brief_review: dict,
    candidate_angles: list[str],
) -> list[str]:
    lines: list[str] = []
    final_angle = _shorten_context_value(str(creative_brief_review.get("final_angle", "")).strip(), limit=40)
    hook_line = _shorten_context_value(str(creative_brief_review.get("hook_line", "")).strip(), limit=44)
    proposed_summary = _shorten_context_value(str(creative_brief_review.get("proposed_summary", "")).strip(), limit=44)
    must_keep_signals = [
        _shorten_context_value(str(item).strip(), limit=20)
        for item in creative_brief_review.get("must_keep_signals", []) or []
        if str(item).strip()
    ]

    if final_angle:
        lines.append(f"지금은 '{final_angle}' 쪽으로 가는 게 가장 설득력 있어 보여요.")
    elif proposed_summary:
        lines.append(f"지금은 '{proposed_summary}' 쪽으로 가는 게 가장 설득력 있어 보여요.")
    elif candidate_angles:
        best_angle = _shorten_context_value(_normalize_candidate_angle(candidate_angles[0]), limit=40)
        if best_angle:
            lines.append(f"지금은 '{best_angle}' 쪽으로 가는 게 가장 설득력 있어 보여요.")

    if hook_line:
        lines.append(f"첫 훅은 '{hook_line}'처럼 여는 그림을 생각하고 있어요.")
    if must_keep_signals:
        lines.append(f"이번 버전에서 꼭 살릴 신호는 {_join_labels(must_keep_signals[:3])}예요.")
    return lines


def _build_brief_review_risk_line(creative_brief_review: dict) -> str:
    risk_checks = [
        _shorten_context_value(str(item).strip(), limit=28)
        for item in creative_brief_review.get("risk_checks", []) or []
        if str(item).strip()
    ]
    if not risk_checks:
        return ""
    return f"제작 전에 특히 조심할 점은 {_join_labels(risk_checks[:2])}예요."


def _normalize_candidate_angle(angle: str | dict) -> str:
    if isinstance(angle, dict):
        return str(angle.get("summary") or angle.get("label") or angle.get("angle") or "").strip()
    return str(angle or "").strip()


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
    decision_cards: list[dict],
    filled_slots: dict | None = None,
    product_facts: dict | None = None,
) -> str:
    filled_slots = filled_slots or {}
    product_facts = product_facts or {}
    if len(target_slots) > 1:
        intro = _build_phase1_batch_intro(
            video_type=video_type,
            has_product_info=has_product_info,
            is_first_turn=is_first_turn,
            filled_slots=filled_slots,
            product_facts=product_facts,
        )
        context_lead = _build_phase1_batch_context_lead(
            target_slots=target_slots,
            filled_slots=filled_slots,
            product_facts=product_facts,
        )
        feedback_lead = _build_decision_feedback_lead(target_slots, decision_cards)
        guide_core = (
            "지금은 아래 항목만 정하면 다음 기획으로 바로 넘어갈 수 있어요."
            if len(target_slots) > 2
            else "지금은 아래 두 가지만 정하면 다음 기획으로 넘어갈 수 있어요."
        )
        guide_parts = [part for part in [context_lead, feedback_lead, guide_core] if part]
        guide = " ".join(guide_parts).strip()
        items = [_build_phase1_batch_slot_prompt(slot) for slot in target_slots if _build_phase1_batch_slot_prompt(slot)]
        return _compose_numbered_question_block(intro, guide, items)

    target_slot = target_slots[0] if target_slots else "target_audience"
    decision_card = _find_decision_card(decision_cards, target_slot)
    why_needed = _decision_why_needed(decision_card, target_slot)

    if is_first_turn and has_product_info:
        intro = "좋아요. 상품 정보는 확인했어요."
    elif is_first_turn and video_type == "엔터테인먼트":
        intro = "좋아요. 콘텐츠 방향은 확인했어요."
    else:
        intro = "좋아요. 이제 촬영 설정을 맞출게요."

    question_map = {
        "core_message": _compose_ack_reason_question(
            intro,
            f"이번 영상이 결국 한 문장으로 무엇을 말해야 하는지 먼저 잡을게요. {why_needed}",
            "시청자 머리에 남겨야 할 핵심 메시지를 한 줄로 알려주세요.",
        ),
        "face_plan": _compose_ack_reason_question(
            intro,
            f"얼굴 노출 여부부터 정할게요. 얼굴 노출 여부를 알아야 시연 위주로 갈지, 직접 등장하는 구도로 갈지 정할 수 있어요. {why_needed}",
            "얼굴이 나와도 괜찮은지 알려주세요.",
        ),
        "narration_type": _compose_ack_reason_question(
            intro,
            f"전달 방식을 먼저 정해야 목소리 톤과 편집 리듬을 맞출 수 있어요. {why_needed}",
            "직접 녹음할지, AI 보이스로 갈지 알려주세요.",
        ),
        "target_duration_sec": _compose_ack_reason_question(
            intro,
            f"영상 길이부터 정할게요. 영상 길이를 알아야 씬 수와 대사 밀도를 정확히 맞출 수 있어요. {why_needed}",
            "원하는 길이를 초 단위로 알려주세요.",
        ),
        "target_audience": _compose_ack_reason_question(
            intro,
            f"누구에게 꽂히는 영상인지 정해야 훅과 소구점을 더 날카롭게 잡을 수 있어요. {why_needed}",
            "가장 잘 맞는 시청자를 알려주세요.",
        ),
    }
    question = question_map.get(
        target_slot,
        _compose_ack_reason_question(
            intro,
            "지금 필요한 정보 하나만 더 정리하면 다음 단계로 넘어갈 수 있어요.",
            "그 정보 하나만 짧게 알려주세요.",
        ),
    )
    return question


def _build_phase1_product_question(target_slots: list[str], decision_cards: list[dict]) -> str:
    target_slot = target_slots[0] if target_slots else "product_name"
    decision_card = _find_decision_card(decision_cards, target_slot)
    why_needed = _decision_why_needed(decision_card, target_slot)
    question_map = {
        "product_name": _compose_ack_reason_question(
            "좋아요. 상품홍보 영상으로 갈게요.",
            f"그럼 어떤 제품인지부터 알아야 해요. 훅과 시연 장면을 정확히 맞추려면 제품 정체를 먼저 알아야 해요. {why_needed}",
            "상품 이름이나 제품 종류를 알려주세요.",
        ),
        "core_message": _compose_ack_reason_question(
            "좋아요. 상품은 확인했어요.",
            f"이제 한 줄 메시지를 잡을게요. 레퍼런스 문법을 실제 제품에 맞추려면 핵심 메시지를 먼저 정해야 해요. {why_needed}",
            "이 상품을 한마디로 기억하게 만들 포인트를 알려주세요.",
        ),
        "product_url": _compose_ack_reason_question(
            "좋아요.",
            f"참고할 링크가 있으면 기획을 더 정확히 맞출 수 있어요. {why_needed}",
            "링크가 있으면 보내주시고, 없으면 '없어요'라고 답해 주세요.",
        ),
    }
    return question_map.get(
        target_slot,
        _compose_ack_reason_question(
            "상품홍보로 방향은 잡혔어요.",
            "지금 필요한 상품 정보 하나만 더 확인하면 다음 단계로 넘어갈 수 있어요.",
            "그 정보 하나만 짧게 알려주세요.",
        ),
    )


def _build_phase2_product_detail_question(target_slots: list[str], decision_cards: list[dict]) -> str:
    target_slot = target_slots[0] if target_slots else "product_problem"
    decision_card = _find_decision_card(decision_cards, target_slot)
    why_needed = _decision_why_needed(decision_card, target_slot)
    question_map = {
        "product_problem": _compose_ack_reason_question(
            "좋아요.",
            f"이 상품이 해결하는 불편부터 분명히 할게요. 문제 제기형 훅을 살리려면 어떤 불편을 건드릴지 먼저 알아야 해요. {why_needed}",
            "사람들이 가장 답답해하는 순간을 한 가지로 말해 주세요.",
        ),
        "product_proof": _compose_ack_reason_question(
            "좋아요.",
            f"이제 왜 믿어야 하는지만 정하면 기획이 훨씬 단단해져요. {why_needed}",
            "숫자, 기능, 후기, 인증, 가격 중 바로 믿게 되는 근거 하나를 알려주세요.",
        ),
        "cta_intent": _compose_ack_reason_question(
            "좋아요.",
            f"마지막 행동도 정할게요. 영상 끝의 힘을 만들려면 어떤 반응을 유도할지 먼저 정해야 해요. {why_needed}",
            "영상 끝에서 구매, 문의, 클릭, 저장 중 어떤 반응을 만들고 싶은지 말해 주세요. 어렵다면 '추천해줘'라고 답해 주세요.",
        ),
    }
    return question_map.get(
        target_slot,
        _compose_ack_reason_question(
            "좋아요.",
            "지금은 상품 이해에 필요한 정보 하나가 부족해요.",
            "그 정보 하나만 짧게 알려주세요.",
        ),
    )


def _build_phase0_purpose_question(*, benchmark_dna: dict | None = None, person_identity_hint: dict | None = None) -> str:
    benchmark_dna = benchmark_dna or {}
    person_identity_hint = person_identity_hint or {}
    if benchmark_dna.get("reference_risk_level") == "high" or person_identity_hint.get("status") in {"medium", "high"}:
        return _compose_ack_reason_question(
            "좋아요.",
            "먼저 만들고 싶은 영상 종류부터 정해야 레퍼런스를 어디까지 가져갈지 안전하게 판단할 수 있어요. 레퍼런스는 공인이나 연설형 문법에 가까워 보여요.",
            "상품 홍보, 리뷰, 브이로그처럼 말해 주고, 레퍼런스는 구조만 참고할지 같은 결로 갈지도 함께 적어 주세요.",
        )
    return _compose_ack_reason_question(
        "좋아요.",
        "먼저 만들고 싶은 영상 종류를 알아야 다음 질문을 정확히 고를 수 있어요.",
        "상품 홍보, 브이로그, 리뷰처럼 한 줄로 말해주면 돼요.",
    )


def _build_phase2_content_question(
    *,
    video_type: str,
    target_slots: list[str],
    filled_slots_summary: str,
    decision_cards: list[dict],
    filled_slots: dict | None = None,
    product_facts: dict | None = None,
) -> str:
    filled_slots = filled_slots or {}
    product_facts = product_facts or {}
    if len(target_slots) > 1:
        inline_summary = _summarize_filled_slots_inline(filled_slots_summary)
        if video_type == "상품홍보":
            intro = _build_phase2_content_intro(
                video_type=video_type,
                filled_slots=filled_slots,
                product_facts=product_facts,
            )
            context_lead = _build_phase2_content_context_lead(
                filled_slots=filled_slots,
                product_facts=product_facts,
            )
            guide_core = "아래 항목만 정하면 레퍼런스 차용 강도와 마무리 톤을 확정할 수 있어요."
            guide = f"{context_lead} {guide_core}".strip() if context_lead else guide_core
        else:
            intro = _build_phase2_content_intro(
                video_type=video_type,
                filled_slots=filled_slots,
                product_facts=product_facts,
            )
            context_lead = _build_phase2_content_context_lead(
                filled_slots=filled_slots,
                product_facts=product_facts,
            )
            if context_lead:
                guide = f"{context_lead} 아래 항목만 정하면 기획을 닫을 수 있어요."
            elif inline_summary:
                guide = f"현재까지 정리된 내용은 {inline_summary}예요. 아래 항목만 정하면 기획을 닫을 수 있어요."
            else:
                guide = "아래 항목만 정하면 기획을 닫을 수 있어요."
        items = [_build_phase2_content_slot_prompt(slot) for slot in target_slots if _build_phase2_content_slot_prompt(slot)]
        return _compose_numbered_question_block(intro, guide, items)

    target_slot = target_slots[0] if target_slots else ""
    decision_card = _find_decision_card(decision_cards, target_slot)
    why_needed = _decision_why_needed(decision_card, target_slot)
    requested_labels = _join_labels([slot_label(slot) for slot in target_slots if slot])
    if video_type == "상품홍보":
        return _compose_ack_reason_question(
            "좋아요.",
            f"이제 레퍼런스에서 어떤 느낌을 가져갈지도 정할게요. {why_needed}",
            "참고 영상에서 꼭 살리고 싶은 톤이나 편집 느낌이 있다면 알려주세요. 없으면 '추천해줘'라고 답해 주세요.",
        )

    inline_summary = _summarize_filled_slots_inline(filled_slots_summary)
    summary_clause = f"현재까지 정리된 내용은 {inline_summary}이고, " if inline_summary else ""
    reason = (
        f"{summary_clause}이제 {requested_labels} 방향만 정하면 기획을 닫을 수 있어요."
        if requested_labels != "핵심"
        else f"{summary_clause}이제 남은 방향 하나만 정하면 기획을 닫을 수 있어요."
    )
    return _compose_ack_reason_question(
        "좋아요. 이제 영상 스타일을 맞출게요.",
        f"{reason} {why_needed}",
        f"{requested_labels} 방향 중에서 이번에 가져가고 싶은 포인트를 짧게 알려주세요.",
    )


def _compose_ack_reason_question(ack: str, reason: str, question: str) -> str:
    ack_text = ack.strip()
    reason_text = reason.strip()
    question_text = question.strip()

    if ack_text and not ack_text.endswith((".", "!", "?")):
        ack_text = f"{ack_text}."
    if reason_text and not reason_text.endswith((".", "!", "?")):
        reason_text = f"{reason_text}."

    parts = [part for part in [ack_text, reason_text, question_text] if part]
    return " ".join(parts)


def _compose_numbered_question_block(intro: str, guide: str, items: list[str]) -> str:
    lines = [line for line in [intro.strip(), guide.strip()] if line]
    for index, item in enumerate(items, start=1):
        lines.append(f"{_to_circled_number(index)} {item.strip()}")
    return "\n".join(lines)


def _build_phase1_batch_slot_prompt(slot: str) -> str:
    prompt_map = {
        "core_message": "이번 영상이 결국 한 문장으로 무엇을 말해야 하는지 알려주세요.",
        "target_audience": "가장 잘 맞는 시청자를 알려주세요.",
        "target_duration_sec": "원하는 길이를 초 단위로 알려주세요.",
        "narration_type": "직접 녹음할지, AI 보이스로 갈지 알려주세요.",
        "face_plan": "얼굴이 나와도 괜찮은지 알려주세요.",
    }
    return prompt_map.get(slot, f"{slot_label(slot)}을 짧게 알려주세요.")


def _build_phase2_content_slot_prompt(slot: str) -> str:
    prompt_map = {
        "hook_point": "초반에 가장 강하게 내세우고 싶은 포인트를 알려주세요.",
        "story_direction": "결과 먼저, 과정 먼저, 반전 중심 중 어떤 흐름이 맞는지 알려주세요.",
        "style_preference": "참고 영상에서 살리고 싶은 점이나 다르게 가고 싶은 점을 알려주세요. 없으면 '추천해줘'라고 답해 주세요.",
        "cta_intent": "영상 끝에서 만들고 싶은 반응을 알려주세요. 없으면 '추천해줘'라고 답해 주세요.",
        "core_message": "이번 영상에서 가장 세게 남길 메시지를 한 줄로 알려주세요.",
        "target_reaction": "부러움, 공감, 신뢰, 정보성 납득 중 어떤 반응을 가장 노리는지 알려주세요.",
        "cta_goal": "댓글, 팔로우, 구매, 다음 편 기대 중 어떤 행동을 만들고 싶은지 알려주세요.",
        "target_audience": "이번 영상이 가장 잘 맞아야 하는 시청자를 알려주세요.",
    }
    return prompt_map.get(slot, f"{slot_label(slot)} 방향을 짧게 알려주세요.")


def _build_phase1_batch_intro(
    *,
    video_type: str,
    has_product_info: bool,
    is_first_turn: bool,
    filled_slots: dict,
    product_facts: dict,
) -> str:
    product_name = _resolve_known_product_name(filled_slots, product_facts)
    if product_name:
        return f"좋아요. {product_name} 기준으로 촬영 설정을 맞출게요."
    if is_first_turn and has_product_info:
        return "좋아요. 상품 정보는 확인했어요."
    if is_first_turn and video_type == "엔터테인먼트":
        return "좋아요. 콘텐츠 방향은 확인했어요."
    return "좋아요. 이제 촬영 설정을 맞출게요."


def _build_phase1_batch_context_lead(
    *,
    target_slots: list[str],
    filled_slots: dict,
    product_facts: dict,
) -> str:
    context_clauses = _build_context_clauses(
        filled_slots=filled_slots,
        product_facts=product_facts,
        excluded_slots=set(target_slots),
        include_product_name=False,
    )
    return _compose_context_lead(context_clauses[:2])


def _build_phase2_content_intro(
    *,
    video_type: str,
    filled_slots: dict,
    product_facts: dict,
) -> str:
    product_name = _resolve_known_product_name(filled_slots, product_facts)
    if video_type == "상품홍보" and product_name:
        return f"좋아요. {product_name} 방향은 거의 잡혔어요."
    if video_type == "상품홍보":
        return "좋아요. 이제 방향만 마무리할게요."
    return "좋아요. 이제 영상 방향을 맞출게요."


def _build_phase2_content_context_lead(
    *,
    filled_slots: dict,
    product_facts: dict,
) -> str:
    context_clauses = _build_context_clauses(
        filled_slots=filled_slots,
        product_facts=product_facts,
        excluded_slots=set(),
        include_product_name=False,
    )
    return _compose_context_lead(context_clauses[:2])


def _build_decision_feedback_lead(target_slots: list[str], decision_cards: list[dict]) -> str:
    for slot in target_slots:
        decision_card = _find_decision_card(decision_cards, slot)
        why_needed = str(decision_card.get("why_needed", "")).strip()
        if "브리프 리뷰에서" in why_needed:
            return why_needed.rstrip(". ") + "."
    return ""


def _build_context_clauses(
    *,
    filled_slots: dict,
    product_facts: dict,
    excluded_slots: set[str],
    include_product_name: bool,
) -> list[str]:
    clauses: list[str] = []
    product_name = _resolve_known_product_name(filled_slots, product_facts)
    core_message = _shorten_context_value(str(filled_slots.get("core_message") or "").strip(), limit=32)
    target_audience = _shorten_context_value(str(filled_slots.get("target_audience") or "").strip(), limit=24)

    if include_product_name and product_name and "product_name" not in excluded_slots:
        clauses.append(f"{product_name} 기준으로 보고 있어요")
    if core_message and "core_message" not in excluded_slots:
        clauses.append(f"메시지는 '{core_message}' 쪽으로 잡혀 있어요")
    if target_audience and "target_audience" not in excluded_slots:
        clauses.append(f"타겟은 '{target_audience}'로 보고 있어요")
    return clauses


def _resolve_known_product_name(filled_slots: dict, product_facts: dict) -> str:
    return _shorten_context_value(
        str(filled_slots.get("product_name") or product_facts.get("product_name") or "").strip(),
        limit=24,
    )


def _shorten_context_value(value: str, *, limit: int) -> str:
    cleaned = " ".join(str(value or "").split())
    if not cleaned:
        return ""
    return cleaned if len(cleaned) <= limit else f"{cleaned[: limit - 1].rstrip()}…"


def _compose_context_lead(clauses: list[str]) -> str:
    normalized = [clause.strip().rstrip(". ") for clause in clauses if clause and clause.strip()]
    if not normalized:
        return ""
    return ". ".join(normalized) + "."


def _summarize_filled_slots_inline(filled_slots_summary: str) -> str:
    normalized_lines = []
    for raw_line in str(filled_slots_summary or "").splitlines():
        normalized = raw_line.strip().lstrip("-").strip()
        if normalized:
            normalized_lines.append(normalized)
    return "; ".join(normalized_lines[:3])


def _find_decision_card(decision_cards: list[dict], slot: str) -> dict:
    for card in decision_cards:
        if card.get("slot") == slot:
            return card
    return {}


def _decision_why_needed(decision_card: dict, slot: str) -> str:
    why_needed = str(decision_card.get("why_needed", "")).strip()
    if not why_needed:
        return f"{slot_label(slot)}을 정확히 잡아야 다음 기획 단계로 넘어갈 수 있어요."
    why_needed = why_needed.rstrip(". ")
    return f"{why_needed}. "


def _join_labels(labels: list[str]) -> str:
    if not labels:
        return "핵심"
    if len(labels) == 1:
        return labels[0]
    if len(labels) == 2:
        return _join_two_labels(labels[0], labels[1])
    return f"{', '.join(labels[:-1])}, 그리고 {labels[-1]}"


def _join_two_labels(left: str, right: str) -> str:
    particle = "과" if _ends_with_batchim(left) else "와"
    return f"{left}{particle} {right}"


def _ends_with_batchim(text: str) -> bool:
    cleaned = text.strip()
    if not cleaned:
        return False
    last_char = cleaned[-1]
    if not ("가" <= last_char <= "힣"):
        return False
    return (ord(last_char) - ord("가")) % 28 != 0


def _to_circled_number(index: int) -> str:
    circled = {1: "①", 2: "②", 3: "③", 4: "④"}
    return circled.get(index, f"{index}.")
