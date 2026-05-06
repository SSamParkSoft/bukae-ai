from __future__ import annotations

import json
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.sanitized_context import sanitize_for_llm
from src.platform.generation.generation_filming_guide import build_filming_guide
from src.utils.settings import settings

_PROMPT_NAME = "generation_filming_guide_prompt"


class GenerationGuideLLMError(RuntimeError):
    pass


async def build_llm_filming_guide(
    *,
    context: dict[str, Any],
    validation_context: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
) -> dict[str, Any]:
    prompt_data = llm_client.load_prompt(_PROMPT_NAME)
    seed_guide = build_filming_guide(
        context=context,
        validation_context=validation_context,
        strategy_context=strategy_context,
        benchmark_breakdown=benchmark_breakdown,
    )
    generation_context = _build_generation_context_dump(
        context=context,
        validation_context=validation_context,
        strategy_context=strategy_context,
        benchmark_breakdown=benchmark_breakdown,
        seed_guide=seed_guide,
    )
    prompt = str(prompt_data.get("prompt_template", "")).format(
        generation_context_dump=_json_dump(generation_context)
    )
    response = await llm_client.generate_json_structured_async(
        system_instruction=str(prompt_data.get("system_instruction", "")),
        prompt=prompt,
        schema=_response_schema(),
        route="quality",
        model_name=settings.generation_guide_model_name,
        temperature=0.28,
        prompt_name=_PROMPT_NAME,
    )
    return _normalize_llm_guide(
        response=response,
        seed_guide=seed_guide,
        target_duration_sec=int(seed_guide.get("meta", {}).get("target_duration_sec") or 30),
    )


def _build_generation_context_dump(
    *,
    context: dict[str, Any],
    validation_context: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    seed_guide: dict[str, Any],
) -> dict[str, Any]:
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    project_brief = dict(context.get("projectBrief") or {})
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    product_facts = dict(strategy_context.get("product_facts") or {})
    return sanitize_for_llm(
        {
            "target_duration_sec": seed_guide.get("meta", {}).get("target_duration_sec"),
            "frontend_contract_note": "Return the same DTO fields used by the seed guide. Do not copy seed scene text if it is generic.",
            "visible_field_contract": {
                "planning_rationale": "Shown as 기획 및 산출 근거. Write at least 3 sentences covering reference evidence, user input evidence, and scene purpose.",
                "reference_mapping": "Explain the exact reference-to-user-content transfer rule.",
                "director_note": "Shown as AI 디렉팅. Write executable filming instructions with framing, subject placement, actor action, product exposure, cut length, subtitle position, transition, and sound when relevant.",
                "narration": "Natural spoken line.",
                "subtitle_text": "Short on-screen copy; do not duplicate narration.",
            },
            "user_input_coverage_requirements": _build_user_input_coverage_requirements(
                project_brief=project_brief,
                product_fact_sheet=dict(context.get("productFactSheet") or {}),
                filled_slots=filled_slots,
                product_facts=product_facts,
            ),
            "reference_transfer_requirements": _build_reference_transfer_requirements(
                analysis_raw_payload=analysis_raw_payload,
                benchmark_breakdown=benchmark_breakdown,
                benchmark_profile=dict(context.get("benchmarkProfile") or {}),
            ),
            "validation_context": validation_context,
            "benchmark_profile": context.get("benchmarkProfile") or {},
            "benchmark_dna": context.get("benchmarkDna") or {},
            "benchmark_breakdown": benchmark_breakdown,
            "analysis_evidence_summary": analysis_raw_payload.get("analysis_evidence_summary") or {},
            "frontend_analysis": {
                "thumbnail": analysis_raw_payload.get("thumbnail") or {},
                "hook": analysis_raw_payload.get("hook") or {},
                "structure": analysis_raw_payload.get("structure") or {},
            },
            "project_brief": project_brief,
            "canonical_slot_state": context.get("canonicalSlotState") or {},
            "product_fact_sheet": context.get("productFactSheet") or {},
            "filled_slots": filled_slots,
            "creative_brief": strategy_context.get("creative_brief") or {},
            "product_facts": product_facts,
            "reference_dimension_cards": strategy_context.get("reference_dimension_cards") or [],
            "selection_policy": strategy_context.get("selection_policy") or {},
            "planning_blueprint": {
                "storyboard_rewrite_plan": project_brief.get("storyboard_rewrite_plan") or [],
                "filming_guide_blueprint": project_brief.get("filming_guide_blueprint") or {},
                "script_blueprint": project_brief.get("script_blueprint") or {},
            },
            "seed_guide_shape": {
                "top_level_keys": list(seed_guide.keys()),
                "scene_field_keys": list((seed_guide.get("scenes") or [{}])[0].keys()),
            },
        },
        max_length=1800,
    )


def _build_user_input_coverage_requirements(
    *,
    project_brief: dict[str, Any],
    product_fact_sheet: dict[str, Any],
    filled_slots: dict[str, Any],
    product_facts: dict[str, Any],
) -> dict[str, Any]:
    return {
        "instruction": (
            "Reflect these values across scenes. If a value is useful for the video, it should appear in "
            "subject, narration, subtitle_text, must_show, planning_rationale, or director_note."
        ),
        "promotion_subject_type": _first_non_empty(
            product_facts.get("promotion_subject_type"),
            filled_slots.get("promotion_subject_type"),
        ),
        "promotion_subject_reason": _first_non_empty(
            product_facts.get("promotion_subject_reason"),
            filled_slots.get("promotion_subject_reason"),
        ),
        "product_name": _first_non_empty(
            product_fact_sheet.get("product_name"),
            product_facts.get("product_name"),
            filled_slots.get("product_name"),
        ),
        "core_features_or_benefits": _compact_list(
            product_fact_sheet.get("core_benefits"),
            product_facts.get("primary_benefits"),
            filled_slots.get("core_message"),
        ),
        "differentiators": _compact_list(
            product_fact_sheet.get("differentiator"),
            product_fact_sheet.get("price_or_offer"),
            product_facts.get("price_points"),
            filled_slots.get("main_benefit"),
            filled_slots.get("core_message"),
        ),
        "target_audience": _first_non_empty(
            project_brief.get("target_audience"),
            filled_slots.get("target_audience"),
            product_facts.get("target_audience_hint"),
        ),
        "hook_direction": _first_non_empty(
            project_brief.get("hook_direction"),
            filled_slots.get("hook_point"),
        ),
        "story_direction": _first_non_empty(
            project_brief.get("story_direction"),
            filled_slots.get("story_direction"),
        ),
        "core_message": _first_non_empty(
            project_brief.get("core_message"),
            filled_slots.get("core_message"),
            product_fact_sheet.get("one_line_intro"),
        ),
        "proof_source": _first_non_empty(
            filled_slots.get("proof_source"),
            _first_list_item(product_fact_sheet.get("proof_points")),
            _first_list_item(product_facts.get("proof_points")),
        ),
        "cta_goal": _first_non_empty(
            project_brief.get("cta_direction"),
            filled_slots.get("cta_goal"),
            product_fact_sheet.get("cta_goal"),
            product_facts.get("cta_goal"),
        ),
    }


def _build_reference_transfer_requirements(
    *,
    analysis_raw_payload: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    benchmark_profile: dict[str, Any],
) -> dict[str, Any]:
    frontend_structure = dict((analysis_raw_payload.get("structure") or {}))
    frontend_hook = dict((analysis_raw_payload.get("hook") or {}))
    frontend_thumbnail = dict((analysis_raw_payload.get("thumbnail") or {}))
    return {
        "instruction": (
            "Use these observed reference mechanics as transfer sources. Do not copy wording; convert the "
            "mechanic into the user's product, proof, and CTA."
        ),
        "thumbnail_mechanics": _compact_list(
            frontend_thumbnail.get("mainText"),
            frontend_thumbnail.get("layout"),
            frontend_thumbnail.get("emotionTrigger"),
            frontend_thumbnail.get("coreAnalysis"),
        ),
        "hook_mechanics": _compact_list(
            frontend_hook.get("openingType"),
            frontend_hook.get("emotionTrigger"),
            frontend_hook.get("coreAnalysis"),
            frontend_hook.get("evidence"),
        ),
        "structure_mechanics": _compact_list(
            benchmark_profile.get("structure_summary"),
            frontend_structure.get("oneLineSummary"),
            frontend_structure.get("editingPoints"),
            frontend_structure.get("viralPoints"),
            frontend_structure.get("ctaStrategy"),
        ),
        "reference_scenes": list(benchmark_breakdown.get("scenes") or [])[:8],
    }


def _normalize_llm_guide(
    *,
    response: dict[str, Any],
    seed_guide: dict[str, Any],
    target_duration_sec: int,
) -> dict[str, Any]:
    scenes = list(response.get("scenes") or [])
    if not 2 <= len(scenes) <= 8:
        raise GenerationGuideLLMError("LLM generation guide must contain 2 to 8 scenes")

    normalized_scenes = _normalize_scenes(scenes, target_duration_sec=target_duration_sec)
    guide = dict(seed_guide)
    guide["hook_strategy"] = _string_value(response.get("hook_strategy"), guide.get("hook_strategy"))
    guide["viral_point"] = _string_value(response.get("viral_point"), guide.get("viral_point"))
    guide["benchmark_rationale"] = _string_value(
        response.get("benchmark_rationale"),
        guide.get("benchmark_rationale"),
    )
    guide["camera_guide"] = _merge_camera_guide(guide.get("camera_guide"), response.get("camera_guide"))
    guide["layout_guide"] = _merge_dict(guide.get("layout_guide"), response.get("layout_guide"))
    guide["differentiation"] = _merge_dict(guide.get("differentiation"), response.get("differentiation"))
    guide["delivery_strategy"] = _merge_dict(guide.get("delivery_strategy"), response.get("delivery_strategy"))
    production_specs = dict(guide.get("production_specs") or {})
    production_specs["recommended_cut_count"] = len(normalized_scenes)
    guide["production_specs"] = production_specs
    guide["scenes"] = normalized_scenes
    return guide


def _normalize_scenes(raw_scenes: list[Any], *, target_duration_sec: int) -> list[dict[str, Any]]:
    durations = [_positive_float(dict(scene or {}).get("duration_sec")) for scene in raw_scenes]
    duration_sum = round(sum(durations), 2)
    if abs(duration_sum - float(target_duration_sec)) > max(2.0, float(target_duration_sec) * 0.12):
        raise GenerationGuideLLMError(
            f"LLM scene durations must sum close to target duration: sum={duration_sum} target={target_duration_sec}"
        )

    normalized: list[dict[str, Any]] = []
    cursor = 0.0
    seen_subjects: set[str] = set()
    required_text_fields = (
        "scene_role",
        "role_purpose",
        "subject",
        "narration",
        "subtitle_text",
        "camera_action",
        "director_note",
        "planning_rationale",
        "reference_mapping",
    )
    for index, raw in enumerate(raw_scenes, start=1):
        scene = dict(raw or {})
        duration = _positive_float(scene.get("duration_sec"))
        normalized_scene = {
            "scene_number": index,
            "beat_id": _string_value(scene.get("beat_id"), f"llm_scene_{index}"),
            "scene_role": _string_value(scene.get("scene_role"), ""),
            "role_purpose": _string_value(scene.get("role_purpose"), ""),
            "time_range": _format_time_range(cursor, cursor + duration),
            "duration_sec": duration,
            "shot_type": _string_value(scene.get("shot_type"), ""),
            "camera_action": _string_value(scene.get("camera_action"), ""),
            "subject": _string_value(scene.get("subject"), ""),
            "narration": _string_value(scene.get("narration"), ""),
            "subtitle_text": _string_value(scene.get("subtitle_text"), ""),
            "transition": _string_value(scene.get("transition"), "hard_cut"),
            "reference_dimensions": _string_list(scene.get("reference_dimensions")),
            "proof_insertion": _string_value(scene.get("proof_insertion"), ""),
            "must_show": _string_list(scene.get("must_show")),
            "must_say": _string_list(scene.get("must_say")),
            "emotion_target": _string_value(scene.get("emotion_target"), ""),
            "retention_trigger": _string_value(scene.get("retention_trigger"), ""),
            "proof_requirement": _string_value(scene.get("proof_requirement"), ""),
            "forbidden_moves": _string_list(scene.get("forbidden_moves")),
            "line_budget_chars": _positive_int(scene.get("line_budget_chars"), 42),
            "subtitle_budget_chars": _positive_int(scene.get("subtitle_budget_chars"), 24),
            "scene_emphasis": _string_value(scene.get("scene_emphasis"), ""),
            "planning_rationale": _string_value(scene.get("planning_rationale"), ""),
            "reference_mapping": _string_value(scene.get("reference_mapping"), ""),
            "director_note": _string_value(scene.get("director_note"), ""),
        }
        missing = [field for field in required_text_fields if not normalized_scene[field]]
        if missing:
            raise GenerationGuideLLMError(f"LLM scene {index} is missing required fields: {','.join(missing)}")
        subject = normalized_scene["subject"]
        if subject in seen_subjects:
            raise GenerationGuideLLMError(f"LLM scene subject duplicated: {subject}")
        seen_subjects.add(subject)
        normalized.append(normalized_scene)
        cursor = round(cursor + duration, 2)
    return normalized


def _response_schema() -> dict[str, Any]:
    string_array = {"type": "array", "items": {"type": "string"}}
    scene_schema = {
        "type": "object",
        "properties": {
            "beat_id": {"type": "string"},
            "scene_role": {"type": "string"},
            "role_purpose": {"type": "string"},
            "duration_sec": {"type": "number"},
            "shot_type": {"type": "string"},
            "camera_action": {"type": "string"},
            "subject": {"type": "string"},
            "narration": {"type": "string"},
            "subtitle_text": {"type": "string"},
            "transition": {"type": "string"},
            "reference_dimensions": {"type": "array", "items": {"type": "string"}},
            "proof_insertion": {"type": "string"},
            "must_show": {"type": "array", "items": {"type": "string"}},
            "must_say": {"type": "array", "items": {"type": "string"}},
            "emotion_target": {"type": "string"},
            "retention_trigger": {"type": "string"},
            "proof_requirement": {"type": "string"},
            "forbidden_moves": {"type": "array", "items": {"type": "string"}},
            "line_budget_chars": {"type": "integer"},
            "subtitle_budget_chars": {"type": "integer"},
            "scene_emphasis": {"type": "string"},
            "planning_rationale": {"type": "string"},
            "reference_mapping": {"type": "string"},
            "director_note": {"type": "string"},
        },
        "required": [
            "scene_role",
            "role_purpose",
            "duration_sec",
            "shot_type",
            "camera_action",
            "subject",
            "narration",
            "subtitle_text",
            "transition",
            "must_show",
            "must_say",
            "planning_rationale",
            "reference_mapping",
            "director_note",
        ],
    }
    return {
        "type": "object",
        "properties": {
            "hook_strategy": {"type": "string"},
            "viral_point": {"type": "string"},
            "benchmark_rationale": {"type": "string"},
            "camera_guide": {
                "type": "object",
                "properties": {
                    "primary_angle": {"type": "string"},
                    "movement": {"type": "string"},
                    "face_instruction": {"type": "string"},
                },
                "required": ["primary_angle", "movement", "face_instruction"],
            },
            "layout_guide": {
                "type": "object",
                "properties": {
                    "subtitle_zone": {"type": "string"},
                    "text_density": {"type": "string"},
                },
                "required": ["subtitle_zone", "text_density"],
            },
            "differentiation": {
                "type": "object",
                "properties": {
                    "inspired_from_reference": {"type": "string"},
                    "unique_to_creator": {"type": "string"},
                    "target_audience": {"type": "string"},
                    "core_message": {"type": "string"},
                    "cta": {"type": "string"},
                },
                "required": [
                    "inspired_from_reference",
                    "unique_to_creator",
                    "target_audience",
                    "core_message",
                    "cta",
                ],
            },
            "delivery_strategy": {
                "type": "object",
                "properties": {
                    "visual_motif": {"type": "string"},
                    "transition_motif": {"type": "string"},
                    "retention_devices": string_array,
                    "performance_notes": string_array,
                    "subtitle_keywords": string_array,
                    "proof_bridge_lines": string_array,
                    "cta_close_variants": string_array,
                    "tone_anchors": string_array,
                    "execution_guardrails": string_array,
                },
                "required": [
                    "visual_motif",
                    "transition_motif",
                    "retention_devices",
                    "performance_notes",
                    "subtitle_keywords",
                    "proof_bridge_lines",
                    "cta_close_variants",
                    "tone_anchors",
                    "execution_guardrails",
                ],
            },
            "scenes": {"type": "array", "items": scene_schema},
        },
        "required": [
            "hook_strategy",
            "viral_point",
            "benchmark_rationale",
            "camera_guide",
            "layout_guide",
            "differentiation",
            "delivery_strategy",
            "scenes",
        ],
    }


def _compact_list(*values: Any) -> list[str]:
    items: list[str] = []
    for value in values:
        if isinstance(value, list):
            for item in value:
                text = _string_value(item, "")
                if text and text not in items:
                    items.append(text)
            continue
        text = _string_value(value, "")
        if text and text not in items:
            items.append(text)
    return items


def _first_non_empty(*values: Any) -> str:
    for value in values:
        if isinstance(value, list):
            value = _first_list_item(value)
        text = _string_value(value, "")
        if text:
            return text
    return ""


def _first_list_item(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for value in values:
        text = _string_value(value, "")
        if text:
            return text
    return ""


def _merge_dict(base: Any, override: Any) -> dict[str, Any]:
    merged = dict(base or {})
    if isinstance(override, dict):
        for key, value in override.items():
            if value not in (None, "", [], {}):
                merged[str(key)] = value
    return merged


def _merge_camera_guide(base: Any, override: Any) -> dict[str, Any]:
    merged = _merge_dict(base, override)
    base_instruction = _string_value(dict(base or {}).get("face_instruction"), "")
    merged_instruction = _string_value(merged.get("face_instruction"), "")
    if ("절대" in base_instruction or "금지" in base_instruction) and not (
        "절대" in merged_instruction or "금지" in merged_instruction
    ):
        merged["face_instruction"] = base_instruction
    return merged


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _format_time_range(start: float, end: float) -> str:
    return f"{start:.1f}s - {end:.1f}s"


def _positive_float(value: Any) -> float:
    try:
        normalized = float(value)
    except (TypeError, ValueError):
        raise GenerationGuideLLMError("LLM scene duration_sec must be a positive number")
    if normalized <= 0:
        raise GenerationGuideLLMError("LLM scene duration_sec must be a positive number")
    return round(normalized, 2)


def _positive_int(value: Any, default: int) -> int:
    try:
        normalized = int(value)
    except (TypeError, ValueError):
        return default
    return normalized if normalized > 0 else default


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [text for text in (_string_value(item, "") for item in value) if text]


def _string_value(value: Any, fallback: Any = "") -> str:
    text = str(value if value is not None else fallback or "").strip()
    return text
