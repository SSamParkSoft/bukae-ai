import re
from typing import Any
from uuid import uuid4


_DEFAULT_SLOT_ORDER = [
    "target_duration_sec",
    "target_audience",
    "narration_type",
    "face_plan",
    "core_message",
    "style_preference",
    "cta_intent",
    "product_name",
    "product_url",
]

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


def default_required_slots(
    *,
    video_type: str,
    has_product_info: bool,
    face_appears_in_video: bool,
    voice_type: str | None,
) -> list[str]:
    slots = ["target_duration_sec", "target_audience", "core_message", "style_preference"]

    if video_type != "엔터테인먼트" and voice_type != "tts":
        slots.append("narration_type")

    if video_type != "엔터테인먼트" and face_appears_in_video:
        slots.append("face_plan")

    if video_type == "상품홍보":
        slots.append("cta_intent")
        if not has_product_info:
            slots.extend(["product_name", "product_url"])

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


def determine_question_slots(
    *,
    video_type: str,
    required_slots: list[str],
    filled_slots: dict[str, Any],
) -> tuple[str, list[str]]:
    unfilled = [slot for slot in required_slots if not _is_slot_filled(filled_slots.get(slot))]

    if video_type == "미분류":
        return "phase0_purpose", ["video_type"]

    phase1_group = ["face_plan", "narration_type", "target_duration_sec", "target_audience"]
    phase2_group = ["product_name", "product_url", "core_message", "style_preference", "cta_intent"]

    phase1_slots = [slot for slot in phase1_group if slot in unfilled]
    if phase1_slots:
        return "phase1_batch", phase1_slots

    phase2_slots = [slot for slot in phase2_group if slot in unfilled]
    if phase2_slots:
        return "phase2_content", phase2_slots

    return "phase3_confirm", []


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
        duration_value = _extract_duration_seconds(slot_segments.get("target_duration_sec", normalized_answer))
        if duration_value is not None:
            extracted["target_duration_sec"] = duration_value

    if "narration_type" in target_slots:
        narration_source = slot_segments.get("narration_type", normalized_answer)
        narration_lowered = narration_source.lower()
        if any(keyword in narration_lowered for keyword in ["tts", "ai 보이스", "ai voice", "ai목소리", "보이스"]):
            extracted["narration_type"] = "AI_TTS"
        elif any(keyword in narration_source for keyword in ["직접", "녹음", "제 목소리", "내 목소리", "제가 말", "직접 말"]):
            extracted["narration_type"] = "직접녹음"

    if "face_plan" in target_slots:
        face_source = slot_segments.get("face_plan", normalized_answer)
        if any(keyword in face_source for keyword in ["안 보여", "안보여", "안 나와", "안나와", "미노출", "안 나왔으면", "노출 안", "안 비출", "no"]):
            extracted["face_plan"] = "얼굴 미노출"
        elif any(keyword in face_source for keyword in ["보여", "출연", "등장", "나와", "나올", "보일", "yes"]):
            extracted["face_plan"] = "얼굴 노출"

    if "product_url" in target_slots:
        url_match = re.search(r"https?://\S+", slot_segments.get("product_url", normalized_answer))
        if url_match:
            extracted["product_url"] = url_match.group(0).rstrip(".,)")

    if "product_name" in target_slots and "product_name" not in extracted:
        product_name_source = slot_segments.get("product_name", normalized_answer)
        if "product_url" in extracted:
            candidate_name = product_name_source.replace(extracted["product_url"], "").strip(" ,")
            if candidate_name and not is_url_only_answer and not _is_non_answer(candidate_name):
                extracted["product_name"] = candidate_name
        elif product_name_source and not _is_non_answer(product_name_source) and not is_url_only_answer:
            extracted["product_name"] = product_name_source

    passthrough_slots = {
        "target_audience",
        "core_message",
        "style_preference",
        "cta_intent",
        "video_type",
    }
    for slot in target_slots:
        slot_value = slot_segments.get(slot, normalized_answer)
        if slot in passthrough_slots and slot not in extracted and slot_value and not _is_non_answer(slot_value):
            extracted[slot] = slot_value

    return extracted


def create_trace_entry(event_type: str, **payload: Any) -> dict[str, Any]:
    entry = {"trace_id": str(uuid4()), "event_type": event_type}
    entry.update(payload)
    return entry


def is_final_confirmation_answer(answer: str) -> bool:
    lowered = " ".join(answer.strip().split()).lower()
    return any(pattern in lowered for pattern in _FINAL_CONFIRM_PATTERNS)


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
        "개인브랜딩": "인물의 캐릭터와 전문성 표현이 핵심이므로 말투/캐릭터 슬롯을 우선 파악해야 함",
        "일상브이로그": "감정선과 분위기 표현이 중요하므로 스타일/톤 관련 답변을 더 잘 끌어내야 함",
        "정보튜토리얼": "정보의 핵심 인사이트와 전달 순서를 먼저 확보해야 함",
        "후기리뷰": "체험 포인트와 총평의 신뢰감을 높일 근거를 우선 물어야 함",
        "엔터테인먼트": "핵심 훅과 재미 포인트를 짧고 강하게 받는 것이 중요함",
        "이벤트장소홍보": "현장 포인트와 방문 유도 CTA가 질문의 핵심이어야 함",
    }

    return {
        "content_category": content_category,
        "pacing_cluster": pacing_cluster,
        "subtitle_cluster": subtitle_cluster,
        "narration_cluster": narration_cluster,
        "target_slots": list(target_slots),
        "strategy_hint": video_type_tips.get(video_type, "핵심 슬롯을 빠르게 채우는 질문이 우선"),
    }


def _dedupe_slots(slots: list[str]) -> list[str]:
    seen = set()
    ordered = []
    for slot in _DEFAULT_SLOT_ORDER + [slot for slot in slots if slot not in _DEFAULT_SLOT_ORDER]:
        if slot in slots and slot not in seen:
            seen.add(slot)
            ordered.append(slot)
    return ordered


def _is_slot_filled(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def _is_non_answer(value: str) -> bool:
    lowered = value.strip().lower()
    return any(pattern in lowered for pattern in _NON_ANSWER_PATTERNS)


def _extract_duration_seconds(value: str) -> int | None:
    duration_match = re.search(r"(\d{1,3})\s*(?:~|-|에서|내외)?\s*(\d{1,3})?\s*초", value)
    if not duration_match:
        return None
    first_value = int(duration_match.group(1))
    second_value = int(duration_match.group(2)) if duration_match.group(2) else first_value
    return max(15, min(60, int(round((first_value + second_value) / 2))))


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
