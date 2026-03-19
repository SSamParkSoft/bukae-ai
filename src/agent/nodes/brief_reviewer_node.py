import json
from typing import Any

from src.agent.graph_state import AgentState
from src.agent.interview_slots import create_trace_entry, summarize_creative_brief, summarize_filled_slots
from src.agent.llm_client import llm_client
from src.agent.planning_schema import build_planning_state_payload
from src.agent.sanitized_context import build_fact_record_context, sanitize_for_llm
from src.utils.status_logger import logger


async def review_creative_brief_node(state: AgentState) -> AgentState:
    job_id = state.get("job_id", "unknown")
    logger.info(f"[{job_id}] 🧠 [Brief Reviewer] 생성 전 creative brief 정제 시작")

    creative_brief = dict(state.get("creative_brief", {}))
    candidate_angles = list(state.get("candidate_angles", []))
    benchmark_dna = dict(state.get("benchmark_dna", {}))
    analysis_evidence_summary = dict(state.get("analysis_evidence_summary", {}))
    decision_cards = list(state.get("decision_cards", []))
    product_facts = dict(state.get("product_facts", {}))

    if not creative_brief:
        logger.info(f"[{job_id}] 🧠 [Brief Reviewer] 정리할 creative brief가 없어 리뷰를 생략합니다.")
        return {"creative_brief_review": {}, "brief_reviewer_done": False}

    prompt_data = llm_client.load_prompt("brief_reviewer_prompt")
    system_instruction = prompt_data.get("system_instruction", "")
    prompt = prompt_data.get("prompt_template", "").format(
        video_type=state.get("video_type", "미분류"),
        creative_brief_summary=summarize_creative_brief(creative_brief),
        creative_brief_dump=json.dumps(build_fact_record_context("creative_brief", creative_brief), ensure_ascii=False),
        candidate_angles_dump=json.dumps(sanitize_for_llm(candidate_angles), ensure_ascii=False),
        benchmark_dna_dump=json.dumps(build_fact_record_context("benchmark_dna", benchmark_dna), ensure_ascii=False),
        analysis_evidence_dump=json.dumps(build_fact_record_context("analysis_evidence", analysis_evidence_summary), ensure_ascii=False),
        filled_slots_summary=summarize_filled_slots(state.get("filled_slots", {})),
        decision_cards_dump=json.dumps(sanitize_for_llm(decision_cards), ensure_ascii=False),
        product_facts_dump=json.dumps(build_fact_record_context("product_facts", product_facts), ensure_ascii=False),
        brand_persona_dump=json.dumps(sanitize_for_llm(state.get("brand_persona", {})), ensure_ascii=False),
        person_identity_hint_dump=json.dumps(sanitize_for_llm(state.get("person_identity_hint", {})), ensure_ascii=False),
        session_memory_dump=json.dumps(sanitize_for_llm(state.get("session_memory", {})), ensure_ascii=False),
        long_term_memory_dump=json.dumps(sanitize_for_llm(state.get("long_term_memory", {})), ensure_ascii=False),
        product_info_dump=json.dumps(build_fact_record_context("product_info", state.get("product_info", {})), ensure_ascii=False),
    )

    schema = {
        "type": "object",
        "properties": {
            "confirmed_summary": {"type": "string"},
            "proposed_summary": {"type": "string"},
            "pending_summary": {"type": "string"},
            "final_angle": {"type": "string"},
            "hook_line": {"type": "string"},
            "tone_direction": {"type": "string"},
            "audience_frame": {"type": "string"},
            "core_promise": {"type": "string"},
            "shot_focus": {"type": "string"},
            "differentiation_note": {"type": "string"},
            "must_keep_signals": {"type": "array", "items": {"type": "string"}},
            "risk_checks": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "confirmed_summary",
            "proposed_summary",
            "pending_summary",
            "final_angle",
            "hook_line",
            "tone_direction",
            "audience_frame",
            "core_promise",
            "shot_focus",
            "differentiation_note",
            "must_keep_signals",
            "risk_checks",
        ],
    }

    try:
        review = await llm_client.generate_json_structured_async(
            system_instruction=system_instruction,
            prompt=prompt,
            schema=schema,
            route="quality",
        )
        planning_updates = build_planning_state_payload(
            {
                **state,
                "creative_brief_review": review,
            }
        )
        logger.info(f"[{job_id}] 🧠 [Brief Reviewer] final_angle={review.get('final_angle', '')}")
        return {
            "creative_brief_review": review,
            "brief_reviewer_done": True,
            **planning_updates,
            "trace_log": [
                create_trace_entry(
                    "BRIEF_REVIEWER_RESULT",
                    final_angle=review.get("final_angle", ""),
                    risk_checks=review.get("risk_checks", []),
                )
            ],
        }
    except Exception as exc:
        logger.warning(f"[{job_id}] 🧠 [Brief Reviewer] 리뷰 실패로 기존 brief를 그대로 사용합니다: {exc}")
        return {
            "creative_brief_review": {},
            "brief_reviewer_done": False,
            "trace_log": [
                create_trace_entry(
                    "BRIEF_REVIEWER_SKIPPED",
                    reason=str(exc),
                )
            ],
        }
