from __future__ import annotations

from collections.abc import Callable
from typing import Any, Mapping

from src.agent.interview_slots import slot_label
from src.platform.planning.planning_state_payload_support import (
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
    if not payload and state.get("detail_gap_state"):
        return []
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
    detail_gap_state = state.get("detail_gap_state") if isinstance(state.get("detail_gap_state"), Mapping) else {}
    if state.get("has_error") or state.get("ready_for_approval") or detail_gap_state.get("is_sufficient") is True:
        return []
    questions: list[Any] = []
    max_questions = max(1, int(state.get("max_clarifying_questions") or 6))
    current_question = _blank_to_none(state.get("current_question"))
    current_target_slots = [str(item).strip() for item in state.get("current_target_slots", []) or [] if str(item).strip()]
    if current_question:
        slot = current_target_slots[0] if current_target_slots else "planning"
        override = _question_override_for_slot(state, slot)
        decision = _open_decision_for_slot(state, slot)
        options = _override_options(override) or _override_options(decision) or _build_clarifying_question_options(state, slot)
        questions.append(
            clarifying_question_factory(
                question_id=_override_text(override, "question_id", _override_text(decision, "question_id", f"q_{slot}")),
                slot_key=slot,
                title=_override_text(override, "title", _override_text(decision, "title", slot_label(slot))),
                question=_override_text(override, "question", current_question),
                reference_insight=_override_text(override, "reference_insight", _build_question_reference_insight(state, slot)),
                reference_application=_override_text(
                    override,
                    "reference_application",
                    _override_text(decision, "reference_application", ""),
                ),
                question_axis=_override_text(override, "question_axis", _override_text(decision, "question_axis", "")),
                reason_why_asked=_override_text(
                    override,
                    "reason_why_asked",
                    _override_text(decision, "reason_why_asked", _build_question_reason(state, slot)),
                ),
                question_type="single_select_with_custom" if options else "short_text",
                options=options,
                allow_custom=_override_bool(override, "allow_custom", _override_bool(decision, "allow_custom", True)),
                custom_placeholder=_override_text(
                    override,
                    "custom_placeholder",
                    _override_text(decision, "custom_placeholder", _build_custom_placeholder(slot)),
                ),
                required=_override_bool(override, "required", _override_bool(decision, "required", True)),
                priority=int(decision.get("priority") or 1),
            )
        )
    priority_cursor = len(questions) + 1
    for decision in list(state.get("open_decisions", []) or [])[: max(0, max_questions - len(questions))]:
        slot = str(decision.get("slot") or "").strip()
        prompt = _blank_to_none(decision.get("question")) or _blank_to_none(decision.get("reason"))
        if not slot or not prompt:
            continue
        question_id = f"q_{slot}"
        if any(getattr(item, "slot_key", "") == slot or item.question_id == question_id for item in questions):
            continue
        override = _question_override_for_slot(state, slot)
        options = _override_options(override) or _override_options(decision) or _build_clarifying_question_options(state, slot)
        questions.append(
            clarifying_question_factory(
                question_id=_override_text(override, "question_id", _override_text(decision, "question_id", question_id)),
                slot_key=slot,
                title=_override_text(override, "title", _override_text(decision, "title", slot_label(slot))),
                question=_override_text(override, "question", prompt),
                reference_insight=_override_text(
                    override,
                    "reference_insight",
                    _override_text(decision, "reference_insight", _build_question_reference_insight(state, slot)),
                ),
                reference_application=_override_text(
                    override,
                    "reference_application",
                    _override_text(decision, "reference_application", ""),
                ),
                question_axis=_override_text(override, "question_axis", _override_text(decision, "question_axis", "")),
                reason_why_asked=_override_text(
                    override,
                    "reason_why_asked",
                    _override_text(decision, "reason_why_asked", _blank_to_none(decision.get("reason")) or _build_question_reason(state, slot)),
                ),
                question_type=_override_text(
                    override,
                    "response_type",
                    _override_text(decision, "response_type", "single_select_with_custom" if options else "short_text"),
                ),
                options=options,
                allow_custom=_override_bool(override, "allow_custom", _override_bool(decision, "allow_custom", True)),
                custom_placeholder=_override_text(
                    override,
                    "custom_placeholder",
                    _override_text(decision, "custom_placeholder", _build_custom_placeholder(slot)),
                ),
                required=_override_bool(override, "required", _override_bool(decision, "required", True)),
                priority=int(decision.get("priority") or priority_cursor),
            )
        )
        priority_cursor += 1
    if len(questions) < max_questions:
        for slot in _additional_priority_question_slots(state):
            question_id = f"q_{slot}"
            if any(getattr(item, "slot_key", "") == slot or item.question_id == question_id for item in questions):
                continue
            override = _question_override_for_slot(state, slot)
            options = _override_options(override) or _build_clarifying_question_options(state, slot)
            prompt = _build_slot_prompt(state, slot)
            if not prompt:
                continue
            questions.append(
                clarifying_question_factory(
                    question_id=_override_text(override, "question_id", question_id),
                    slot_key=slot,
                    title=_override_text(override, "title", slot_label(slot)),
                    question=_override_text(override, "question", prompt),
                    reference_insight=_override_text(override, "reference_insight", _build_question_reference_insight(state, slot)),
                    reference_application=_override_text(override, "reference_application", ""),
                    question_axis=_override_text(override, "question_axis", ""),
                    reason_why_asked=_override_text(override, "reason_why_asked", _build_question_reason(state, slot)),
                    question_type="single_select_with_custom" if options else "short_text",
                    options=options,
                    allow_custom=_override_bool(override, "allow_custom", True),
                    custom_placeholder=_override_text(override, "custom_placeholder", _build_custom_placeholder(slot)),
                    required=_override_bool(override, "required", slot not in {"shoot_environment", "target_duration_sec", "face_plan"}),
                    priority=len(questions) + 1,
                )
            )
            if len(questions) >= max_questions:
                break
    return questions


def _question_override_for_slot(state: Mapping[str, Any], slot: str) -> Mapping[str, Any]:
    overrides = state.get("clarifying_question_overrides") or []
    if isinstance(overrides, Mapping):
        raw = overrides.get(slot)
        return raw if isinstance(raw, Mapping) else {}
    if not isinstance(overrides, list):
        return {}
    for item in overrides:
        if not isinstance(item, Mapping):
            continue
        if str(item.get("slot_key") or item.get("slotKey") or "").strip() == slot:
            return item
    return {}


def _open_decision_for_slot(state: Mapping[str, Any], slot: str) -> Mapping[str, Any]:
    for item in state.get("open_decisions", []) or []:
        if not isinstance(item, Mapping):
            continue
        if str(item.get("slot") or item.get("slot_key") or item.get("slotKey") or "").strip() == slot:
            return item
    return {}


def _override_text(override: Mapping[str, Any], key: str, fallback: str) -> str:
    camel_key = "".join([key.split("_")[0], *[part.capitalize() for part in key.split("_")[1:]]])
    return _blank_to_none(override.get(key)) or _blank_to_none(override.get(camel_key)) or fallback


def _override_bool(override: Mapping[str, Any], key: str, fallback: bool) -> bool:
    camel_key = "".join([key.split("_")[0], *[part.capitalize() for part in key.split("_")[1:]]])
    value = override.get(key) if key in override else override.get(camel_key)
    if value is None:
        return fallback
    return bool(value)


def _override_options(override: Mapping[str, Any]) -> list[dict[str, str]]:
    raw_options = override.get("options")
    if not isinstance(raw_options, list):
        return []
    options: list[dict[str, str]] = []
    for index, raw_option in enumerate(raw_options, start=1):
        if isinstance(raw_option, Mapping):
            label = _blank_to_none(raw_option.get("label")) or _blank_to_none(raw_option.get("value"))
            value = _blank_to_none(raw_option.get("value")) or label
            option_id = _blank_to_none(raw_option.get("option_id")) or _blank_to_none(raw_option.get("optionId")) or f"option:{index}"
            description = (
                _blank_to_none(raw_option.get("description"))
                or _blank_to_none(raw_option.get("why_recommended"))
                or _blank_to_none(raw_option.get("whyRecommended"))
            )
        else:
            label = str(raw_option or "").strip()
            value = label
            option_id = f"option:{index}"
            description = None
        if not label:
            continue
        item = {"option_id": option_id, "label": label, "value": value}
        if description:
            item["description"] = description
        options.append(item)
    return options[:6]


def _build_clarifying_question_options(state: Mapping[str, Any], slot: str) -> list[dict[str, str]]:
    category = str(state.get("category") or state.get("video_type") or "").strip().upper()
    option_labels = _slot_option_labels(slot, category=category)
    return [
        {
            "option_id": f"{slot}:{index + 1}",
            "label": label,
            "value": label,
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
        if category in {"PRODUCT_PROMOTION", "REVIEW"}:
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


def _additional_priority_question_slots(state: Mapping[str, Any]) -> list[str]:
    supported_slots = {
        "hook_point",
        "story_direction",
        "core_message",
        "target_reaction",
        "cta_goal",
        "target_audience",
        "target_duration_sec",
        "face_plan",
        "shoot_environment",
        "product_name",
    }
    canonical_slot_state = dict(state.get("canonical_slot_state") or {})
    priority_slots = [str(item).strip() for item in canonical_slot_state.get("priority_slots", []) or [] if str(item).strip()]
    missing_slots = [str(item).strip() for item in canonical_slot_state.get("missing_slots", []) or [] if str(item).strip()]
    missing_supporting = [str(item).strip() for item in canonical_slot_state.get("missing_supporting_slots", []) or [] if str(item).strip()]
    ordered = [*priority_slots, *missing_slots, *missing_supporting]
    deduped: list[str] = []
    for slot in ordered:
        if slot and slot in supported_slots and slot not in deduped:
            deduped.append(slot)
    return deduped


def _build_slot_prompt(state: Mapping[str, Any], slot: str) -> str:
    category = str(state.get("category") or state.get("video_type") or "").strip().upper()
    prompt_map = {
        "hook_point": "이번 영상은 어떤 방식으로 시작하는 게 가장 맞나요?",
        "story_direction": "이 영상을 어떤 전개 흐름으로 풀어가는 게 가장 자연스러울까요?",
        "core_message": "이번 영상에서 시청자가 가장 분명히 기억해야 할 핵심 메시지는 무엇인가요?",
        "target_reaction": "시청자가 보고 어떤 반응을 느끼면 가장 좋을까요?",
        "cta_goal": "이 영상을 보고 시청자가 가장 먼저 했으면 하는 행동은 무엇인가요?",
        "target_audience": "누가 보면 이 영상을 가장 필요하게 느낄까요?",
        "target_duration_sec": "이번 영상 길이는 어느 정도가 가장 적절할까요?",
        "face_plan": "이번 영상에서 어느 정도까지 직접 등장할 수 있나요?",
        "shoot_environment": "지금 실제로 활용 가능한 촬영 환경은 어느 쪽에 가깝나요?",
        "product_name": "이번 영상에서 중심으로 다룰 대상은 무엇인가요?",
    }
    if slot == "product_name" and category == "REVIEW":
        return "이번 영상에서 직접 써보거나 경험한 대상은 무엇인가요?"
    return prompt_map.get(slot, f"{slot_label(slot)}은(는) 어느 쪽이 가장 가까운가요?")


def _build_question_reference_insight(state: Mapping[str, Any], slot: str) -> str:
    benchmark_profile = dict(state.get("skeleton_data", {}) or {}).get("benchmark_profile") or {}
    benchmark_profile = dict(benchmark_profile or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    planning_llm_context = dict(state.get("planning_llm_context") or {})
    evidence_summary = dict(planning_llm_context.get("analysis_evidence_summary") or {})
    hook_summary = _blank_to_none(benchmark_profile.get("hook_summary"))
    profile_summary = _blank_to_none(benchmark_profile.get("profile_summary"))
    hook_model = _blank_to_none(benchmark_dna.get("hook_model"))
    edit_rhythm = _blank_to_none(benchmark_dna.get("edit_rhythm"))
    headline = _blank_to_none(evidence_summary.get("headline"))
    key_points = [str(item).strip() for item in evidence_summary.get("key_points", []) or [] if str(item).strip()]

    slot_specific = {
        "hook_point": hook_summary or hook_model or headline,
        "story_direction": profile_summary or edit_rhythm or headline,
        "core_message": headline or profile_summary,
        "target_reaction": benchmark_profile.get("target_audience_guess") or headline,
        "cta_goal": headline or _first_non_empty(*key_points[:1], ""),
        "shoot_environment": _first_non_empty(*key_points[:1], profile_summary or "", ""),
        "target_duration_sec": edit_rhythm or profile_summary,
    }
    insight = _blank_to_none(slot_specific.get(slot))
    if insight:
        return insight
    if key_points:
        return key_points[0]
    return "벤치마킹 분석과 현재 프리세팅을 함께 읽어 이 질문이 우선 필요하다고 판단했습니다."


def _build_question_reason(state: Mapping[str, Any], slot: str) -> str:
    canonical_slot_state = dict(state.get("canonical_slot_state") or {})
    reopened_slots = {str(item).strip() for item in canonical_slot_state.get("reopened_slots", []) or [] if str(item).strip()}
    if slot in reopened_slots:
        return f"이 슬롯은 수정 요청으로 다시 확인이 필요합니다."
    if slot in {"hook_point", "story_direction", "core_message", "target_reaction", "cta_goal"}:
        return f"{slot_label(slot)}이 비어 있으면 pt.2 대화와 브리프 방향이 불안정해집니다."
    if slot == "shoot_environment":
        return "촬영 가능한 환경이 없으면 실제로 만들 수 있는 장면 구성이 흔들립니다."
    if slot == "product_name":
        return "영상의 중심 대상이 불분명하면 훅과 메시지가 흐려집니다."
    return f"{slot_label(slot)} 정보를 먼저 확인해야 다음 기획 단계로 안정적으로 넘어갈 수 있습니다."


def _build_custom_placeholder(slot: str) -> str:
    placeholders = {
        "hook_point": "예: 문제를 먼저 던지고 바로 해결 장면을 보여주고 싶어요",
        "story_direction": "예: 결과를 먼저 보여주고 그 이유를 뒤에서 설명하고 싶어요",
        "core_message": "예: 비싸도 결국 오래 쓰는 게 더 이득이라는 메시지",
        "target_reaction": "예: 공감하면서도 바로 저장하고 싶게 만들고 싶어요",
        "cta_goal": "예: 댓글보다 저장과 팔로우를 더 유도하고 싶어요",
        "target_audience": "예: 첫 구매를 고민하는 20대 직장인",
        "shoot_environment": "예: 집 책상 위 탑뷰, 사무실 셀프캠, 매장 내부 촬영 가능",
    }
    return placeholders.get(slot, "직접 원하는 방향을 입력해 주세요")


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
        message_type = str(item.get("message_type") or item.get("messageType") or "free_text").strip() or "free_text"
        messages.append(
            message_factory(
                role=role,
                message_type=message_type,
                content=content,
                payload=dict(item.get("payload") or {}),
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
