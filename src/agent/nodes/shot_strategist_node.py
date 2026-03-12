import json

from src.agent.graph_state import AgentState
from src.agent.interview_slots import create_trace_entry
from src.agent.llm_client import llm_client
from src.agent.sanitized_context import build_fact_record_context, sanitize_for_llm
from src.utils.status_logger import logger


async def build_shot_strategy_node(state: AgentState) -> AgentState:
    job_id = state.get("job_id", "unknown")
    logger.info(f"[{job_id}] 🎞️ [Shot Strategist] generator 직전 shot strategy 설계 시작")

    creative_brief = dict(state.get("creative_brief", {}))
    creative_brief_review = dict(state.get("creative_brief_review", {}))
    if not creative_brief:
        logger.info(f"[{job_id}] 🎞️ [Shot Strategist] creative brief가 없어 전략 설계를 생략합니다.")
        return {"shot_strategy": {}}

    prompt_data = llm_client.load_prompt("shot_strategist_prompt")
    system_instruction = prompt_data.get("system_instruction", "")
    prompt = prompt_data.get("prompt_template", "").format(
        video_type=state.get("video_type", "미분류"),
        creative_brief_dump=json.dumps(build_fact_record_context("creative_brief", creative_brief), ensure_ascii=False),
        creative_brief_review_dump=json.dumps(sanitize_for_llm(creative_brief_review), ensure_ascii=False),
        benchmark_dna_dump=json.dumps(build_fact_record_context("benchmark_dna", state.get("benchmark_dna", {})), ensure_ascii=False),
        benchmark_breakdown_dump=json.dumps(build_fact_record_context("benchmark_breakdown", (state.get("skeleton_data", {}) or {}).get("benchmark_breakdown", {})), ensure_ascii=False),
        candidate_angles_dump=json.dumps(sanitize_for_llm(state.get("candidate_angles", [])), ensure_ascii=False),
        analysis_evidence_dump=json.dumps(build_fact_record_context("analysis_evidence", state.get("analysis_evidence_summary", {})), ensure_ascii=False),
        claim_safety_dump=json.dumps(sanitize_for_llm(state.get("claim_safety_report", {})), ensure_ascii=False),
        product_facts_dump=json.dumps(build_fact_record_context("product_facts", state.get("product_facts", {})), ensure_ascii=False),
        brand_persona_dump=json.dumps(sanitize_for_llm(state.get("brand_persona", {})), ensure_ascii=False),
        person_identity_hint_dump=json.dumps(sanitize_for_llm(state.get("person_identity_hint", {})), ensure_ascii=False),
    )

    schema = {
        "type": "object",
        "properties": {
            "opening_hook": {"type": "string"},
            "scene_flow": {"type": "array", "items": {"type": "string"}},
            "product_focus": {"type": "string"},
            "proof_points_to_surface": {"type": "array", "items": {"type": "string"}},
            "visual_priority": {"type": "string"},
            "proof_insertion": {"type": "string"},
            "cta_timing": {"type": "string"},
            "pacing_note": {"type": "string"},
        },
        "required": [
            "opening_hook",
            "scene_flow",
            "product_focus",
            "proof_points_to_surface",
            "visual_priority",
            "proof_insertion",
            "cta_timing",
            "pacing_note",
        ],
    }

    try:
        strategy = await llm_client.generate_json_structured_async(
            system_instruction=system_instruction,
            prompt=prompt,
            schema=schema,
            route="quality",
        )
        strategy = _apply_product_fact_defaults(
            strategy,
            state.get("product_facts", {}),
            state.get("creative_brief", {}),
        )
        logger.info(f"[{job_id}] 🎞️ [Shot Strategist] opening_hook={strategy.get('opening_hook', '')}")
        return {
            "shot_strategy": strategy,
            "trace_log": [
                create_trace_entry(
                    "SHOT_STRATEGY_RESULT",
                    opening_hook=strategy.get("opening_hook", ""),
                    cta_timing=strategy.get("cta_timing", ""),
                )
            ],
        }
    except Exception as exc:
        logger.warning(f"[{job_id}] 🎞️ [Shot Strategist] 전략 설계 실패로 빈 전략을 사용합니다: {exc}")
        return {
            "shot_strategy": {},
            "trace_log": [
                create_trace_entry(
                    "SHOT_STRATEGY_SKIPPED",
                    reason=str(exc),
                )
            ],
        }


def _apply_product_fact_defaults(
    strategy: dict,
    product_facts: dict | None,
    creative_brief: dict | None = None,
) -> dict:
    strategy = dict(strategy or {})
    product_facts = dict(product_facts or {})
    creative_brief = dict(creative_brief or {})
    benefits = [str(item).strip() for item in product_facts.get("primary_benefits", []) or [] if str(item).strip()]
    proofs = [str(item).strip() for item in product_facts.get("proof_points", []) or [] if str(item).strip()]
    specs = [str(item).strip() for item in product_facts.get("spec_points", []) or [] if str(item).strip()]
    prices = [str(item).strip() for item in product_facts.get("price_points", []) or [] if str(item).strip()]

    if not str(strategy.get("product_focus", "")).strip():
        strategy["product_focus"] = (
            benefits[0]
            if benefits else
            str(product_facts.get("summary", "")).strip() or
            str(creative_brief.get("core_message", "")).strip()
        )
    surface_points = [str(item).strip() for item in strategy.get("proof_points_to_surface", []) or [] if str(item).strip()]
    if not surface_points:
        strategy["proof_points_to_surface"] = (proofs[:2] + specs[:1] + prices[:1])[:3]
    return strategy
