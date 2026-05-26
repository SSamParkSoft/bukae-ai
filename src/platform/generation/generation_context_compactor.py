from __future__ import annotations

import json
from typing import Any

from src.agent.sanitized_context import sanitize_for_llm, sanitize_text


def estimate_compacted_json_size(payload: Any) -> int:
    return len(json.dumps(sanitize_for_llm(payload), ensure_ascii=False))


def build_generation_context_pack(
    *,
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
    filming_guide: dict[str, Any],
    script_markdown: str,
) -> dict[str, Any]:
    raw_strategy_chars = estimate_compacted_json_size(generation_strategy_context)
    raw_validation_chars = estimate_compacted_json_size(validation_context)
    raw_guide_chars = estimate_compacted_json_size(filming_guide)
    pack = {
        "meta": {
            "prompt_budget_version": "2026-04-generation-compact-v1",
            "raw_strategy_chars": raw_strategy_chars,
            "raw_validation_chars": raw_validation_chars,
            "raw_guide_chars": raw_guide_chars,
            "script_chars": len(str(script_markdown or "")),
        },
        "grounded_fact_pack": _build_grounded_fact_pack(generation_strategy_context),
        "user_intent_pack": _build_user_intent_pack(generation_strategy_context),
        "benchmark_contract": _build_benchmark_contract(validation_context, filming_guide),
        "benchmark_story_pattern": _build_benchmark_story_pattern(generation_strategy_context),
        "planning_contract": _build_planning_contract(generation_strategy_context, filming_guide),
        "claim_safety_contract": _build_claim_safety_contract(generation_strategy_context),
        "generation_tasks": _build_generation_tasks(filming_guide),
    }
    pack["meta"]["final_pack_chars"] = estimate_compacted_json_size(pack)
    return pack


def compact_generation_filming_guide(filming_guide: dict[str, Any], *, max_scenes: int = 16) -> dict[str, Any]:
    scenes = list(filming_guide.get("scenes") or [])
    return {
        "meta": _pick(filming_guide.get("meta"), ["target_duration_sec", "aspect_ratio", "narration_type"]),
        "hook_strategy": _text(filming_guide.get("hook_strategy"), 240),
        "viral_point": _text(filming_guide.get("viral_point"), 240),
        "benchmark_rationale": _text(filming_guide.get("benchmark_rationale"), 320),
        "production_specs": _pick(
            filming_guide.get("production_specs"),
            ["target_cps", "target_silence_ratio", "recommended_cut_count", "person_appears"],
        ),
        "camera_guide": _pick(
            filming_guide.get("camera_guide"),
            ["primary_angle", "movement", "face_instruction"],
            max_string=260,
        ),
        "layout_guide": _pick(filming_guide.get("layout_guide"), ["subtitle_zone", "text_density"], max_string=220),
        "differentiation": _pick(
            filming_guide.get("differentiation"),
            ["target_audience", "core_message", "cta", "unique_to_creator", "inspired_from_reference"],
            max_string=260,
        ),
        "delivery_strategy": _compact_delivery_strategy(dict(filming_guide.get("delivery_strategy") or {})),
        "scenes": [_compact_scene(scene) for scene in scenes[:max_scenes] if isinstance(scene, dict)],
    }


def compact_script_markdown(script_markdown: str, *, max_chars: int) -> str:
    text = str(script_markdown or "").strip()
    if len(text) <= max_chars:
        return text
    lines = text.splitlines()
    if len(lines) <= 8:
        return sanitize_text(text, max_length=max_chars)
    header = lines[:2]
    body = lines[2:]
    if len(body) <= 8:
        return sanitize_text(text, max_length=max_chars)
    keep_each_side = max(2, min(5, (max_chars // 900)))
    compacted = header + body[:keep_each_side] + ["| ... | ... | ... | ... | ... |"] + body[-keep_each_side:]
    return sanitize_text("\n".join(compacted), max_length=max_chars)


def _build_grounded_fact_pack(strategy_context: dict[str, Any]) -> dict[str, Any]:
    candidates = []
    for key in ("grounded_fact_pack", "grounded_facts", "grounding_result", "google_search_grounding"):
        value = strategy_context.get(key)
        if value:
            candidates.append(value)
    product_facts = dict(strategy_context.get("product_facts") or {})
    facts = []
    for key in (
        "promotion_subject_type",
        "product_name",
        "summary",
        "problem_statement",
        "primary_benefits",
        "proof_points",
        "price_points",
        "reference_url",
    ):
        value = product_facts.get(key)
        if value:
            facts.append({"claim": _text(value, 260), "source": "product_facts", "usage_rule": "soft_claim"})
    return {
        "source_priority": "grounded_web_first",
        "status": "available" if candidates else "not_attached",
        "grounded_payloads": [_shrink(item, max_string=320, max_list_items=4, max_dict_items=8) for item in candidates[:2]],
        "product_fact_claims": facts[:8],
        "claim_boundaries": [
            "공식 출처가 없는 수치 성능은 단정하지 않는다.",
            "사용자 입력만 있는 장점은 촬영 가능한 proof와 연결해 보수적으로 표현한다.",
            "grounded fact와 충돌하는 claim은 최종 스크립트에 넣지 않는다.",
        ],
    }


def _build_user_intent_pack(strategy_context: dict[str, Any]) -> dict[str, Any]:
    reference_transfer = dict(strategy_context.get("reference_transfer") or {})
    payload = {
        "video_type": _text(strategy_context.get("video_type"), 80),
        "tone_rule": _text(strategy_context.get("tone_rule"), 220),
        "copy_style_rule": _text(strategy_context.get("copy_style_rule"), 180),
        "target_audience": _text(strategy_context.get("target_audience_hint"), 240),
        "core_message": _text(strategy_context.get("core_message_hint"), 240),
        "cta": _text(strategy_context.get("cta_hint"), 180),
        "style_preference": _text(strategy_context.get("style_preference_hint"), 220),
        "product_fact_focus": _shrink(strategy_context.get("product_fact_focus"), max_string=220, max_list_items=4, max_dict_items=12),
        "filled_slot_keys": list(strategy_context.get("filled_slot_keys") or [])[:12],
        "revision_hints": _shrink(strategy_context.get("revision_hints"), max_string=220, max_list_items=5, max_dict_items=10),
        "reference_usage_mode": _text(reference_transfer.get("reference_usage_mode"), 80),
        "reference_focus_point": _text(reference_transfer.get("reference_focus_point"), 180),
    }
    if _should_keep_silent_gap_strategy(reference_transfer):
        payload["silent_gap_strategy"] = _text(
            dict(strategy_context.get("filled_slots") or {}).get("silent_gap_strategy"),
            220,
        )
    return payload


def _should_keep_silent_gap_strategy(reference_transfer: dict[str, Any]) -> bool:
    if reference_transfer.get("reference_usage_mode") != "structure_transfer":
        return False
    if reference_transfer.get("has_meaningful_silent_gaps") is True:
        return True
    return bool(reference_transfer.get("silent_gap_beats"))


def _build_benchmark_contract(validation_context: dict[str, Any], filming_guide: dict[str, Any]) -> dict[str, Any]:
    production_specs = dict(filming_guide.get("production_specs") or {})
    face_restricted = bool(validation_context.get("face_restricted"))
    face_rule = (
        "user face_exposure_plan restricts faces/persons; do not introduce face/person subjects"
        if face_restricted
        else "benchmark face-free is reference evidence only; user face_exposure_plan allows face/person scenes when useful"
    )
    return {
        "total_cuts": validation_context.get("total_cuts"),
        "target_cps": validation_context.get("cps"),
        "silence_ratio": validation_context.get("silence_ratio"),
        "face_appears_in_video": validation_context.get("face_appears_in_video"),
        "face_exposure_plan": validation_context.get("face_exposure_plan"),
        "face_restricted": face_restricted,
        "video_type": validation_context.get("video_type"),
        "reference_transfer": _shrink(
            validation_context.get("reference_transfer"),
            max_string=220,
            max_list_items=16,
            max_dict_items=8,
        ),
        "current_recommended_cut_count": production_specs.get("recommended_cut_count"),
        "must_preserve": [
            "recommended_cut_count is the selected scene count and may differ from benchmark total_cuts",
            "target_cps and target_silence_ratio must stay close to validation_context",
            "CTA must remain concrete for product promotion",
            face_rule,
        ],
    }


def _build_benchmark_story_pattern(strategy_context: dict[str, Any]) -> dict[str, Any]:
    breakdown = dict(strategy_context.get("benchmark_breakdown") or {})
    focus = dict(strategy_context.get("benchmark_scene_focus") or {})
    reference_transfer = dict(strategy_context.get("reference_transfer") or {})
    scenes = list(breakdown.get("scenes") or focus.get("scenes") or [])
    return {
        "profile_summary": _text(strategy_context.get("profile_summary"), 320),
        "analysis_headline": _text(strategy_context.get("analysis_headline"), 240),
        "benchmark_cluster": _text(strategy_context.get("benchmark_cluster"), 120),
        "focus_points": _string_list(strategy_context.get("focus_points"), max_items=6, max_string=160),
        "scene_count": len(scenes),
        "reference_transfer": _shrink(reference_transfer, max_string=220, max_list_items=16, max_dict_items=8),
        "representative_scenes": [_compact_benchmark_scene(scene) for scene in scenes[:6] if isinstance(scene, dict)],
        "benchmark_dna": _shrink(strategy_context.get("benchmark_dna"), max_string=180, max_list_items=4, max_dict_items=10),
        "selection_policy": _shrink(strategy_context.get("selection_policy"), max_string=200, max_list_items=5, max_dict_items=10),
    }


def _build_planning_contract(strategy_context: dict[str, Any], filming_guide: dict[str, Any]) -> dict[str, Any]:
    blueprint = dict(filming_guide.get("planning_blueprint") or {})
    script_blueprint = dict(blueprint.get("script_blueprint") or {})
    filming_blueprint = dict(blueprint.get("filming_guide_blueprint") or {})
    return {
        "winning_angle": _shrink(strategy_context.get("winning_angle"), max_string=220, max_list_items=4, max_dict_items=8),
        "reference_dimension_cards": _shrink(
            strategy_context.get("reference_dimension_cards"),
            max_string=180,
            max_list_items=5,
            max_dict_items=8,
        ),
        "evidence_pack": _shrink(strategy_context.get("evidence_pack"), max_string=180, max_list_items=6, max_dict_items=8),
        "storyboard_rewrite_plan": [
            _compact_storyboard_beat(beat)
            for beat in list(blueprint.get("storyboard_rewrite_plan") or [])[:16]
            if isinstance(beat, dict)
        ],
        "script_blueprint": _pick(
            script_blueprint,
            ["hook_line_candidates", "beat_script_outline", "cta_variants", "execution_contract", "risk_watchouts"],
            max_string=220,
        ),
        "filming_guide_blueprint": _pick(
            filming_blueprint,
            ["must_capture_shots", "proof_focus", "editing_rules", "execution_contract", "execution_guardrails", "subtitle_system"],
            max_string=220,
        ),
    }


def _build_claim_safety_contract(strategy_context: dict[str, Any]) -> dict[str, Any]:
    claim_safety = dict(strategy_context.get("claim_safety_report") or {})
    product_facts = dict(strategy_context.get("product_facts") or {})
    return {
        "claim_safety_report": _shrink(claim_safety, max_string=260, max_list_items=6, max_dict_items=10),
        "product_facts": _pick(
            product_facts,
            [
                "promotion_subject_type",
                "promotion_subject_reason",
                "product_name",
                "summary",
                "primary_benefits",
                "proof_points",
                "price_points",
                "reference_url",
                "cta_goal",
            ],
            max_string=260,
        ),
        "review_rules": [
            "수치/성능/가격/인증 claim은 product_facts나 grounded facts에 있는 경우만 사용한다.",
            "proof_points는 실제 촬영 장면과 연결한다.",
            "불확실한 claim은 체감/도움/가능성 표현으로 낮춘다.",
        ],
    }


def _build_generation_tasks(filming_guide: dict[str, Any]) -> dict[str, Any]:
    scenes = list(filming_guide.get("scenes") or [])
    roles = []
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        role = _text(scene.get("scene_role"), 80)
        if role and role not in roles:
            roles.append(role)
    return {
        "scene_count": len(scenes),
        "scene_roles": roles[:12],
        "polish_targets": [
            "hook clarity",
            "proof credibility",
            "CTA specificity",
            "script-guide alignment",
            "shootability",
        ],
    }


def _compact_delivery_strategy(delivery_strategy: dict[str, Any]) -> dict[str, Any]:
    return _pick(
        delivery_strategy,
        [
            "visual_motif",
            "transition_motif",
            "retention_devices",
            "performance_notes",
            "message_ladder",
            "subtitle_keywords",
            "proof_bridge_lines",
            "cta_close_variants",
            "tone_anchors",
            "execution_guardrails",
            "execution_contract",
        ],
        max_string=180,
    )


def _compact_scene(scene: dict[str, Any]) -> dict[str, Any]:
    return {
        "scene_number": scene.get("scene_number"),
        "beat_id": _text(scene.get("beat_id"), 120),
        "scene_role": _text(scene.get("scene_role"), 80),
        "time_range": _text(scene.get("time_range"), 80),
        "duration_sec": scene.get("duration_sec"),
        "shot_type": _text(scene.get("shot_type"), 120),
        "camera_action": _text(scene.get("camera_action"), 160),
        "subject": _text(scene.get("subject"), 220),
        "narration": _text(scene.get("narration"), 320),
        "subtitle_text": _text(scene.get("subtitle_text"), 180),
        "director_note": _text(scene.get("director_note"), 320),
        "must_show": _string_list(scene.get("must_show"), max_items=4, max_string=140),
        "must_say": _string_list(scene.get("must_say"), max_items=4, max_string=140),
        "proof_requirement": _text(scene.get("proof_requirement"), 220),
        "forbidden_moves": _string_list(scene.get("forbidden_moves"), max_items=4, max_string=140),
        "line_budget_chars": scene.get("line_budget_chars"),
        "subtitle_budget_chars": scene.get("subtitle_budget_chars"),
    }


def _compact_benchmark_scene(scene: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": _text(scene.get("role") or scene.get("scene_role") or scene.get("phase"), 80),
        "time_range": _text(scene.get("time_range") or scene.get("timestamp"), 80),
        "visual": _text(scene.get("visual_summary") or scene.get("visual") or scene.get("description"), 260),
        "subtitle": _text(scene.get("subtitle_summary") or scene.get("subtitle") or scene.get("text"), 180),
        "takeaway": _text(scene.get("takeaway") or scene.get("insight"), 220),
    }


def _compact_storyboard_beat(beat: dict[str, Any]) -> dict[str, Any]:
    return {
        "beat_id": _text(beat.get("beat_id"), 120),
        "spoken_intent": _text(beat.get("spoken_intent"), 260),
        "subtitle_intent": _text(beat.get("subtitle_intent"), 180),
        "visual_intent": _text(beat.get("visual_intent"), 260),
        "beat_goal": _text(beat.get("beat_goal"), 220),
        "must_show": _string_list(beat.get("must_show"), max_items=4, max_string=120),
        "must_say": _string_list(beat.get("must_say"), max_items=4, max_string=120),
        "proof_requirement": _text(beat.get("proof_requirement"), 180),
        "line_budget_chars": beat.get("line_budget_chars"),
        "subtitle_budget_chars": beat.get("subtitle_budget_chars"),
    }


def _pick(value: Any, keys: list[str], *, max_string: int = 200) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, Any] = {}
    for key in keys:
        if key not in value:
            continue
        result[key] = _shrink(value.get(key), max_string=max_string, max_list_items=6, max_dict_items=8)
    return result


def _shrink(
    value: Any,
    *,
    max_string: int,
    max_list_items: int,
    max_dict_items: int,
) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        return _text(value, max_string)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= max_dict_items:
                break
            result[str(key)] = _shrink(
                item,
                max_string=max_string,
                max_list_items=max_list_items,
                max_dict_items=max_dict_items,
            )
        return result
    if isinstance(value, list):
        return [
            _shrink(item, max_string=max_string, max_list_items=max_list_items, max_dict_items=max_dict_items)
            for item in value[:max_list_items]
        ]
    return value


def _string_list(value: Any, *, max_items: int, max_string: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_text(item, max_string) for item in value[:max_items] if _text(item, max_string)]


def _text(value: Any, max_length: int) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(sanitize_for_llm(value), ensure_ascii=False)
    return sanitize_text(str(value), max_length=max_length)


__all__ = [
    "build_generation_context_pack",
    "compact_generation_filming_guide",
    "compact_script_markdown",
    "estimate_compacted_json_size",
]
