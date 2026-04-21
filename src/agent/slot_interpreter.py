"""
Slot interpretation helpers for interview answers.
"""

from __future__ import annotations

import json
import re
from typing import Any

from src.agent.interview_slots import (
    is_brief_confirmation_answer,
    is_final_confirmation_answer,
    looks_like_cta_intent,
    looks_like_problem_statement,
    looks_like_promotional_proof,
)
from src.agent.llm_client import llm_client
from src.utils.runtime_logger import logger

EXTRACTOR_SLOT_SET = {
    "product_name",
    "video_type",
    "hook_point",
    "story_direction",
    "core_message",
    "target_reaction",
    "cta_goal",
    "target_audience",
    "style_preference",
    "product_problem",
    "product_proof",
    "cta_intent",
    "upload_platforms",
    "shoot_environment",
}

CLASSIFIER_SLOT_SET = {
    "video_type",
    "face_plan",
    "narration_type",
    "target_duration_sec",
}

ALLOWED_VIDEO_TYPES = {
    "상품홍보",
    "개인브랜딩",
    "일상브이로그",
    "정보튜토리얼",
    "후기리뷰",
    "엔터테인먼트",
    "이벤트장소홍보",
    "미분류",
}


def should_prioritize_llm_answer_interpretation(target_slots: list[str]) -> bool:
    return is_extractor_slot_set(target_slots)


def is_extractor_slot_set(target_slots: list[str]) -> bool:
    return bool(target_slots) and all(slot in EXTRACTOR_SLOT_SET for slot in target_slots)


def is_classifier_slot_set(target_slots: list[str]) -> bool:
    return bool(target_slots) and all(slot in CLASSIFIER_SLOT_SET for slot in target_slots)


def merge_interpreted_slots(
    parsed_slots: dict[str, Any],
    interpreted_slots: dict[str, Any],
    *,
    prefer_interpreted: bool,
) -> dict[str, Any]:
    if not prefer_interpreted:
        return _merge_dicts(parsed_slots, interpreted_slots)

    merged = dict(parsed_slots)
    merged.update(interpreted_slots)
    return merged


def merge_llm_slot_preferences(
    slot_preferences: dict[str, Any],
    interpreted_slots: dict[str, Any],
    *,
    raw_answer: str,
) -> dict[str, Any]:
    merged = dict(slot_preferences or {})
    for key, value in dict(interpreted_slots or {}).items():
        if key not in merged and value is not None and str(value).strip():
            merged[key] = {
                "decision_mode": "user_provided",
                "confidence": 0.88,
                "raw_answer": str(raw_answer or "").strip(),
                "value": value,
            }
    return merged


async def maybe_enrich_answer_signals_with_llm(
    *,
    answer_signals: dict[str, Any],
    user_answer: str,
    target_slots: list[str],
    current_question: str | None,
) -> dict[str, Any]:
    if not target_slots:
        return answer_signals

    extracted_slots = dict(answer_signals.get("extracted_slots", {}) or {})
    slot_preferences = dict(answer_signals.get("slot_preferences", {}) or {})

    if should_prioritize_llm_answer_interpretation(target_slots):
        llm_target_slots = list(target_slots)
        prefer_interpreted = True
    else:
        llm_target_slots = [slot for slot in target_slots if slot not in extracted_slots]
        prefer_interpreted = False

    if not llm_target_slots:
        return answer_signals

    llm_interpreted = await interpret_answer_with_llm(
        user_answer=user_answer,
        target_slots=llm_target_slots,
        current_question=current_question,
        existing_extracted=extracted_slots,
    )
    if not llm_interpreted:
        return answer_signals

    return {
        **answer_signals,
        "extracted_slots": merge_interpreted_slots(
            extracted_slots,
            llm_interpreted,
            prefer_interpreted=prefer_interpreted,
        ),
        "slot_preferences": merge_llm_slot_preferences(
            slot_preferences,
            llm_interpreted,
            raw_answer=user_answer,
        ),
    }


async def interpret_answer_with_llm(
    *,
    user_answer: str,
    target_slots: list[str],
    current_question: str | None,
    existing_extracted: dict[str, Any],
) -> dict[str, Any]:
    if target_slots == ["video_type"]:
        return await classify_video_type_with_llm(
            user_answer=user_answer,
            current_question=current_question,
        )
    if target_slots == ["product_name"]:
        return await extract_product_name_with_llm(
            user_answer=user_answer,
            current_question=current_question,
        )

    if is_classifier_slot_set(target_slots):
        return await interpret_classifier_slots_with_llm(
            user_answer=user_answer,
            target_slots=target_slots,
            current_question=current_question,
            existing_extracted=existing_extracted,
        )

    if is_extractor_slot_set(target_slots):
        return await interpret_extractor_slots_with_llm(
            user_answer=user_answer,
            target_slots=target_slots,
            current_question=current_question,
            existing_extracted=existing_extracted,
        )

    classifier_slots = [slot for slot in target_slots if slot in CLASSIFIER_SLOT_SET]
    extractor_slots = [slot for slot in target_slots if slot in EXTRACTOR_SLOT_SET and slot not in classifier_slots]
    merged: dict[str, Any] = {}
    if classifier_slots:
        merged.update(
            await interpret_classifier_slots_with_llm(
                user_answer=user_answer,
                target_slots=classifier_slots,
                current_question=current_question,
                existing_extracted=existing_extracted,
            )
        )
    if extractor_slots:
        merged.update(
            await interpret_extractor_slots_with_llm(
                user_answer=user_answer,
                target_slots=extractor_slots,
                current_question=current_question,
                existing_extracted=existing_extracted,
            )
        )
    return merged


async def interpret_extractor_slots_with_llm(
    *,
    user_answer: str,
    target_slots: list[str],
    current_question: str | None,
    existing_extracted: dict[str, Any],
) -> dict[str, Any]:
    supported_slots = {
        "product_name",
        "video_type",
        "hook_point",
        "story_direction",
        "core_message",
        "target_reaction",
        "cta_goal",
        "product_problem",
        "product_proof",
        "cta_intent",
        "target_audience",
        "target_duration_sec",
        "style_preference",
        "upload_platforms",
        "shoot_environment",
    }
    if not target_slots or any(slot not in supported_slots for slot in target_slots):
        return {}

    prompt_data = llm_client.load_prompt("answer_interpreter_prompt")
    schema = {
        "type": "object",
        "properties": {
            "extracted_slots": {"type": "object"},
            "confidence": {"type": "number"},
            "rationale": {"type": "string"},
        },
        "required": ["extracted_slots", "confidence", "rationale"],
    }
    try:
        response = await llm_client.generate_json_structured_async(
            system_instruction=prompt_data.get("system_instruction", ""),
            prompt=prompt_data.get("prompt_template", "").format(
                target_slots_dump=json.dumps(target_slots, ensure_ascii=False),
                current_question=str(current_question or ""),
                user_answer=str(user_answer or ""),
                existing_extracted_dump=json.dumps(existing_extracted or {}, ensure_ascii=False),
            ),
            schema=schema,
            route="fast",
        )
        confidence = float(response.get("confidence", 0.0) or 0.0)
        raw_extracted = canonicalize_interpreted_slot_keys(
            dict(response.get("extracted_slots", {}) or {})
        )
        extracted = {
            key: value for key, value in raw_extracted.items()
            if key in target_slots and str(value).strip()
        }
        if not extracted:
            logger.info(
                "[Workflow] 답변 LLM 해석 결과가 비어 있습니다: "
                f"target_slots={target_slots}, confidence={confidence:.2f}, "
                f"rationale={str(response.get('rationale') or '').strip()}"
            )
            return {}
        min_confidence = min_llm_confidence_for_slots(target_slots)
        if confidence < min_confidence:
            logger.info(
                "[Workflow] 답변 LLM 해석을 confidence 부족으로 무시합니다: "
                f"target_slots={target_slots}, confidence={confidence:.2f}, "
                f"min_confidence={min_confidence:.2f}, extracted={extracted or '-'}"
            )
            return {}
        sanitized = sanitize_interpreted_slots(extracted)
        if not sanitized and extracted:
            logger.info(
                "[Workflow] 답변 LLM 해석 결과가 정규화 과정에서 비워졌습니다: "
                f"target_slots={target_slots}, extracted={extracted}"
            )
        elif sanitized:
            logger.info(
                "[Workflow] 답변 LLM 해석 성공: "
                f"target_slots={target_slots}, confidence={confidence:.2f}, sanitized={sanitized}"
            )
        return sanitized
    except Exception as exc:
        logger.warning(f"[Workflow] 답변 LLM 해석을 건너뜁니다: {exc}")
        return {}


async def interpret_classifier_slots_with_llm(
    *,
    user_answer: str,
    target_slots: list[str],
    current_question: str | None,
    existing_extracted: dict[str, Any],
) -> dict[str, Any]:
    supported_slots = {"face_plan", "narration_type", "target_duration_sec", "video_type"}
    if not target_slots or any(slot not in supported_slots for slot in target_slots):
        return {}

    schema = {
        "type": "object",
        "properties": {
            "extracted_slots": {"type": "object"},
            "confidence": {"type": "number"},
            "rationale": {"type": "string"},
        },
        "required": ["extracted_slots", "confidence", "rationale"],
    }
    prompt = (
        "너는 숏폼 제작 인터뷰에서 분류형 슬롯만 정규화하는 해석기다.\n"
        "target_slots에 포함된 슬롯만 다뤄라.\n"
        "가능한 슬롯:\n"
        "- face_plan: 얼굴 노출 | 얼굴 미노출\n"
        "- narration_type: AI_TTS | 직접녹음\n"
        "- target_duration_sec: 15~60 범위 정수\n"
        "- video_type: 상품홍보 | 개인브랜딩 | 일상브이로그 | 정보튜토리얼 | 후기리뷰 | 엔터테인먼트 | 이벤트장소홍보 | 미분류\n"
        "규칙:\n"
        "- extracted_slots 키는 반드시 snake_case만 사용한다.\n"
        "- 답변이 명확하면 confidence와 무관하게 가장 가까운 정규값을 반환한다.\n"
        "- 모호하면 extracted_slots를 빈 객체로 둔다.\n\n"
        f"현재 질문 대상 슬롯:\n{json.dumps(target_slots, ensure_ascii=False)}\n\n"
        f"직전 질문:\n{str(current_question or '')}\n\n"
        f"유저 답변:\n{str(user_answer or '')}\n\n"
        f"이미 추출된 슬롯:\n{json.dumps(existing_extracted or {}, ensure_ascii=False)}\n"
    )
    try:
        response = await llm_client.generate_json_structured_async(
            system_instruction="짧은 한국어 답변을 분류형 인터뷰 슬롯으로 정규화한다.",
            prompt=prompt,
            schema=schema,
            route="fast",
        )
        confidence = float(response.get("confidence", 0.0) or 0.0)
        raw_extracted = canonicalize_interpreted_slot_keys(
            dict(response.get("extracted_slots", {}) or {})
        )
        extracted = {
            key: value for key, value in raw_extracted.items()
            if key in target_slots and str(value).strip()
        }
        if not extracted:
            logger.info(
                "[Workflow] classifier LLM 해석 결과가 비어 있습니다: "
                f"target_slots={target_slots}, confidence={confidence:.2f}, "
                f"rationale={str(response.get('rationale') or '').strip()}"
            )
            return {}
        sanitized = sanitize_interpreted_slots(extracted)
        if not sanitized and extracted:
            logger.info(
                "[Workflow] classifier LLM 해석 결과가 정규화 과정에서 비워졌습니다: "
                f"target_slots={target_slots}, extracted={extracted}"
            )
            return {}
        logger.info(
            "[Workflow] classifier LLM 해석 성공: "
            f"target_slots={target_slots}, confidence={confidence:.2f}, sanitized={sanitized}"
        )
        return sanitized
    except Exception as exc:
        logger.warning(f"[Workflow] classifier LLM 해석을 건너뜁니다: {exc}")
        return {}


async def extract_product_name_with_llm(
    *,
    user_answer: str,
    current_question: str | None,
) -> dict[str, Any]:
    schema = {
        "type": "object",
        "properties": {
            "product_name": {"type": "string"},
            "confidence": {"type": "number"},
            "rationale": {"type": "string"},
        },
        "required": ["product_name", "confidence", "rationale"],
    }
    prompt = (
        "너는 숏폼 제작 인터뷰에서 상품명 또는 제품 종류를 짧게 정리하는 추출기다.\n"
        "질문은 '상품 이름이나 제품 종류를 알려주세요' 문맥이다.\n"
        "규칙:\n"
        "- 답변에 따옴표로 감싼 이름이 있으면 그 이름을 우선 사용한다.\n"
        "- 정확한 모델명이 없어도 제품 종류가 분명하면 그 제품 종류를 product_name으로 둔다.\n"
        "- '최강 로봇청소기', '로봇청소기야', 'd787 로봇청소기' 같은 답은 비우지 말고 핵심 이름을 추출한다.\n"
        "- '내가 만든 제품인데 이름이 \"최강 로봇청소기\"야' -> '최강 로봇청소기'\n"
        "- '로봇청소기야' -> '로봇청소기'\n"
        "- 답변이 확인/거절/모름 표현이면 빈 문자열을 반환한다.\n"
        "- confidence는 참고용이며, product_name이 분명하면 낮아도 값을 유지한다.\n\n"
        f"직전 질문:\n{str(current_question or '')}\n\n"
        f"유저 답변:\n{str(user_answer or '')}\n"
    )
    try:
        response = await llm_client.generate_json_structured_async(
            system_instruction="짧은 한국어 답변에서 상품명 또는 제품 종류를 추출한다.",
            prompt=prompt,
            schema=schema,
            route="fast",
        )
        raw_product_name = str(response.get("product_name") or "").strip()
        confidence = float(response.get("confidence", 0.0) or 0.0)
        product_name = normalize_interpreted_slot_value("product_name", raw_product_name)
        if product_name and not looks_like_empty_product_name(product_name):
            logger.info(
                "[Workflow] product_name 추출 성공: "
                f"confidence={confidence:.2f}, product_name={product_name}, "
                f"rationale={str(response.get('rationale') or '').strip()}"
            )
            return {"product_name": product_name}
        logger.info(
            "[Workflow] product_name 추출을 유지하지 않습니다: "
            f"confidence={confidence:.2f}, raw_product_name={raw_product_name or '-'}, "
            f"rationale={str(response.get('rationale') or '').strip()}"
        )
        return {}
    except Exception as exc:
        logger.warning(f"[Workflow] product_name 전용 LLM 추출을 건너뜁니다: {exc}")
        return {}


async def classify_video_type_with_llm(
    *,
    user_answer: str,
    current_question: str | None,
) -> dict[str, Any]:
    schema = {
        "type": "object",
        "properties": {
            "video_type": {
                "type": "string",
                "enum": sorted(ALLOWED_VIDEO_TYPES),
            },
            "confidence": {"type": "number"},
            "rationale": {"type": "string"},
        },
        "required": ["video_type", "confidence", "rationale"],
    }
    prompt = (
        "너는 숏폼 제작 인터뷰의 첫 질문 답변을 분류하는 분류기다.\n"
        "유저가 만들고 싶은 영상 유형을 아래 라벨 중 하나로 반드시 고른다.\n"
        "가능한 라벨: 상품홍보, 개인브랜딩, 일상브이로그, 정보튜토리얼, 후기리뷰, 엔터테인먼트, 이벤트장소홍보, 미분류\n"
        "규칙:\n"
        "- '상품 홍보', '홍보 영상', '광고', '내 상품', '제품 소개', '팔고 싶어'는 상품홍보\n"
        "- '브이로그', '일상', '하루', '데일리'는 일상브이로그\n"
        "- '리뷰', '후기', '써봤는데'는 후기리뷰\n"
        "- '정보', '방법', '가이드', '설명', '튜토리얼'은 정보튜토리얼\n"
        "- '브랜딩', '자기소개', '회사 소개', '포트폴리오'는 개인브랜딩\n"
        "- '웃긴', '예능', '밈', '재미'는 엔터테인먼트\n"
        "- '행사', '매장', '공간', '장소', '오픈'은 이벤트장소홍보\n"
        "- 정말 불가능할 때만 미분류를 고른다.\n"
        "- confidence는 참고용이며 낮아도 가장 가까운 라벨은 반드시 고른다.\n\n"
        f"직전 질문:\n{str(current_question or '')}\n\n"
        f"유저 답변:\n{str(user_answer or '')}\n"
    )
    try:
        response = await llm_client.generate_json_structured_async(
            system_instruction="짧은 한국어 답변을 영상 유형 라벨 하나로 분류한다.",
            prompt=prompt,
            schema=schema,
            route="fast",
        )
        video_type = normalize_interpreted_slot_value("video_type", response.get("video_type"))
        confidence = float(response.get("confidence", 0.0) or 0.0)
        if video_type and video_type != "미분류":
            logger.info(
                "[Workflow] video_type 분류 성공: "
                f"confidence={confidence:.2f}, video_type={video_type}, "
                f"rationale={str(response.get('rationale') or '').strip()}"
            )
            return {"video_type": video_type}
        logger.info(
            "[Workflow] video_type 분류를 유지하지 않습니다: "
            f"confidence={confidence:.2f}, raw_video_type={response.get('video_type')}, "
            f"rationale={str(response.get('rationale') or '').strip()}"
        )
        return {}
    except Exception as exc:
        logger.warning(f"[Workflow] video_type 전용 LLM 분류를 건너뜁니다: {exc}")
        return {}


def canonicalize_interpreted_slot_keys(extracted: dict[str, Any]) -> dict[str, Any]:
    alias_map = {
        "videoType": "video_type",
        "productName": "product_name",
        "hookPoint": "hook_point",
        "storyDirection": "story_direction",
        "productProblem": "product_problem",
        "productProof": "product_proof",
        "targetReaction": "target_reaction",
        "ctaGoal": "cta_goal",
        "ctaIntent": "cta_intent",
        "targetAudience": "target_audience",
        "targetDurationSec": "target_duration_sec",
        "stylePreference": "style_preference",
        "narrationType": "narration_type",
        "facePlan": "face_plan",
        "uploadPlatforms": "upload_platforms",
        "shootEnvironment": "shoot_environment",
    }
    normalized: dict[str, Any] = {}
    for key, value in dict(extracted or {}).items():
        normalized[alias_map.get(str(key), str(key))] = value
    return normalized


def min_llm_confidence_for_slots(target_slots: list[str]) -> float:
    slot_set = set(target_slots or [])
    if slot_set.intersection({"narration_type", "face_plan"}):
        return 0.8
    if slot_set.intersection({"video_type", "product_name"}):
        return 0.55
    return 0.65


def sanitize_interpreted_slots(extracted: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for key, value in (extracted or {}).items():
        normalized_value = normalize_interpreted_slot_value(key, value)
        if normalized_value is not None:
            sanitized[key] = normalized_value
    return sanitized


def normalize_interpreted_slot_value(key: str, value: Any) -> Any | None:
    text = str(value or "").strip()
    if not text:
        return None

    lowered = text.lower()
    normalized_ascii = lowered.replace("_", " ").replace("-", " ")

    if key == "core_message":
        if (
            looks_like_promotional_proof(text)
            or looks_like_problem_statement(text)
            or looks_like_cta_intent(text)
            or is_brief_confirmation_answer(text)
            or is_final_confirmation_answer(text)
        ):
            return None
        return text
    if key == "hook_point":
        return None if is_brief_confirmation_answer(text) or is_final_confirmation_answer(text) else text
    if key == "story_direction":
        return None if is_brief_confirmation_answer(text) or is_final_confirmation_answer(text) else text
    if key == "product_name":
        cleaned = re.sub(r"(?:라고|이라도|이라고|라서|인데|입니다|이에요|예요|이야|야)\b.*$", "", text).strip(" ,.!?~")
        cleaned = re.sub(r"^(?:내|저희|우리)\s+", "", cleaned).strip()
        if not cleaned or is_brief_confirmation_answer(cleaned) or is_final_confirmation_answer(cleaned):
            return None
        if len(cleaned) <= 1:
            return None
        return cleaned
    if key == "video_type":
        if text in ALLOWED_VIDEO_TYPES:
            return text
        if any(keyword in lowered for keyword in ("홍보", "광고", "프로모션", "판매")):
            return "상품홍보"
        if any(keyword in lowered for keyword in ("브이로그", "vlog")):
            return "일상브이로그"
        if any(keyword in lowered for keyword in ("리뷰", "후기")):
            return "후기리뷰"
        if any(keyword in lowered for keyword in ("튜토리얼", "정보", "가이드", "방법", "설명")):
            return "정보튜토리얼"
        if any(keyword in lowered for keyword in ("브랜딩", "자기소개", "포트폴리오")):
            return "개인브랜딩"
        if any(keyword in lowered for keyword in ("예능", "재미", "밈", "웃긴", "엔터")):
            return "엔터테인먼트"
        if any(keyword in lowered for keyword in ("행사", "이벤트", "장소", "매장")):
            return "이벤트장소홍보"
        return None
    if key == "product_problem":
        return text if looks_like_problem_statement(text) else None
    if key == "product_proof":
        if looks_like_promotional_proof(text) or any(char.isdigit() for char in text) or any(
            token in lowered for token in ("기능", "인증", "정품", "보증", "후기", "리뷰", "평점", "kc")
        ):
            return text
        return None
    if key == "target_reaction":
        return None if is_brief_confirmation_answer(text) or is_final_confirmation_answer(text) else text
    if key == "cta_goal":
        return text if looks_like_cta_intent(text) else None
    if key == "cta_intent":
        return text if looks_like_cta_intent(text) else None
    if key == "target_duration_sec":
        try:
            if isinstance(value, (int, float)) or text.isdigit():
                return max(15, min(60, int(float(value))))
        except (TypeError, ValueError):
            return None
        duration_value = extract_duration_from_text(text)
        if duration_value is not None:
            return duration_value
        return None
    if key == "narration_type":
        if text == "AI_TTS" or any(
            keyword in normalized_ascii for keyword in ("tts", "ai 보이스", "ai voice", "ai 목소리", "ai목소리", "보이스", "ai tts")
        ):
            return "AI_TTS"
        if text == "직접녹음" or any(
            keyword in text for keyword in ("직접", "녹음", "제 목소리", "내 목소리", "제가 말", "직접 말", "self")
        ):
            return "직접녹음"
        return None
    if key == "face_plan":
        if text in {"얼굴 노출", "얼굴 미노출"}:
            return text
        if any(keyword in normalized_ascii for keyword in ("no", "hide face")) or any(
            keyword in text for keyword in ("안 보여", "안보여", "안 나와", "안나와", "미노출", "노출 안", "안 비출")
        ):
            return "얼굴 미노출"
        if any(keyword in normalized_ascii for keyword in ("yes", "show face")) or any(
            keyword in text for keyword in ("보여", "출연", "등장", "나와", "나올", "보일")
        ):
            return "얼굴 노출"
        return None
    if key == "target_audience":
        if is_brief_confirmation_answer(text) or is_final_confirmation_answer(text):
            return None
        if re.fullmatch(r"\d+[가-힣]+", text) and "대" not in text and "세" not in text:
            return None
        return text
    if key == "style_preference":
        return None if is_brief_confirmation_answer(text) else text
    if key == "upload_platforms":
        platforms = []
        if "youtube" in normalized_ascii or "유튜브" in text:
            platforms.append("YOUTUBE")
        if "instagram" in normalized_ascii or "인스타" in text:
            platforms.append("INSTAGRAM")
        if "tiktok" in normalized_ascii or "틱톡" in text:
            platforms.append("TIKTOK")
        if platforms:
            return list(dict.fromkeys(platforms))
        return [item.strip().upper() for item in re.split(r"[,/]|및|그리고", text) if item.strip()] or None
    if key == "shoot_environment":
        return None if is_brief_confirmation_answer(text) else text
    return text


def extract_duration_from_text(text: str) -> int | None:
    normalized = " ".join(str(text or "").strip().split()).lower()
    explicit_match = re.search(
        r"(\d{1,3})\s*(?:~|-|에서|내외)?\s*(\d{1,3})?\s*초(?:\s*(?:정도|쯤|내외))?(?:로|로해|로 해|으로)?",
        normalized,
    )
    if explicit_match:
        first_value = int(explicit_match.group(1))
        second_value = int(explicit_match.group(2)) if explicit_match.group(2) else first_value
        return max(15, min(60, int(round((first_value + second_value) / 2))))
    return None


def looks_like_empty_product_name(text: str) -> bool:
    normalized = " ".join(str(text or "").strip().split()).lower()
    return normalized in {
        "",
        "없음",
        "없어요",
        "모름",
        "몰라",
        "모르겠어",
        "모르겠습니다",
        "아직 없음",
        "미정",
    }


def _merge_dicts(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base or {})
    merged.update({k: v for k, v in dict(incoming or {}).items() if v is not None})
    return merged
