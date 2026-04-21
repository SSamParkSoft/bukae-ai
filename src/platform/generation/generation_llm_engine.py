from __future__ import annotations

import json
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.policy_registry import evaluate_brand_safety_policy, evaluate_public_figure_policy
from src.agent.sanitized_context import sanitize_for_llm
from src.utils.artifact_validation import validate_generated_outputs
from src.utils.settings import settings
from src.utils.runtime_logger import logger

_PROMPT_TEMPERATURES = {
    "generation_polish_prompt": 0.52,
    "generation_hook_polish_prompt": 0.46,
    "generation_proof_polish_prompt": 0.42,
    "generation_cta_polish_prompt": 0.4,
    "generation_director_polish_prompt": 0.38,
    "output_reviewer_prompt": 0.18,
    "generation_repair_prompt": 0.28,
}


def is_generation_llm_available() -> bool:
    return bool(settings.generation_llm_enabled and settings.gemini_api_key)


async def maybe_run_generation_quality_loop(
    *,
    job_id: str,
    filming_guide: dict[str, Any],
    script_markdown: str,
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
) -> tuple[dict[str, Any], str, dict[str, Any] | None]:
    if not is_generation_llm_available():
        return filming_guide, script_markdown, None

    try:
        current_guide = dict(filming_guide)
        current_script = str(script_markdown)
        polish_trace: list[dict[str, str]] = []
        polished_guide, polished_script, polish_summary = await _run_generation_polish(
            filming_guide=current_guide,
            script=current_script,
            generation_strategy_context=generation_strategy_context,
            validation_context=validation_context,
        )
        if polished_guide and polished_script:
            validate_generated_outputs(polished_guide, polished_script, validation_context)
            current_guide = polished_guide
            current_script = polished_script
            if polish_summary:
                polish_trace.append({"step": "global_polish", "summary": polish_summary})
        current_guide, current_script, specialized_trace = await _run_generation_specialized_polish_steps(
            filming_guide=current_guide,
            script=current_script,
            generation_strategy_context=generation_strategy_context,
            validation_context=validation_context,
        )
        polish_trace.extend(specialized_trace)
        review = await _review_generated_output(
            filming_guide=current_guide,
            script=current_script,
            generation_strategy_context=generation_strategy_context,
            validation_context=validation_context,
        )
        if review is None:
            return current_guide, current_script, None
        if polish_trace:
            review["polish_trace"] = polish_trace
            review["polish_summary"] = " / ".join(item["summary"] for item in polish_trace if item.get("summary"))

        repair_count = 0
        while review and not review.get("approved", True) and repair_count < max(0, settings.reviewer_repair_loop_max):
            repair_count += 1
            repair = await _run_generation_repair(
                filming_guide=current_guide,
                script=current_script,
                review=review,
                generation_strategy_context=generation_strategy_context,
                validation_context=validation_context,
            )
            repaired_guide = dict(repair.get("filming_guide") or {})
            repaired_script = str(repair.get("script_markdown") or "")
            validate_generated_outputs(repaired_guide, repaired_script, validation_context)
            current_guide = repaired_guide
            current_script = repaired_script
            review = await _review_generated_output(
                filming_guide=current_guide,
                script=current_script,
                generation_strategy_context=generation_strategy_context,
                validation_context=validation_context,
            )
            if review is not None:
                review["repair_count"] = repair_count
                review["repair_summary"] = str(repair.get("repair_summary") or "").strip()
                if polish_trace and "polish_summary" not in review:
                    review["polish_trace"] = polish_trace
                    review["polish_summary"] = " / ".join(
                        item["summary"]
                        for item in polish_trace
                        if item.get("summary")
                    )

        return current_guide, current_script, review
    except Exception as exc:
        logger.warning(f"[GenerationLLM] quality loop failed, keeping deterministic outputs: {exc}")
        return filming_guide, script_markdown, None


async def _run_generation_polish(
    *,
    filming_guide: dict[str, Any],
    script: str,
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
) -> tuple[dict[str, Any], str, str]:
    schema = {
        "type": "object",
        "properties": {
            "filming_guide": {"type": "object"},
            "script_markdown": {"type": "string"},
            "polish_summary": {"type": "string"},
        },
        "required": ["filming_guide", "script_markdown", "polish_summary"],
    }
    try:
        prompt = _format_prompt(
            "generation_polish_prompt",
            video_type=str(validation_context.get("video_type", "미분류")),
            generation_strategy_dump=_json_dump(generation_strategy_context),
            validation_context_dump=_json_dump(validation_context),
            filming_guide_dump=_json_dump(filming_guide),
            script_dump=sanitize_for_llm(script),
        )
        polished = await _generate_json("generation_polish_prompt", prompt, schema, route="quality")
        return (
            dict(polished.get("filming_guide") or {}),
            str(polished.get("script_markdown") or ""),
            str(polished.get("polish_summary") or "").strip(),
        )
    except Exception as exc:
        logger.warning(f"[GenerationLLM] polish step failed, keeping deterministic draft: {exc}")
        return filming_guide, script, ""


async def _run_generation_specialized_polish_steps(
    *,
    filming_guide: dict[str, Any],
    script: str,
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
) -> tuple[dict[str, Any], str, list[dict[str, str]]]:
    current_guide = dict(filming_guide)
    current_script = str(script)
    polish_trace: list[dict[str, str]] = []
    for prompt_name, step_id in (
        ("generation_hook_polish_prompt", "hook_polish"),
        ("generation_proof_polish_prompt", "proof_polish"),
        ("generation_cta_polish_prompt", "cta_polish"),
        ("generation_director_polish_prompt", "director_polish"),
    ):
        updated_guide, updated_script, summary = await _run_generation_specialized_polish_step(
            prompt_name=prompt_name,
            filming_guide=current_guide,
            script=current_script,
            generation_strategy_context=generation_strategy_context,
            validation_context=validation_context,
        )
        if updated_guide and updated_script:
            validate_generated_outputs(updated_guide, updated_script, validation_context)
            current_guide = updated_guide
            current_script = updated_script
            if summary:
                polish_trace.append({"step": step_id, "summary": summary})
    return current_guide, current_script, polish_trace


async def _run_generation_specialized_polish_step(
    *,
    prompt_name: str,
    filming_guide: dict[str, Any],
    script: str,
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
) -> tuple[dict[str, Any], str, str]:
    schema = {
        "type": "object",
        "properties": {
            "filming_guide": {"type": "object"},
            "script_markdown": {"type": "string"},
            "polish_summary": {"type": "string"},
        },
        "required": ["filming_guide", "script_markdown", "polish_summary"],
    }
    try:
        prompt = _format_prompt(
            prompt_name,
            video_type=str(validation_context.get("video_type", "미분류")),
            generation_strategy_dump=_json_dump(generation_strategy_context),
            validation_context_dump=_json_dump(validation_context),
            filming_guide_dump=_json_dump(filming_guide),
            script_dump=sanitize_for_llm(script),
        )
        polished = await _generate_json(prompt_name, prompt, schema, route="quality")
        return (
            dict(polished.get("filming_guide") or {}),
            str(polished.get("script_markdown") or ""),
            str(polished.get("polish_summary") or "").strip(),
        )
    except Exception as exc:
        logger.warning(f"[GenerationLLM] {prompt_name} failed, keeping current draft: {exc}")
        return filming_guide, script, ""


async def _review_generated_output(
    *,
    filming_guide: dict[str, Any],
    script: str,
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
) -> dict[str, Any] | None:
    schema = {
        "type": "object",
        "properties": {
            "approved": {"type": "boolean"},
            "verdict": {"type": "string"},
            "benchmark_fit_score": {"type": "integer"},
            "claim_safety_score": {"type": "integer"},
            "shootability_score": {"type": "integer"},
            "script_alignment_score": {"type": "integer"},
            "cta_clarity_score": {"type": "integer"},
            "corrective_actions": {"type": "array", "items": {"type": "string"}},
            "risk_flags": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "approved",
            "verdict",
            "benchmark_fit_score",
            "claim_safety_score",
            "shootability_score",
            "script_alignment_score",
            "cta_clarity_score",
            "corrective_actions",
            "risk_flags",
        ],
    }
    try:
        prompt = _format_prompt(
            "output_reviewer_prompt",
            video_type=str(validation_context.get("video_type", "미분류")),
            generation_strategy_dump=_json_dump(generation_strategy_context),
            validation_context_dump=_json_dump(validation_context),
            filming_guide_dump=_json_dump(filming_guide),
            script_dump=sanitize_for_llm(script),
        )
        review = await _generate_json("output_reviewer_prompt", prompt, schema, route="review")
        return _normalize_output_review(
            review=review,
            generation_strategy_context=generation_strategy_context,
            filming_guide=filming_guide,
            script=script,
        )
    except Exception as exc:
        logger.warning(f"[GenerationLLM] output reviewer failed, skipping review: {exc}")
        return None


async def _run_generation_repair(
    *,
    filming_guide: dict[str, Any],
    script: str,
    review: dict[str, Any],
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
) -> dict[str, Any]:
    schema = {
        "type": "object",
        "properties": {
            "filming_guide": {"type": "object"},
            "script_markdown": {"type": "string"},
            "repair_summary": {"type": "string"},
        },
        "required": ["filming_guide", "script_markdown", "repair_summary"],
    }
    prompt = _format_prompt(
        "generation_repair_prompt",
        video_type=str(validation_context.get("video_type", "미분류")),
        generation_strategy_dump=_json_dump(generation_strategy_context),
        validation_context_dump=_json_dump(validation_context),
        filming_guide_dump=_json_dump(filming_guide),
        script_dump=sanitize_for_llm(script),
        review_dump=_json_dump(review),
    )
    return await _generate_json("generation_repair_prompt", prompt, schema, route="quality")


def _format_prompt(prompt_name: str, **kwargs: str) -> str:
    prompt_data = llm_client.load_prompt(prompt_name)
    return str(prompt_data.get("prompt_template", "")).format(**kwargs)


async def _generate_json(
    prompt_name: str,
    prompt: str,
    schema: dict[str, Any],
    *,
    route: str,
) -> dict[str, Any]:
    prompt_data = llm_client.load_prompt(prompt_name)
    system_instruction = str(prompt_data.get("system_instruction", ""))
    return await llm_client.generate_json_structured_async(
        system_instruction=system_instruction,
        prompt=prompt,
        schema=schema,
        route=route,  # type: ignore[arg-type]
        temperature=_PROMPT_TEMPERATURES.get(prompt_name, 0.22 if route == "review" else 0.3),
    )


def _normalize_output_review(
    *,
    review: dict[str, Any],
    generation_strategy_context: dict[str, Any],
    filming_guide: dict[str, Any],
    script: str,
) -> dict[str, Any]:
    normalized = {
        "approved": bool(review.get("approved", True)),
        "verdict": str(review.get("verdict", "")).strip(),
        "benchmark_fit_score": _clamp_review_score(review.get("benchmark_fit_score")),
        "claim_safety_score": _clamp_review_score(review.get("claim_safety_score")),
        "shootability_score": _clamp_review_score(review.get("shootability_score")),
        "script_alignment_score": _clamp_review_score(review.get("script_alignment_score")),
        "cta_clarity_score": _clamp_review_score(review.get("cta_clarity_score")),
        "corrective_actions": [
            str(item).strip() for item in review.get("corrective_actions", []) if str(item).strip()
        ][:4],
        "risk_flags": [
            str(item).strip() for item in review.get("risk_flags", []) if str(item).strip()
        ][:4],
    }
    low_scores = [
        normalized["benchmark_fit_score"],
        normalized["claim_safety_score"],
        normalized["shootability_score"],
        normalized["script_alignment_score"],
        normalized["cta_clarity_score"],
    ]
    if any(score <= 2 for score in low_scores):
        normalized["approved"] = False
        if not normalized["verdict"]:
            normalized["verdict"] = "결과물 품질 점수 중 낮은 항목이 있어 보완이 필요합니다."

    _apply_claim_safety_guardrail(normalized, generation_strategy_context, filming_guide, script)
    _apply_public_figure_guardrail(normalized, generation_strategy_context, filming_guide, script)
    _apply_brand_safety_guardrail(normalized, filming_guide, script)
    _apply_product_fact_guardrail(normalized, generation_strategy_context, filming_guide, script)
    return normalized


def _clamp_review_score(value: object) -> int:
    try:
        score = int(value)
    except (TypeError, ValueError):
        score = 5
    return max(1, min(5, score))


def _apply_claim_safety_guardrail(
    normalized: dict[str, Any],
    generation_strategy_context: dict[str, Any],
    filming_guide: dict[str, Any],
    script: str,
) -> None:
    claim_safety_report = generation_strategy_context.get("claim_safety_report", {}) or {}
    status = str(claim_safety_report.get("status", "")).strip()
    claim_type = str(claim_safety_report.get("claim_type", "")).strip()
    risk_level = str(claim_safety_report.get("risk_level", "")).strip()
    risky_claims = [str(item).strip() for item in claim_safety_report.get("risky_claims", []) if str(item).strip()]
    resolution = str(claim_safety_report.get("resolution", "")).strip()
    if not risky_claims or status not in {"clarify", "blocked", "resolved"}:
        return

    unsafe_text = f"{json.dumps(filming_guide, ensure_ascii=False)}\n{script}"
    leaked_claims = [claim for claim in risky_claims if claim and claim in unsafe_text]
    if not leaked_claims:
        return

    if status in {"clarify", "blocked"} or resolution == "concept_only":
        normalized["approved"] = False
        normalized["claim_safety_score"] = min(normalized["claim_safety_score"], 1 if risk_level == "high" else 2)
        risk_suffix = f" ({claim_type})" if claim_type else ""
        message = f"검증되지 않은 표현({', '.join(leaked_claims)})이 결과물에 사실처럼 남아 있습니다{risk_suffix}."
        if message not in normalized["corrective_actions"]:
            normalized["corrective_actions"] = (normalized["corrective_actions"] + [message])[:4]
        if "claim_safety_risk" not in normalized["risk_flags"]:
            normalized["risk_flags"] = (normalized["risk_flags"] + ["claim_safety_risk"])[:4]
        if not normalized["verdict"]:
            normalized["verdict"] = "검증되지 않은 claim이 결과물에 남아 있어 보완이 필요합니다."


def _apply_product_fact_guardrail(
    normalized: dict[str, Any],
    generation_strategy_context: dict[str, Any],
    filming_guide: dict[str, Any],
    script: str,
) -> None:
    product_facts = generation_strategy_context.get("product_facts", {}) or {}
    shot_strategy = generation_strategy_context.get("shot_strategy", {}) or {}
    if not product_facts:
        return

    expected_tokens: list[str] = []
    for value in [
        product_facts.get("product_name"),
        ((product_facts.get("primary_benefits") or [""])[0] if product_facts.get("primary_benefits") else ""),
        ((product_facts.get("proof_points") or [""])[0] if product_facts.get("proof_points") else ""),
        (
            (shot_strategy.get("proof_points_to_surface") or [""])[0]
            if shot_strategy.get("proof_points_to_surface")
            else ""
        ),
        shot_strategy.get("product_focus"),
    ]:
        token = str(value or "").strip()
        if token and len(token) >= 2 and token not in expected_tokens:
            expected_tokens.append(token)

    if not expected_tokens:
        return

    rendered_text = f"{json.dumps(filming_guide, ensure_ascii=False)}\n{script}"
    matched = [token for token in expected_tokens if token in rendered_text]
    if matched:
        return

    normalized["approved"] = False
    normalized["benchmark_fit_score"] = min(normalized["benchmark_fit_score"], 3)
    normalized["script_alignment_score"] = min(normalized["script_alignment_score"], 3)
    message = "상품명/핵심 장점/근거가 결과물에 충분히 드러나지 않습니다."
    if message not in normalized["corrective_actions"]:
        normalized["corrective_actions"] = (normalized["corrective_actions"] + [message])[:4]
    if "product_fact_missing" not in normalized["risk_flags"]:
        normalized["risk_flags"] = (normalized["risk_flags"] + ["product_fact_missing"])[:4]
    if not normalized["verdict"]:
        normalized["verdict"] = "상품 사실 반영이 약해 보완이 필요합니다."


def _apply_public_figure_guardrail(
    normalized: dict[str, Any],
    generation_strategy_context: dict[str, Any],
    filming_guide: dict[str, Any],
    script: str,
) -> None:
    policy = evaluate_public_figure_policy(generation_strategy_context.get("person_identity_hint", {}))
    if policy.status == "ok":
        return

    rendered_text = f"{json.dumps(filming_guide, ensure_ascii=False)}\n{script}"
    candidate_name = str(policy.metadata.get("candidate_name", "")).strip()
    if not candidate_name or candidate_name not in rendered_text:
        return

    normalized["approved"] = False
    normalized["benchmark_fit_score"] = min(normalized["benchmark_fit_score"], 3)
    message = f"실존 인물로 오인될 수 있는 표현({candidate_name})이 결과물에 남아 있습니다."
    if message not in normalized["corrective_actions"]:
        normalized["corrective_actions"] = (normalized["corrective_actions"] + [message])[:4]
    if "public_figure_risk" not in normalized["risk_flags"]:
        normalized["risk_flags"] = (normalized["risk_flags"] + ["public_figure_risk"])[:4]
    if not normalized["verdict"]:
        normalized["verdict"] = policy.reason


def _apply_brand_safety_guardrail(
    normalized: dict[str, Any],
    filming_guide: dict[str, Any],
    script: str,
) -> None:
    policy = evaluate_brand_safety_policy([json.dumps(filming_guide, ensure_ascii=False), script])
    if policy.status == "ok":
        return

    normalized["approved"] = False
    normalized["claim_safety_score"] = min(normalized["claim_safety_score"], 2)
    message = f"브랜드 안전성 저해 표현이 감지됐습니다: {', '.join(policy.metadata.get('matched_keywords', []))}"
    if message not in normalized["corrective_actions"]:
        normalized["corrective_actions"] = (normalized["corrective_actions"] + [message])[:4]
    if "brand_safety_risk" not in normalized["risk_flags"]:
        normalized["risk_flags"] = (normalized["risk_flags"] + ["brand_safety_risk"])[:4]
    if not normalized["verdict"]:
        normalized["verdict"] = policy.reason


def _json_dump(payload: Any) -> str:
    return json.dumps(sanitize_for_llm(payload), ensure_ascii=False)


__all__ = ["is_generation_llm_available", "maybe_run_generation_quality_loop"]
