from __future__ import annotations

import ast
from typing import Any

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
from src.platform.generation.generation_output_builder import GenerationOutputBuilder
from src.platform.generation.generation_variant_renderer import GenerationVariantRenderer
from src.platform.generation.reference_template_filming_guide_builder import ReferenceTemplateFilmingGuideBuilder
from src.platform.reference_template import normalize_reference_template_generation_context
from src.platform.reference_transfer import compact_reference_transfer_context, normalize_reference_transfer_request
from src.utils.artifact_validation import build_generation_strategy_context
from src.utils.settings import settings


def render_generation_result(context: dict[str, Any]) -> dict[str, Any]:
    return GenerationVariantRenderer(render_single=_render_single_generation_result).render(context)


async def render_generation_result_async(context: dict[str, Any]) -> dict[str, Any]:
    return await GenerationVariantRenderer(
        render_single=_render_single_generation_result,
        render_single_async=_render_single_generation_result_async,
    ).render_async(context)


def _render_single_generation_result(context: dict[str, Any]) -> dict[str, Any]:
    parts = _build_generation_render_parts(context)
    reference_template_guide = _build_reference_template_filming_guide(
        parts["strategy_context"],
        validation_context=parts["validation_context"],
    )
    if reference_template_guide:
        return _finish_single_generation_result(
            context=context,
            parts=parts,
            filming_guide=reference_template_guide,
        )
    filming_guide = build_filming_guide(
        context=context,
        validation_context=parts["validation_context"],
        strategy_context=parts["strategy_context"],
        benchmark_breakdown=parts["benchmark_breakdown"],
    )
    return _finish_single_generation_result(context=context, parts=parts, filming_guide=filming_guide)


async def _render_single_generation_result_async(context: dict[str, Any]) -> dict[str, Any]:
    parts = _build_generation_render_parts(context)
    reference_template_guide = _build_reference_template_filming_guide(
        parts["strategy_context"],
        validation_context=parts["validation_context"],
    )
    if reference_template_guide:
        reference_template_guide = await _enrich_reference_template_director_comments_async(
            filming_guide=reference_template_guide,
            reference_template=dict(parts["strategy_context"].get("reference_template") or {}),
            visual_motion_analysis=dict(parts["strategy_context"].get("visual_motion_analysis") or {}),
        )
        return _finish_single_generation_result(
            context=context,
            parts=parts,
            filming_guide=reference_template_guide,
        )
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
    if reference_template:
        reference_transfer = {
            "reference_usage_mode": "inspiration_only",
            "reference_focus_point": "",
            "reference_scene_count": 0,
            "has_meaningful_silent_gaps": False,
            "reference_timeline": [],
            "silent_gap_beats": [],
        }
        validation_context["reference_transfer"] = reference_transfer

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
    if isinstance(analysis_raw_payload.get("visual_motion_analysis"), dict):
        strategy_context["visual_motion_analysis"] = dict(analysis_raw_payload.get("visual_motion_analysis") or {})
    return {
        "validation_context": validation_context,
        "benchmark_breakdown": benchmark_breakdown,
        "strategy_context": strategy_context,
    }


def _build_reference_template_filming_guide(
    strategy_context: dict[str, Any],
    *,
    validation_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return ReferenceTemplateFilmingGuideBuilder().build(
        strategy_context,
        validation_context=validation_context,
    )


async def _enrich_reference_template_director_comments_async(
    *,
    filming_guide: dict[str, Any],
    reference_template: dict[str, Any],
    visual_motion_analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await ReferenceTemplateFilmingGuideBuilder().enrich_director_comments_async(
        filming_guide=filming_guide,
        reference_template=reference_template,
        visual_motion_analysis=visual_motion_analysis,
    )


def _finish_single_generation_result(
    *,
    context: dict[str, Any],
    parts: dict[str, Any],
    filming_guide: dict[str, Any],
) -> dict[str, Any]:
    return GenerationOutputBuilder().build(context=context, parts=parts, filming_guide=filming_guide)


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, list):
        text = " ".join(_string_value(item, "") for item in value).strip()
        return text if text else fallback
    text = _unwrap_stringified_list(str(value).strip())
    return text if text else fallback


def _unwrap_stringified_list(text: str) -> str:
    if not (text.startswith("[") and text.endswith("]")):
        return text
    try:
        parsed = ast.literal_eval(text)
    except (SyntaxError, ValueError):
        return text
    if not isinstance(parsed, list):
        return text
    return " ".join(_string_value(item, "") for item in parsed).strip()
