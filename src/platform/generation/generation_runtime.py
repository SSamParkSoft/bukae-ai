from __future__ import annotations

import ast
import json
import re
from typing import Any

from src.agent.llm_client import llm_client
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
    reference_template = dict(strategy_context.get("reference_template") or {})
    if reference_template.get("selectedCreationMode") != "reference_template":
        return {}
    display_summary = dict(reference_template.get("displayFrameworkSummary") or {})
    scenes = [scene for scene in list(display_summary.get("scenes") or []) if isinstance(scene, dict)]
    if not scenes:
        return {}

    slots = {str(slot.get("slotId") or ""): dict(slot) for slot in list(reference_template.get("slots") or []) if isinstance(slot, dict)}
    replacement_directives = _reference_template_replacement_directives(reference_template)
    generated_scenes = []
    for index, scene in enumerate(scenes, start=1):
        scene_number = _positive_int(scene.get("sceneNumber"), index)
        start_sec, end_sec = _parse_time_range(scene.get("timeRange"), fallback_start=sum(
            float(item.get("duration_sec") or 0.0) for item in generated_scenes
        ))
        duration_sec = round(max(0.5, end_sec - start_sec), 2)
        role = _string_value(scene.get("role"), "reference_scene")
        scene_slot_ids = list(scene.get("slotIds") or [])
        visual_summary = _correct_korean_particles(_apply_template_slot_values(
            _string_value(scene.get("visualSummary"), ""),
            scene_slot_ids=scene_slot_ids,
            slots=slots,
        ))
        visual_summary = _apply_replacement_directives_to_text(visual_summary, replacement_directives)
        narration = _correct_korean_particles(_apply_template_slot_values(
            _string_value(scene.get("spokenTranscript"), ""),
            scene_slot_ids=scene_slot_ids,
            slots=slots,
        ))
        narration = _apply_replacement_directives_to_text(narration, replacement_directives)
        subtitle = _correct_korean_particles(_apply_template_slot_values(
            _string_value(scene.get("subtitle"), ""),
            scene_slot_ids=scene_slot_ids,
            slots=slots,
        ))
        subtitle = _apply_replacement_directives_to_text(subtitle, replacement_directives)
        subject = _reference_template_visual_subject(
            scene_number=scene_number,
            visual_summary=visual_summary,
            subtitle=subtitle,
            narration=narration,
        )
        shot_type = _infer_reference_shot_type(visual_summary)
        camera_action = _infer_reference_camera_action(visual_summary)
        generated_scenes.append(
            {
                "scene_number": scene_number,
                "beat_id": _string_value(scene.get("sceneId"), f"reference_scene_{scene_number}"),
                "scene_role": role or "reference_scene",
                "role_purpose": f"레퍼런스 Scene {scene_number}의 자막과 화면 흐름을 유지합니다.",
                "time_range": _format_time_range(start_sec, end_sec),
                "duration_sec": duration_sec,
                "shot_type": shot_type,
                "camera_action": camera_action,
                "subject": subject,
                "narration": narration,
                "subtitle_text": subtitle,
                "transition": _reference_template_transition_label(scene),
                "reference_dimensions": ["reference_template"],
                "proof_insertion": "",
                "must_show": _reference_template_must_show(subject, visual_summary, subtitle, narration),
                "must_say": [narration] if narration else [],
                "emotion_target": "레퍼런스와 같은 장면 감정 유지",
                "retention_trigger": subtitle or narration or "레퍼런스 자막 흐름 유지",
                "proof_requirement": "",
                "forbidden_moves": ["레퍼런스에 없는 새 장면 추가 금지", "사용자가 입력하지 않은 슬롯 재작성 금지"],
                "line_budget_chars": max(24, len(narration) + 8) if narration else 42,
                "subtitle_budget_chars": max(16, len(subtitle) + 6) if subtitle else 24,
                "scene_emphasis": role or "reference_template",
                "planning_rationale": (
                    f"이 장면은 레퍼런스의 {scene_number}번 scene 순서와 시간대를 그대로 사용합니다. "
                    "자막과 나레이션은 사용자가 입력한 가변영역만 치환한 정본을 사용합니다. "
                    "촬영가이드는 추가 창작보다 기존 분석의 visualSummary를 우선해 레퍼런스 화면 흐름을 보존합니다."
                ),
                "reference_mapping": (
                    f"reference scene {scene_number}의 visualSummary, subtitle, spokenTranscript를 "
                    "사용자 슬롯 값만 바꾼 템플릿 scene으로 매핑합니다."
                ),
                "director_note": _reference_template_director_note(
                    visual_summary=visual_summary,
                    subtitle=subtitle,
                    narration=narration,
                ),
            }
        )

    validation_context = dict(validation_context or {})
    generated_scenes = _fit_reference_template_scene_durations(generated_scenes)
    scene_duration_total = round(sum(float(scene.get("duration_sec") or 0.0) for scene in generated_scenes), 2)
    target_duration_sec = min(60, max(15, int(round(scene_duration_total))))
    return _apply_replacement_directives_to_filming_guide({
        "meta": {
            "target_duration_sec": target_duration_sec,
            "aspect_ratio": "9:16",
            "narration_type": "레퍼런스 템플릿",
        },
        "hook_strategy": _string_value(generated_scenes[0].get("narration") or generated_scenes[0].get("subtitle_text"), ""),
        "viral_point": "레퍼런스 자막/씬 프레임워크를 유지하고 가변영역만 치환합니다.",
        "benchmark_rationale": "레퍼런스 템플릿 모드에서는 scene outline과 치환 결과를 정본으로 사용합니다.",
        "camera_guide": {
            "primary_angle": "레퍼런스 visualSummary 기준",
            "movement": "원본 scene 흐름을 보존하는 컷 구성",
            "face_instruction": "원본 장면의 출연/비출연 맥락을 따릅니다.",
        },
        "layout_guide": {
            "subtitle_zone": "레퍼런스 자막 위치를 우선하고, 정보가 길면 하단 중앙에 배치합니다.",
            "text_density": "원본 자막 길이를 유지합니다.",
        },
        "differentiation": {},
        "delivery_strategy": {},
        "production_specs": {
            "recommended_cut_count": len(generated_scenes),
            "target_cps": float(validation_context.get("cps") or 0.0),
            "target_silence_ratio": float(validation_context.get("silence_ratio") or 0.0),
        },
        "scenes": generated_scenes,
    }, replacement_directives)


def _fit_reference_template_scene_durations(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    total = round(sum(float(scene.get("duration_sec") or 0.0) for scene in scenes), 2)
    if total <= 60.0:
        return scenes

    ratio = 60.0 / total
    fitted: list[dict[str, Any]] = []
    cursor = 0.0
    for index, scene in enumerate(scenes):
        updated = dict(scene)
        if index == len(scenes) - 1:
            duration = round(max(0.5, 60.0 - cursor), 2)
        else:
            duration = round(max(0.5, float(scene.get("duration_sec") or 0.0) * ratio), 2)
        end = round(min(60.0, cursor + duration), 2)
        updated["duration_sec"] = round(max(0.1, end - cursor), 2)
        updated["time_range"] = _format_time_range(cursor, end)
        fitted.append(updated)
        cursor = end
    return fitted


def _reference_template_replacement_directives(reference_template: dict[str, Any]) -> list[dict[str, str]]:
    directives = []
    for raw in list(reference_template.get("replacementDirectives") or []):
        if not isinstance(raw, dict):
            continue
        original_text = _string_value(raw.get("originalText") or raw.get("original_text"), "")
        replacement_text = _string_value(raw.get("replacementText") or raw.get("replacement_text"), "")
        if not original_text or not replacement_text or original_text == replacement_text:
            continue
        directives.append(
            {
                "originalText": original_text,
                "replacementText": replacement_text,
            }
        )
    return directives


def _apply_replacement_directives_to_text(text: str, directives: list[dict[str, str]]) -> str:
    result = text
    for directive in directives:
        original_text = directive.get("originalText") or ""
        replacement_text = directive.get("replacementText") or ""
        if original_text and replacement_text:
            result = result.replace(original_text, replacement_text)
    return result


def _apply_replacement_directives_to_value(value: Any, directives: list[dict[str, str]]) -> Any:
    if isinstance(value, str):
        return _apply_replacement_directives_to_text(value, directives)
    if isinstance(value, list):
        return [_apply_replacement_directives_to_value(item, directives) for item in value]
    return value


def _apply_replacement_directives_to_filming_guide(
    filming_guide: dict[str, Any],
    directives: list[dict[str, str]],
) -> dict[str, Any]:
    if not directives:
        return filming_guide
    updated = dict(filming_guide)
    updated["scenes"] = [
        {
            key: _apply_replacement_directives_to_value(value, directives)
            for key, value in scene.items()
        }
        if isinstance(scene, dict)
        else scene
        for scene in list(filming_guide.get("scenes") or [])
    ]
    return updated


def _apply_template_slot_values(text: str, *, scene_slot_ids: list[Any], slots: dict[str, dict[str, Any]]) -> str:
    result = text
    ordered_slot_ids = [str(raw_slot_id) for raw_slot_id in scene_slot_ids]
    ordered_slot_ids.extend(slot_id for slot_id in slots.keys() if slot_id not in ordered_slot_ids)
    for raw_slot_id in ordered_slot_ids:
        slot = slots.get(str(raw_slot_id))
        if not slot:
            continue
        value = _string_value(slot.get("value"), "")
        if not value:
            continue
        label = _string_value(slot.get("label"), "")
        original_text = _string_value(slot.get("originalText"), "")
        if label:
            result = result.replace(f"[{label}]", value)
        if original_text:
            result = result.replace(original_text, value)
    return result


def _correct_korean_particles(text: str) -> str:
    replacements = [
        ("를", "을"),
        ("가", "이"),
        ("는", "은"),
        ("와", "과"),
    ]
    result = text
    for vowel_particle, consonant_particle in replacements:
        result = re.sub(
            rf"([가-힣]){vowel_particle}\b",
            lambda match: f"{match.group(1)}{vowel_particle if _has_jongseong(match.group(1)) is False else consonant_particle}",
            result,
        )
        result = re.sub(
            rf"([가-힣]){consonant_particle}\b",
            lambda match: f"{match.group(1)}{consonant_particle if _has_jongseong(match.group(1)) else vowel_particle}",
            result,
        )
    result = re.sub(
        r"([가-힣])으로\b",
        lambda match: f"{match.group(1)}{'으로' if _has_jongseong(match.group(1)) and _jongseong_index(match.group(1)) != 8 else '로'}",
        result,
    )
    return result


def _has_jongseong(char: str) -> bool:
    return _jongseong_index(char) != 0


def _jongseong_index(char: str) -> int:
    code = ord(char) - ord("가")
    if code < 0 or code > 11171:
        return 0
    return code % 28


def _parse_time_range(value: Any, *, fallback_start: float) -> tuple[float, float]:
    text = _string_value(value, "")
    numbers = re.findall(r"(\d+(?:\.\d+)?)s", text)
    if len(numbers) >= 2:
        start = float(numbers[0])
        end = float(numbers[1])
        return start, end if end > start else start + 1.0
    mmss = re.findall(r"(\d{1,2}):(\d{2})", text)
    if len(mmss) >= 2:
        start = int(mmss[0][0]) * 60 + int(mmss[0][1])
        end = int(mmss[1][0]) * 60 + int(mmss[1][1])
        return float(start), float(end if end > start else start + 1)
    return fallback_start, fallback_start + 3.0


def _format_time_range(start_sec: float, end_sec: float) -> str:
    return f"{round(start_sec, 1)}s - {round(end_sec, 1)}s"


def _positive_int(value: Any, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return number if number > 0 else fallback


def _infer_reference_shot_type(visual_summary: str) -> str:
    text = visual_summary.lower()
    if "클로즈" in text or "표정" in visual_summary or "얼굴" in visual_summary:
        return "클로즈업"
    if "손" in visual_summary or "제품" in visual_summary or "물건" in visual_summary:
        return "디테일 샷"
    if "화면" in visual_summary or "자막" in visual_summary:
        return "화면 중심 샷"
    return "레퍼런스 구도 유지"


def _infer_reference_camera_action(visual_summary: str) -> str:
    if "움직" in visual_summary or "이동" in visual_summary:
        return "레퍼런스 움직임 유지"
    if "줌" in visual_summary:
        return "줌 움직임 유지"
    return "고정샷"


def _reference_template_visual_subject(
    *,
    scene_number: int,
    visual_summary: str,
    subtitle: str,
    narration: str,
) -> str:
    if visual_summary and not _is_script_like_visual_summary(visual_summary, subtitle, narration):
        return visual_summary
    return f"레퍼런스 {scene_number}번 장면의 화면 구도와 피사체 배치"


def _is_script_like_visual_summary(visual_summary: str, subtitle: str, narration: str) -> bool:
    visual = _normalized_compare_text(visual_summary)
    if not visual:
        return True
    script_candidates = [_normalized_compare_text(subtitle), _normalized_compare_text(narration)]
    return any(
        candidate and (visual == candidate or _text_similarity(visual, candidate) >= 0.86)
        for candidate in script_candidates
    )


def _reference_template_must_show(subject: str, visual_summary: str, subtitle: str, narration: str) -> list[str]:
    values = [subject]
    if visual_summary and visual_summary != subject and not _is_script_like_visual_summary(visual_summary, subtitle, narration):
        values.append(visual_summary)
    return values[:3]


def _normalized_compare_text(value: Any) -> str:
    return re.sub(r"[\s\W_]+", "", _string_value(value, "").lower(), flags=re.UNICODE)


def _text_similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if len(left) < 3 or len(right) < 3:
        return 1.0 if left == right else 0.0
    left_grams = {left[index:index + 3] for index in range(len(left) - 2)}
    right_grams = {right[index:index + 3] for index in range(len(right) - 2)}
    if not left_grams or not right_grams:
        return 0.0
    return len(left_grams & right_grams) / len(left_grams | right_grams)


def _reference_template_transition_label(scene: dict[str, Any]) -> str:
    transition = scene.get("transition")
    if isinstance(transition, dict):
        label = _string_value(transition.get("label"), "")
        if label:
            return label
        transition_type = _string_value(transition.get("type"), "")
        return {
            "cut": "바로 다음 장면으로 전환",
            "jump_cut": "같은 구도에서 시간을 건너뛰듯 끊어 전환",
            "match_cut": "비슷한 구도/동작/형태를 맞춰 전환",
            "fade": "서서히 사라지거나 나타나며 전환",
            "dissolve": "두 장면이 겹치며 전환",
            "slide": "화면이 밀리듯 전환",
            "wipe": "화면을 쓸고 지나가듯 전환",
            "zoom": "줌 움직임으로 전환",
            "whip_pan": "빠른 카메라 회전/모션 블러로 전환",
            "flash": "번쩍이는 빛으로 전환",
            "glitch": "화면 깨짐/노이즈 효과로 전환",
            "mask": "물체가 화면을 가렸다가 다음 장면으로 전환",
            "hold": "같은 화면 유지 후 전환",
            "unknown": "전환 방식 판단 불가",
        }.get(transition_type, "전환 방식 판단 불가")
    return "바로 다음 장면으로 전환"


async def _enrich_reference_template_director_comments_async(
    *,
    filming_guide: dict[str, Any],
    reference_template: dict[str, Any],
) -> dict[str, Any]:
    scenes = [scene for scene in list(filming_guide.get("scenes") or []) if isinstance(scene, dict)]
    if not scenes:
        return filming_guide
    try:
        response = await llm_client.generate_json_structured_async(
            system_instruction=(
                "당신은 숏폼 레퍼런스 영상을 실제 촬영 가능한 가이드로 번역하는 촬영감독입니다. "
                "최종 자막과 나레이션은 절대 다시 쓰지 말고, 촬영자가 이해할 수 있는 코멘트만 작성합니다."
            ),
            prompt=_reference_template_director_comment_prompt(
                filming_guide=filming_guide,
                reference_template=reference_template,
            ),
            schema=_reference_template_director_comment_schema(),
            route="quality",
            model_name=settings.generation_guide_model_name,
            temperature=0.25,
            prompt_name="reference_template_director_comment_prompt",
        )
    except Exception:
        return filming_guide
    comments_by_scene = _reference_template_director_comments_by_scene(response)
    if not comments_by_scene:
        return filming_guide
    replacement_directives = _reference_template_replacement_directives(reference_template)
    enriched = dict(filming_guide)
    enriched["scenes"] = [
        _merge_reference_template_director_comment(scene, comments_by_scene)
        if isinstance(scene, dict)
        else scene
        for scene in list(filming_guide.get("scenes") or [])
    ]
    return _apply_replacement_directives_to_filming_guide(enriched, replacement_directives)


def _reference_template_director_comment_prompt(
    *,
    filming_guide: dict[str, Any],
    reference_template: dict[str, Any],
) -> str:
    payload = {
        "instruction": {
            "goal": "씬별 AI 촬영감독 코멘트를 작성합니다.",
            "keep_unchanged": ["narration", "subtitle_text", "subject", "shot_type", "camera_action", "transition"],
            "write": ["director_note", "planning_rationale", "reference_mapping", "emotion_target"],
            "tone": "촬영감독이 촬영자에게 직접 말하듯 구체적이고 실행 가능한 한국어",
        },
        "slotValues": [
            {
                "label": _string_value(slot.get("label"), ""),
                "originalText": _string_value(slot.get("originalText"), ""),
                "value": _string_value(slot.get("value"), ""),
            }
            for slot in list(reference_template.get("slots") or [])
            if isinstance(slot, dict)
        ],
        "replacementDirectives": [
            {
                "originalText": directive["originalText"],
                "replacementText": directive["replacementText"],
            }
            for directive in _reference_template_replacement_directives(reference_template)
        ],
        "scenes": [
            {
                "sceneNumber": scene.get("scene_number"),
                "role": scene.get("scene_role"),
                "timeRange": scene.get("time_range"),
                "subject": scene.get("subject"),
                "shotType": scene.get("shot_type"),
                "cameraAction": scene.get("camera_action"),
                "transition": scene.get("transition"),
                "mustShow": scene.get("must_show"),
                "narration": scene.get("narration"),
                "subtitleText": scene.get("subtitle_text"),
                "currentDirectorNote": scene.get("director_note"),
                "currentPlanningRationale": scene.get("planning_rationale"),
                "currentReferenceMapping": scene.get("reference_mapping"),
            }
            for scene in list(filming_guide.get("scenes") or [])
            if isinstance(scene, dict)
        ],
    }
    return (
        "아래 JSON을 보고 scenes 배열만 JSON schema에 맞춰 반환하세요. "
        "각 directorNote는 피사체, 구도, 손동작/표정, 자막 위치, 컷 길이, 전환 감각 중 최소 3가지를 포함하세요. "
        "replacementDirectives의 originalText는 원본 레퍼런스 표현이므로 절대 다시 쓰지 말고 replacementText로 치환하세요. "
        "planningRationale은 왜 이 장면이 필요한지 레퍼런스 구조와 사용자 치환 소재를 연결해 1-2문장으로 설명하세요. "
        "referenceMapping은 원본 장면의 어떤 작동 원리를 새 소재로 옮겼는지 짧게 쓰세요. "
        "emotionTarget은 시청자가 받아야 할 감정을 짧게 쓰세요.\n\n"
        f"{json.dumps(payload, ensure_ascii=False, sort_keys=True)}"
    )


def _reference_template_director_comment_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "scenes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "sceneNumber": {"type": "integer"},
                        "directorNote": {"type": "string"},
                        "planningRationale": {"type": "string"},
                        "referenceMapping": {"type": "string"},
                        "emotionTarget": {"type": "string"},
                    },
                    "required": [
                        "sceneNumber",
                        "directorNote",
                        "planningRationale",
                        "referenceMapping",
                        "emotionTarget",
                    ],
                },
            }
        },
        "required": ["scenes"],
    }


def _reference_template_director_comments_by_scene(response: dict[str, Any]) -> dict[int, dict[str, str]]:
    result: dict[int, dict[str, str]] = {}
    for raw in list(response.get("scenes") or []):
        if not isinstance(raw, dict):
            continue
        scene_number = _positive_int(raw.get("sceneNumber") or raw.get("scene_number"), 0)
        if scene_number <= 0:
            continue
        result[scene_number] = {
            "director_note": _string_value(raw.get("directorNote") or raw.get("director_note"), ""),
            "planning_rationale": _string_value(raw.get("planningRationale") or raw.get("planning_rationale"), ""),
            "reference_mapping": _string_value(raw.get("referenceMapping") or raw.get("reference_mapping"), ""),
            "emotion_target": _string_value(raw.get("emotionTarget") or raw.get("emotion_target"), ""),
        }
    return result


def _merge_reference_template_director_comment(
    scene: dict[str, Any],
    comments_by_scene: dict[int, dict[str, str]],
) -> dict[str, Any]:
    scene_number = _positive_int(scene.get("scene_number"), 0)
    comment = comments_by_scene.get(scene_number)
    if not comment:
        return scene
    updated = dict(scene)
    for key in ("director_note", "planning_rationale", "reference_mapping", "emotion_target"):
        value = _string_value(comment.get(key), "")
        if value:
            updated[key] = value
    return updated


def _reference_template_director_note(*, visual_summary: str, subtitle: str, narration: str) -> str:
    visual = visual_summary or "원본 레퍼런스와 같은 화면 구도"
    line = subtitle or narration
    subtitle_note = f"자막은 '{line}' 문장이 읽히도록 원본과 같은 위치와 호흡으로 고정합니다." if line else "자막은 원본과 같은 위치와 호흡으로 고정합니다."
    return (
        f"{visual}을 기준으로 피사체 배치와 컷 길이를 맞춥니다. "
        f"{subtitle_note} "
        "새 장면을 추가하지 말고, 사용자 입력으로 치환된 소재만 화면 안에서 바꿔 촬영하세요."
    )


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
