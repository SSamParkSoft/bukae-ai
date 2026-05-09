from __future__ import annotations

import asyncio
import json
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.prompt_registry import resolve_category_prompt_name
from src.agent.sanitized_context import sanitize_for_llm
from src.domain.category_profiles import PRODUCT_PROMOTION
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
_MAX_SLOT_SCORE = 5
_MIN_USABLE_SCORE = 3
_STRONG_SCORE = 4
_GUIDE_READY_REQUIRED_SLOTS = (
    "core_subject",
    "target_audience",
    "viewer_problem",
    "main_benefit",
    "proof_source",
    "cta_goal",
    "benchmark_transfer_intent",
)
_CONCEPT_READY_REQUIRED_SLOTS = (
    "core_subject",
    "viewer_problem",
    "main_benefit",
    "cta_goal",
    "benchmark_transfer_intent",
)
_WEAK_ALLOWED_SLOTS = {
    "production_constraints",
}


class SlotReadinessEvaluationError(RuntimeError):
    """Raised when LLM-only slot readiness evaluation cannot produce a valid score."""


async def evaluate_product_promotion_readiness(
    filled_slots: dict[str, Any] | None,
    *,
    slot_status: dict[str, Any] | None = None,
    context_summary: dict[str, Any] | None = None,
    raw_category: str | None = PRODUCT_PROMOTION,
    raw_variant: str | None = None,
    max_attempts: int = _RETRY_ATTEMPTS,
) -> dict[str, Any]:
    if not is_planning_llm_available():
        raise SlotReadinessEvaluationError("planning LLM is not available for slot readiness evaluation")

    prompt_name = resolve_category_prompt_name(
        raw_category or PRODUCT_PROMOTION,
        "slot_readiness_evaluator",
        raw_variant=raw_variant,
    )
    prompt_data = llm_client.load_prompt(prompt_name)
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
                prompt_name=prompt_name,
            )
            normalized = _normalize_readiness_response(response)
            normalized["evaluation_source"] = "llm"
            normalized["prompt_version"] = str(prompt_data.get("prompt_version") or prompt_name)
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

    normalized_planning = _normalize_planning_item(planning_readiness, normalized_slots)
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
        "needs_follow_up": score < _MIN_USABLE_SCORE
        or bool(item.get("needs_follow_up", item.get("needsFollowUp", False))),
        "follow_up_goal": str(item.get("follow_up_goal") or item.get("followUpGoal") or "").strip(),
    }


def _normalize_planning_item(item: dict[str, Any], slot_readiness: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if not str(item.get("level") or "").strip():
        raise SlotReadinessEvaluationError("planning_readiness.level is required")

    scores = {slot: int(data.get("score", 0)) for slot, data in slot_readiness.items()}
    blocking_slots = _compute_blocking_slots(scores)
    weak_slots = _compute_weak_slots(scores=scores, blocking_slots=set(blocking_slots))
    strong_slots = [slot for slot in PRODUCT_PROMOTION_READINESS_SLOTS if scores.get(slot, 0) >= _STRONG_SCORE]
    can_generate_concept = all(scores.get(slot, 0) >= _MIN_USABLE_SCORE for slot in _CONCEPT_READY_REQUIRED_SLOTS)
    can_generate_filming_guide = not blocking_slots and all(
        scores.get(slot, 0) >= _MIN_USABLE_SCORE for slot in _GUIDE_READY_REQUIRED_SLOTS
    )
    level = (
        "guide_ready"
        if can_generate_filming_guide
        else "concept_ready"
        if can_generate_concept
        else "needs_more_info"
        if any(scores.values())
        else "blocked"
    )
    llm_reason = str(item.get("reason") or "").strip()
    deterministic_reason = _planning_readiness_reason(
        level=level,
        blocking_slots=blocking_slots,
        weak_slots=weak_slots,
    )
    return {
        "level": level,
        "overall_score": _compute_overall_score(scores),
        "can_generate_concept": can_generate_concept,
        "can_generate_filming_guide": can_generate_filming_guide,
        "blocking_slots": blocking_slots,
        "weak_slots": weak_slots,
        "strong_slots": strong_slots,
        "reason": f"{deterministic_reason} LLM 평가 근거: {llm_reason}" if llm_reason else deterministic_reason,
    }


def _compute_blocking_slots(scores: dict[str, int]) -> list[str]:
    blocking_slots: list[str] = []
    for slot in _GUIDE_READY_REQUIRED_SLOTS:
        if scores.get(slot, 0) < _MIN_USABLE_SCORE:
            blocking_slots.append(slot)
    return blocking_slots


def _compute_weak_slots(*, scores: dict[str, int], blocking_slots: set[str]) -> list[str]:
    weak_slots: list[str] = []
    for slot in PRODUCT_PROMOTION_READINESS_SLOTS:
        score = scores.get(slot, 0)
        if slot in blocking_slots:
            continue
        if score < _STRONG_SCORE or slot in _WEAK_ALLOWED_SLOTS and score < _MIN_USABLE_SCORE:
            weak_slots.append(slot)
    return weak_slots


def _compute_overall_score(scores: dict[str, int]) -> int:
    if not scores:
        return 0
    weighted_slots = list(_GUIDE_READY_REQUIRED_SLOTS) + ["production_constraints"]
    weighted_total = sum(scores.get(slot, 0) for slot in weighted_slots)
    weighted_max = len(weighted_slots) * _MAX_SLOT_SCORE
    return int(round((weighted_total / weighted_max) * 100)) if weighted_max else 0


def _planning_readiness_reason(*, level: str, blocking_slots: list[str], weak_slots: list[str]) -> str:
    if blocking_slots:
        return f"필수 슬롯이 아직 부족합니다: {', '.join(blocking_slots)}."
    if weak_slots:
        return f"생성은 가능하지만 보강하면 품질이 좋아지는 슬롯이 있습니다: {', '.join(weak_slots)}."
    return f"필수 정보가 충분해 {level} 상태입니다."


def _coerce_score(value: Any) -> int:
    try:
        score = int(value)
    except (TypeError, ValueError):
        raise SlotReadinessEvaluationError(f"invalid slot score: {value}") from None
    if score < 0 or score > _MAX_SLOT_SCORE:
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
    return ["missing", "vague", "weak", "usable", "strong", "sufficient"][score]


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
        "score는 0~5 정수, overall_score는 0~100 정수로만 반환한다."
    )


def _json_dump(payload: Any) -> str:
    return json.dumps(sanitize_for_llm(payload), ensure_ascii=False)
