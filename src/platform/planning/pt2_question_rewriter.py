from __future__ import annotations

import asyncio
import json
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.prompt_registry import resolve_category_prompt_name
from src.agent.sanitized_context import sanitize_for_llm
from src.platform.planning.category_context import resolve_planning_category_context
from src.platform.planning.pt1_question_engine import build_benchmark_compact_context
from src.platform.planning.planning_llm_engine import is_planning_llm_available
from src.utils.runtime_logger import logger

_REWRITE_TIMEOUT_SECONDS = 5.0


async def rewrite_pt2_detail_question(
    *,
    context: dict[str, Any],
    state: dict[str, Any],
    detail_gap_state: dict[str, Any],
    next_question: dict[str, Any],
) -> dict[str, Any]:
    if not next_question:
        return {}
    if not is_planning_llm_available():
        raise RuntimeError("planning LLM is not available for PT2 question rewrite")
    try:
        rewritten = await asyncio.wait_for(
            _rewrite_with_llm(
                context=context,
                state=state,
                detail_gap_state=detail_gap_state,
                next_question=next_question,
            ),
            timeout=_REWRITE_TIMEOUT_SECONDS,
        )
    except Exception as error:
        logger.warning(
            f"[PT2QuestionRewrite] rewrite failed: {type(error).__name__}: {error}"
        )
        raise
    return rewritten


async def _rewrite_with_llm(
    *,
    context: dict[str, Any],
    state: dict[str, Any],
    detail_gap_state: dict[str, Any],
    next_question: dict[str, Any],
) -> dict[str, Any]:
    slot = str(next_question.get("slot") or "").strip()
    category_context = resolve_planning_category_context(context)
    prompt_name = resolve_category_prompt_name(
        category_context["category"],
        "pt2_micro_question_rewrite",
        raw_variant=category_context["variant"],
    )
    prompt_data = llm_client.load_prompt(prompt_name)
    prompt = str(prompt_data.get("prompt_template", "")).format(
        selected_gap_dump=_json_dump(next_question),
        current_slot_value_dump=_json_dump(dict(state.get("filled_slots") or {}).get(slot, "")),
        slot_readiness_dump=_json_dump(dict(state.get("slot_readiness") or {}).get(slot, {})),
        planning_readiness_dump=_json_dump(state.get("planning_readiness") or {}),
        recent_pt2_messages_dump=_json_dump(_recent_pt2_messages(context)),
        product_context_dump=_json_dump(_product_context(context, state)),
        benchmark_compact_dump=_json_dump(_benchmark_compact(context)),
    )
    schema = {
        "type": "object",
        "properties": {
            "question_id": {"type": "string"},
            "slot_key": {"type": "string"},
            "question_axis": {"type": "string"},
            "title": {"type": "string"},
            "question": {"type": "string"},
            "reference_insight": {"type": "string"},
            "reference_application": {"type": "string"},
            "reason_why_asked": {"type": "string"},
            "response_type": {"type": "string"},
            "options": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "option_id": {"type": "string"},
                        "label": {"type": "string"},
                        "value": {"type": "string"},
                        "description": {"type": "string"},
                        "why_recommended": {"type": "string"},
                    },
                    "required": ["label", "value"],
                },
            },
            "allow_custom": {"type": "boolean"},
            "custom_placeholder": {"type": "string"},
            "required": {"type": "boolean"},
            "priority": {"type": "integer"},
        },
        "required": [
            "title",
            "question",
            "reference_insight",
            "reference_application",
            "reason_why_asked",
            "response_type",
            "options",
            "allow_custom",
            "custom_placeholder",
        ],
    }
    response = await llm_client.generate_json_structured_async(
        system_instruction=str(prompt_data.get("system_instruction", "")),
        prompt=prompt,
        schema=schema,
        route="fast",
        temperature=0.24,
        prompt_name=prompt_name,
    )
    return _normalize_rewrite(response, next_question=next_question)


def _normalize_rewrite(response: dict[str, Any], *, next_question: dict[str, Any]) -> dict[str, Any]:
    question = str(response.get("question") or "").strip()
    reference_insight = str(response.get("reference_insight") or response.get("referenceInsight") or "").strip()
    reference_application = str(
        response.get("reference_application") or response.get("referenceApplication") or ""
    ).strip()
    reason_why_asked = str(response.get("reason_why_asked") or response.get("reasonWhyAsked") or "").strip()
    options = _normalize_options(response.get("options"))
    if len(question) < 12:
        raise ValueError("rewritten PT2 question is too short")
    if "이 레퍼런스의 성공 구조는" not in question or "이걸" not in question:
        raise ValueError("rewritten PT2 question must use the reference-to-user two sentence template")
    if question.count("?") + question.count("나요") > 3:
        raise ValueError("rewritten PT2 question asks too many things")
    if len(options) < 3:
        raise ValueError("rewritten PT2 question must include at least three options")
    rewritten = dict(next_question)
    slot = str(response.get("slot_key") or response.get("slot") or next_question.get("slot") or "").strip()
    if slot:
        rewritten["slot"] = slot
        rewritten["slot_key"] = slot
    rewritten["question_id"] = str(
        response.get("question_id") or response.get("questionId") or next_question.get("question_id") or f"pt2_q_{slot}"
    ).strip()
    rewritten["title"] = str(response.get("title") or next_question.get("title") or "").strip()
    rewritten["question"] = question
    if reference_insight:
        rewritten["reference_insight"] = reference_insight
    if reference_application:
        rewritten["reference_application"] = reference_application
    if reason_why_asked:
        rewritten["reason"] = reason_why_asked
        rewritten["reason_why_asked"] = reason_why_asked
    rewritten["response_type"] = str(
        response.get("response_type") or response.get("responseType") or "single_select_with_custom"
    ).strip()
    rewritten["options"] = options
    rewritten["allow_custom"] = response.get("allow_custom", response.get("allowCustom", True)) is not False
    rewritten["custom_placeholder"] = str(
        response.get("custom_placeholder") or response.get("customPlaceholder") or "직접 입력"
    ).strip()
    rewritten["required"] = response.get("required", True) is not False
    rewritten["priority"] = int(response.get("priority") or next_question.get("priority") or 1)
    if response.get("question_axis") or response.get("questionAxis"):
        rewritten["question_axis"] = str(response.get("question_axis") or response.get("questionAxis")).strip()
    rewritten["question_source"] = "llm_rewrite"
    return rewritten


def _normalize_options(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    options: list[dict[str, str]] = []
    for index, raw in enumerate(value, start=1):
        if not isinstance(raw, dict):
            continue
        label = str(raw.get("label") or "").strip()
        option_value = str(raw.get("value") or label).strip()
        if not label or not option_value:
            continue
        option_id = str(raw.get("option_id") or raw.get("optionId") or raw.get("id") or chr(96 + index)).strip()
        options.append({
            "id": option_id,
            "option_id": option_id,
            "label": label,
            "value": option_value,
            "description": str(
                raw.get("description") or raw.get("why_recommended") or raw.get("whyRecommended") or ""
            ).strip(),
        })
    return options[:5]


def _recent_pt2_messages(context: dict[str, Any]) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for message in list(context.get("messages") or [])[-12:]:
        if not isinstance(message, dict):
            continue
        message_type = str(message.get("message_type") or message.get("messageType") or "").strip()
        payload = dict(message.get("payload") or {})
        if message_type not in {"free_text", "revision_note", "planning_workspace_entered"}:
            continue
        event_type = str(payload.get("event_type") or "").strip()
        answer_source = str(payload.get("answer_source") or "").strip()
        if message_type == "free_text" and event_type != "pt2_answer" and answer_source != "planning_pt2":
            continue
        messages.append(
            {
                "role": str(message.get("role") or "user").strip(),
                "message_type": message_type,
                "slot_key": str(payload.get("slot_key") or payload.get("slotKey") or "").strip(),
                "content": str(message.get("content") or message.get("message") or "").strip(),
            }
        )
    return [item for item in messages if item.get("content")][-6:]


def _product_context(context: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    product_facts = dict(context.get("productFactSheet") or {})
    return {
        "category": context.get("category"),
        "product_facts": product_facts,
        "filled_slots": dict(state.get("filled_slots") or {}),
    }


def _benchmark_compact(context: dict[str, Any]) -> dict[str, Any]:
    compact = build_benchmark_compact_context(context)
    return {
        "hook": compact.get("hook_pattern"),
        "structure": compact.get("story_pattern"),
        "message": compact.get("message_pattern"),
        "reaction": compact.get("emotion_pattern"),
        "proof": compact.get("proof_pattern"),
        "cta": compact.get("cta_pattern"),
        "editing": compact.get("editing_pattern"),
        "reference_axis_observations": compact.get("reference_axis_observations"),
    }


def _json_dump(payload: Any) -> str:
    return json.dumps(sanitize_for_llm(payload), ensure_ascii=False)
