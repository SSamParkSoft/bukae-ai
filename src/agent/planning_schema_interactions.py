from __future__ import annotations

from collections.abc import Callable
from typing import Any, Mapping

from src.agent.interview_slots import slot_label
from src.agent.planning_schema_support import (
    _blank_to_none,
    _first_non_empty,
    _non_empty_list,
    _normalize_string_values,
    _truncate,
)


def _build_candidate_angle_cards(
    state: Mapping[str, Any],
    *,
    candidate_angle_factory: Callable[..., Any],
) -> list[Any]:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    target_audience = _first_non_empty(
        dict(state.get("creative_brief", {}) or {}).get("target_audience"),
        "핵심 타겟 시청자",
    )
    payload: list[Any] = []
    for index, raw_angle in enumerate(state.get("candidate_angles", []) or [], start=1):
        if isinstance(raw_angle, Mapping):
            angle_id = _first_non_empty(raw_angle.get("angle_id"), f"angle_{index}")
            title = _first_non_empty(raw_angle.get("title"), raw_angle.get("summary"), f"angle {index}")
            summary = _first_non_empty(raw_angle.get("summary"), title)
            why_it_fits = _normalize_string_values(
                raw_angle.get("why_it_fits"),
                fallback=[
                    f"{benchmark_dna.get('hook_model') or '벤치마크 훅'}과 잘 맞습니다.",
                    f"{target_audience}에게 바로 이해되는 메시지 구조입니다.",
                ],
            )
            tradeoffs = _normalize_string_values(
                raw_angle.get("tradeoffs"),
                fallback=["표현을 강하게 밀면 감성 톤은 줄어들 수 있습니다."],
            )
            payload.append(
                candidate_angle_factory(
                    angle_id=angle_id,
                    title=_truncate(title, 36),
                    summary=summary,
                    why_it_fits=why_it_fits,
                    tradeoffs=tradeoffs,
                    recommended=bool(raw_angle.get("recommended")) if raw_angle.get("recommended") is not None else index == 1,
                )
            )
            continue

        angle = str(raw_angle).strip()
        if not angle:
            continue
        payload.append(
            candidate_angle_factory(
                angle_id=f"angle_{index}",
                title=_truncate(angle, 36),
                summary=angle,
                why_it_fits=[
                    f"{benchmark_dna.get('hook_model') or '벤치마크 훅'}과 잘 맞습니다.",
                    f"{target_audience}에게 바로 이해되는 메시지 구조입니다.",
                ],
                tradeoffs=["표현을 강하게 밀면 감성 톤은 줄어들 수 있습니다."],
                recommended=index == 1,
            )
        )
    if not payload:
        payload.append(
            candidate_angle_factory(
                angle_id="angle_1",
                title="기본 기획 방향",
                summary="벤치마크의 구조를 참고하되 우리 제품 정보에 맞게 재작성합니다.",
                why_it_fits=["현재 확보된 정보만으로도 시작 가능한 가장 안전한 방향입니다."],
                tradeoffs=["추가 답변이 오면 더 정교하게 바뀔 수 있습니다."],
                recommended=True,
            )
        )
    return payload[:3]


def _build_planning_decision_cards(
    state: Mapping[str, Any],
    *,
    decision_card_factory: Callable[..., Any],
    decision_option_factory: Callable[..., Any],
) -> list[Any]:
    cards = list(state.get("decision_cards", []) or [])
    payload: list[Any] = []
    for card in cards[:4]:
        slot = str(card.get("slot") or "").strip()
        if not slot:
            continue
        suggested_value = _blank_to_none((state.get("filled_slots", {}) or {}).get(slot))
        options = [
            decision_option_factory(
                option_id=f"{slot}:keep",
                label="현재 방향 유지",
                summary=suggested_value or f"{slot_label(slot)} 방향을 현재 추천안 기준으로 정리합니다.",
                pros=["빠르게 다음 단계로 넘어갈 수 있습니다."],
                cons=["세부 취향이 다르면 수정이 필요할 수 있습니다."],
            ),
            decision_option_factory(
                option_id=f"{slot}:revise",
                label="직접 지정",
                summary=f"{slot_label(slot)}을(를) 사용자가 직접 구체화합니다.",
                pros=["의도 반영이 더 정확합니다."],
                cons=["추가 입력이 필요합니다."],
            ),
        ]
        recommended_option_id = options[0].option_id if card.get("status") in {"suggested", "confirmed"} else options[1].option_id
        payload.append(
            decision_card_factory(
                decision_id=str(card.get("decision_id") or f"decision:{slot}"),
                title=slot_label(slot),
                description=_blank_to_none(card.get("why_needed")) or _blank_to_none(card.get("goal")),
                options=options,
                recommended_option_id=recommended_option_id,
                reason=_blank_to_none(card.get("why_needed")) or _blank_to_none(card.get("goal")),
                required=True,
            )
        )
    return payload


def _build_clarifying_questions(
    state: Mapping[str, Any],
    *,
    clarifying_question_factory: Callable[..., Any],
) -> list[Any]:
    if state.get("has_error"):
        return []
    questions: list[Any] = []
    current_question = _blank_to_none(state.get("current_question"))
    current_target_slots = [str(item).strip() for item in state.get("current_target_slots", []) or [] if str(item).strip()]
    if current_question:
        slot = current_target_slots[0] if current_target_slots else "planning"
        options = _build_clarifying_question_options(state, slot)
        questions.append(
            clarifying_question_factory(
                question_id=f"q_{slot}",
                title=slot_label(slot),
                question=current_question,
                question_type="single_select_with_custom" if options else "short_text",
                options=options,
                required=True,
            )
        )
    for decision in list(state.get("open_decisions", []) or [])[: max(0, 3 - len(questions))]:
        slot = str(decision.get("slot") or "").strip()
        prompt = _blank_to_none(decision.get("question")) or _blank_to_none(decision.get("reason"))
        if not slot or not prompt:
            continue
        question_id = f"q_{slot}"
        if any(item.question_id == question_id for item in questions):
            continue
        options = _build_clarifying_question_options(state, slot)
        questions.append(
            clarifying_question_factory(
                question_id=question_id,
                title=slot_label(slot),
                question=prompt,
                question_type="single_select_with_custom" if options else "short_text",
                options=options,
                required=True,
            )
        )
    return questions


def _build_clarifying_question_options(state: Mapping[str, Any], slot: str) -> list[dict[str, str]]:
    category = str(state.get("category") or state.get("video_type") or "").strip().upper()
    option_labels = _slot_option_labels(slot, category=category)
    return [
        {
            "option_id": f"{slot}:{index + 1}",
            "label": label,
        }
        for index, label in enumerate(option_labels)
    ]


def _slot_option_labels(slot: str, *, category: str) -> list[str]:
    if slot == "hook_point":
        return [
            "성취 결과 강조",
            "문제 제기형 시작",
            "반전 포인트로 시작",
            "결과 장면 먼저 노출",
            "직접 입력",
        ]
    if slot == "story_direction":
        return [
            "결과 먼저",
            "과정 먼저",
            "반전 중심",
            "비교 중심",
            "직접 입력",
        ]
    if slot in {"core_message", "cta_intent"}:
        if category in {"PRODUCT_PROMOTION", "REVIEW", "EVENT_PROMOTION", "VENUE_PROMOTION"}:
            return [
                "편리함 강조",
                "가성비 강조",
                "믿고 살 만함 강조",
                "당장 써보고 싶게",
                "직접 입력",
            ]
        return [
            "성취 결과 강조",
            "노력 과정 강조",
            "현실 조언형 강조",
            "공감 포인트 강조",
            "직접 입력",
        ]
    if slot == "target_reaction":
        return [
            "부러움 유도형",
            "공감 유도형",
            "신뢰 형성형",
            "정보성 납득형",
            "구매 욕구형",
            "직접 입력",
        ]
    if slot == "cta_goal":
        return [
            "댓글 달게 만들기",
            "팔로우하게 만들기",
            "구매하게 만들기",
            "다음 편 기다리게 만들기",
            "직접 입력",
        ]
    if slot == "target_duration_sec":
        return [
            "15초 이내",
            "15~30초",
            "30~45초",
            "45~60초",
            "직접 입력",
        ]
    if slot == "face_plan":
        return [
            "얼굴 노출 가능",
            "얼굴 노출 불가",
            "손만 노출",
            "직접 입력",
        ]
    if slot == "upload_platforms":
        return [
            "유튜브",
            "인스타그램",
            "틱톡",
            "유튜브 + 인스타그램",
            "직접 입력",
        ]
    if slot == "shoot_environment":
        return [
            "집",
            "사무실",
            "매장",
            "야외",
            "직접 입력",
        ]
    return []


def _build_planning_summary(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    planning_artifacts: Any,
    ready_for_approval: bool,
) -> str:
    review = dict(state.get("creative_brief_review", {}) or {})
    if _blank_to_none(review.get("proposed_summary")):
        return str(review["proposed_summary"])
    winning_angle_title = _first_non_empty(
        planning_artifacts.winning_angle.get("title"),
        updated_brief.hook_direction or "현재 추천 훅",
    )
    blockers = planning_artifacts.approval_blockers
    if ready_for_approval:
        return (
            f"{updated_brief.target_audience}에게 '{updated_brief.core_message}'를 전달하는 방향으로 정리됐고, "
            f"레퍼런스 반영은 {winning_angle_title} 중심으로 묶였으며 CTA는 {updated_brief.cta_direction}로 맞추는 안이 가장 적합합니다."
        )
    if blockers:
        blocker_text = blockers[0]
        return (
            f"{updated_brief.target_audience} 기준 기획 방향은 {winning_angle_title}으로 수렴했지만 "
            f"승인 전 '{blocker_text}'를 먼저 해소해야 합니다."
        )
    return (
        f"{updated_brief.target_audience} 기준 기획은 잡혔지만 아직 확인할 결정이 남아 있습니다. "
        f"현재 추천 방향은 {winning_angle_title}이며, CTA는 {updated_brief.cta_direction} 쪽이 유력합니다."
    )


def _build_planning_messages(
    state: Mapping[str, Any],
    *,
    message_factory: Callable[..., Any],
) -> list[Any]:
    messages: list[Any] = []
    for item in state.get("chat_history", []) or []:
        role = str(item.get("role") or "").strip()
        content = str(item.get("content") or "").strip()
        if not role or not content:
            continue
        messages.append(
            message_factory(
                role=role,
                message_type="free_text",
                content=content,
            )
        )
    if not messages:
        product_info = dict(state.get("product_info", {}) or {})
        client_request = _blank_to_none(product_info.get("client_request"))
        if client_request:
            messages.append(
                message_factory(
                    role="user",
                    message_type="free_text",
                    content=client_request,
                )
            )
    return messages


def _build_must_include_phrases(state: Mapping[str, Any]) -> list[str]:
    phrases = _non_empty_list(
        [
            dict(state.get("creative_brief_review", {}) or {}).get("core_promise"),
            dict(state.get("creative_brief", {}) or {}).get("core_message"),
        ]
    )
    return phrases[:3]


def _build_risk_memo(state: Mapping[str, Any]) -> list[str]:
    review = dict(state.get("creative_brief_review", {}) or {})
    claim_safety_report = dict(state.get("claim_safety_report", {}) or {})
    memos = _non_empty_list(review.get("risk_checks"))
    if claim_safety_report.get("safe_usage_instruction"):
        memos.append(str(claim_safety_report["safe_usage_instruction"]))
    return memos[:4]
