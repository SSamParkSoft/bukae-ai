from __future__ import annotations

from copy import deepcopy
from typing import Any

from src.utils.settings import settings


def build_generation_variant_specs(context: dict[str, Any]) -> list[dict[str, Any]]:
    requested_count = max(
        1,
        min(int(context.get("variantCount") or 1), max(1, settings.generation_variant_max_count)),
    )
    generation_mode = _string_value(context.get("generationMode"), "single").lower()
    specs = [
        {"variant_id": "balanced", "title": "균형형", "focus": "reference-balanced", "priority": 1},
        {"variant_id": "hook_push", "title": "훅 강공형", "focus": "hook-dominant", "priority": 2},
        {"variant_id": "proof_push", "title": "근거 선행형", "focus": "proof-forward", "priority": 3},
        {"variant_id": "cta_push", "title": "CTA 선명형", "focus": "conversion-clarity", "priority": 4},
    ]
    if "hook" in generation_mode:
        specs = _prioritize_generation_variant(specs, "hook_push")
    elif "proof" in generation_mode:
        specs = _prioritize_generation_variant(specs, "proof_push")
    elif "cta" in generation_mode:
        specs = _prioritize_generation_variant(specs, "cta_push")
    return specs[:requested_count]


def apply_generation_variant_profile(context: dict[str, Any], variant_spec: dict[str, Any]) -> dict[str, Any]:
    if variant_spec["variant_id"] == "balanced":
        return context

    variant_context = deepcopy(context)
    project_brief = dict(variant_context.get("projectBrief") or {})
    product_fact_sheet = dict(variant_context.get("productFactSheet") or {})
    adaptation_rules = dict(variant_context.get("adaptationRules") or {})
    storyboard_plan = list(project_brief.get("storyboard_rewrite_plan") or [])
    filming_guide_blueprint = dict(project_brief.get("filming_guide_blueprint") or {})
    script_blueprint = dict(project_brief.get("script_blueprint") or {})
    script_outline = list(script_blueprint.get("beat_script_outline") or [])
    hook_candidates = [
        str(item).strip()
        for item in script_blueprint.get("hook_line_candidates", [])
        if str(item).strip()
    ]
    cta_variants = [str(item).strip() for item in script_blueprint.get("cta_variants", []) if str(item).strip()]
    proof_point = _first_list_item(product_fact_sheet.get("proof_points")) or _string_value(
        project_brief.get("core_message"),
        "",
    )

    if variant_spec["variant_id"] == "hook_push":
        hook_line = (
            hook_candidates[0]
            if hook_candidates
            else _string_value(project_brief.get("hook_direction"), "문제를 더 직접적으로 던진다")
        )
        filming_guide_blueprint["camera_energy"] = "very_fast"
        filming_guide_blueprint["subtitle_system"] = "hook_punch"
        project_brief["hook_direction"] = hook_line
        if storyboard_plan:
            storyboard_plan[0] = {
                **storyboard_plan[0],
                "beat_goal": "첫 1초 안에 문제 훅을 더 강하게 찌른다",
                "spoken_intent": hook_line,
                "subtitle_intent": _compact_variant_line(hook_line),
            }
        if script_outline:
            script_outline[0] = {
                **script_outline[0],
                "spoken_intent": hook_line,
                "subtitle_intent": _compact_variant_line(hook_line),
            }
    elif variant_spec["variant_id"] == "proof_push":
        filming_guide_blueprint["camera_energy"] = "fast"
        filming_guide_blueprint["subtitle_system"] = "proof_punch"
        project_brief["core_message"] = proof_point or _string_value(project_brief.get("core_message"), "")
        proof_index = _find_generation_proof_index(storyboard_plan)
        if proof_index > 1:
            proof_beat = storyboard_plan.pop(proof_index)
            storyboard_plan.insert(1, proof_beat)
        proof_outline_index = _find_generation_proof_index(script_outline)
        if proof_outline_index > 1:
            proof_item = script_outline.pop(proof_outline_index)
            script_outline.insert(1, proof_item)
        if len(storyboard_plan) > 1:
            storyboard_plan[1] = {
                **storyboard_plan[1],
                "beat_goal": "문제 직후 핵심 근거를 바로 보여준다",
                "spoken_intent": proof_point or _string_value(storyboard_plan[1].get("spoken_intent"), ""),
                "subtitle_intent": _compact_variant_line(
                    proof_point or _string_value(storyboard_plan[1].get("subtitle_intent"), "")
                ),
                "proof_insertion": proof_point or _string_value(storyboard_plan[1].get("proof_insertion"), ""),
                "reference_dimensions": _dedupe([*(storyboard_plan[1].get("reference_dimensions") or []), "proof"]),
            }
        if len(script_outline) > 1:
            script_outline[1] = {
                **script_outline[1],
                "spoken_intent": proof_point or _string_value(script_outline[1].get("spoken_intent"), ""),
                "subtitle_intent": _compact_variant_line(
                    proof_point or _string_value(script_outline[1].get("subtitle_intent"), "")
                ),
            }
    elif variant_spec["variant_id"] == "cta_push":
        cta_line = (
            cta_variants[0]
            if cta_variants
            else _build_direct_cta_line(_string_value(project_brief.get("cta_direction"), "지금 바로 확인하기"))
        )
        filming_guide_blueprint["subtitle_system"] = "cta_emphasis"
        project_brief["cta_direction"] = cta_line
        if storyboard_plan:
            storyboard_plan[-1] = {
                **storyboard_plan[-1],
                "beat_goal": "행동 유도를 더 직접적으로 닫는다",
                "spoken_intent": cta_line,
                "subtitle_intent": _compact_variant_line(cta_line),
            }
        if script_outline:
            script_outline[-1] = {
                **script_outline[-1],
                "spoken_intent": cta_line,
                "subtitle_intent": _compact_variant_line(cta_line),
            }

    project_brief["filming_guide_blueprint"] = filming_guide_blueprint
    project_brief["script_blueprint"] = {
        **script_blueprint,
        "beat_script_outline": script_outline,
    }
    project_brief["storyboard_rewrite_plan"] = storyboard_plan
    project_brief["generation_variant"] = {
        "variant_id": variant_spec["variant_id"],
        "title": variant_spec["title"],
        "focus": variant_spec["focus"],
    }
    adaptation_rules["generation_variant_focus"] = {
        "variant_id": variant_spec["variant_id"],
        "priority_dimensions": list((adaptation_rules.get("selection_policy") or {}).get("priority_dimensions") or []),
    }
    variant_context["projectBrief"] = project_brief
    variant_context["adaptationRules"] = adaptation_rules
    return variant_context


def generation_variant_score(
    quality_review: dict[str, Any] | None,
    priority: int,
    *,
    output_audit_report: dict[str, Any] | None = None,
) -> float:
    if quality_review:
        metrics = [
            int(quality_review.get("benchmark_fit_score", 0) or 0),
            int(quality_review.get("claim_safety_score", 0) or 0),
            int(quality_review.get("shootability_score", 0) or 0),
            int(quality_review.get("script_alignment_score", 0) or 0),
            int(quality_review.get("cta_clarity_score", 0) or 0),
        ]
        average = sum(metrics) / max(1, len(metrics))
        score = average / 5.0
        if not quality_review.get("approved", True):
            score -= 0.05
        if output_audit_report:
            audit_score = float(output_audit_report.get("audit_score", 0.0) or 0.0)
            score = (score * 0.8) + (audit_score * 0.2)
        return round(max(0.0, min(1.0, score)), 3)
    if output_audit_report:
        audit_score = float(output_audit_report.get("audit_score", 0.0) or 0.0)
        default_score = generation_variant_default_score(priority)
        return round(max(0.0, min(1.0, (default_score * 0.7) + (audit_score * 0.3))), 3)
    return generation_variant_default_score(priority)


def generation_variant_default_score(priority: int) -> float:
    return round(max(0.55, 0.82 - ((max(priority, 1) - 1) * 0.03)), 3)


def _prioritize_generation_variant(specs: list[dict[str, Any]], variant_id: str) -> list[dict[str, Any]]:
    prioritized = sorted(specs, key=lambda item: 0 if item["variant_id"] == variant_id else item["priority"])
    for index, spec in enumerate(prioritized, start=1):
        spec["priority"] = index
    return prioritized


def _find_generation_proof_index(items: list[dict[str, Any]]) -> int:
    for index, item in enumerate(items):
        text = " ".join(
            [
                _string_value(item.get("beat_id"), ""),
                _string_value(item.get("beat_goal"), ""),
                _string_value(item.get("spoken_intent"), ""),
                _string_value(item.get("subtitle_intent"), ""),
                _string_value(item.get("proof_insertion"), ""),
                " ".join(str(value) for value in item.get("reference_dimensions", []) or []),
            ]
        ).lower()
        if "proof" in text or "근거" in text or "증거" in text:
            return index
    return 1 if len(items) > 1 else 0


def _compact_variant_line(text: str) -> str:
    normalized = " ".join(str(text or "").split()).strip()
    if len(normalized) <= 20:
        return normalized
    return normalized[:20].rstrip() + "..."


def _build_direct_cta_line(cta_direction: str) -> str:
    base = _string_value(cta_direction, "지금 바로 확인하기")
    if any(keyword in base for keyword in ("지금", "바로", "확인", "클릭", "보세요")):
        return base
    return f"{base} 지금 바로 확인해 보세요."


def _first_list_item(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for item in values:
        text = _string_value(item, "")
        if text:
            return text
    return ""


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = _strip_internal_context_markers(str(value).strip())
    return text if text else fallback


def _strip_internal_context_markers(text: str) -> str:
    if not text:
        return ""
    if "사용자 답변:" in text:
        answer = text.split("사용자 답변:", 1)[1]
        for marker in (" / 질문 의도:", " / 대상 슬롯:", " / 질문 맥락:"):
            answer = answer.split(marker, 1)[0]
        text = answer.strip()
    for marker in ("질문 맥락:", "질문 의도:", "대상 슬롯:"):
        text = text.replace(marker, "").strip()
    return " ".join(text.split())


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = _string_value(value, "")
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result
