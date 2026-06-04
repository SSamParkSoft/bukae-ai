from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from src.platform.evaluation.evaluation_trace import build_generation_evaluation_trace
from src.platform.generation.generation_variants import (
    apply_generation_variant_profile,
    build_generation_variant_specs,
    generation_variant_default_score,
)
from src.platform.planning.category_context import resolve_planning_category_context
from src.platform.runtime_surfaces import (
    build_generation_production_surface,
    build_generation_qa_surface,
    build_variant_comparison_summary,
    build_variant_scorecard,
)


class GenerationVariantRenderer:
    def __init__(
        self,
        *,
        render_single: Callable[[dict[str, Any]], dict[str, Any]],
        render_single_async: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]] | None = None,
    ) -> None:
        self._render_single = render_single
        self._render_single_async = render_single_async

    def render(self, context: dict[str, Any]) -> dict[str, Any]:
        if not _should_render_variants(context):
            return self._render_single(context)
        variant_candidates = self._render_variant_candidates(context)
        return self.finalize(context, variant_candidates)

    async def render_async(self, context: dict[str, Any]) -> dict[str, Any]:
        if self._render_single_async is None:
            return self.render(context)
        if not _should_render_variants(context):
            return await self._render_single_async(context)
        variant_candidates = await self._render_variant_candidates_async(context)
        return self.finalize(context, variant_candidates)

    def finalize(
        self,
        context: dict[str, Any],
        variant_candidates: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not variant_candidates:
            return self._render_single(context)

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

    def _render_variant_candidates(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        for variant_spec in build_generation_variant_specs(context):
            variant_context = apply_generation_variant_profile(context, variant_spec)
            rendered = self._render_single(variant_context)
            candidates.append(_candidate_from_rendered(variant_spec=variant_spec, rendered=rendered))
        return candidates

    async def _render_variant_candidates_async(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        assert self._render_single_async is not None
        candidates: list[dict[str, Any]] = []
        for variant_spec in build_generation_variant_specs(context):
            variant_context = apply_generation_variant_profile(context, variant_spec)
            rendered = await self._render_single_async(variant_context)
            candidates.append(_candidate_from_rendered(variant_spec=variant_spec, rendered=rendered))
        return candidates


def _candidate_from_rendered(
    *,
    variant_spec: dict[str, Any],
    rendered: dict[str, Any],
) -> dict[str, Any]:
    guide_content = dict(rendered.get("guideContent") or {})
    strategy_context = dict(guide_content.get("generation_strategy_context") or {})
    strategy_context["generation_variant"] = _variant_metadata(variant_spec)
    guide_content["generation_strategy_context"] = strategy_context
    guide_content["generation_variant"] = _variant_metadata(variant_spec)
    return {
        "variant_id": variant_spec["variant_id"],
        "title": variant_spec["title"],
        "focus": variant_spec["focus"],
        "priority": int(variant_spec["priority"]),
        "guide_content": guide_content,
        "script_content": str(rendered.get("scriptContent") or ""),
        "quality_review": {},
        "overall_score": generation_variant_default_score(int(variant_spec["priority"])),
    }


def _variant_metadata(variant_spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "variant_id": variant_spec["variant_id"],
        "title": variant_spec["title"],
        "focus": variant_spec["focus"],
        "priority": variant_spec["priority"],
    }


def _should_render_variants(context: dict[str, Any]) -> bool:
    generation_mode = _string_value(context.get("generationMode"), "single").lower()
    try:
        variant_count = int(context.get("variantCount") or 1)
    except (TypeError, ValueError):
        variant_count = 1
    return variant_count > 1 or generation_mode not in {"single", "balanced", "default"}


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text or fallback
