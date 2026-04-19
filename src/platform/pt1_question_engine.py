from __future__ import annotations

import asyncio
import json
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.sanitized_context import sanitize_for_llm
from src.platform.pt1_question_profiles import (
    PRODUCT_PROMOTION_FALLBACK_QUESTIONS,
    PRODUCT_PROMOTION_PRIORITY_SLOTS,
    PRODUCT_PROMOTION_REQUIRED_SLOTS,
    product_promotion_profile,
)
from src.platform.planning_llm_engine import is_planning_llm_available
from src.utils.settings import settings
from src.utils.status_logger import logger


FAST_PT1_PLANNING_MODE = "pt1_fast"
FAST_PT1_SOURCE_TYPE = "fast_pt1_questions"
_QUESTION_TIMEOUT_SECONDS = 8.0


async def build_fast_pt1_question_result(
    context: dict[str, Any],
    *,
    allow_llm: bool = True,
) -> dict[str, Any]:
    user_intake = _build_user_intake(context)
    benchmark_compact = build_benchmark_compact_context(context)
    slot_state = build_product_promotion_slot_state(context, user_intake=user_intake)
    questions = await generate_pt1_questions_once(
        user_intake=user_intake,
        slot_state=slot_state,
        benchmark_compact=benchmark_compact,
        allow_llm=allow_llm,
    )
    canonical_slot_state = {
        "readiness_level": slot_state["readiness_level"],
        "required_slots": list(PRODUCT_PROMOTION_REQUIRED_SLOTS),
        "priority_slots": list(PRODUCT_PROMOTION_PRIORITY_SLOTS),
        "filled_slots": dict(slot_state["filled_slots"]),
        "missing_slots": list(slot_state["missing_slots"]),
        "blocking_slots": list(slot_state["blocking_slots"]),
        "slot_status": dict(slot_state["slot_status"]),
    }
    return {
        "planningSessionId": context.get("planningSessionId"),
        "planningMode": FAST_PT1_PLANNING_MODE,
        "planningStatus": "WAITING_FOR_USER",
        "latestSummary": "기획 질문이 준비되었습니다.",
        "candidateAngles": [],
        "decisionCards": [],
        "clarifyingQuestions": questions,
        "canonicalSlotState": canonical_slot_state,
        "planningArtifacts": {
            "pt1_question_context": {
                "category": "PRODUCT_PROMOTION",
                "user_intake": user_intake,
                "slot_state": slot_state,
                "benchmark_compact": benchmark_compact,
                "question_source": "llm" if any(q.get("source") == "llm" for q in questions) else "fallback",
            }
        },
        "briefTitle": "상품홍보 기획 준비",
        "projectBrief": {},
        "adaptationRules": {},
        "riskReport": {},
        "planningSummary": "기획 질문이 준비되었습니다.",
        "readyForApproval": False,
        "sourceType": FAST_PT1_SOURCE_TYPE,
        "assistantMessage": "상품홍보 기획에 필요한 핵심 질문을 준비했습니다.",
        "categoryProfile": product_promotion_profile(),
        "planningSurface": {
            "mode": FAST_PT1_PLANNING_MODE,
            "summary": "pt.1 질문 수집 단계입니다.",
            "canonical_slot_state": canonical_slot_state,
            "benchmark_compact": benchmark_compact,
        },
        "evaluationTrace": {
            "stage": "planning",
            "planningMode": FAST_PT1_PLANNING_MODE,
            "planningStatus": "WAITING_FOR_USER",
            "evaluationSummary": "fast pt.1 question generation",
        },
    }


async def generate_pt1_questions_once(
    *,
    user_intake: dict[str, Any],
    slot_state: dict[str, Any],
    benchmark_compact: dict[str, Any],
    allow_llm: bool = True,
) -> list[dict[str, Any]]:
    target_slots = _target_question_slots(slot_state)
    fallback_questions = _fallback_questions_for_slots(target_slots)
    if not allow_llm or not is_planning_llm_available():
        return fallback_questions
    try:
        llm_questions = await asyncio.wait_for(
            _generate_llm_questions(
                user_intake=user_intake,
                slot_state={**slot_state, "target_slots": target_slots},
                benchmark_compact=benchmark_compact,
            ),
            timeout=_QUESTION_TIMEOUT_SECONDS,
        )
    except Exception as error:
        logger.warning(f"[FastPT1] LLM question generation fallback: {error}")
        return fallback_questions
    normalized = _normalize_questions(llm_questions, allowed_slots=set(target_slots))
    if len(normalized) < len(target_slots):
        existing_slots = {item["slotKey"] for item in normalized}
        normalized.extend([item for item in fallback_questions if item["slotKey"] not in existing_slots])
    return normalized[:6] or fallback_questions


def build_product_promotion_slot_state(
    context: dict[str, Any],
    *,
    user_intake: dict[str, Any] | None = None,
) -> dict[str, Any]:
    intake = user_intake or _build_user_intake(context)
    product_facts = dict(context.get("productFactSheet") or {})
    messages = list(context.get("messages") or [])
    slot_answers = _extract_pt1_slot_answers(messages)
    filled_slots = {
        "core_subject": _first_text(
            product_facts.get("product_name"),
            product_facts.get("one_line_intro"),
            intake.get("core_material"),
        ),
        "target_audience": _first_text(product_facts.get("target_customer"), slot_answers.get("target_audience")),
        "viewer_problem": _first_text(product_facts.get("core_problem"), slot_answers.get("viewer_problem")),
        "main_benefit": _first_text(product_facts.get("one_line_intro"), _first_list_item(product_facts.get("core_benefits")), slot_answers.get("main_benefit")),
        "proof_source": _first_text(_first_list_item(product_facts.get("proof_points")), slot_answers.get("proof_source")),
        "cta_goal": _first_text(product_facts.get("cta_goal"), slot_answers.get("cta_goal")),
        "benchmark_transfer_intent": _first_text(slot_answers.get("benchmark_transfer_intent")),
        "production_constraints": _production_constraints_value(intake, product_facts, slot_answers),
    }
    filled_slots = {key: value for key, value in filled_slots.items() if _is_usable(value)}
    slot_status = {
        slot: _slot_quality(filled_slots.get(slot))
        for slot in PRODUCT_PROMOTION_REQUIRED_SLOTS
    }
    missing_slots = [
        slot for slot in PRODUCT_PROMOTION_REQUIRED_SLOTS
        if slot_status.get(slot) in {"missing", "vague"}
    ]
    blocking_slots = [
        slot for slot in ("core_subject", "target_audience", "viewer_problem", "cta_goal")
        if slot in missing_slots
    ]
    readiness_level = _readiness_level(filled_slots, blocking_slots)
    return {
        "filled_slots": filled_slots,
        "missing_slots": missing_slots,
        "priority_slots": [slot for slot in PRODUCT_PROMOTION_PRIORITY_SLOTS if slot in missing_slots],
        "blocking_slots": blocking_slots,
        "slot_status": slot_status,
        "readiness_level": readiness_level,
    }


def build_benchmark_compact_context(context: dict[str, Any]) -> dict[str, Any]:
    profile = dict(context.get("benchmarkProfile") or {})
    dna = dict(context.get("benchmarkDna") or {})
    raw = dict(context.get("analysisRawPayload") or {})
    tabs = dict(raw.get("normalized_analysis_tabs") or {})
    hook = dict(tabs.get("hook") or {})
    structure = dict(tabs.get("structure") or {})
    evidence = dict(raw.get("analysis_evidence_summary") or {})
    deep_dive = dict(raw.get("deep_dive_analysis") or {})
    return {
        "hook_pattern": _first_text(
            profile.get("hook_summary"),
            dna.get("hook_model"),
            hook.get("headline"),
            evidence.get("hook_summary"),
            "초반에 문제나 선택 기준을 빠르게 고정하는 훅",
        ),
        "story_pattern": _first_text(
            profile.get("structure_summary"),
            structure.get("overview"),
            evidence.get("summary_lines"),
            "문제 제기 -> 근거/데모 -> 행동 유도",
        ),
        "editing_pattern": _first_text(
            profile.get("editing_summary"),
            raw.get("edit_pace"),
            "짧은 컷과 핵심 자막을 반복하는 빠른 편집",
        ),
        "viral_reason": _first_text(
            profile.get("viral_reason"),
            deep_dive.get("final_deep_dive"),
            "기존 선택을 재해석해 시청자가 저장하거나 비교하게 만듦",
        ),
        "transferable_points": _normalize_string_list([
            dna.get("hook_model"),
            "문제 지적형 훅",
            "근거/데모 중심 전개",
            "명확한 행동 추천",
        ]),
        "avoid_points": [
            "레퍼런스의 문구를 그대로 복제하지 않기",
            "원본 카테고리 고유 표현을 사용자 상품에 억지로 붙이지 않기",
        ],
        "reference_style_keywords": _normalize_string_list([
            profile.get("tone_keyword"),
            "빠른 자막",
            "문제 제기",
            "추천형 결말",
        ]),
    }


async def _generate_llm_questions(
    *,
    user_intake: dict[str, Any],
    slot_state: dict[str, Any],
    benchmark_compact: dict[str, Any],
) -> list[dict[str, Any]]:
    prompt_data = llm_client.load_prompt("pt1_fast_question_prompt")
    prompt = str(prompt_data.get("prompt_template", "")).format(
        profile_dump=_json_dump(product_promotion_profile()),
        user_intake_dump=_json_dump(user_intake),
        slot_state_dump=_json_dump(slot_state),
        benchmark_compact_dump=_json_dump(benchmark_compact),
    )
    schema = {
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "question_id": {"type": "string"},
                        "slot_key": {"type": "string"},
                        "title": {"type": "string"},
                        "question": {"type": "string"},
                        "reference_insight": {"type": "string"},
                        "reason_why_asked": {"type": "string"},
                        "options": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "label": {"type": "string"},
                                    "value": {"type": "string"},
                                },
                                "required": ["label", "value"],
                            },
                        },
                        "allow_custom": {"type": "boolean"},
                    },
                    "required": ["question_id", "slot_key", "title", "question", "options"],
                },
            }
        },
        "required": ["questions"],
    }
    response = await llm_client.generate_json_structured_async(
        system_instruction=str(prompt_data.get("system_instruction", "")),
        prompt=prompt,
        schema=schema,
        route="fast",
        temperature=0.35,
        prompt_name="pt1_fast_question_prompt",
    )
    return list(response.get("questions") or [])


def _target_question_slots(slot_state: dict[str, Any]) -> list[str]:
    priority = [slot for slot in slot_state.get("priority_slots", []) if slot in PRODUCT_PROMOTION_PRIORITY_SLOTS]
    if priority:
        return priority[:6]
    missing = [slot for slot in PRODUCT_PROMOTION_PRIORITY_SLOTS if slot in set(slot_state.get("missing_slots", []))]
    return missing[:6]


def _fallback_questions_for_slots(slots: list[str]) -> list[dict[str, Any]]:
    if not slots:
        return []
    by_slot = {item["slotKey"]: dict(item) for item in PRODUCT_PROMOTION_FALLBACK_QUESTIONS}
    return [by_slot[slot] for slot in slots if slot in by_slot][:6] or [dict(item) for item in PRODUCT_PROMOTION_FALLBACK_QUESTIONS[:4]]


def _normalize_questions(raw_questions: Any, *, allowed_slots: set[str]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen_slots: set[str] = set()
    for index, raw in enumerate(raw_questions or [], start=1):
        if not isinstance(raw, dict):
            continue
        slot = str(raw.get("slot_key") or raw.get("slotKey") or "").strip()
        if slot not in allowed_slots or slot in seen_slots:
            continue
        question = str(raw.get("question") or raw.get("title") or "").strip()
        title = str(raw.get("title") or question or PRODUCT_PROMOTION_SLOT_RULES_TITLE(slot)).strip()
        options = _normalize_options(raw.get("options"))
        if len(question) < 8 or len(options) < 2:
            continue
        seen_slots.add(slot)
        normalized.append({
            "questionId": str(raw.get("question_id") or raw.get("questionId") or f"q_{slot}").strip(),
            "slotKey": slot,
            "title": title,
            "question": question,
            "referenceInsight": str(raw.get("reference_insight") or raw.get("referenceInsight") or "").strip(),
            "reasonWhyAsked": str(raw.get("reason_why_asked") or raw.get("reasonWhyAsked") or "").strip(),
            "options": options,
            "allowCustom": raw.get("allow_custom", raw.get("allowCustom", True)) is not False,
            "customPlaceholder": str(raw.get("custom_placeholder") or raw.get("customPlaceholder") or "직접 답변을 입력해 주세요.").strip(),
            "required": raw.get("required", True) is not False,
            "priority": index,
            "source": "llm",
        })
    return normalized[:6]


def PRODUCT_PROMOTION_SLOT_RULES_TITLE(slot: str) -> str:
    return {
        "target_audience": "타겟 시청자",
        "viewer_problem": "시청자 문제",
        "main_benefit": "핵심 장점",
        "cta_goal": "CTA 목표",
        "benchmark_transfer_intent": "레퍼런스 적용 방식",
        "proof_source": "신뢰 근거",
    }.get(slot, slot)


def _normalize_options(raw_options: Any) -> list[dict[str, str]]:
    options: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_options or [], start=1):
        if isinstance(raw, dict):
            label = str(raw.get("label") or raw.get("title") or raw.get("value") or "").strip()
            value = str(raw.get("value") or label).strip()
            option_id = str(raw.get("id") or raw.get("option_id") or raw.get("optionId") or chr(96 + min(index, 26))).strip()
        else:
            label = str(raw or "").strip()
            value = label
            option_id = chr(96 + min(index, 26))
        if not label or label in seen:
            continue
        seen.add(label)
        options.append({"optionId": option_id, "label": label, "value": value or label})
    return options[:5]


def _build_user_intake(context: dict[str, Any]) -> dict[str, Any]:
    intake_context = dict(context.get("intakeContext") or {})
    product_facts = dict(context.get("productFactSheet") or {})
    fixed_inputs = dict(intake_context.get("fixed_inputs") or {})
    return {
        "core_material": _first_text(product_facts.get("core_material"), fixed_inputs.get("core_material"), product_facts.get("one_line_intro")),
        "face_exposure_plan": _first_text(product_facts.get("face_exposure_plan"), fixed_inputs.get("face_exposure_plan")),
        "target_duration_sec": product_facts.get("target_duration_sec") or fixed_inputs.get("target_duration_sec"),
        "shoot_planned": product_facts.get("shoot_planned") if product_facts.get("shoot_planned") is not None else fixed_inputs.get("shoot_planned"),
        "shoot_environment": _first_text(product_facts.get("shoot_environment"), fixed_inputs.get("shoot_environment")),
        "raw_input_summary": _first_text(intake_context.get("raw_input_summary")),
    }


def _extract_pt1_slot_answers(messages: list[dict[str, Any]]) -> dict[str, Any]:
    answers: dict[str, Any] = {}
    for message in messages:
        payload = dict(message.get("payload") or {})
        if str(message.get("message_type") or message.get("messageType") or "").strip() != "slot_answer":
            continue
        if str(payload.get("answer_source") or "").strip() != "planning_pt1":
            continue
        slot = str(payload.get("slot_key") or payload.get("slotKey") or "").strip()
        value = _first_text(payload.get("custom_value"), payload.get("selected_option_value"), payload.get("selected_option_label"), message.get("content"))
        if slot and value:
            answers[slot] = value
    return answers


def _production_constraints_value(intake: dict[str, Any], product_facts: dict[str, Any], slot_answers: dict[str, Any]) -> str:
    parts = _normalize_string_list([
        intake.get("face_exposure_plan"),
        str(intake.get("target_duration_sec") or ""),
        intake.get("shoot_environment"),
        product_facts.get("shoot_environment"),
        slot_answers.get("production_constraints"),
    ])
    return " / ".join(parts)


def _readiness_level(filled_slots: dict[str, Any], blocking_slots: list[str]) -> str:
    if not _is_usable(filled_slots.get("core_subject")):
        return "BLOCKED"
    if len(blocking_slots) >= 2:
        return "INSUFFICIENT"
    filled_count = sum(1 for slot in PRODUCT_PROMOTION_REQUIRED_SLOTS if _is_usable(filled_slots.get(slot)))
    if filled_count >= 7:
        return "ACTIONABLE"
    if filled_count >= 5:
        return "DRAFTABLE"
    return "INSUFFICIENT"


def _slot_quality(value: Any) -> str:
    if not _is_usable(value):
        return "missing"
    text = str(value).strip()
    if len(text) < 8 or text in {"상품", "제품", "홍보", "모든 사람", "일반 고객"}:
        return "vague"
    return "usable"


def _first_list_item(value: Any) -> str:
    if isinstance(value, list):
        for item in value:
            text = str(item or "").strip()
            if text:
                return text
    return ""


def _first_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, list):
            value = _first_list_item(value)
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _is_usable(value: Any) -> bool:
    return bool(str(value or "").strip())


def _normalize_string_list(values: Any) -> list[str]:
    if not isinstance(values, list):
        values = [values]
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _json_dump(payload: Any) -> str:
    return json.dumps(sanitize_for_llm(payload), ensure_ascii=False)
