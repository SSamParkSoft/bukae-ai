from __future__ import annotations

from typing import Any

from src.platform.evaluation.evaluation_trace import build_generation_evaluation_trace
from src.platform.generation.generation_artifacts import (
    build_output_audit_report,
    build_script_markdown,
    build_script_payload,
)
from src.platform.planning.category_context import resolve_planning_category_context
from src.platform.runtime_surfaces import (
    build_generation_production_surface,
    build_generation_qa_surface,
    build_variant_scorecard,
)
from src.utils.artifact_validation import (
    TRUSTED_REFERENCE_TIMELINE_FLAG,
    validate_generated_outputs,
)


class GenerationOutputBuilder:
    def build(
        self,
        *,
        context: dict[str, Any],
        parts: dict[str, Any],
        filming_guide: dict[str, Any],
    ) -> dict[str, Any]:
        validation_context = dict(parts.get("validation_context") or {})
        strategy_context = dict(parts.get("strategy_context") or {})
        reference_template = dict(strategy_context.get("reference_template") or {})
        validation_context[TRUSTED_REFERENCE_TIMELINE_FLAG] = (
            reference_template.get("selectedCreationMode") == "reference_template"
        )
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
            "scriptContent": _top_level_script_content(
                script_content,
                strategy_context=strategy_context,
            ),
            "generationQualityReview": {},
            "generationScorecard": dict(guide_content.get("generation_scorecard") or {}),
            "variantBundle": {},
            "productionSurface": dict(guide_content.get("production_surface") or {}),
            "qaSurface": qa_surface,
            "categoryProfile": resolve_planning_category_context(context)["profile"],
            "evaluationTrace": evaluation_trace,
        }


def _top_level_script_content(script_content: str, *, strategy_context: dict[str, Any]) -> str:
    if strategy_context.get("reference_template"):
        return script_content
    marker = "| 타임라인 |"
    marker_index = script_content.find(marker)
    if marker_index < 0:
        return script_content
    return script_content[marker_index:].strip() + "\n"


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, list):
        text = " ".join(_string_value(item, "") for item in value).strip()
        return text if text else fallback
    text = str(value).strip()
    return text if text else fallback
