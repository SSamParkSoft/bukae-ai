import re
from typing import Any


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


def _clean_product_hint(value: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        return ""
    if "아직 상품/서비스에 대한 구체적인 정보가 제공되지 않았습니다" in cleaned:
        return ""
    return cleaned
