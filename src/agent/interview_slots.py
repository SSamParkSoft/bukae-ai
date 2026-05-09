import re
from typing import Any
from uuid import uuid4


_DEFAULT_SLOT_ORDER = [
    "product_name",
    "product_url",
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "cta_goal",
    "product_problem",
    "product_proof",
    "target_duration_sec",
    "upload_platforms",
    "target_audience",
    "narration_type",
    "face_plan",
    "shoot_environment",
    "style_preference",
    "cta_intent",
]

_CANONICAL_SLOT_ORDER = [
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "cta_goal",
]

_PHASE1_BATCH_BUNDLE_ORDER = [
    "core_message",
    "target_audience",
    "target_duration_sec",
    "narration_type",
    "face_plan",
]

_PHASE1_TECHNICAL_BUNDLE_ORDER = [
    "target_duration_sec",
    "target_audience",
    "narration_type",
    "face_plan",
]

_PHASE2_CONTENT_BUNDLE_ORDER = [
    "style_preference",
    "cta_intent",
]

_SLOT_LABEL_MAP = {
    "core_subject": "홍보할 핵심 대상",
    "viewer_problem": "시청자 문제",
    "main_benefit": "핵심 장점",
    "proof_source": "보여줄 증명 장면",
    "benchmark_transfer_intent": "레퍼런스 적용 방식",
    "production_constraints": "제작 제약",
    "product_name": "상품 이름",
    "product_url": "상품 링크",
    "hook_point": "후킹 방향",
    "story_direction": "스토리 방향",
    "core_message": "핵심 장점",
    "target_reaction": "유도 반응",
    "cta_goal": "CTA 목표",
    "product_problem": "해결하는 문제",
    "product_proof": "믿을 근거",
    "target_duration_sec": "목표 길이",
    "upload_platforms": "업로드 플랫폼",
    "target_audience": "타겟 시청자",
    "narration_type": "나레이션 방식",
    "face_plan": "얼굴 노출 방식",
    "shoot_environment": "촬영 환경",
    "style_preference": "스타일 방향",
    "cta_intent": "마지막 행동 유도",
    "video_type": "영상 유형",
}

_NON_ANSWER_PATTERNS = (
    "없어요",
    "없습니다",
    "잘 모르겠어요",
    "모르겠어요",
    "모르겠습니다",
    "아직 없어요",
    "정해진 건 없어요",
    "상관없어요",
    "아무거나",
)

_URL_ONLY_PATTERNS = (
    "링크만",
    "url만",
    "주소만",
)

_FINAL_CONFIRM_PATTERNS = (
    "없어요",
    "없습니다",
    "충분해요",
    "충분합니다",
    "괜찮아요",
    "다 괜찮아요",
    "더 없어요",
    "추가로 없어요",
    "이대로 좋아요",
)

_BRIEF_CONFIRM_PATTERNS = (
    "이대로 진행",
    "이대로 가자",
    "진행해줘",
    "맞아요",
    "좋아요",
    "좋습니다",
    "오케이",
    "확인",
    "그대로 해줘",
)

_DELEGATION_PATTERNS = (
    "네가",
    "너가",
    "니가",
    "알아서",
    "추천",
    "정해줘",
    "정해주세요",
    "골라줘",
    "선별해줘",
    "맡길게",
    "맡길게요",
)

_DEFAULT_SLOT_CONFIDENCE = {
    "user_provided": 0.95,
    "agent_inferred": 0.72,
    "agent_suggested": 0.55,
    "unknown": 0.0,
}

_SUBSTANTIVE_INTERVIEW_MODES = {
    "phase0_purpose",
    "phase1_product",
    "phase2_product_detail",
    "phase1_batch",
    "phase2_content",
    "claim_safety",
    "brief_review",
    "phase3_confirm",
}

_BRIEF_REVIEW_FEEDBACK_SLOT_KEYWORDS = {
    "product_name": ("상품명", "제품명", "브랜드"),
    "product_url": ("링크", "url", "상세페이지"),
    "hook_point": ("후킹", "훅", "첫 장면", "시작 방식"),
    "story_direction": ("스토리", "전개", "과정", "결과", "반전"),
    "core_message": ("메시지", "핵심 메시지", "한 줄", "포인트"),
    "target_reaction": ("반응", "공감", "신뢰", "부러움", "구매 욕구", "다음 편"),
    "cta_goal": ("cta", "행동 유도", "댓글", "팔로우", "구매", "다음 편"),
    "product_problem": ("문제", "불편", "답답", "페인포인트"),
    "product_proof": ("근거", "증거", "후기", "인증", "스펙", "기능", "가격", "혜택"),
    "target_duration_sec": ("길이", "러닝타임", "분량", "초"),
    "upload_platforms": ("플랫폼", "유튜브", "인스타", "틱톡", "업로드"),
    "target_audience": ("타겟", "타깃", "시청자", "고객층"),
    "narration_type": ("나레이션", "목소리", "tts", "ai 보이스", "직접 녹음"),
    "face_plan": ("얼굴", "등장", "미노출", "손 위주"),
    "shoot_environment": ("촬영", "환경", "장소", "집", "매장", "사무실", "야외"),
    "style_preference": ("스타일", "톤", "분위기", "편집", "레퍼런스", "무드"),
    "cta_intent": ("cta", "행동 유도", "구매", "문의", "클릭", "저장", "팔로우"),
}


def default_required_slots(
    *,
    video_type: str,
    has_product_info: bool,
    face_appears_in_video: bool,
    voice_type: str | None,
) -> list[str]:
    slots = ["target_duration_sec", "target_audience", "core_message", "style_preference"]

    if video_type != "챌린지밈" and voice_type != "tts":
        slots.append("narration_type")

    if video_type != "챌린지밈" and face_appears_in_video:
        slots.append("face_plan")

    if video_type == "상품홍보":
        slots.extend(["product_problem", "product_proof", "cta_intent"])
        if not has_product_info:
            slots.extend(["product_name"])

    return _dedupe_slots(slots)


def normalize_required_slots(
    raw_slots: list[str] | None,
    *,
    video_type: str,
    has_product_info: bool,
    face_appears_in_video: bool,
    voice_type: str | None,
) -> list[str]:
    candidate = [slot for slot in (raw_slots or []) if slot in _DEFAULT_SLOT_ORDER]
    fallback = default_required_slots(
        video_type=video_type,
        has_product_info=has_product_info,
        face_appears_in_video=face_appears_in_video,
        voice_type=voice_type,
    )
    return _dedupe_slots(candidate + fallback)


def slot_label(slot: str) -> str:
    return _SLOT_LABEL_MAP.get(slot, slot)


def analyze_brief_review_feedback(feedback: str | None) -> dict[str, Any]:
    normalized_feedback = " ".join(str(feedback or "").strip().split())
    if not normalized_feedback:
        return {
            "normalized_feedback": "",
            "reopened_slots": [],
            "requested_values": {},
            "resolved_slots": [],
        }

    reopened_slots: list[str] = []
    requested_values: dict[str, str] = {}
    lowered_feedback = normalized_feedback.lower()

    for slot in _DEFAULT_SLOT_ORDER:
        keywords = _BRIEF_REVIEW_FEEDBACK_SLOT_KEYWORDS.get(slot, ())
        if not keywords:
            continue
        if not any(keyword.lower() in lowered_feedback for keyword in keywords):
            continue
        reopened_slots.append(slot)
        requested_value = _extract_brief_review_requested_value(normalized_feedback, keywords)
        if requested_value:
            requested_values[slot] = requested_value

    return {
        "normalized_feedback": normalized_feedback,
        "reopened_slots": reopened_slots,
        "requested_values": requested_values,
        "resolved_slots": [],
    }


def normalize_decision_cards(decision_cards: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen_ids = set()
    for card in decision_cards or []:
        decision_id = str((card or {}).get("decision_id", "")).strip()
        if not decision_id or decision_id in seen_ids:
            continue
        seen_ids.add(decision_id)
        normalized.append(
            {
                "decision_id": decision_id,
                "slot": str((card or {}).get("slot", "")).strip(),
                "goal": str((card or {}).get("goal", "")).strip(),
                "why_needed": str((card or {}).get("why_needed", "")).strip(),
                "acceptance_criteria": str((card or {}).get("acceptance_criteria", "")).strip(),
                "evidence_needed": list((card or {}).get("evidence_needed", []) or []),
                "source": str((card or {}).get("source", "")).strip() or "user",
                "confidence": _safe_float((card or {}).get("confidence", 0.0)),
                "status": str((card or {}).get("status", "")).strip() or "open",
                "priority": _safe_int((card or {}).get("priority", 50), default=50),
            }
        )
    normalized.sort(key=lambda item: item["priority"])
    return normalized


def build_decision_cards(
    *,
    required_slots: list[str] | None = None,
    filled_slots: dict[str, Any] | None = None,
    open_decisions: list[dict[str, Any]],
    slot_preferences: dict[str, Any],
) -> list[dict[str, Any]]:
    required_slots = required_slots or []
    filled_slots = filled_slots or {}
    open_decision_map = {decision.get("slot", ""): decision for decision in normalize_open_decisions(open_decisions)}
    candidate_slots = _dedupe_slots(
        list(required_slots)
        + list(open_decision_map.keys())
        + [slot for slot in slot_preferences.keys() if slot]
    )
    cards: list[dict[str, Any]] = []
    for slot in candidate_slots:
        decision = open_decision_map.get(slot, {})
        preference = slot_preferences.get(slot, {}) or {}
        delegated = preference.get("decision_mode") == "agent_suggested"
        is_reopened = bool(decision.get("reopened"))
        filled_value = filled_slots.get(slot)
        is_confirmed = _is_slot_filled(filled_value) and not is_reopened
        status = "confirmed" if is_confirmed else "suggested" if delegated else "open"
        source = "agent" if delegated and not is_confirmed else "user"
        confidence = 0.55 if delegated else 0.95 if is_confirmed else 0.0
        cards.append(
            {
                "decision_id": f"decision:{slot}",
                "slot": slot,
                "goal": f"{slot_label(slot)}을(를) 확정한다.",
                "why_needed": decision.get("reason") or decision.get("question") or f"{slot_label(slot)} 정보가 더 필요합니다.",
                "acceptance_criteria": f"{slot_label(slot)} 정보가 구체적으로 정리되어 다음 기획 단계로 넘길 수 있어야 합니다.",
                "evidence_needed": [slot],
                "source": source,
                "confidence": confidence,
                "status": status,
                "priority": _safe_int(decision.get("priority", 50), default=50),
            }
        )
    return normalize_decision_cards(cards)


def determine_question_slots(
    *,
    video_type: str,
    required_slots: list[str],
    filled_slots: dict[str, Any],
    trace_log: list[dict[str, Any]] | None = None,
) -> tuple[str, list[str]]:
    unfilled = [
        slot for slot in required_slots
        if not _is_slot_filled(filled_slots.get(slot)) and not _has_reached_follow_up_limit(slot, trace_log)
    ]

    if video_type == "미분류":
        return "phase0_purpose", ["video_type"]

    if video_type == "상품홍보":
        product_foundation_group = ["product_name", "core_message", "product_url"]
        product_foundation_slots = [slot for slot in product_foundation_group if slot in unfilled]
        if product_foundation_slots and (
            "product_name" in product_foundation_slots or "core_message" in product_foundation_slots
        ):
            return "phase1_product", product_foundation_slots[:1]

        product_detail_group = ["product_problem", "product_proof", "cta_intent"]
        product_detail_slots = [slot for slot in product_detail_group if slot in unfilled]
        if product_detail_slots and bool(filled_slots.get("product_name") or filled_slots.get("core_message")):
            return "phase2_product_detail", product_detail_slots[:1]

    prioritized_unfilled = [slot for slot in _category_priority_slots_for_video_type(video_type) if slot in unfilled]
    if prioritized_unfilled:
        return "phase2_content", prioritized_unfilled[:1]

    phase1_group = ["core_message", "target_duration_sec", "target_audience", "narration_type", "face_plan"]
    phase2_group = ["style_preference", "cta_intent"]

    phase1_slots = [slot for slot in phase1_group if slot in unfilled]
    if phase1_slots:
        return "phase1_batch", build_question_bundle(
            mode="phase1_batch",
            required_slots=required_slots,
            filled_slots=filled_slots,
            anchor_slot=phase1_slots[0],
        )

    phase2_slots = [slot for slot in phase2_group if slot in unfilled]
    if phase2_slots:
        return "phase2_content", build_question_bundle(
            mode="phase2_content",
            required_slots=required_slots,
            filled_slots=filled_slots,
            anchor_slot=phase2_slots[0],
        )

    return "phase3_confirm", []


def build_question_bundle(
    *,
    mode: str,
    required_slots: list[str],
    filled_slots: dict[str, Any],
    anchor_slot: str | None = None,
) -> list[str]:
    unfilled = [slot for slot in required_slots if not _is_slot_filled(filled_slots.get(slot))]
    if not unfilled:
        return [anchor_slot] if anchor_slot else []

    if mode == "phase1_batch":
        return _build_phase1_batch_bundle(unfilled, anchor_slot=anchor_slot)
    if mode == "phase2_content":
        return _build_phase2_content_bundle(unfilled, anchor_slot=anchor_slot)
    return [anchor_slot] if anchor_slot else []


def count_substantive_interview_turns(trace_log: list[dict[str, Any]] | None) -> int:
    count = 0
    for entry in trace_log or []:
        if (entry or {}).get("event_type") != "INTERVIEW_QUESTION":
            continue
        if str((entry or {}).get("interview_mode", "")).strip() in _SUBSTANTIVE_INTERVIEW_MODES:
            count += 1
    return count


def count_slot_question_turns(trace_log: list[dict[str, Any]] | None, slot: str) -> int:
    normalized_slot = str(slot or "").strip()
    if not normalized_slot:
        return 0
    count = 0
    for entry in trace_log or []:
        if (entry or {}).get("event_type") != "INTERVIEW_QUESTION":
            continue
        target_slots = [str(item).strip() for item in list((entry or {}).get("target_slots", []) or []) if str(item).strip()]
        if normalized_slot in target_slots:
            count += 1
    return count


def summarize_filled_slots(filled_slots: dict[str, Any]) -> str:
    if not filled_slots:
        return "아직 구조화된 인터뷰 슬롯이 채워지지 않았습니다."

    ordered = []
    for slot in _DEFAULT_SLOT_ORDER:
        value = filled_slots.get(slot)
        if _is_slot_filled(value):
            ordered.append(f"- {slot}: {value}")

    return "\n".join(ordered) if ordered else "아직 구조화된 인터뷰 슬롯이 채워지지 않았습니다."


def parse_answer_into_slots(answer: str, target_slots: list[str]) -> dict[str, Any]:
    normalized_answer = " ".join(answer.strip().split())
    lowered = normalized_answer.lower()
    extracted: dict[str, Any] = {}
    is_non_answer = _is_non_answer(normalized_answer)
    is_url_only_answer = any(pattern in lowered for pattern in _URL_ONLY_PATTERNS)
    segmented_answers = _segment_answer(normalized_answer)
    slot_segments = _build_slot_segments(target_slots, normalized_answer, segmented_answers)

    if "target_duration_sec" in target_slots:
        duration_value = _extract_duration_seconds(
            _extract_slot_focus_text("target_duration_sec", slot_segments, normalized_answer)
        )
        if duration_value is not None:
            extracted["target_duration_sec"] = duration_value

    if "narration_type" in target_slots:
        narration_source = _extract_slot_focus_text("narration_type", slot_segments, normalized_answer)
        narration_lowered = _normalize_narration_text(narration_source)
        if any(keyword in narration_lowered for keyword in ["tts", "ai 보이스", "ai voice", "ai 목소리", "ai목소리", "보이스"]):
            extracted["narration_type"] = "AI_TTS"
        elif any(keyword in narration_source for keyword in ["직접", "녹음", "제 목소리", "내 목소리", "제가 말", "직접 말"]):
            extracted["narration_type"] = "직접녹음"

    if "face_plan" in target_slots:
        face_source = _extract_slot_focus_text("face_plan", slot_segments, normalized_answer)
        if any(keyword in face_source for keyword in ["안 보여", "안보여", "안 나와", "안나와", "미노출", "안 나왔으면", "노출 안", "안 비출", "no"]) or _is_negative_answer(face_source):
            extracted["face_plan"] = "얼굴 미노출"
        elif any(keyword in face_source for keyword in ["보여", "출연", "등장", "나와", "나올", "보일", "yes"]) or _is_affirmative_answer(face_source):
            extracted["face_plan"] = "얼굴 노출"

    if "product_url" in target_slots:
        url_match = re.search(r"https?://\S+", _extract_slot_focus_text("product_url", slot_segments, normalized_answer))
        if url_match:
            extracted["product_url"] = url_match.group(0).rstrip(".,)")

    foundation_slots = {slot for slot in target_slots if slot in {"product_name", "product_url", "core_message"}}
    if (
        "product_name" in target_slots
        and "product_name" not in extracted
        and foundation_slots.issubset({"product_name", "product_url"})
    ):
        product_name_source = _extract_slot_focus_text("product_name", slot_segments, normalized_answer)
        if "product_url" in extracted:
            candidate_name = product_name_source.replace(extracted["product_url"], "").strip(" ,")
            if candidate_name and not is_url_only_answer and not _is_non_answer(candidate_name):
                extracted["product_name"] = candidate_name
        elif product_name_source and not _is_non_answer(product_name_source) and not is_url_only_answer:
            extracted["product_name"] = product_name_source

    foundation_values = _extract_product_foundation_values(
        normalized_answer=normalized_answer,
        target_slots=target_slots,
        already_extracted=extracted,
        is_url_only_answer=is_url_only_answer,
    )
    extracted.update({key: value for key, value in foundation_values.items() if value and key not in extracted})
    product_detail_values = _extract_product_detail_values(
        normalized_answer=normalized_answer,
        target_slots=target_slots,
        already_extracted=extracted,
        slot_segments=slot_segments,
    )
    extracted.update({key: value for key, value in product_detail_values.items() if value and key not in extracted})

    passthrough_slots = {
        "target_audience",
        "core_message",
        "style_preference",
        "video_type",
    }
    for slot in target_slots:
        slot_value = _extract_slot_focus_text(slot, slot_segments, normalized_answer)
        if (
            slot in passthrough_slots
            and slot not in extracted
            and slot_value
            and not _is_non_answer(slot_value)
            and not _is_delegated_decision(slot_value)
        ):
            if slot == "target_audience":
                slot_value = _clean_target_audience_text(slot_value)
                if not _is_valid_target_audience_text(slot_value):
                    continue
            elif slot == "core_message" and looks_like_promotional_proof(slot_value):
                continue
            elif slot == "core_message" and looks_like_problem_statement(slot_value):
                continue
            elif slot == "core_message" and looks_like_cta_intent(slot_value):
                continue
            elif slot == "core_message" and _looks_like_control_confirmation(slot_value):
                continue
            elif slot == "style_preference" and _looks_like_control_confirmation(slot_value):
                continue
            elif slot == "video_type":
                normalized_video_type = _normalize_video_type_text(slot_value)
                slot_value = normalized_video_type or slot_value
            elif slot in {"core_message", "product_problem", "product_proof"}:
                slot_value = _strip_trailing_delegation(slot_value)
            extracted[slot] = slot_value

    return extracted


def analyze_answer_signals(answer: str, target_slots: list[str]) -> dict[str, Any]:
    extracted_slots = parse_answer_into_slots(answer, target_slots)
    slot_preferences = build_slot_preferences(answer, target_slots, extracted_slots)
    for slot, meta in slot_preferences.items():
        if meta.get("decision_mode") == "agent_suggested":
            extracted_slots.pop(slot, None)
    delegated_slots = [
        slot for slot, meta in slot_preferences.items()
        if meta.get("decision_mode") == "agent_suggested"
    ]
    return {
        "extracted_slots": extracted_slots,
        "slot_preferences": slot_preferences,
        "delegated_slots": delegated_slots,
    }


def create_trace_entry(event_type: str, **payload: Any) -> dict[str, Any]:
    entry = {"trace_id": str(uuid4()), "event_type": event_type}
    entry.update(payload)
    return entry


def is_final_confirmation_answer(answer: str) -> bool:
    lowered = " ".join(answer.strip().split()).lower()
    return any(pattern in lowered for pattern in _FINAL_CONFIRM_PATTERNS)


def is_brief_confirmation_answer(answer: str) -> bool:
    lowered = " ".join(answer.strip().split()).lower()
    return any(pattern in lowered for pattern in _BRIEF_CONFIRM_PATTERNS)


def is_confirmation_accept_answer(answer: str) -> bool:
    lowered = " ".join(answer.strip().split()).lower()
    if is_brief_confirmation_answer(answer) or is_final_confirmation_answer(answer):
        return True
    return _is_affirmative_answer(lowered)


def is_confirmation_reject_answer(answer: str) -> bool:
    lowered = " ".join(answer.strip().split()).lower()
    return _is_negative_answer(lowered)


def build_slot_preferences(answer: str, target_slots: list[str], extracted_slots: dict[str, Any]) -> dict[str, Any]:
    normalized_answer = " ".join(answer.strip().split())
    segmented_answers = _segment_answer(normalized_answer)
    slot_segments = _build_slot_segments(target_slots, normalized_answer, segmented_answers)
    preferences: dict[str, Any] = {}

    for slot in target_slots:
        slot_text = _extract_slot_focus_text(slot, slot_segments, normalized_answer).strip()
        if not slot_text:
            continue
        cleaned_slot_text = _strip_trailing_delegation(slot_text).strip()

        if _is_delegated_decision(slot_text):
            preferences[slot] = {
                "decision_mode": "agent_suggested",
                "confidence": _DEFAULT_SLOT_CONFIDENCE["agent_suggested"],
                "raw_answer": slot_text,
            }
            continue

        if slot in extracted_slots:
            preferences[slot] = {
                "decision_mode": "user_provided",
                "confidence": _DEFAULT_SLOT_CONFIDENCE["user_provided"],
                "raw_answer": cleaned_slot_text or slot_text,
                "value": extracted_slots[slot],
            }
            continue

    return preferences


def build_interview_strategy_context(
    *,
    video_type: str,
    benchmark_profile: dict[str, Any] | None,
    content_classification: dict[str, Any] | None,
    target_slots: list[str],
) -> dict[str, Any]:
    benchmark_profile = benchmark_profile or {}
    content_classification = content_classification or {}
    content_category = content_classification.get("content_category", "미분류")
    pacing_cluster = benchmark_profile.get("pacing_cluster", "balanced_pacing")
    subtitle_cluster = benchmark_profile.get("subtitle_cluster", "visual_led")
    narration_cluster = benchmark_profile.get("narration_cluster", "music_or_visual_first")

    video_type_tips = {
        "상품홍보": "상품 장점과 CTA가 바로 촬영 지시로 이어질 수 있게 질문을 구체화해야 함",
        "정보전달": "정보의 핵심 인사이트와 전달 순서를 먼저 확보해야 함",
        "튜토리얼": "완성 목표와 단계별 실패 방지 정보를 먼저 확보해야 함",
        "후기리뷰": "체험 포인트와 총평의 신뢰감을 높일 근거를 우선 물어야 함",
        "브이로그": "감정선과 분위기 표현이 중요하므로 스타일/톤 관련 답변을 더 잘 끌어내야 함",
        "자기서사": "인물의 경험과 전환점, 메시지를 구체적으로 확보해야 함",
        "챌린지밈": "핵심 훅과 재미 포인트를 짧고 강하게 받는 것이 중요함",
        "인터뷰토크": "질문 흐름과 핵심 발언, 시청자 인사이트를 먼저 확보해야 함",
    }

    return {
        "content_category": content_category,
        "pacing_cluster": pacing_cluster,
        "subtitle_cluster": subtitle_cluster,
        "narration_cluster": narration_cluster,
        "target_slots": list(target_slots),
        "strategy_hint": video_type_tips.get(video_type, "핵심 슬롯을 빠르게 채우는 질문이 우선"),
    }


def build_creative_brief(
    *,
    video_type: str,
    filled_slots: dict[str, Any] | None,
    benchmark_dna: dict[str, Any] | None,
    product_info: dict[str, Any] | None,
    candidate_angles: list[str] | None,
) -> dict[str, Any]:
    filled_slots = filled_slots or {}
    benchmark_dna = benchmark_dna or {}
    product_info = product_info or {}
    candidate_angles = candidate_angles or []
    inferred_product_name = extract_product_name_from_info(product_info)
    inferred_reference_url = extract_reference_url_from_info(product_info)

    return {
        "video_type": video_type,
        "target_audience": _sanitize_summary_slot_value("target_audience", filled_slots.get("target_audience")),
        "target_duration_sec": filled_slots.get("target_duration_sec"),
        "narration_type": filled_slots.get("narration_type", ""),
        "face_plan": filled_slots.get("face_plan", ""),
        "core_message": _sanitize_summary_slot_value("core_message", filled_slots.get("core_message")),
        "product_problem": _sanitize_summary_slot_value("product_problem", filled_slots.get("product_problem")),
        "product_proof": _sanitize_summary_slot_value("product_proof", filled_slots.get("product_proof")),
        "style_preference": _sanitize_summary_slot_value("style_preference", filled_slots.get("style_preference")),
        "cta_intent": filled_slots.get("cta_intent", ""),
        "product_name": filled_slots.get("product_name") or inferred_product_name,
        "product_url": filled_slots.get("product_url") or inferred_reference_url,
        "hook_model": benchmark_dna.get("hook_model", ""),
        "edit_rhythm": benchmark_dna.get("edit_rhythm", ""),
        "visual_formula": benchmark_dna.get("visual_formula", ""),
        "lead_angle": candidate_angles[0] if candidate_angles else "",
    }


def summarize_creative_brief(creative_brief: dict[str, Any] | None) -> str:
    if not creative_brief:
        return "아직 정리된 기획 브리프가 없습니다."

    lines = []
    ordered_keys = [
        ("video_type", "영상 유형"),
        ("product_name", "상품/서비스"),
        ("lead_angle", "추천 기획 각도"),
        ("target_audience", "타겟 시청자"),
        ("core_message", "핵심 메시지"),
        ("product_problem", "해결하는 문제"),
        ("product_proof", "보여줄 증명 장면"),
        ("target_duration_sec", "목표 길이"),
        ("narration_type", "나레이션"),
        ("face_plan", "얼굴 노출"),
        ("style_preference", "스타일 취향"),
        ("cta_intent", "CTA 방향"),
    ]

    for key, label in ordered_keys:
        value = _sanitize_summary_slot_value(key, creative_brief.get(key))
        if _is_slot_filled(value):
            lines.append(f"- {label}: {value}")

    return "\n".join(lines) if lines else "아직 정리된 기획 브리프가 없습니다."


def normalize_open_decisions(open_decisions: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen_slots = set()
    for decision in open_decisions or []:
        slot = str((decision or {}).get("slot", "")).strip()
        if not slot or slot in seen_slots:
            continue
        seen_slots.add(slot)
        normalized.append(
            {
                "slot": slot,
                "question": str((decision or {}).get("question", "")).strip(),
                "reason": str((decision or {}).get("reason", "")).strip(),
                "priority": int((decision or {}).get("priority", 50)),
                "reopened": bool((decision or {}).get("reopened", False)),
                "requested_value": str((decision or {}).get("requested_value", "")).strip(),
            }
        )
    return normalized


def _extract_brief_review_requested_value(feedback: str, keywords: tuple[str, ...]) -> str:
    keyword_pattern = "|".join(
        re.escape(keyword) for keyword in sorted(keywords, key=len, reverse=True)
    )
    patterns = [
        rf"(?:{keyword_pattern})\s*(?:은|는|이|가)\s*[\"']?(.+?)[\"']?\s*(?:로|으로)\s*(?:바꿔|바꾸|변경|수정|맞춰|잡아)",
        rf"(?:{keyword_pattern})\s*(?:은|는|이|가)\s*[\"']?(.+?)[\"']?\s*$",
    ]
    for pattern in patterns:
        match = re.search(pattern, feedback, re.IGNORECASE)
        if not match:
            continue
        candidate = " ".join(str(match.group(1) or "").strip().split())
        candidate = re.sub(
            r"\s*(?:로|으로)?\s*(?:바꿔.*|바꾸.*|변경.*|수정.*|맞춰.*|잡아.*)$",
            "",
            candidate,
            flags=re.IGNORECASE,
        ).strip(" '\"")
        if candidate:
            return candidate
    return ""


def extract_product_text_from_info(product_info: dict[str, Any] | None) -> str:
    if not product_info:
        return ""
    candidates = [
        product_info.get("product_info_text"),
        product_info.get("productInfoText"),
        product_info.get("client_request"),
        product_info.get("description"),
        product_info.get("summary"),
    ]
    for value in candidates:
        cleaned = _clean_product_hint(value)
        if cleaned:
            return cleaned
    return ""


def extract_reference_url_from_info(product_info: dict[str, Any] | None) -> str:
    if not product_info:
        return ""
    for key in ("product_url", "product_info_url", "productInfoUrl", "reference_url", "referenceUrl"):
        cleaned = _clean_product_hint(product_info.get(key))
        if cleaned and cleaned != "제공된 링크 없음":
            return cleaned
    text = extract_product_text_from_info(product_info)
    match = re.search(r"https?://\S+", text)
    return match.group(0).rstrip(".,)") if match else ""


def extract_product_name_from_info(product_info: dict[str, Any] | None) -> str:
    if not product_info:
        return ""
    for key in ("product_name", "productName", "service_name", "serviceName"):
        cleaned = _clean_product_hint(product_info.get(key))
        if cleaned:
            return cleaned

    text = extract_product_text_from_info(product_info)
    if not text:
        return ""

    labeled_patterns = (
        r"(?:상품명|제품명|모델명|서비스명)\s*[:：]\s*([^\n,;/]+)",
        r"(?:상품명|제품명|모델명|서비스명)\s*은\s*([^\n,;/]+)",
    )
    for pattern in labeled_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return _clean_product_hint(match.group(1).strip())

    english_candidates = [
        _clean_product_hint(match.group(1).strip())
        for match in re.finditer(
            r"([A-Z][A-Za-z0-9]+(?:\s+[A-Za-z0-9][A-Za-z0-9-]*){1,4})(?:은|는|이|가|을|를|의)?(?=\s|$|[,.!/])",
            text,
        )
    ]
    english_candidates = [candidate for candidate in english_candidates if candidate]
    if english_candidates:
        return max(english_candidates, key=len)

    first_line = text.splitlines()[0].strip()
    first_line = re.sub(r"https?://\S+", "", first_line).strip(" ,-")
    if 2 <= len(first_line) <= 40 and not any(token in first_line for token in ("설명", "특징", "스펙", "장점", "혜택")):
        return _clean_product_hint(first_line)
    return ""


def _dedupe_slots(slots: list[str]) -> list[str]:
    seen = set()
    ordered = []
    for slot in _DEFAULT_SLOT_ORDER + [slot for slot in slots if slot not in _DEFAULT_SLOT_ORDER]:
        if slot in slots and slot not in seen:
            seen.add(slot)
            ordered.append(slot)
    return ordered


def _category_priority_slots_for_video_type(video_type: str) -> list[str]:
    normalized = str(video_type or "").strip()
    if normalized in {"상품홍보", "후기리뷰"}:
        return ["core_message", "target_reaction", "cta_goal", "hook_point", "story_direction"]
    if normalized in {"정보전달", "튜토리얼"}:
        return ["core_message", "story_direction", "target_reaction", "cta_goal", "hook_point"]
    if normalized in {"브이로그", "자기서사", "인터뷰토크"}:
        return list(_CANONICAL_SLOT_ORDER)
    if normalized in {"챌린지밈"}:
        return ["hook_point", "target_reaction", "story_direction", "cta_goal", "core_message"]
    return list(_CANONICAL_SLOT_ORDER)


def _build_phase1_batch_bundle(unfilled_slots: list[str], *, anchor_slot: str | None = None) -> list[str]:
    available = [slot for slot in _PHASE1_BATCH_BUNDLE_ORDER if slot in unfilled_slots]
    if not available:
        return [anchor_slot] if anchor_slot else []

    if anchor_slot == "core_message" or (anchor_slot is None and "core_message" in available):
        bundle = ["core_message"] if "core_message" in available else []
        for slot in ("target_audience", "target_duration_sec"):
            if slot in available and slot not in bundle:
                bundle.append(slot)
            if len(bundle) >= 2:
                break
        return bundle or available[:1]

    if anchor_slot in _PHASE1_TECHNICAL_BUNDLE_ORDER:
        bundle = [anchor_slot]
        for slot in _PHASE1_TECHNICAL_BUNDLE_ORDER:
            if slot in available and slot not in bundle:
                bundle.append(slot)
            if len(bundle) >= 3:
                break
        return bundle

    technical_available = [slot for slot in _PHASE1_TECHNICAL_BUNDLE_ORDER if slot in available]
    if technical_available:
        return technical_available[:3]
    return available[:1]


def _build_phase2_content_bundle(unfilled_slots: list[str], *, anchor_slot: str | None = None) -> list[str]:
    available = [slot for slot in _PHASE2_CONTENT_BUNDLE_ORDER if slot in unfilled_slots]
    if not available:
        return [anchor_slot] if anchor_slot else []

    if anchor_slot and anchor_slot in available:
        return [anchor_slot] + [slot for slot in available if slot != anchor_slot]
    return available[:2]


def _safe_int(value: Any, *, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _is_slot_filled(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def _has_reached_follow_up_limit(slot: str, trace_log: list[dict[str, Any]] | None, *, limit: int = 2) -> bool:
    return count_slot_question_turns(trace_log, slot) >= limit


def _is_non_answer(value: str) -> bool:
    lowered = value.strip().lower()
    return any(pattern in lowered for pattern in _NON_ANSWER_PATTERNS)


def _is_delegated_decision(value: str) -> bool:
    lowered = value.strip().lower()
    return any(pattern in lowered for pattern in _DELEGATION_PATTERNS)


def _is_affirmative_answer(value: str) -> bool:
    lowered = value.strip().lower()
    if not lowered:
        return False
    if _is_negative_answer(lowered):
        return False
    return bool(
        re.search(
            r"^(응|네|예|맞아|맞아요|그래|그럴게|그럴거야|가능|가능해|가능해요|괜찮아|괜찮아요)\b|"
            r"\b(나와도|보여줄|보일|출연할|등장할)\b",
            lowered,
        )
    )


def _is_negative_answer(value: str) -> bool:
    lowered = value.strip().lower()
    return bool(
        re.search(
            r"^(아니|안돼|안 돼|싫어)\b|"
            r"\b(안해|안 할|안할|안나와|안 나와|미노출|말고|빼고|no)\b",
            lowered,
        )
    )


def _extract_duration_seconds(value: str) -> int | None:
    normalized = " ".join(str(value or "").strip().split()).lower()
    duration_match = re.search(
        r"(\d{1,3})\s*(?:~|-|에서|내외)?\s*(\d{1,3})?\s*초(?:\s*(?:정도|쯤|내외))?(?:로|로해|로 해|으로)?",
        normalized,
    )
    if not duration_match:
        duration_match = re.fullmatch(
            r"(?:한\s*)?(\d{1,3})(?:\s*(?:정도|쯤|내외))?[?？!.,]*",
            normalized,
        )
    if not duration_match:
        return None
    first_value = int(duration_match.group(1))
    second_group = duration_match.group(2) if duration_match.lastindex and duration_match.lastindex >= 2 else None
    second_value = int(second_group) if second_group else first_value
    return max(15, min(60, int(round((first_value + second_value) / 2))))


def _clean_target_audience_text(value: str) -> str:
    cleaned = re.sub(r"(?:한\s*)?\d{1,3}\s*(?:~|-|에서|내외)?\s*\d{0,3}\s*초(?:정도)?[?？]?", "", value)
    cleaned = re.sub(r"\b(?:이고|이고요|이고 한|한)\b", " ", cleaned)
    cleaned = re.sub(r"(?:이고요?|인데요?|인데|이고)\s*$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.?")
    return cleaned


def _is_valid_target_audience_text(value: str) -> bool:
    cleaned = _clean_target_audience_text(str(value or ""))
    if not cleaned:
        return False
    if _looks_like_control_confirmation(cleaned):
        return False
    if re.fullmatch(r"\d+[가-힣]+", cleaned) and "대" not in cleaned and "세" not in cleaned:
        return False
    return True


def _looks_like_control_confirmation(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    return is_brief_confirmation_answer(text) or is_final_confirmation_answer(text)


def _normalize_video_type_text(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text in _SLOT_LABEL_MAP:
        return ""
    lowered = text.lower()
    if "상품홍보" in text or any(keyword in lowered for keyword in ("홍보", "광고", "프로모션", "판매")):
        return "상품홍보"
    if any(keyword in lowered for keyword in ("브이로그", "vlog")):
        return "브이로그"
    if any(keyword in lowered for keyword in ("리뷰", "후기")):
        return "후기리뷰"
    if any(keyword in lowered for keyword in ("튜토리얼", "정보", "가이드", "방법", "설명")):
        return "튜토리얼" if "튜토리얼" in text else "정보전달"
    if any(keyword in lowered for keyword in ("브랜딩", "자기소개", "포트폴리오")):
        return "자기서사"
    if any(keyword in lowered for keyword in ("예능", "재미", "밈", "웃긴", "엔터")):
        return "챌린지밈"
    if any(keyword in lowered for keyword in ("인터뷰", "토크", "대화")):
        return "인터뷰토크"
    return ""


def _sanitize_summary_slot_value(slot: str, value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if slot == "target_audience":
        cleaned = _clean_target_audience_text(text)
        return cleaned if _is_valid_target_audience_text(cleaned) else ""
    if slot in {"core_message", "style_preference", "product_problem", "product_proof"}:
        return "" if _looks_like_control_confirmation(text) else text
    return text


def _strip_trailing_delegation(value: str) -> str:
    cleaned = re.sub(
        r"(?:[, ]*(?:나머진?|나머지는|그 외는?|그건|스타일은?|cta는?|타겟은?).{0,20}?(?:알아서|정해줘|추천해줘|골라줘).*)$",
        "",
        value,
        flags=re.IGNORECASE,
    )
    return cleaned.strip(" ,.?")


def _segment_answer(answer: str) -> list[str]:
    markers = tuple(re.finditer(r"(?:^|\s)([①②③④⑤]|[1-5][\.\)])\s*", answer))
    if len(markers) < 2:
        return []

    segments: list[str] = []
    for index, match in enumerate(markers):
        start = match.end()
        end = markers[index + 1].start() if index + 1 < len(markers) else len(answer)
        segment = answer[start:end].strip(" ,")
        if segment:
            segments.append(segment)
    return segments


def _build_slot_segments(target_slots: list[str], normalized_answer: str, segmented_answers: list[str]) -> dict[str, str]:
    if not segmented_answers:
        return {}

    mapping: dict[str, str] = {}
    for slot, segment in zip(target_slots, segmented_answers):
        cleaned = segment.strip()
        if cleaned:
            mapping[slot] = cleaned

    if "product_name" in target_slots and "product_name" not in mapping and "product_url" in mapping:
        candidate_name = normalized_answer.replace(mapping["product_url"], "").strip(" ,")
        if candidate_name:
            mapping["product_name"] = candidate_name

    return mapping


def _extract_slot_focus_text(slot: str, slot_segments: dict[str, str], normalized_answer: str) -> str:
    if slot in slot_segments:
        return slot_segments[slot]

    lowered = normalized_answer.lower()

    if slot == "face_plan":
        if "얼굴" in normalized_answer:
            if any(keyword in normalized_answer for keyword in ["안 보여", "안보여", "안 나와", "안나와", "미노출", "노출 안", "안 비출"]):
                return "안 나와"
            if any(keyword in normalized_answer for keyword in ["나올", "나와", "보여", "출연", "등장"]):
                return "나올"
        return normalized_answer

    if slot == "narration_type":
        narration_lowered = _normalize_narration_text(normalized_answer)
        if any(keyword in narration_lowered for keyword in ["tts", "ai 보이스", "ai voice", "ai 목소리", "ai목소리", "보이스"]):
            return "tts"
        if any(keyword in normalized_answer for keyword in ["직접", "녹음", "제 목소리", "내 목소리", "제가 말", "직접 말"]):
            return "직접"
        return normalized_answer

    if slot == "target_duration_sec":
        duration_match = re.search(r"((?:한\s*)?\d{1,3}\s*(?:~|-|에서|내외)?\s*\d{0,3}\s*초)", normalized_answer)
        if duration_match:
            return duration_match.group(1).strip()
        return normalized_answer

    pattern_map = {
        "target_audience": r"(?:타겟(?:\s*시청자)?(?:는|은)?\s*)([^,.;\n]+)",
        "style_preference": r"(?:스타일(?:은|는)?\s*)([^,.;\n]+)",
        "core_message": r"(?:핵심\s*메시지(?:는|은)?\s*)([^,.;\n]+)",
        "cta_intent": r"(?:cta|콜투액션|행동\s*유도)(?:는|은)?\s*([^,.;\n]+)",
    }

    pattern = pattern_map.get(slot)
    if not pattern:
        return normalized_answer

    match = re.search(pattern, normalized_answer, re.IGNORECASE)
    if match:
        return (match.group(1) or "").strip()

    return normalized_answer


def _normalize_narration_text(text: str) -> str:
    return str(text or "").lower().replace("_", " ").replace("-", " ")


def _extract_product_foundation_values(
    *,
    normalized_answer: str,
    target_slots: list[str],
    already_extracted: dict[str, Any],
    is_url_only_answer: bool,
) -> dict[str, str]:
    extracted: dict[str, str] = {}
    if is_url_only_answer:
        return extracted
    base_text = normalized_answer

    existing_url = already_extracted.get("product_url")
    if existing_url:
        base_text = base_text.replace(existing_url, " ")
    base_text = _strip_trailing_delegation(base_text)
    base_text = re.sub(r"(?:링크는?\s*(?:없어요|없고|없음))", " ", base_text)
    base_text = re.sub(r"\s+", " ", base_text).strip(" ,.?")

    if "product_name" in target_slots and "product_name" not in already_extracted:
        product_name_match = re.match(r"(.+?)(?:이야|예요|입니다|이고|인데|야|고)\s+(.+)", base_text)
        if product_name_match:
            candidate_name = product_name_match.group(1).strip(" ,.?")
            if candidate_name and not _is_non_answer(candidate_name):
                extracted["product_name"] = candidate_name
                base_text = product_name_match.group(2).strip(" ,.?")
        elif len(base_text) <= 24 and not _is_non_answer(base_text):
            extracted["product_name"] = base_text

    if "core_message" in target_slots and "core_message" not in already_extracted:
        core_text = re.sub(r"^(?:상품명은|제품명은|제품은|상품은)\s*", "", base_text).strip(" ,.?")
        core_text = _strip_trailing_delegation(core_text)
        if (
            core_text
            and not _is_non_answer(core_text)
            and not _is_delegated_decision(core_text)
            and not looks_like_promotional_proof(core_text)
            and not looks_like_problem_statement(core_text)
            and not looks_like_cta_intent(core_text)
        ):
            extracted["core_message"] = core_text

    return extracted


def _extract_product_detail_values(
    *,
    normalized_answer: str,
    target_slots: list[str],
    already_extracted: dict[str, Any],
    slot_segments: dict[str, str],
) -> dict[str, str]:
    extracted: dict[str, str] = {}
    detail_slots = {slot for slot in target_slots if slot in {"product_problem", "product_proof", "cta_intent"}}
    if not detail_slots:
        return extracted

    cleaned_answer = _strip_trailing_delegation(normalized_answer)
    clauses = [
        clause.strip(" ,.?")
        for clause in re.split(r"[,\n]|(?:\s+그리고\s+)|(?:\s+근데\s+)|(?:\s+그래서\s+)", cleaned_answer)
        if clause.strip(" ,.?")
    ]

    proof_keywords = ("후기", "리뷰", "인증", "보증", "평점", "별점", "kc", "특허", "정품", "배터리", "시간", "숫자", "판매", "기능", "할인", "%", "쿠폰", "이벤트", "특가")
    problem_keywords = (
        "불편", "귀찮", "번거", "힘들", "문제", "먼지", "충전", "손에", "무거", "소음",
        "시간이 오래", "걸려", "빨리 꺼", "금방 꺼", "오래 못", "짧아", "방전", "배터리가 너무 빨리",
    )
    cta_keywords = ("구매", "주문", "문의", "상담", "방문", "클릭", "들어오", "보러", "문의하", "사게", "사보", "알아보")

    proof_clause = next((clause for clause in clauses if any(keyword in clause.lower() for keyword in proof_keywords)), "")
    problem_clause = next((clause for clause in clauses if any(keyword in clause for keyword in problem_keywords)), "")
    cta_clause = next((clause for clause in clauses if any(keyword in clause for keyword in cta_keywords)), "")

    if "product_problem" in target_slots and "product_problem" not in already_extracted:
        segmented_problem = slot_segments.get("product_problem", "").strip()
        if segmented_problem and not _is_non_answer(segmented_problem):
            extracted["product_problem"] = _strip_trailing_delegation(segmented_problem)
        elif problem_clause:
            extracted["product_problem"] = problem_clause
        elif (
            len(detail_slots) == 1
            and not _is_non_answer(cleaned_answer)
            and not _is_delegated_decision(cleaned_answer)
            and looks_like_problem_statement(cleaned_answer)
        ):
            extracted["product_problem"] = cleaned_answer

    if "product_proof" in target_slots and "product_proof" not in already_extracted:
        segmented_proof = slot_segments.get("product_proof", "").strip()
        if segmented_proof and not _is_non_answer(segmented_proof):
            extracted["product_proof"] = _strip_trailing_delegation(segmented_proof)
        elif proof_clause:
            extracted["product_proof"] = proof_clause
        elif (
            len(detail_slots) == 1
            and not _is_non_answer(cleaned_answer)
            and not _is_delegated_decision(cleaned_answer)
            and looks_like_promotional_proof(cleaned_answer)
        ):
            extracted["product_proof"] = cleaned_answer

    if "cta_intent" in target_slots and "cta_intent" not in already_extracted:
        segmented_cta = slot_segments.get("cta_intent", "").strip()
        if segmented_cta and not _is_delegated_decision(segmented_cta) and not _is_non_answer(segmented_cta):
            extracted["cta_intent"] = _strip_trailing_delegation(segmented_cta)
        elif cta_clause and not _is_delegated_decision(cta_clause):
            extracted["cta_intent"] = cta_clause
        elif (
            len(detail_slots) == 1
            and not _is_non_answer(cleaned_answer)
            and not _is_delegated_decision(cleaned_answer)
            and looks_like_cta_intent(cleaned_answer)
        ):
            extracted["cta_intent"] = cleaned_answer

    return extracted


def _clean_product_hint(value: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        return ""
    if "아직 상품/서비스에 대한 구체적인 정보가 제공되지 않았습니다" in cleaned:
        return ""
    return cleaned


def looks_like_promotional_proof(value: str) -> bool:
    lowered = value.lower()
    promo_keywords = ("할인", "후기", "리뷰", "평점", "별점", "%", "쿠폰", "이벤트", "특가")
    benefit_keywords = ("자동", "흡입", "충전", "배터리", "절약", "강력", "편해", "깨끗", "비움", "센서")
    if any(keyword in lowered for keyword in promo_keywords) and not any(keyword in lowered for keyword in benefit_keywords):
        return True
    return False


def looks_like_problem_statement(value: str) -> bool:
    lowered = value.lower()
    problem_keywords = (
        "불편", "귀찮", "번거", "힘들", "문제", "무거", "소음",
        "시간이 오래", "걸려", "빨리 꺼", "금방 꺼", "오래 못", "짧아", "방전",
        "답답", "불안", "계속 꽂아", "자주 충전", "배터리가 너무 빨리",
        "손이 더 많이 가", "손이 많이 가", "손이 가", "먼지 묻", "먼지가 묻",
    )
    return any(keyword in lowered for keyword in problem_keywords)


def looks_like_cta_intent(value: str) -> bool:
    lowered = value.lower()
    cta_keywords = (
        "구매", "주문", "문의", "상담", "방문", "클릭", "들어오", "보러",
        "신청", "예약", "저장", "공유", "팔로우", "문의하", "사게", "사보",
        "알아보", "추천해줘",
    )
    return any(keyword in lowered for keyword in cta_keywords)
