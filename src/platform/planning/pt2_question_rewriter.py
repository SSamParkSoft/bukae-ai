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
    if not next_question or not is_planning_llm_available():
        return _with_rewrite_source(next_question, "template")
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
            f"[PT2QuestionRewrite] rewrite failed, keeping template question: {type(error).__name__}: {error}"
        )
        return _with_rewrite_source(next_question, "template_fallback")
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
            "question": {"type": "string"},
            "reference_insight": {"type": "string"},
            "reason_why_asked": {"type": "string"},
        },
        "required": ["question", "reference_insight", "reason_why_asked"],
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
    reason_why_asked = str(response.get("reason_why_asked") or response.get("reasonWhyAsked") or "").strip()
    if len(question) < 12:
        raise ValueError("rewritten PT2 question is too short")
    if question.count("?") + question.count("나요") > 2:
        raise ValueError("rewritten PT2 question asks too many things")
    rewritten = dict(next_question)
    rewritten["question"] = question
    if reference_insight:
        rewritten["reference_insight"] = reference_insight
    if reason_why_asked:
        rewritten["reason"] = reason_why_asked
        rewritten["reason_why_asked"] = reason_why_asked
    rewritten["question_source"] = "llm_rewrite"
    return rewritten


def _with_rewrite_source(next_question: dict[str, Any], source: str) -> dict[str, Any]:
    question = dict(next_question or {})
    if question:
        question["question_source"] = source
    return question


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
