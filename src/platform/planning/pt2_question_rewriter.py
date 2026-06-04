from __future__ import annotations

import asyncio
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.prompt_registry import resolve_category_prompt_name
from src.platform.planning.category_context import resolve_planning_category_context
from src.platform.planning.pt2_rewrite_context import Pt2RewriteContextBuilder
from src.platform.planning.pt2_rewrite_contract import Pt2RewriteContract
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
    context_builder = Pt2RewriteContextBuilder()
    contract = Pt2RewriteContract()
    prompt_name = resolve_category_prompt_name(
        category_context["category"],
        "pt2_micro_question_rewrite",
        raw_variant=category_context["variant"],
    )
    prompt_data = llm_client.load_prompt(prompt_name)
    prompt = str(prompt_data.get("prompt_template", "")).format(
        **context_builder.build_prompt_values(
            context=context,
            state=state,
            next_question={**next_question, "slot": slot},
        ),
    )
    response = await llm_client.generate_json_structured_async(
        system_instruction=str(prompt_data.get("system_instruction", "")),
        prompt=prompt,
        schema=contract.response_schema(),
        route="fast",
        temperature=0.24,
        prompt_name=prompt_name,
    )
    return contract.normalize(response, next_question=next_question)
