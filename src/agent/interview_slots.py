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

_DEFAULT_SLOT_CONFIDENCE = {
    "user_provided": 0.95,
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

    return {
        "normalized_feedback": normalized_feedback,
        "reopened_slots": [],
        "requested_values": {},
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
    extracted: dict[str, Any] = {}
    segmented_answers = _segment_answer(normalized_answer)
    slot_segments = _build_slot_segments(target_slots, normalized_answer, segmented_answers)

    if "target_duration_sec" in target_slots:
        duration_value = _extract_duration_seconds(
            _extract_slot_focus_text("target_duration_sec", slot_segments, normalized_answer)
        )
        if duration_value is not None:
            extracted["target_duration_sec"] = duration_value

    if "product_url" in target_slots:
        url_match = re.search(r"https?://\S+", _extract_slot_focus_text("product_url", slot_segments, normalized_answer))
        if url_match:
            extracted["product_url"] = url_match.group(0).rstrip(".,)")

    text_slots = {
        "product_name",
        "hook_point",
        "story_direction",
        "core_message",
        "target_reaction",
        "cta_goal",
        "product_problem",
        "product_proof",
        "target_audience",
        "narration_type",
        "face_plan",
        "shoot_environment",
        "style_preference",
        "cta_intent",
        "video_type",
    }

    for slot in target_slots:
        if slot in extracted or slot not in text_slots:
            continue
        slot_value = slot_segments.get(slot, "").strip()
        if not slot_value and len(target_slots) == 1:
            slot_value = normalized_answer
        if not slot_value:
            continue
        if slot == "video_type":
            slot_value = _normalize_video_type_text(slot_value)
            if not slot_value:
                continue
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
    return False


def is_brief_confirmation_answer(answer: str) -> bool:
    return False


def is_confirmation_accept_answer(answer: str) -> bool:
    return False


def is_confirmation_reject_answer(answer: str) -> bool:
    return False


def build_slot_preferences(answer: str, target_slots: list[str], extracted_slots: dict[str, Any]) -> dict[str, Any]:
    normalized_answer = " ".join(answer.strip().split())
    segmented_answers = _segment_answer(normalized_answer)
    slot_segments = _build_slot_segments(target_slots, normalized_answer, segmented_answers)
    preferences: dict[str, Any] = {}

    for slot in target_slots:
        slot_text = slot_segments.get(slot, "").strip()
        if not slot_text and len(target_slots) == 1 and slot in extracted_slots:
            slot_text = normalized_answer
        if not slot_text:
            continue

        if slot in extracted_slots:
            preferences[slot] = {
                "decision_mode": "user_provided",
                "confidence": _DEFAULT_SLOT_CONFIDENCE["user_provided"],
                "raw_answer": slot_text,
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


def _normalize_video_type_text(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    exact_map = {
        "상품홍보": "상품홍보",
        "정보전달": "정보전달",
        "튜토리얼": "튜토리얼",
        "후기리뷰": "후기리뷰",
        "브이로그": "브이로그",
        "자기서사": "자기서사",
        "챌린지밈": "챌린지밈",
        "인터뷰토크": "인터뷰토크",
    }
    return exact_map.get(text, "")


def _sanitize_summary_slot_value(slot: str, value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text


def _strip_trailing_delegation(value: str) -> str:
    return str(value or "").strip(" ,.?")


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

    if slot == "target_duration_sec":
        duration_match = re.search(r"((?:한\s*)?\d{1,3}\s*(?:~|-|에서|내외)?\s*\d{0,3}\s*초)", normalized_answer)
        if duration_match:
            return duration_match.group(1).strip()
        return normalized_answer

    return normalized_answer


def _clean_product_hint(value: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        return ""
    if "아직 상품/서비스에 대한 구체적인 정보가 제공되지 않았습니다" in cleaned:
        return ""
    return cleaned
