from __future__ import annotations

import asyncio
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.prompt_registry import resolve_category_prompt_name
from src.domain.category_profiles import PRODUCT_PROMOTION
from src.platform.planning.planning_llm_engine import is_planning_llm_available
from src.platform.prompt_budgeting import budgeted_json_dump
from src.utils.runtime_logger import logger
from src.utils.settings import settings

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

_RETRY_ATTEMPTS = 2
_RETRY_DELAY_SECONDS = 0.45
_DEFAULT_MAX_OUTPUT_TOKENS = 8192
_DEFAULT_TIMEOUT_SECONDS = 90.0
_REPAIR_PROMPT_NAME = "slot_readiness_repair_prompt"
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

_ALLOWED_NEXT_ACTIONS = {"proceed", "ask_one", "blocked"}
_REASON_MAX_CHARS = 240
_QUESTION_MAX_CHARS = 260
_OPTION_VALUE_MAX_CHARS = 180
_OPTION_DESCRIPTION_MAX_CHARS = 80

_READINESS_OUTPUT_CONTRACT = """

[공통 출력 계약 - 모든 카테고리 필수]
- 최상위 key는 반드시 planning_readiness와 slot_readiness 두 개를 모두 포함한다.
- planning_readiness를 먼저 작성한 뒤 slot_readiness를 작성한다.
- planning_readiness.next_action은 반드시 proceed, ask_one, blocked 중 하나다.
- finalize_ready=true이면 next_action은 proceed여야 한다.
- next_action이 ask_one 또는 blocked이면 next_question을 반드시 완성된 선택형 질문 카드로 작성한다.
- next_question은 자유 서술형 질문이 아니다. 반드시 slot, question, response_type, options, allow_custom을 포함한다.
- next_question.slot은 readiness_slots 중 하나여야 한다.
- next_question.question은 반드시 아래 두 문장 구조를 따른다.
  1문장: "이 레퍼런스의 성공 구조는 {{reference_success_structure}}입니다."
  2문장: "이걸 {{user_subject}}에 적용하려면, {{slot_specific_follow_up}}?"
- question에는 "이 레퍼런스의 성공 구조는"과 "이걸" 문구가 반드시 포함되어야 한다.
- next_question.response_type은 반드시 single_select_with_custom이다.
- next_question.allow_custom은 반드시 true다.
- next_question.options는 3~5개이며 각 option은 label, value, description을 포함한다.
- options 안에 "직접 입력" 선택지는 넣지 않는다. 직접 입력은 allow_custom=true로만 표현한다.
- proceed이면 next_question은 생략한다. 빈 object를 출력하지 않는다.
- 각 reason, reference_insight, reference_application, reason_why_asked는 240자 이내로 쓴다.
- option.description은 80자 이내로 쓴다.
- 설명을 반복하지 말고 JSON 외 문장, markdown, 코드블록을 절대 출력하지 않는다.

[next_question 예시]
{
  "slot": "proof_source",
  "slot_key": "proof_source",
  "question_id": "pt2_q_proof_source",
  "title": "화면 근거 선택",
  "question": "이 레퍼런스의 성공 구조는 실제 장면으로 주장에 대한 판단 기준을 먼저 만드는 방식입니다. 이걸 사용자의 아이디어에 적용하려면, 어떤 화면 근거를 가장 먼저 보여줄까요?",
  "reference_insight": "레퍼런스는 말보다 실제 장면으로 신뢰를 만든다.",
  "reference_application": "사용자 아이디어에서 촬영 가능한 증거 장면을 고른다.",
  "reason_why_asked": "이 답변은 최종 촬영가이드의 증명 장면을 결정한다.",
  "response_type": "single_select_with_custom",
  "allow_custom": true,
  "custom_placeholder": "직접 입력",
  "required": true,
  "priority": 1,
  "options": [
    {"id": "a", "label": "전후 비교", "value": "문제 상황과 해결 결과를 같은 구도로 비교한다.", "description": "레퍼런스의 즉시 납득 구조를 가장 직접적으로 옮긴다."},
    {"id": "b", "label": "실제 사용 장면", "value": "대상이 실제로 쓰이는 순간을 클로즈업으로 보여준다.", "description": "사용자가 말한 아이디어를 화면 증거로 바꾼다."},
    {"id": "c", "label": "결과 리액션", "value": "사용 후 표정이나 반응으로 변화가 느껴지게 한다.", "description": "시청자가 결과를 감정적으로 이해하기 쉽다."}
  ]
}

[필수 JSON 골격]
{
  "planning_readiness": {
    "level": "needs_more_info",
    "overall_score": 0,
    "concept_ready": false,
    "guide_ready": false,
    "finalize_ready": false,
    "next_action": "proceed",
    "hard_blockers": [],
    "soft_gaps": [],
    "strong_slots": [],
    "reason": "..."
  },
  "slot_readiness": {
    "core_subject": {"score": 0, "level": "missing", "reason": "...", "needs_follow_up": true},
    "target_audience": {"score": 0, "level": "missing", "reason": "...", "needs_follow_up": true},
    "viewer_problem": {"score": 0, "level": "missing", "reason": "...", "needs_follow_up": true},
    "main_benefit": {"score": 0, "level": "missing", "reason": "...", "needs_follow_up": true},
    "proof_source": {"score": 0, "level": "missing", "reason": "...", "needs_follow_up": true},
    "cta_goal": {"score": 0, "level": "missing", "reason": "...", "needs_follow_up": true},
    "benchmark_transfer_intent": {"score": 0, "level": "missing", "reason": "...", "needs_follow_up": true},
    "production_constraints": {"score": 0, "level": "missing", "reason": "...", "needs_follow_up": true}
  }
}
"""


class SlotReadinessEvaluationError(RuntimeError):
    """Raised when LLM-only slot readiness evaluation cannot produce a valid score."""


async def evaluate_product_promotion_readiness(
    filled_slots: dict[str, Any] | None,
    *,
    slot_status: dict[str, Any] | None = None,
    context_summary: dict[str, Any] | None = None,
    raw_category: str | None = PRODUCT_PROMOTION,
    raw_variant: str | None = None,
    max_attempts: int | None = None,
) -> dict[str, Any]:
    if not is_planning_llm_available():
        raise SlotReadinessEvaluationError("planning LLM is not available for slot readiness evaluation")

    prompt_name = resolve_category_prompt_name(
        raw_category or PRODUCT_PROMOTION,
        "slot_readiness_evaluator",
        raw_variant=raw_variant,
    )
    prompt_data = llm_client.load_prompt(prompt_name)
    prompt_context = {
        "readiness_slots": list(PRODUCT_PROMOTION_READINESS_SLOTS),
        "filled_slots": dict(filled_slots or {}),
        "slot_status": dict(slot_status or {}),
        "context_summary": dict(context_summary or {}),
    }
    prompt = str(prompt_data.get("prompt_template", "")).format(
        readiness_slots_dump=_prompt_dump(prompt_name, "readiness_slots_dump", PRODUCT_PROMOTION_READINESS_SLOTS),
        filled_slots_dump=_prompt_dump(prompt_name, "filled_slots_dump", filled_slots or {}),
        slot_status_dump=_prompt_dump(prompt_name, "slot_status_dump", slot_status or {}),
        context_summary_dump=_prompt_dump(prompt_name, "context_summary_dump", context_summary or {}),
    ) + _READINESS_OUTPUT_CONTRACT
    schema = _readiness_schema()
    last_error: Exception | None = None
    last_response: dict[str, Any] | None = None
    resolved_max_attempts = _positive_int(
        max_attempts if max_attempts is not None else getattr(settings, "slot_readiness_retry_max_attempts", None),
        _RETRY_ATTEMPTS,
    )
    max_output_tokens = _positive_int(
        getattr(settings, "slot_readiness_max_output_tokens", None),
        _DEFAULT_MAX_OUTPUT_TOKENS,
    )
    timeout_seconds = _positive_float(
        getattr(settings, "slot_readiness_timeout_seconds", None),
        _DEFAULT_TIMEOUT_SECONDS,
    )
    for attempt in range(1, resolved_max_attempts + 1):
        repair_attempt = attempt > 1 and last_response is not None
        response: dict[str, Any] | None = None
        try:
            if repair_attempt:
                response = await _repair_readiness_response(
                    prompt_name=prompt_name,
                    prompt_context=prompt_context,
                    previous_response=last_response,
                    contract_error=last_error,
                    schema=schema,
                    max_output_tokens=max_output_tokens,
                    timeout_seconds=timeout_seconds,
                )
            else:
                response = await llm_client.generate_json_structured_async(
                    system_instruction=str(prompt_data.get("system_instruction", "")),
                    prompt=_append_retry_instruction(prompt, attempt, last_error),
                    schema=schema,
                    route="fast",
                    temperature=0.1 if attempt == 1 else 0.0,
                    prompt_name=prompt_name,
                    max_output_tokens=max_output_tokens,
                    timeout_seconds=timeout_seconds,
                )
            normalized = _normalize_readiness_response(response)
            normalized["evaluation_source"] = "llm"
            normalized["prompt_version"] = str(prompt_data.get("prompt_version") or prompt_name)
            normalized["attempt_count"] = attempt
            normalized["repair_attempt_count"] = 1 if repair_attempt else 0
            return normalized
        except Exception as error:
            last_error = error
            if isinstance(response, dict):
                last_response = response
            logger.warning(
                f"[SlotReadiness] LLM readiness evaluation failed "
                f"attempt={attempt}/{resolved_max_attempts} type={type(error).__name__} "
                f"repair_attempt={repair_attempt} max_output_tokens={max_output_tokens} "
                f"timeout_seconds={timeout_seconds:.1f} detail={error}"
            )
            if attempt < resolved_max_attempts:
                await asyncio.sleep(_RETRY_DELAY_SECONDS * attempt)
    raise SlotReadinessEvaluationError(
        f"slot readiness LLM evaluation failed after {resolved_max_attempts} attempts: {last_error}"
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
    _require_max_length(f"slot_readiness.{slot}.reason", reason, _REASON_MAX_CHARS)
    follow_up_goal = str(item.get("follow_up_goal") or item.get("followUpGoal") or "").strip()
    _require_max_length(f"slot_readiness.{slot}.follow_up_goal", follow_up_goal, _REASON_MAX_CHARS)
    return {
        "slot": slot,
        "label": str(item.get("label") or slot).strip(),
        "score": score,
        "level": level,
        "value_preview": str(item.get("value_preview") or item.get("valuePreview") or "").strip(),
        "reason": reason,
        "needs_follow_up": score < _MIN_USABLE_SCORE
        or bool(item.get("needs_follow_up", item.get("needsFollowUp", False))),
        "follow_up_goal": follow_up_goal,
        "confidence": _optional_float(item.get("confidence")),
        "evidence_kind": str(item.get("evidence_kind") or item.get("evidenceKind") or "").strip(),
        "gap_level": str(item.get("gap_level") or item.get("gapLevel") or "").strip(),
    }


def _normalize_planning_item(item: dict[str, Any], slot_readiness: dict[str, dict[str, Any]]) -> dict[str, Any]:
    level = str(item.get("level") or "").strip()
    if not level:
        raise SlotReadinessEvaluationError("planning_readiness.level is required")
    overall_score = _coerce_overall_score(item.get("overall_score", item.get("overallScore")))

    hard_blockers = _string_list(item.get("hard_blockers") or item.get("hardBlockers"))
    soft_gaps = _string_list(item.get("soft_gaps") or item.get("softGaps"))
    blocking_slots = _string_list(item.get("blocking_slots") or item.get("blockingSlots") or hard_blockers)
    weak_slots = _string_list(item.get("weak_slots") or item.get("weakSlots") or soft_gaps)
    strong_slots = _string_list(item.get("strong_slots") or item.get("strongSlots"))
    concept_ready = _optional_bool(item.get("concept_ready", item.get("conceptReady")))
    guide_ready = _optional_bool(item.get("guide_ready", item.get("guideReady")))
    finalize_ready = _optional_bool(item.get("finalize_ready", item.get("finalizeReady")))
    if concept_ready is None:
        concept_ready = bool(item.get("can_generate_concept", item.get("canGenerateConcept", False)))
    if guide_ready is None:
        guide_ready = bool(item.get("can_generate_filming_guide", item.get("canGenerateFilmingGuide", False)))
    if finalize_ready is None:
        raise SlotReadinessEvaluationError("planning_readiness.finalize_ready is required")
    next_action = _normalize_next_action(item.get("next_action") or item.get("nextAction"))
    next_question = _normalize_next_question(item.get("next_question") or item.get("nextQuestion"))
    llm_reason = str(item.get("reason") or "").strip()
    if not llm_reason:
        raise SlotReadinessEvaluationError("planning_readiness.reason is required")
    _require_max_length("planning_readiness.reason", llm_reason, _REASON_MAX_CHARS)
    if next_action == "proceed" and not finalize_ready:
        raise SlotReadinessEvaluationError("planning_readiness.next_action=proceed requires finalize_ready=true")
    if next_action != "proceed" and finalize_ready:
        raise SlotReadinessEvaluationError("planning_readiness.next_action conflicts with finalize_ready=true")
    if next_action != "proceed" and not (hard_blockers or blocking_slots or soft_gaps or weak_slots):
        raise SlotReadinessEvaluationError("planning_readiness must explain non-proceed action with hard_blockers or soft_gaps")
    if next_action != "proceed":
        _validate_next_question_card(next_question)
    return {
        "level": level,
        "overall_score": overall_score,
        "can_generate_concept": concept_ready,
        "can_generate_filming_guide": guide_ready,
        "concept_ready": concept_ready,
        "guide_ready": guide_ready,
        "finalize_ready": finalize_ready,
        "next_action": next_action,
        "blocking_slots": blocking_slots,
        "weak_slots": weak_slots,
        "hard_blockers": hard_blockers or blocking_slots,
        "soft_gaps": soft_gaps or weak_slots,
        "strong_slots": strong_slots,
        "highest_value_question_slot": str(
            item.get("highest_value_question_slot") or item.get("highestValueQuestionSlot") or ""
        ).strip(),
        "next_question": next_question,
        "reason": llm_reason,
    }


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


def _optional_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise SlotReadinessEvaluationError(f"invalid confidence: {value}") from None


def _optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


def _normalize_next_action(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text:
        raise SlotReadinessEvaluationError("planning_readiness.next_action is required")
    if text not in _ALLOWED_NEXT_ACTIONS:
        raise SlotReadinessEvaluationError(f"invalid next_action: {value}")
    return text


def _normalize_next_question(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    question = str(value.get("question") or "").strip()
    slot = str(value.get("slot") or value.get("slot_key") or value.get("slotKey") or "").strip()
    if not question and not slot:
        return {}
    options = _normalize_question_options(value.get("options"))
    return {
        "question_id": str(value.get("question_id") or value.get("questionId") or f"pt2_q_{slot}").strip(),
        "slot": slot,
        "slot_key": slot,
        "title": str(value.get("title") or "").strip(),
        "question": question,
        "reference_insight": str(value.get("reference_insight") or value.get("referenceInsight") or "").strip(),
        "reference_application": str(
            value.get("reference_application") or value.get("referenceApplication") or ""
        ).strip(),
        "reason": str(value.get("reason") or value.get("reason_why_asked") or value.get("reasonWhyAsked") or "").strip(),
        "reason_why_asked": str(
            value.get("reason_why_asked") or value.get("reasonWhyAsked") or value.get("reason") or ""
        ).strip(),
        "response_type": str(
            value.get("response_type") or value.get("responseType") or value.get("question_type") or ""
        ).strip(),
        "options": options,
        "allow_custom": value.get("allow_custom", value.get("allowCustom")) is True,
        "custom_placeholder": str(
            value.get("custom_placeholder") or value.get("customPlaceholder") or "직접 입력"
        ).strip(),
        "required": value.get("required", True) is not False,
        "priority": int(value.get("priority") or 1),
        "question_axis": str(value.get("question_axis") or value.get("questionAxis") or "").strip(),
        "source": str(value.get("source") or "llm_readiness").strip(),
    }


def _normalize_question_options(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    options: list[dict[str, str]] = []
    seen_values: set[str] = set()
    for index, raw in enumerate(value, start=1):
        if not isinstance(raw, dict):
            continue
        label = str(raw.get("label") or "").strip()
        option_value = str(raw.get("value") or "").strip()
        description = str(
            raw.get("description") or raw.get("why_recommended") or raw.get("whyRecommended") or ""
        ).strip()
        if not label or not option_value or not description:
            continue
        duplicate_key = f"{label}\n{option_value}"
        if duplicate_key in seen_values:
            continue
        seen_values.add(duplicate_key)
        option_id = str(raw.get("option_id") or raw.get("optionId") or raw.get("id") or chr(96 + index)).strip()
        options.append({
            "option_id": option_id,
            "id": option_id,
            "label": label,
            "value": option_value,
            "description": description,
        })
    return options


def _validate_next_question_card(question: dict[str, Any]) -> None:
    slot = str(question.get("slot") or question.get("slot_key") or "").strip()
    text = str(question.get("question") or "").strip()
    response_type = str(question.get("response_type") or "").strip()
    options = question.get("options") if isinstance(question.get("options"), list) else []
    if not slot or not text:
        raise SlotReadinessEvaluationError("planning_readiness.next_question requires slot and question")
    _require_max_length("planning_readiness.next_question.question", text, _QUESTION_MAX_CHARS)
    _require_max_length(
        "planning_readiness.next_question.reference_insight",
        str(question.get("reference_insight") or "").strip(),
        _REASON_MAX_CHARS,
    )
    _require_max_length(
        "planning_readiness.next_question.reference_application",
        str(question.get("reference_application") or "").strip(),
        _REASON_MAX_CHARS,
    )
    _require_max_length(
        "planning_readiness.next_question.reason_why_asked",
        str(question.get("reason_why_asked") or question.get("reason") or "").strip(),
        _REASON_MAX_CHARS,
    )
    if "이 레퍼런스의 성공 구조는" not in text or "이걸" not in text:
        raise SlotReadinessEvaluationError("planning_readiness.next_question must use the reference-to-user template")
    if response_type != "single_select_with_custom":
        raise SlotReadinessEvaluationError("planning_readiness.next_question must be single_select_with_custom")
    if question.get("allow_custom") is not True:
        raise SlotReadinessEvaluationError("planning_readiness.next_question.allow_custom must be true")
    if len(options) < 3 or len(options) > 5:
        raise SlotReadinessEvaluationError("planning_readiness.next_question requires 3 to 5 options")
    for index, option in enumerate(options, start=1):
        label = str(option.get("label") or "").strip()
        value = str(option.get("value") or "").strip()
        description = str(option.get("description") or "").strip()
        if not label or not value or not description:
            raise SlotReadinessEvaluationError(
                f"planning_readiness.next_question.options[{index}] requires label, value, description"
            )
        _require_max_length(
            f"planning_readiness.next_question.options[{index}].value",
            value,
            _OPTION_VALUE_MAX_CHARS,
        )
        _require_max_length(
            f"planning_readiness.next_question.options[{index}].description",
            description,
            _OPTION_DESCRIPTION_MAX_CHARS,
        )


def _require_max_length(path: str, value: str, max_chars: int) -> None:
    if value and len(value) > max_chars:
        raise SlotReadinessEvaluationError(f"{path} exceeds {max_chars} chars")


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
            "score": {
                "type": "integer",
                "minimum": 0,
                "maximum": _MAX_SLOT_SCORE,
                "description": "0~5 integer readiness score judged by the LLM.",
            },
            "level": {"type": "string", "description": "missing, vague, weak, usable, strong, or sufficient."},
            "label": {"type": "string"},
            "value_preview": {"type": "string"},
            "reason": {
                "type": "string",
                "description": "Concise Korean reason, 240 chars or less.",
                "maxLength": _REASON_MAX_CHARS,
            },
            "needs_follow_up": {"type": "boolean"},
            "follow_up_goal": {
                "type": "string",
                "description": "One short sentence describing what more is needed.",
                "maxLength": _REASON_MAX_CHARS,
            },
            "confidence": {"type": "number"},
            "evidence_kind": {"type": "string"},
            "gap_level": {"type": "string"},
        },
        "required": ["score", "level", "reason", "needs_follow_up"],
    }
    question_option_schema = {
        "type": "object",
        "properties": {
            "id": {"type": "string"},
            "option_id": {"type": "string"},
            "label": {"type": "string"},
            "value": {
                "type": "string",
                "description": "Concrete answer text that can be reflected in planning.",
                "maxLength": _OPTION_VALUE_MAX_CHARS,
            },
            "description": {
                "type": "string",
                "description": "Why this option fits, 80 chars or less.",
                "maxLength": _OPTION_DESCRIPTION_MAX_CHARS,
            },
            "why_recommended": {"type": "string"},
        },
        "required": ["label", "value", "description"],
    }
    next_question_schema = {
        "type": "object",
        "properties": {
            "question_id": {"type": "string"},
            "slot": {"type": "string"},
            "slot_key": {"type": "string"},
            "question_axis": {"type": "string"},
            "title": {"type": "string"},
            "question": {"type": "string", "maxLength": _QUESTION_MAX_CHARS},
            "reference_insight": {"type": "string", "maxLength": _REASON_MAX_CHARS},
            "reference_application": {"type": "string", "maxLength": _REASON_MAX_CHARS},
            "reason_why_asked": {"type": "string", "maxLength": _REASON_MAX_CHARS},
            "response_type": {"type": "string", "enum": ["single_select_with_custom"]},
            "options": {
                "type": "array",
                "items": question_option_schema,
                "minItems": 3,
                "maxItems": 5,
            },
            "allow_custom": {"type": "boolean"},
            "custom_placeholder": {"type": "string"},
            "required": {"type": "boolean"},
            "priority": {"type": "integer"},
            "source": {"type": "string"},
        },
        "required": ["slot", "question", "response_type", "options", "allow_custom"],
    }
    return {
        "type": "object",
        "properties": {
            "planning_readiness": {
                "type": "object",
                "properties": {
                    "level": {"type": "string"},
                    "overall_score": {"type": "integer", "minimum": 0, "maximum": 100},
                    "can_generate_concept": {"type": "boolean"},
                    "can_generate_filming_guide": {"type": "boolean"},
                    "concept_ready": {"type": "boolean"},
                    "guide_ready": {"type": "boolean"},
                    "finalize_ready": {"type": "boolean"},
                    "next_action": {"type": "string", "enum": ["proceed", "ask_one", "blocked"]},
                    "blocking_slots": {"type": "array", "items": {"type": "string"}},
                    "weak_slots": {"type": "array", "items": {"type": "string"}},
                    "hard_blockers": {"type": "array", "items": {"type": "string"}},
                    "soft_gaps": {"type": "array", "items": {"type": "string"}},
                    "strong_slots": {"type": "array", "items": {"type": "string"}},
                    "highest_value_question_slot": {"type": "string"},
                    "next_question": next_question_schema,
                    "reason": {"type": "string", "maxLength": _REASON_MAX_CHARS},
                },
                "required": [
                    "level",
                    "overall_score",
                    "concept_ready",
                    "guide_ready",
                    "finalize_ready",
                    "next_action",
                    "hard_blockers",
                    "soft_gaps",
                    "strong_slots",
                    "reason",
                ],
            },
            "slot_readiness": {
                "type": "object",
                "properties": {slot: slot_item_schema for slot in PRODUCT_PROMOTION_READINESS_SLOTS},
                "required": list(PRODUCT_PROMOTION_READINESS_SLOTS),
            },
        },
        "required": ["planning_readiness", "slot_readiness"],
    }


async def _repair_readiness_response(
    *,
    prompt_name: str,
    prompt_context: dict[str, Any],
    previous_response: dict[str, Any],
    contract_error: Exception | None,
    schema: dict[str, Any],
    max_output_tokens: int,
    timeout_seconds: float,
) -> dict[str, Any]:
    repair_prompt_data = llm_client.load_prompt(_REPAIR_PROMPT_NAME)
    repair_prompt = str(repair_prompt_data.get("prompt_template", "")).format(
        source_prompt_name=prompt_name,
        readiness_slots_dump=_prompt_dump(prompt_name, "readiness_slots_dump", prompt_context.get("readiness_slots") or []),
        filled_slots_dump=_prompt_dump(prompt_name, "filled_slots_dump", prompt_context.get("filled_slots") or {}),
        slot_status_dump=_prompt_dump(prompt_name, "slot_status_dump", prompt_context.get("slot_status") or {}),
        context_summary_dump=_prompt_dump(prompt_name, "context_summary_dump", prompt_context.get("context_summary") or {}),
        previous_response_dump=_prompt_dump(
            prompt_name,
            "previous_response_dump",
            {"previous_response": previous_response},
        ),
        contract_error_dump=_prompt_dump(prompt_name, "contract_error_dump", _contract_error_summary(contract_error)),
        required_contract_dump=_prompt_dump(
            prompt_name,
            "required_contract_dump",
            {"required_contract": _repair_contract_summary()},
        ),
    )
    return await llm_client.generate_json_structured_async(
        system_instruction=str(repair_prompt_data.get("system_instruction", "")),
        prompt=repair_prompt,
        schema=schema,
        route="fast",
        temperature=0.0,
        prompt_name=_REPAIR_PROMPT_NAME,
        max_output_tokens=max_output_tokens,
        timeout_seconds=timeout_seconds,
    )


def _repair_contract_summary() -> dict[str, Any]:
    return {
        "root_required": ["planning_readiness", "slot_readiness"],
        "readiness_slots": list(PRODUCT_PROMOTION_READINESS_SLOTS),
        "next_action_enum": sorted(_ALLOWED_NEXT_ACTIONS),
        "next_question_when_required": {
            "required_fields": ["slot", "question", "response_type", "options", "allow_custom"],
            "response_type": "single_select_with_custom",
            "allow_custom": True,
            "options_min": 3,
            "options_max": 5,
            "question_required_phrases": ["이 레퍼런스의 성공 구조는", "이걸"],
        },
        "text_length_limits": {
            "reason": _REASON_MAX_CHARS,
            "reference_insight": _REASON_MAX_CHARS,
            "reference_application": _REASON_MAX_CHARS,
            "reason_why_asked": _REASON_MAX_CHARS,
        },
        "python_role": "contract validation only; the LLM must decide all semantic scores, blockers, and option text.",
    }


def _contract_error_summary(error: Exception | None) -> dict[str, Any]:
    message = str(error or "unknown contract validation failure")
    path = "unknown"
    if "slot_readiness and planning_readiness" in message:
        path = "planning_readiness"
    elif "omitted slots" in message:
        omitted = message.split("omitted slots:", 1)[-1].strip()
        first_slot = omitted.split(",", 1)[0].strip()
        path = f"slot_readiness.{first_slot}" if first_slot else "slot_readiness"
    elif "next_question requires 3 to 5 options" in message:
        path = "planning_readiness.next_question.options"
    elif "requires label, value, description" in message:
        path = "planning_readiness.next_question.options"
    elif "next_question requires slot and question" in message:
        path = "planning_readiness.next_question"
    elif "next_question must use the reference-to-user template" in message:
        path = "planning_readiness.next_question.question"
    elif "next_question.allow_custom" in message:
        path = "planning_readiness.next_question.allow_custom"
    elif "next_question must be single_select_with_custom" in message:
        path = "planning_readiness.next_question.response_type"
    elif "exceeds" in message:
        path = message.split(" exceeds ", 1)[0].strip() or "unknown"
    elif "planning_readiness.reason" in message:
        path = "planning_readiness.reason"
    elif "next_action" in message:
        path = "planning_readiness.next_action"
    return {
        "contract_errors": [
            {
                "path": path,
                "type": type(error).__name__ if error else "unknown",
                "message": message,
            }
        ]
    }


def _append_retry_instruction(prompt: str, attempt: int, last_error: Exception | None = None) -> str:
    if attempt <= 1:
        return prompt
    failure_reason = str(last_error or "schema validation failed").strip()
    return (
        f"{prompt}\n\n"
        f"[재시도 지시]\n"
        f"이전 응답이 schema 검증에 실패했다. 실패 사유: {failure_reason}\n"
        "반드시 최상위 key slot_readiness와 planning_readiness를 둘 다 포함한다. "
        "모든 slot을 빠짐없이 포함하고, "
        "score는 0~5 정수, overall_score는 0~100 정수로만 반환한다. "
        "planning_readiness.next_action은 proceed, ask_one, blocked 중 하나로 반환한다. "
        "ask_one 또는 blocked이면 planning_readiness.next_question에 slot, question, "
        "response_type=single_select_with_custom, allow_custom=true, options 3~5개를 반드시 포함한다. "
        "question은 반드시 '이 레퍼런스의 성공 구조는 ...입니다. 이걸 ...에 적용하려면, ...?' 구조로 쓴다. "
        "설명을 반복하지 말고 짧은 JSON만 반환한다."
    )


def _prompt_dump(prompt_name: str, section_name: str, payload: Any) -> str:
    return budgeted_json_dump(
        prompt_name=prompt_name,
        section_name=section_name,
        payload=payload,
    )


def _positive_int(value: Any, fallback: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if parsed > 0 else fallback


def _positive_float(value: Any, fallback: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if parsed > 0 else fallback
