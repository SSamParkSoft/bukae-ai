from __future__ import annotations

from typing import Any

from src.platform.evaluation.evaluation_trace import build_generation_evaluation_trace
from src.platform.generation.generation_artifacts import (
    build_output_audit_report,
    build_script_markdown,
    build_script_payload,
)
from src.platform.generation.generation_context import (
    build_filled_slots_from_context,
    build_generation_creative_brief_payload,
    build_generation_revision_hints,
    normalize_generation_validation_context,
    to_claim_safety_report,
    to_generation_product_facts_with_slots,
    video_type_label_from_context,
)
from src.platform.generation.generation_filming_guide import build_filming_guide
from src.platform.generation.generation_llm_guide import build_llm_filming_guide
from src.platform.generation.generation_variants import (
    apply_generation_variant_profile,
    build_generation_variant_specs,
    generation_variant_default_score,
)
from src.platform.planning.category_context import resolve_planning_category_context
from src.platform.reference_template import normalize_reference_template_generation_context
from src.platform.reference_transfer import compact_reference_transfer_context, normalize_reference_transfer_request
from src.platform.runtime_surfaces import (
    build_generation_production_surface,
    build_generation_qa_surface,
    build_variant_comparison_summary,
    build_variant_scorecard,
)
from src.utils.artifact_validation import build_generation_strategy_context, validate_generated_outputs
from src.utils.settings import settings

def render_generation_result(context: dict[str, Any]) -> dict[str, Any]:
    variant_candidates = _render_generation_variant_candidates(context)
    return _finalize_generation_variant_candidates(context, variant_candidates)


async def render_generation_result_async(context: dict[str, Any]) -> dict[str, Any]:
    variant_candidates = await _render_generation_variant_candidates_async(context)
    return _finalize_generation_variant_candidates(context, variant_candidates)


def _render_generation_variant_candidates(context: dict[str, Any]) -> list[dict[str, Any]]:
    variant_specs = build_generation_variant_specs(context)
    candidates: list[dict[str, Any]] = []
    for variant_spec in variant_specs:
        variant_context = apply_generation_variant_profile(context, variant_spec)
        rendered = _render_single_generation_result(variant_context)
        guide_content = dict(rendered.get("guideContent") or {})
        strategy_context = dict(guide_content.get("generation_strategy_context") or {})
        strategy_context["generation_variant"] = {
            "variant_id": variant_spec["variant_id"],
            "title": variant_spec["title"],
            "focus": variant_spec["focus"],
            "priority": variant_spec["priority"],
        }
        guide_content["generation_strategy_context"] = strategy_context
        guide_content["generation_variant"] = {
            "variant_id": variant_spec["variant_id"],
            "title": variant_spec["title"],
            "focus": variant_spec["focus"],
            "priority": variant_spec["priority"],
        }
        candidates.append(
            {
                "variant_id": variant_spec["variant_id"],
                "title": variant_spec["title"],
                "focus": variant_spec["focus"],
                "priority": int(variant_spec["priority"]),
                "guide_content": guide_content,
                "script_content": str(rendered.get("scriptContent") or ""),
                "quality_review": {},
                "overall_score": generation_variant_default_score(int(variant_spec["priority"])),
            }
        )
    return candidates


async def _render_generation_variant_candidates_async(context: dict[str, Any]) -> list[dict[str, Any]]:
    variant_specs = build_generation_variant_specs(context)
    candidates: list[dict[str, Any]] = []
    for variant_spec in variant_specs:
        variant_context = apply_generation_variant_profile(context, variant_spec)
        rendered = await _render_single_generation_result_async(variant_context)
        guide_content = dict(rendered.get("guideContent") or {})
        strategy_context = dict(guide_content.get("generation_strategy_context") or {})
        strategy_context["generation_variant"] = {
            "variant_id": variant_spec["variant_id"],
            "title": variant_spec["title"],
            "focus": variant_spec["focus"],
            "priority": variant_spec["priority"],
        }
        guide_content["generation_strategy_context"] = strategy_context
        guide_content["generation_variant"] = {
            "variant_id": variant_spec["variant_id"],
            "title": variant_spec["title"],
            "focus": variant_spec["focus"],
            "priority": variant_spec["priority"],
        }
        candidates.append(
            {
                "variant_id": variant_spec["variant_id"],
                "title": variant_spec["title"],
                "focus": variant_spec["focus"],
                "priority": int(variant_spec["priority"]),
                "guide_content": guide_content,
                "script_content": str(rendered.get("scriptContent") or ""),
                "quality_review": {},
                "overall_score": generation_variant_default_score(int(variant_spec["priority"])),
            }
        )
    return candidates


def _finalize_generation_variant_candidates(
    context: dict[str, Any],
    variant_candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    if not variant_candidates:
        return _render_single_generation_result(context)

    ranked_candidates = sorted(
        variant_candidates,
        key=lambda candidate: (
            float(candidate.get("overall_score", 0.0) or 0.0),
            -int(candidate.get("priority", 99) or 99),
        ),
        reverse=True,
    )
    primary_candidate = ranked_candidates[0]
    guide_content = dict(primary_candidate.get("guide_content") or {})
    guide_content["script_markdown"] = str(primary_candidate.get("script_content") or "")
    guide_content["generation_quality_review"] = dict(primary_candidate.get("quality_review") or {})
    guide_content["generation_scorecard"] = build_variant_scorecard(primary_candidate)
    guide_content["production_surface"] = build_generation_production_surface(primary_candidate)

    if len(ranked_candidates) > 1:
        variant_scorecards = [build_variant_scorecard(candidate) for candidate in ranked_candidates]
        guide_content["variant_bundle"] = {
            "generation_mode": _string_value(context.get("generationMode"), "single"),
            "requested_variant_count": max(1, int(context.get("variantCount") or 1)),
            "selected_variant_id": primary_candidate["variant_id"],
            "comparison_summary": build_variant_comparison_summary(ranked_candidates),
            "selected_variant_scorecard": build_variant_scorecard(primary_candidate),
            "variant_scorecards": variant_scorecards,
            "variants": [
                {
                    "variant_id": candidate["variant_id"],
                    "title": candidate["title"],
                    "focus": candidate["focus"],
                    "priority": candidate["priority"],
                    "overall_score": round(float(candidate.get("overall_score", 0.0) or 0.0), 3),
                    "quality_review": dict(candidate.get("quality_review") or {}),
                    "scorecard": build_variant_scorecard(candidate),
                    "output_audit_report": dict(
                        (candidate.get("guide_content") or {}).get("output_audit_report") or {}
                    ),
                    "production_surface": build_generation_production_surface(candidate),
                    "filming_guide": dict((candidate.get("guide_content") or {}).get("filming_guide") or {}),
                    "script_payload": dict((candidate.get("guide_content") or {}).get("script_payload") or {}),
                    "script_markdown": str(candidate.get("script_content") or ""),
                }
                for candidate in ranked_candidates
            ],
        }

    generation_quality_review = dict(primary_candidate.get("quality_review") or {})
    generation_scorecard = dict(guide_content.get("generation_scorecard") or {})
    production_surface = dict(guide_content.get("production_surface") or {})
    qa_surface = build_generation_qa_surface(
        category=_string_value(context.get("category"), "PRODUCT_PROMOTION"),
        guide_content=guide_content,
        primary_candidate=primary_candidate,
        ranked_candidates=ranked_candidates,
    )
    evaluation_trace = build_generation_evaluation_trace(
        context=context,
        primary_candidate=primary_candidate,
        ranked_candidates=ranked_candidates,
    )
    guide_content["qa_surface"] = qa_surface
    guide_content["evaluation_trace"] = evaluation_trace
    return {
        "guideContent": guide_content,
        "scriptContent": str(primary_candidate.get("script_content") or ""),
        "generationQualityReview": generation_quality_review,
        "generationScorecard": generation_scorecard,
        "variantBundle": dict(guide_content.get("variant_bundle") or {}),
        "productionSurface": production_surface,
        "qaSurface": qa_surface,
        "categoryProfile": resolve_planning_category_context(context)["profile"],
        "evaluationTrace": evaluation_trace,
    }


def _render_single_generation_result(context: dict[str, Any]) -> dict[str, Any]:
    parts = _build_generation_render_parts(context)
    filming_guide = build_filming_guide(
        context=context,
        validation_context=parts["validation_context"],
        strategy_context=parts["strategy_context"],
        benchmark_breakdown=parts["benchmark_breakdown"],
    )
    return _finish_single_generation_result(context=context, parts=parts, filming_guide=filming_guide)


async def _render_single_generation_result_async(context: dict[str, Any]) -> dict[str, Any]:
    parts = _build_generation_render_parts(context)
    if settings.generation_llm_guide_enabled:
        filming_guide = await build_llm_filming_guide(
            context=context,
            validation_context=parts["validation_context"],
            strategy_context=parts["strategy_context"],
            benchmark_breakdown=parts["benchmark_breakdown"],
        )
    else:
        filming_guide = build_filming_guide(
            context=context,
            validation_context=parts["validation_context"],
            strategy_context=parts["strategy_context"],
            benchmark_breakdown=parts["benchmark_breakdown"],
        )
    return _finish_single_generation_result(context=context, parts=parts, filming_guide=filming_guide)


def _build_generation_render_parts(context: dict[str, Any]) -> dict[str, Any]:
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    validation_context = normalize_generation_validation_context(
        context,
        dict(analysis_raw_payload.get("generation_validation_context") or {}),
    )

    benchmark_breakdown = dict(analysis_raw_payload.get("benchmark_breakdown") or {})
    analysis_evidence_summary = dict(analysis_raw_payload.get("analysis_evidence_summary") or {})
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    project_brief = dict(context.get("projectBrief") or {})
    adaptation_rules = dict(context.get("adaptationRules") or {})
    risk_report = dict(context.get("riskReport") or {})
    product_fact_sheet = dict(context.get("productFactSheet") or {})
    canonical_slot_state = dict(context.get("canonicalSlotState") or {})
    reference_transfer = compact_reference_transfer_context(normalize_reference_transfer_request(context))
    reference_template = normalize_reference_template_generation_context(context)

    video_type = video_type_label_from_context(context, validation_context)
    filled_slots = build_filled_slots_from_context(context)
    revision_hints = build_generation_revision_hints(
        project_brief=project_brief,
        adaptation_rules=adaptation_rules,
        canonical_slot_state=canonical_slot_state,
    )
    strategy_context = build_generation_strategy_context(
        video_type=video_type,
        benchmark_profile=benchmark_profile,
        analysis_evidence_summary=analysis_evidence_summary,
        filled_slots=filled_slots,
        creative_brief=build_generation_creative_brief_payload(
            project_brief,
            product_fact_sheet,
            canonical_slot_state,
        ),
        creative_brief_review={},
        benchmark_dna=benchmark_dna,
        benchmark_breakdown=benchmark_breakdown,
        candidate_angles=[],
        product_facts=to_generation_product_facts_with_slots(product_fact_sheet, canonical_slot_state),
        claim_safety_report=to_claim_safety_report(risk_report),
        shot_strategy={},
        revision_hints=revision_hints,
        brand_persona={},
        session_memory={},
        long_term_memory={},
        person_identity_hint={},
        reference_transfer=reference_transfer,
    )
    if reference_template:
        strategy_context["reference_template"] = reference_template
    strategy_context["selection_policy"] = dict(adaptation_rules.get("selection_policy") or {})
    strategy_context["reference_dimension_cards"] = list(adaptation_rules.get("reference_dimension_cards") or [])
    strategy_context["winning_angle"] = dict(project_brief.get("winning_angle") or {})
    strategy_context["evidence_pack"] = list(adaptation_rules.get("evidence_pack") or [])
    strategy_context["revision_hints"] = revision_hints
    return {
        "validation_context": validation_context,
        "benchmark_breakdown": benchmark_breakdown,
        "strategy_context": strategy_context,
    }


def _finish_single_generation_result(
    *,
    context: dict[str, Any],
    parts: dict[str, Any],
    filming_guide: dict[str, Any],
) -> dict[str, Any]:
    validation_context = dict(parts.get("validation_context") or {})
    strategy_context = dict(parts.get("strategy_context") or {})
    script_content = build_script_markdown(filming_guide)
    script_payload = build_script_payload(filming_guide, script_content)
    output_audit_report = build_output_audit_report(
        filming_guide=filming_guide,
        script_payload=script_payload,
        generation_strategy_context=strategy_context,
        validation_context=validation_context,
    )
    validate_generated_outputs(
        filming_guide,
        script_content,
        validation_context=validation_context,
    )

    guide_content = {
        "filming_guide": filming_guide,
        "script_payload": script_payload,
        "script_markdown": script_content,
        "output_audit_report": output_audit_report,
        "generation_strategy_context": strategy_context,
        "generation_validation_context": validation_context,
    }
    balanced_candidate = {
        "variant_id": "balanced",
        "title": "균형형",
        "focus": "reference-balanced",
        "priority": 1,
        "overall_score": output_audit_report.get("audit_score", 0.0),
        "quality_review": {},
        "guide_content": guide_content,
        "script_content": script_content,
    }
    guide_content["generation_scorecard"] = build_variant_scorecard(balanced_candidate)
    guide_content["production_surface"] = build_generation_production_surface(balanced_candidate)
    evaluation_trace = build_generation_evaluation_trace(
        context=context,
        primary_candidate=balanced_candidate,
        ranked_candidates=[balanced_candidate],
    )
    qa_surface = build_generation_qa_surface(
        category=_string_value(context.get("category"), "PRODUCT_PROMOTION"),
        guide_content=guide_content,
        primary_candidate=balanced_candidate,
        ranked_candidates=[],
    )
    guide_content["qa_surface"] = qa_surface
    guide_content["evaluation_trace"] = evaluation_trace
    return {
        "guideContent": guide_content,
        "scriptContent": script_content,
        "generationQualityReview": {},
        "generationScorecard": dict(guide_content.get("generation_scorecard") or {}),
        "variantBundle": {},
        "productionSurface": dict(guide_content.get("production_surface") or {}),
        "qaSurface": qa_surface,
        "categoryProfile": resolve_planning_category_context(context)["profile"],
        "evaluationTrace": evaluation_trace,
    }


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback
