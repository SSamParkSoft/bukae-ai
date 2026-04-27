from __future__ import annotations

import asyncio
import json
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.sanitized_context import sanitize_for_llm
from src.platform.planning.planning_llm_engine import is_planning_llm_available
from src.utils.runtime_logger import logger

PRODUCT_PROMOTION_READINESS_SLOTS = [
    "core_subject",
    "target_audience",
    "viewer_problem",
    "main_benefit",
    "proof_source",
    "cta_goal",
    "benchmark_transfer_intent",
    "production_constraints",
]

_RETRY_ATTEMPTS = 3
_RETRY_DELAY_SECONDS = 0.45
_PROMPT_NAME = "product_promotion_slot_readiness_evaluator_prompt"


class SlotReadinessEvaluationError(RuntimeError):
    """Raised when LLM-only slot readiness evaluation cannot produce a valid score."""


async def evaluate_product_promotion_readiness(
    filled_slots: dict[str, Any] | None,
    *,
    slot_status: dict[str, Any] | None = None,
    context_summary: dict[str, Any] | None = None,
    max_attempts: int = _RETRY_ATTEMPTS,
) -> dict[str, Any]:
    if not is_planning_llm_available():
        raise SlotReadinessEvaluationError("planning LLM is not available for slot readiness evaluation")

    prompt_data = llm_client.load_prompt(_PROMPT_NAME)
    prompt = str(prompt_data.get("prompt_template", "")).format(
        readiness_slots_dump=_json_dump(PRODUCT_PROMOTION_READINESS_SLOTS),
        filled_slots_dump=_json_dump(filled_slots or {}),
        slot_status_dump=_json_dump(slot_status or {}),
        context_summary_dump=_json_dump(context_summary or {}),
    )
    schema = _readiness_schema()
    last_error: Exception | None = None
    for attempt in range(1, max(1, max_attempts) + 1):
        try:
            response = await llm_client.generate_json_structured_async(
                system_instruction=str(prompt_data.get("system_instruction", "")),
                prompt=_append_retry_instruction(prompt, attempt),
                schema=schema,
                route="fast",
                temperature=0.1 if attempt == 1 else 0.0,
                prompt_name=_PROMPT_NAME,
            )
            normalized = _normalize_readiness_response(response)
            normalized["evaluation_source"] = "llm"
            normalized["prompt_version"] = str(prompt_data.get("prompt_version") or _PROMPT_NAME)
            normalized["attempt_count"] = attempt
            return normalized
        except Exception as error:
            last_error = error
            logger.warning(
                f"[SlotReadiness] LLM readiness evaluation failed "
                f"attempt={attempt}/{max_attempts} type={type(error).__name__} detail={error}"
            )
            if attempt < max_attempts:
                await asyncio.sleep(_RETRY_DELAY_SECONDS * attempt)
    raise SlotReadinessEvaluationError(
        f"slot readiness LLM evaluation failed after {max_attempts} attempts: {last_error}"
    ) from last_error


def _normalize_readiness_response(response: dict[str, Any]) -> dict[str, Any]:
    slot_readiness = response.get("slot_readiness") or response.get("slotReadiness")
    planning_readiness = response.get("planning_readiness") or response.get("planningReadiness")
    if not isinstance(slot_readiness, dict) or not isinstance(planning_readiness, dict):
        raise SlotReadinessEvaluationError(
            "readiness response must include slot_readiness and planning_readiness objects"
        )

    normalized_slots: dict[str, dict[str, Any]] = {}
    missing_slots = []
    for slot in PRODUCT_PROMOTION_READINESS_SLOTS:
        item = slot_readiness.get(slot)
        if not isinstance(item, dict):
            missing_slots.append(slot)
            continue
        normalized_slots[slot] = _normalize_slot_item(slot, item)
    if missing_slots:
        raise SlotReadinessEvaluationError(f"readiness response omitted slots: {', '.join(missing_slots)}")

    normalized_planning = _normalize_planning_item(planning_readiness)
    return {
        "slot_readiness": normalized_slots,
        "planning_readiness": normalized_planning,
    }


def _normalize_slot_item(slot: str, item: dict[str, Any]) -> dict[str, Any]:
    score = _coerce_score(item.get("score"))
    level = str(item.get("level") or _level_for_score(score)).strip() or _level_for_score(score)
    reason = str(item.get("reason") or "").strip()
    if not reason:
        raise SlotReadinessEvaluationError(f"slot {slot} is missing reason")
    return {
        "slot": slot,
        "label": str(item.get("label") or slot).strip(),
        "score": score,
        "level": level,
        "value_preview": str(item.get("value_preview") or item.get("valuePreview") or "").strip(),
        "reason": reason,
        "needs_follow_up": bool(item.get("needs_follow_up", item.get("needsFollowUp", score < 3))),
        "follow_up_goal": str(item.get("follow_up_goal") or item.get("followUpGoal") or "").strip(),
    }


def _normalize_planning_item(item: dict[str, Any]) -> dict[str, Any]:
    level = str(item.get("level") or "").strip()
    if not level:
        raise SlotReadinessEvaluationError("planning_readiness.level is required")
    return {
        "level": level,
        "overall_score": _coerce_overall_score(item.get("overall_score", item.get("overallScore"))),
        "can_generate_concept": bool(item.get("can_generate_concept", item.get("canGenerateConcept", False))),
        "can_generate_filming_guide": bool(
            item.get("can_generate_filming_guide", item.get("canGenerateFilmingGuide", False))
        ),
        "blocking_slots": _string_list(item.get("blocking_slots", item.get("blockingSlots"))),
        "weak_slots": _string_list(item.get("weak_slots", item.get("weakSlots"))),
        "strong_slots": _string_list(item.get("strong_slots", item.get("strongSlots"))),
        "reason": str(item.get("reason") or "").strip(),
    }


def _coerce_score(value: Any) -> int:
    try:
        score = int(value)
    except (TypeError, ValueError):
        raise SlotReadinessEvaluationError(f"invalid slot score: {value}") from None
    if score < 0 or score > 3:
        raise SlotReadinessEvaluationError(f"slot score out of range: {score}")
    return score


def _coerce_overall_score(value: Any) -> int:
    try:
        score = int(round(float(value)))
    except (TypeError, ValueError):
        raise SlotReadinessEvaluationError(f"invalid overall score: {value}") from None
    if score < 0 or score > 100:
        raise SlotReadinessEvaluationError(f"overall score out of range: {score}")
    return score


def _level_for_score(score: int) -> str:
    return ["missing", "vague", "usable", "sufficient"][score]


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        value = [value]
    result = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _readiness_schema() -> dict[str, Any]:
    slot_item_schema = {
        "type": "object",
        "properties": {
            "score": {"type": "integer"},
            "level": {"type": "string"},
            "label": {"type": "string"},
            "value_preview": {"type": "string"},
            "reason": {"type": "string"},
            "needs_follow_up": {"type": "boolean"},
            "follow_up_goal": {"type": "string"},
        },
        "required": ["score", "level", "reason", "needs_follow_up"],
    }
    return {
        "type": "object",
        "properties": {
            "slot_readiness": {
                "type": "object",
                "properties": {slot: slot_item_schema for slot in PRODUCT_PROMOTION_READINESS_SLOTS},
                "required": list(PRODUCT_PROMOTION_READINESS_SLOTS),
            },
            "planning_readiness": {
                "type": "object",
                "properties": {
                    "level": {"type": "string"},
                    "overall_score": {"type": "integer"},
                    "can_generate_concept": {"type": "boolean"},
                    "can_generate_filming_guide": {"type": "boolean"},
                    "blocking_slots": {"type": "array", "items": {"type": "string"}},
                    "weak_slots": {"type": "array", "items": {"type": "string"}},
                    "strong_slots": {"type": "array", "items": {"type": "string"}},
                    "reason": {"type": "string"},
                },
                "required": [
                    "level",
                    "overall_score",
                    "can_generate_concept",
                    "can_generate_filming_guide",
                    "blocking_slots",
                    "weak_slots",
                    "strong_slots",
                    "reason",
                ],
            },
        },
        "required": ["slot_readiness", "planning_readiness"],
    }


def _append_retry_instruction(prompt: str, attempt: int) -> str:
    if attempt <= 1:
        return prompt
    return (
        f"{prompt}\n\n"
        f"[재시도 지시]\n"
        "이전 응답이 schema 검증에 실패했다. 모든 slot을 빠짐없이 포함하고, "
        "score는 0~3 정수, overall_score는 0~100 정수로만 반환한다."
    )


def _json_dump(payload: Any) -> str:
    return json.dumps(sanitize_for_llm(payload), ensure_ascii=False)
