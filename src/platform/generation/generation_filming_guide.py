from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("BukaeWorker")


def build_filming_guide(
    *,
    context: dict[str, Any],
    validation_context: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
) -> dict[str, Any]:
    project_brief = dict(context.get("projectBrief") or {})
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    fact_sheet = dict(context.get("productFactSheet") or {})
    product_name = _string_value(fact_sheet.get("product_name"), "상품")
    target_duration_sec = _safe_int(fact_sheet.get("target_duration_sec"), default=30)
    source_total_cuts = max(1, int(validation_context.get("total_cuts") or 6))
    total_cuts = 4 if _is_product_promotion_context(context=context, strategy_context=strategy_context) else source_total_cuts
    cps = max(0.1, float(validation_context.get("cps") or 4.5))
    silence_ratio = min(0.95, max(0.0, float(validation_context.get("silence_ratio") or 0.15)))
    face_appears_in_video = bool(validation_context.get("face_appears_in_video"))
    silent_scene_count = max(0, round(total_cuts * silence_ratio))
    benchmark_scenes = list(benchmark_breakdown.get("scenes") or [])
    hook_direction = _string_value(
        project_brief.get("hook_direction"),
        benchmark_profile.get("hook_summary") or "문제 제기형",
    )
    core_message = _string_value(
        project_brief.get("core_message"),
        strategy_context.get("core_message_hint") or f"{product_name} 핵심 메시지",
    )
    cta_direction = _string_value(
        strategy_context.get("cta"),
        project_brief.get("cta_direction") or "상세페이지 클릭 유도",
    )
    storyboard_plan = list(project_brief.get("storyboard_rewrite_plan") or [])
    filming_guide_blueprint = dict(project_brief.get("filming_guide_blueprint") or {})
    script_blueprint = dict(project_brief.get("script_blueprint") or {})
    message_ladder = dict(script_blueprint.get("message_ladder") or {})
    retention_devices = _normalize_string_list(filming_guide_blueprint.get("retention_devices"))
    performance_notes = _normalize_string_list(filming_guide_blueprint.get("performance_notes"))
    subtitle_keywords = _normalize_string_list(script_blueprint.get("subtitle_keywords"))
    proof_bridge_lines = _normalize_string_list(script_blueprint.get("proof_bridge_lines"))
    cta_close_variants = _normalize_string_list(script_blueprint.get("cta_close_variants"))
    tone_anchors = _normalize_string_list(script_blueprint.get("tone_anchors"))
    execution_guardrails = _normalize_string_list(
        filming_guide_blueprint.get("execution_guardrails")
        or script_blueprint.get("execution_guardrails")
    )
    scene_emphasis = dict(filming_guide_blueprint.get("scene_emphasis") or {})
    execution_contract = list(
        filming_guide_blueprint.get("execution_contract")
        or script_blueprint.get("execution_contract")
        or []
    )

    scenes = []
    if storyboard_plan:
        script_outline = list(script_blueprint.get("beat_script_outline") or [])
        original_storyboard_count = len(storyboard_plan)
        original_script_outline_count = len(script_outline)
        storyboard_plan, script_outline = _fit_storyboard_assets_to_cut_count(
            storyboard_plan=storyboard_plan,
            script_outline=script_outline,
            target_cut_count=total_cuts,
        )
        logger.info(
            "[GenerationGuide] storyboard cut count fit: benchmark_total_cuts=%s "
            "storyboard_count=%s->%s script_outline_count=%s->%s",
            source_total_cuts,
            original_storyboard_count,
            len(storyboard_plan),
            original_script_outline_count,
            len(script_outline),
        )
    beat_count = len(storyboard_plan) if storyboard_plan else total_cuts
    durations = _build_scene_durations(max(1, beat_count), target_duration_sec)
    if storyboard_plan:
        for index, duration_sec in enumerate(durations, start=1):
            beat = storyboard_plan[index - 1] if index - 1 < len(storyboard_plan) else {}
            beat_id = _string_value(beat.get("beat_id"), f"beat_{index}")
            role = _storyboard_scene_role(beat=beat, beat_id=beat_id, index=index, total=beat_count)
            reference_scene = benchmark_scenes[index - 1] if index - 1 < len(benchmark_scenes) else {}
            script_item = script_outline[index - 1] if index - 1 < len(script_outline) else {}
            narration = _string_value(
                script_item.get("spoken_intent"),
                _string_value(beat.get("spoken_intent"), core_message),
            )
            subtitle_text = _string_value(
                script_item.get("subtitle_intent"),
                _string_value(beat.get("subtitle_intent"), core_message),
            )
            scenes.append(
                {
                    "scene_number": index,
                    "beat_id": beat_id,
                    "scene_role": role,
                    "role_purpose": _scene_role_purpose(role),
                    "time_range": _format_time_range(sum(durations[: index - 1]), sum(durations[:index])),
                    "duration_sec": duration_sec,
                    "shot_type": _scene_shot_type(role, benchmark_dna),
                    "camera_action": _scene_camera_action(role, benchmark_dna),
                    "subject": _string_value(
                        beat.get("visual_intent"),
                        _scene_subject(role, product_name, face_appears_in_video),
                    ),
                    "narration": narration,
                    "subtitle_text": subtitle_text,
                    "transition": _string_value(beat.get("transition_rule"), "hard_cut" if role != "cta" else "hold"),
                    "reference_dimensions": list(beat.get("reference_dimensions") or []),
                    "proof_insertion": _string_value(beat.get("proof_insertion"), ""),
                    "must_show": _normalize_string_list(beat.get("must_show")),
                    "must_say": _normalize_string_list(beat.get("must_say")),
                    "emotion_target": _string_value(beat.get("emotion_target"), ""),
                    "retention_trigger": _string_value(beat.get("retention_trigger"), ""),
                    "proof_requirement": _string_value(beat.get("proof_requirement"), ""),
                    "forbidden_moves": _normalize_string_list(beat.get("forbidden_moves")),
                    "line_budget_chars": _safe_int(beat.get("line_budget_chars"), default=None),
                    "subtitle_budget_chars": _safe_int(beat.get("subtitle_budget_chars"), default=None),
                    "scene_emphasis": _scene_emphasis_for_role(role, scene_emphasis, retention_devices),
                    "planning_rationale": _string_value(
                        beat.get("planning_rationale"),
                        _scene_planning_rationale(role=role, strategy_context=strategy_context),
                    ),
                    "reference_mapping": _string_value(
                        beat.get("reference_mapping"),
                        _scene_reference_mapping(role=role, benchmark_profile=benchmark_profile),
                    ),
                    "director_note": _string_value(
                        beat.get("beat_goal"),
                        _scene_director_note(
                            role=role,
                            hook_direction=hook_direction,
                            reference_scene=reference_scene,
                            strategy_context=strategy_context,
                            face_appears_in_video=face_appears_in_video,
                            cps=cps,
                        ),
                    ),
                }
            )
    else:
        for index, duration_sec in enumerate(durations, start=1):
            role = _scene_role(index=index, total=total_cuts)
            reference_scene = benchmark_scenes[index - 1] if index - 1 < len(benchmark_scenes) else {}
            narration = _build_scene_narration(
                role=role,
                index=index,
                total=total_cuts,
                product_name=product_name,
                core_message=core_message,
                cta_direction=cta_direction,
                fact_sheet=fact_sheet,
                silent=index > total_cuts - silent_scene_count,
            )
            subtitle_text = _build_scene_subtitle(
                role=role,
                product_name=product_name,
                core_message=core_message,
                fact_sheet=fact_sheet,
                silent=not narration,
            )
            scenes.append(
                {
                    "scene_number": index,
                    "beat_id": f"beat_{index}_{role}",
                    "scene_role": role,
                    "role_purpose": _scene_role_purpose(role),
                    "time_range": _format_time_range(sum(durations[: index - 1]), sum(durations[:index])),
                    "duration_sec": duration_sec,
                    "shot_type": _scene_shot_type(role, benchmark_dna),
                    "camera_action": _scene_camera_action(role, benchmark_dna),
                    "subject": _scene_subject(role, product_name, face_appears_in_video),
                    "narration": narration,
                    "subtitle_text": subtitle_text,
                    "transition": "hard_cut" if role != "cta" else "hold",
                    "reference_dimensions": [role] if role in {"hook", "proof", "cta"} else [],
                    "proof_insertion": _first_list_item(fact_sheet.get("proof_points")) if role == "proof" else "",
                    "must_show": _build_default_scene_must_show(role, product_name, fact_sheet),
                    "must_say": _build_default_scene_must_say(
                        role,
                        hook_direction,
                        core_message,
                        cta_direction,
                        fact_sheet,
                    ),
                    "emotion_target": _default_scene_emotion(role),
                    "retention_trigger": _default_scene_retention(role),
                    "proof_requirement": _first_list_item(fact_sheet.get("proof_points")) if role == "proof" else "",
                    "forbidden_moves": _default_scene_forbidden_moves(role),
                    "line_budget_chars": _default_scene_line_budget(role, field_name="narration"),
                    "subtitle_budget_chars": _default_scene_line_budget(role, field_name="subtitle"),
                    "scene_emphasis": _scene_emphasis_for_role(role, scene_emphasis, retention_devices),
                    "planning_rationale": _scene_planning_rationale(role=role, strategy_context=strategy_context),
                    "reference_mapping": _scene_reference_mapping(role=role, benchmark_profile=benchmark_profile),
                    "director_note": _scene_director_note(
                        role=role,
                        hook_direction=hook_direction,
                        reference_scene=reference_scene,
                        strategy_context=strategy_context,
                        face_appears_in_video=face_appears_in_video,
                        cps=cps,
                    ),
                }
            )
    if _is_product_promotion_context(context=context, strategy_context=strategy_context):
        _ensure_product_promo_scene_role_coverage(scenes)
        _polish_product_promo_scene_contract(
            scenes=scenes,
            product_name=product_name,
            core_message=core_message,
            cta_direction=cta_direction,
            fact_sheet=fact_sheet,
            strategy_context=strategy_context,
            benchmark_profile=benchmark_profile,
        )
    else:
        _ensure_product_promo_scene_role_coverage(scenes)

    subtitle_density = _string_value(benchmark_profile.get("subtitle_density"), "medium")
    dominant_zone = _string_value(
        (
            ((context.get("analysisRawPayload") or {}).get("skeleton_data", {}) or {})
            .get("text_rhythm_metrics", {})
            .get("dominant_text_zone")
        ),
        "bottom",
    )
    subtitle_zone = {
        "top": "상단 안전영역 중심",
        "mid": "중앙 텍스트 포인트 최소 사용",
        "bottom": "하단 안전영역 중심",
    }.get(dominant_zone, "하단 안전영역 중심")

    return {
        "meta": {
            "target_duration_sec": target_duration_sec,
            "aspect_ratio": "9:16",
            "narration_type": "직접녹음" if face_appears_in_video else "AI_TTS",
        },
        "hook_strategy": hook_direction,
        "viral_point": _string_value(
            strategy_context.get("analysis_headline"),
            benchmark_profile.get("profile_summary") or "첫 3초 리듬 유지",
        ),
        "benchmark_rationale": (
            f"총 {total_cuts}컷, 목표 CPS {cps:.2f}, 침묵 비율 {silence_ratio:.2f}를 유지하면서 "
            f"{_string_value(benchmark_profile.get('edit_pace'), 'medium')} 템포를 재현합니다."
        ),
        "production_specs": {
            "target_cps": round(cps, 2),
            "target_silence_ratio": round(silence_ratio, 3),
            "recommended_cut_count": max(1, beat_count),
            "person_appears": face_appears_in_video,
        },
        "camera_guide": {
            "primary_angle": _string_value(
                filming_guide_blueprint.get("face_exposure"),
                "인물 중심 미디엄 샷" if face_appears_in_video else "제품/손 클로즈업 중심",
            ),
            "movement": _string_value(filming_guide_blueprint.get("camera_energy"), "빠른 하드컷과 짧은 슬라이드 무빙"),
            "face_instruction": (
                "벤치마크처럼 얼굴 반응 컷을 적절히 배치합니다."
                if face_appears_in_video
                else "얼굴/인물/표정 노출은 절대 금지하고 제품, 손, 텍스트만 사용합니다."
            ),
        },
        "layout_guide": {
            "subtitle_zone": subtitle_zone,
            "text_density": _string_value(
                filming_guide_blueprint.get("subtitle_system"),
                f"{subtitle_density} 밀도 기준으로 한 컷당 1문장 이내 유지",
            ),
        },
        "differentiation": {
            "inspired_from_reference": _string_value(
                benchmark_profile.get("profile_summary"),
                "벤치마크의 리듬과 구조",
            ),
            "unique_to_creator": _string_value(
                project_brief.get("tone_direction"),
                "현재 상품의 핵심 문제와 혜택을 기준으로 새로 작성",
            ),
            "target_audience": _string_value(
                project_brief.get("target_audience"),
                strategy_context.get("target_audience_hint") or "핵심 타겟 시청자",
            ),
            "core_message": core_message,
            "cta": cta_direction,
        },
        "delivery_strategy": {
            "visual_motif": _string_value(filming_guide_blueprint.get("visual_motif"), ""),
            "transition_motif": _string_value(filming_guide_blueprint.get("transition_motif"), ""),
            "retention_devices": retention_devices,
            "performance_notes": performance_notes,
            "scene_emphasis": scene_emphasis,
            "message_ladder": message_ladder,
            "subtitle_keywords": subtitle_keywords,
            "proof_bridge_lines": proof_bridge_lines,
            "cta_close_variants": cta_close_variants,
            "tone_anchors": tone_anchors,
            "execution_guardrails": execution_guardrails,
            "execution_contract": execution_contract,
        },
        "planning_blueprint": {
            "storyboard_rewrite_plan": storyboard_plan,
            "filming_guide_blueprint": filming_guide_blueprint,
            "script_blueprint": script_blueprint,
        },
        "scenes": scenes,
    }


def _fit_storyboard_assets_to_cut_count(
    *,
    storyboard_plan: list[Any],
    script_outline: list[Any],
    target_cut_count: int,
) -> tuple[list[Any], list[Any]]:
    target_count = max(1, int(target_cut_count or 1))
    if len(storyboard_plan) == target_count:
        return storyboard_plan, script_outline
    if len(storyboard_plan) < target_count:
        return _expand_storyboard_assets_to_cut_count(
            storyboard_plan=storyboard_plan,
            script_outline=script_outline,
            target_count=target_count,
        )

    last_index = len(storyboard_plan) - 1
    if target_count == 1:
        selected_indices = [0]
    else:
        selected_indices = [
            min(last_index, max(0, round(index * last_index / (target_count - 1))))
            for index in range(target_count)
        ]

    deduped_indices = []
    for index in selected_indices:
        if index not in deduped_indices:
            deduped_indices.append(index)
    candidate_index = 0
    while len(deduped_indices) < target_count and candidate_index <= last_index:
        if candidate_index not in deduped_indices:
            deduped_indices.append(candidate_index)
        candidate_index += 1
    deduped_indices = sorted(deduped_indices[:target_count])

    fitted_storyboard = [storyboard_plan[index] for index in deduped_indices]
    fitted_script_outline = [
        script_outline[index] if index < len(script_outline) else {}
        for index in deduped_indices
    ]
    return fitted_storyboard, fitted_script_outline


def _expand_storyboard_assets_to_cut_count(
    *,
    storyboard_plan: list[Any],
    script_outline: list[Any],
    target_count: int,
) -> tuple[list[Any], list[Any]]:
    if not storyboard_plan:
        return storyboard_plan, script_outline

    source_last_index = len(storyboard_plan) - 1
    fitted_storyboard = []
    fitted_script_outline = []
    for output_index in range(target_count):
        if target_count == 1:
            source_index = 0
        else:
            source_index = min(
                source_last_index,
                max(0, round(output_index * source_last_index / (target_count - 1))),
            )
        source_beat = _copy_mapping(storyboard_plan[source_index])
        source_script = _copy_mapping(script_outline[source_index]) if source_index < len(script_outline) else {}
        fitted_storyboard.append(_expanded_storyboard_beat(source_beat, output_index=output_index))
        fitted_script_outline.append(_expanded_script_outline_item(source_script, source_beat, output_index=output_index))
    return fitted_storyboard, fitted_script_outline


def _expanded_storyboard_beat(source_beat: dict[str, Any], *, output_index: int) -> dict[str, Any]:
    scene_number = output_index + 1
    expanded = dict(source_beat)
    original_beat_id = _string_value(source_beat.get("beat_id"), f"beat_{scene_number}")
    expanded["beat_id"] = f"{original_beat_id}_cut_{scene_number}"
    if output_index > 0 and output_index < 999:
        expanded["beat_goal"] = _string_value(
            source_beat.get("beat_goal"),
            "벤치마크 컷 수에 맞춘 보조 장면",
        )
    return expanded


def _expanded_script_outline_item(
    source_script: dict[str, Any],
    source_beat: dict[str, Any],
    *,
    output_index: int,
) -> dict[str, Any]:
    scene_number = output_index + 1
    expanded = dict(source_script)
    original_beat_id = _string_value(
        source_script.get("beat_id"),
        _string_value(source_beat.get("beat_id"), f"beat_{scene_number}"),
    )
    expanded["beat_id"] = f"{original_beat_id}_cut_{scene_number}"
    if not _string_value(expanded.get("spoken_intent"), ""):
        expanded["spoken_intent"] = _string_value(source_beat.get("spoken_intent"), "")
    if not _string_value(expanded.get("subtitle_intent"), ""):
        expanded["subtitle_intent"] = _string_value(source_beat.get("subtitle_intent"), "")
    return expanded


def _copy_mapping(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _build_scene_durations(total_cuts: int, target_duration_sec: int) -> list[float]:
    base = round(target_duration_sec / max(total_cuts, 1), 2)
    durations = [base for _ in range(total_cuts)]
    current_total = round(sum(durations), 2)
    durations[-1] = round(durations[-1] + (target_duration_sec - current_total), 2)
    return durations


def _is_product_promotion_context(*, context: dict[str, Any], strategy_context: dict[str, Any]) -> bool:
    category = _string_value(context.get("category"), "")
    video_type = _string_value(strategy_context.get("video_type"), "")
    return category == "PRODUCT_PROMOTION" or video_type == "상품홍보"


def _scene_role(*, index: int, total: int) -> str:
    if index == 1:
        return "hook"
    if index >= total:
        return "cta"
    if index <= max(2, total // 3):
        return "problem"
    if index <= max(3, (total * 2) // 3):
        return "demo"
    return "proof"


_SCENE_ROLE_ALIASES = {
    "hook": "hook",
    "opening": "hook",
    "problem": "problem",
    "context": "problem",
    "context_problem": "problem",
    "pain": "problem",
    "proof": "proof",
    "proof_story": "proof",
    "story": "proof",
    "demo": "demo",
    "demonstration": "demo",
    "evidence": "proof",
    "solution": "demo",
    "benefit": "demo",
    "payoff": "cta",
    "cta": "cta",
    "closing": "cta",
    "close": "cta",
    "conversion": "cta",
}


def _storyboard_scene_role(*, beat: dict[str, Any], beat_id: str, index: int, total: int) -> str:
    for key in ("scene_role", "role", "beat_role"):
        role = _normalize_scene_role(beat.get(key))
        if role:
            return role
    role = _normalize_scene_role(beat_id)
    if role:
        return role
    return _scene_role(index=index, total=total)


def _normalize_scene_role(value: Any) -> str:
    normalized = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not normalized:
        return ""
    if normalized in _SCENE_ROLE_ALIASES:
        return _SCENE_ROLE_ALIASES[normalized]
    for token in reversed([part for part in normalized.split("_") if part]):
        if token in _SCENE_ROLE_ALIASES:
            return _SCENE_ROLE_ALIASES[token]
    return ""


def _ensure_product_promo_scene_role_coverage(scenes: list[dict[str, Any]]) -> None:
    if len(scenes) < 4:
        return

    role_slots = [
        (0, "hook"),
        (1, "problem"),
        (min(2, len(scenes) - 2), "proof"),
        (len(scenes) - 1, "cta"),
    ]
    for scene_index, role in role_slots:
        scene = scenes[scene_index]
        scene["scene_role"] = role
        scene["role_purpose"] = _scene_role_purpose(role)


def _polish_product_promo_scene_contract(
    *,
    scenes: list[dict[str, Any]],
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_profile: dict[str, Any],
) -> None:
    canonical_roles = ["hook", "problem", "proof", "cta"]
    seen_subjects: set[str] = set()
    for index, scene in enumerate(scenes[:4]):
        role = canonical_roles[index]
        scene["scene_role"] = role
        scene["role_purpose"] = _scene_role_purpose(role)
        scene["reference_dimensions"] = [role if role != "problem" else "story"]
        scene["planning_rationale"] = _scene_planning_rationale(role=role, strategy_context=strategy_context)
        scene["reference_mapping"] = _scene_reference_mapping(role=role, benchmark_profile=benchmark_profile)
        subject = _string_value(scene.get("subject"), "")
        if (
            not subject
            or subject in seen_subjects
            or _product_promo_subject_is_role_misaligned(subject=subject, role=role)
            or _product_promo_subject_missing_role_anchor(
                subject=subject,
                role=role,
                fact_sheet=fact_sheet,
                strategy_context=strategy_context,
            )
            or role == "cta"
        ):
            scene["subject"] = _product_promo_scene_subject(
                role=role,
                product_name=product_name,
                core_message=core_message,
                cta_direction=cta_direction,
                fact_sheet=fact_sheet,
                strategy_context=strategy_context,
            )
        seen_subjects.add(_string_value(scene.get("subject"), ""))
        scene["must_show"] = _product_promo_scene_must_show(
            role=role,
            product_name=product_name,
            core_message=core_message,
            cta_direction=cta_direction,
            fact_sheet=fact_sheet,
            strategy_context=strategy_context,
        )
        scene["must_say"] = _product_promo_scene_must_say(
            role=role,
            product_name=product_name,
            core_message=core_message,
            cta_direction=cta_direction,
            fact_sheet=fact_sheet,
            strategy_context=strategy_context,
        )
        if role != "proof":
            scene["proof_insertion"] = ""
            scene["proof_requirement"] = ""
        narration = _string_value(scene.get("narration"), "")
        subtitle = _string_value(scene.get("subtitle_text"), "")
        if role == "cta" or _product_promo_text_is_role_misaligned(text=narration, role=role):
            scene["narration"] = _product_promo_scene_narration(
                role=role,
                product_name=product_name,
                core_message=core_message,
                cta_direction=cta_direction,
                fact_sheet=fact_sheet,
                strategy_context=strategy_context,
            )
            narration = _string_value(scene.get("narration"), "")
        if role == "cta" or _product_promo_text_is_role_misaligned(text=subtitle, role=role):
            scene["subtitle_text"] = _product_promo_scene_subtitle(
                role=role,
                product_name=product_name,
                core_message=core_message,
                cta_direction=cta_direction,
                fact_sheet=fact_sheet,
                strategy_context=strategy_context,
            )
            subtitle = _string_value(scene.get("subtitle_text"), "")
        if narration and subtitle and narration == subtitle:
            scene["subtitle_text"] = _build_scene_subtitle(
                role=role,
                product_name=product_name,
                core_message=core_message,
                fact_sheet=fact_sheet,
                silent=False,
            )
        line_budget = _default_scene_line_budget(role, field_name="narration")
        subtitle_budget = _default_scene_line_budget(role, field_name="subtitle")
        scene["line_budget_chars"] = line_budget
        scene["subtitle_budget_chars"] = subtitle_budget
        scene["narration"] = _budget_scene_text(scene.get("narration"), line_budget)
        scene["subtitle_text"] = _budget_scene_text(scene.get("subtitle_text"), subtitle_budget)
        scene["must_say"] = [
            _string_value(scene.get("subtitle_text"), _string_value(scene.get("narration"), ""))
        ]


def _product_promo_scene_subject(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> str:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(
        filled_slots.get("hook_point") or fact_sheet.get("core_problem"),
        "초반에 보여줄 문제/변화",
    )
    story_direction = _string_value(filled_slots.get("story_direction"), "문제 제기 후 해결")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        "실제 사용 장면",
    )
    if role == "hook":
        return f"{hook_point}가 한눈에 보이는 첫 화면 클로즈업"
    if role == "problem":
        return f"{product_name}을 기존 방식으로 소비할 때의 아쉬움과 {story_direction} 전환 장면"
    if role == "proof":
        return f"{proof_source}를 직접 보여주는 근거/시연 클로즈업"
    if role == "cta":
        return f"{cta_direction} 행동을 남기는 마지막 화면과 저장/공유 유도 자막"
    return core_message or f"{product_name} 상품홍보 장면"


def _product_promo_scene_narration(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> str:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(
        filled_slots.get("hook_point") or fact_sheet.get("core_problem"),
        "이 문제",
    )
    story_direction = _string_value(filled_slots.get("story_direction"), "문제 제기 후 해결")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        "실제 장면",
    )
    if role == "hook":
        return f"{hook_point}, 그냥 넘기면 손해입니다."
    if role == "problem":
        return f"매번 비슷하게 끝났다면, 이번에는 {story_direction} 흐름으로 보세요."
    if role == "proof":
        return f"핵심은 {core_message or product_name}. {proof_source}로 바로 보여줍니다."
    if role == "cta":
        return f"따라 해보고 싶다면 {cta_direction}."
    return core_message or product_name


def _product_promo_scene_subtitle(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> str:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(
        filled_slots.get("hook_point") or fact_sheet.get("core_problem"),
        "이 문제 아직 그대로?",
    )
    story_direction = _string_value(filled_slots.get("story_direction"), "문제 제기 후 해결")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        core_message,
    )
    if role == "hook":
        return hook_point
    if role == "problem":
        return story_direction
    if role == "proof":
        return proof_source or core_message or product_name
    if role == "cta":
        return cta_direction
    return core_message or product_name


def _product_promo_scene_must_show(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> list[str]:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(filled_slots.get("hook_point") or fact_sheet.get("core_problem"), "초반 문제")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        "실제 사용 장면",
    )
    if role == "hook":
        return [_budget_scene_text(hook_point, 18)]
    if role == "problem":
        return [_budget_scene_text(product_name, 18)]
    if role == "proof":
        return [_budget_scene_text(proof_source, 18)]
    if role == "cta":
        return [_budget_scene_text(cta_direction, 18)]
    return [_budget_scene_text(core_message or product_name, 18)]


def _product_promo_scene_must_say(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> list[str]:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(filled_slots.get("hook_point") or fact_sheet.get("core_problem"), "초반 문제")
    story_direction = _string_value(filled_slots.get("story_direction"), "문제 제기 후 해결")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        core_message or product_name,
    )
    if role == "hook":
        return [_budget_scene_text(hook_point, _default_scene_line_budget(role, field_name="subtitle"))]
    if role == "problem":
        return [_budget_scene_text(story_direction, _default_scene_line_budget(role, field_name="narration"))]
    if role == "proof":
        return [_budget_scene_text(proof_source or core_message, _default_scene_line_budget(role, field_name="subtitle"))]
    if role == "cta":
        return [_budget_scene_text(cta_direction, _default_scene_line_budget(role, field_name="subtitle"))]
    return [_budget_scene_text(core_message or product_name, 18)]


def _product_promo_subject_is_role_misaligned(*, subject: str, role: str) -> bool:
    normalized = str(subject or "").strip()
    if not normalized:
        return True
    proof_tokens = ("시연", "조리", "섞", "비교", "근거", "흡입", "사용 장면", "클로즈업")
    cta_tokens = ("저장", "공유", "구매", "문의", "댓글", "팔로우", "확인", "CTA", "행동")
    if role == "cta":
        return not any(token in normalized for token in cta_tokens)
    if role == "problem":
        return any(token in normalized for token in [*cta_tokens, *proof_tokens])
    if role == "proof":
        return any(token in normalized for token in cta_tokens)
    if role == "hook":
        return False
    return any(token in normalized for token in proof_tokens)


def _product_promo_subject_missing_role_anchor(
    *,
    subject: str,
    role: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> bool:
    if role != "proof":
        return False
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        "",
    )
    if not proof_source:
        return False
    return proof_source not in str(subject or "")


def _product_promo_text_is_role_misaligned(*, text: str, role: str) -> bool:
    normalized = str(text or "").strip()
    if not normalized:
        return True
    cta_tokens = ("저장", "공유", "구매", "문의", "댓글", "팔로우", "확인")
    proof_tokens = ("보여", "시연", "근거", "증명", "비교", "섞", "완성", "흡입")
    if role == "cta":
        return not any(token in normalized for token in cta_tokens)
    if role in {"hook", "problem"}:
        return any(token in normalized for token in cta_tokens)
    if role == "proof":
        return any(token in normalized for token in cta_tokens) and not any(token in normalized for token in proof_tokens)
    return False


def _budget_scene_text(value: Any, budget: int) -> str:
    text = _string_value(value, "")
    if not text or budget <= 0 or len(text) <= budget:
        return text
    for separator in (" / ", ". ", " - ", " 그리고 ", " 하지만 "):
        if separator in text:
            candidate = text.split(separator, 1)[0].strip()
            if candidate and len(candidate) <= budget:
                return candidate
    if budget <= 1:
        return text[:budget]
    return text[: budget - 1].rstrip() + "…"


def _scene_role_purpose(role: str) -> str:
    role = str(role or "").strip()
    if role == "hook":
        return "초반 이탈 방지와 가장 강한 포인트 제시"
    if role in {"problem", "context", "context_problem"}:
        return "상황 설명, 문제 제기, 공감 유도"
    if role in {"demo", "proof", "story", "proof_story"}:
        return "과정, 근거, 변화, 제품 장점 제시"
    if role in {"cta", "closing", "cta_closing"}:
        return "댓글, 팔로우, 구매, 저장 등 행동 유도와 메시지 마무리"
    return "레퍼런스 구조를 상품홍보 흐름에 맞게 연결"


def _scene_planning_rationale(*, role: str, strategy_context: dict[str, Any]) -> str:
    product_facts = dict(strategy_context.get("product_facts") or {})
    product_name = _string_value(product_facts.get("product_name"), "제품")
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(filled_slots.get("hook_point") or product_facts.get("core_problem"), "")
    story_direction = _string_value(filled_slots.get("story_direction"), "")
    core_message = _string_value(filled_slots.get("core_message") or product_facts.get("summary"), "")
    cta_goal = _string_value(filled_slots.get("cta_goal") or product_facts.get("cta_goal"), "")
    if role == "hook":
        return f"레퍼런스의 초반 정지 구조를 적용해 {product_name}의 첫 장면에 '{hook_point or '가장 강한 문제/변화'}'를 배치합니다."
    if role in {"problem", "context", "context_problem"}:
        return f"사용자 입력의 문제 맥락을 '{story_direction or '문제 제기 후 해결'}' 흐름으로 풀어 제품 사용 이유를 만듭니다."
    if role in {"demo", "proof", "story", "proof_story"}:
        return f"'{core_message or '핵심 메시지'}'가 주장으로 끝나지 않도록 실제 사용 장면이나 근거 컷으로 신뢰를 만듭니다."
    if role in {"cta", "closing", "cta_closing"}:
        return f"레퍼런스의 마무리 행동 유도 구조를 '{cta_goal or '하나의 CTA'}'로 좁혀 전환을 분명히 합니다."
    return "레퍼런스의 작동 원리를 현재 상품홍보 목적에 맞게 변환합니다."


def _scene_reference_mapping(*, role: str, benchmark_profile: dict[str, Any]) -> str:
    hook = _string_value(benchmark_profile.get("hook_summary"), "")
    structure = _string_value(benchmark_profile.get("structure_summary"), "")
    cta = _string_value(benchmark_profile.get("cta_summary"), "")
    if role == "hook":
        return hook or "레퍼런스의 초반 후킹 구조를 제품 변화/문제 제기로 변환"
    if role in {"problem", "context", "context_problem"}:
        return structure or "레퍼런스의 상황 제시 구조를 상품홍보 문제 제기로 변환"
    if role in {"demo", "proof", "story", "proof_story"}:
        return structure or "레퍼런스의 근거/전개 구조를 제품 사용 장면으로 변환"
    if role in {"cta", "closing", "cta_closing"}:
        return cta or "레퍼런스의 마무리 반응 유도 구조를 상품 CTA로 변환"
    return "레퍼런스 문구가 아니라 구조만 상품홍보 목적에 맞게 차용"


def _build_scene_narration(
    *,
    role: str,
    index: int,
    total: int,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    silent: bool,
) -> str:
    if silent:
        return ""
    product_problem = _string_value(fact_sheet.get("core_problem"), "불편")
    proof_point = _first_list_item(fact_sheet.get("proof_points")) or _string_value(
        fact_sheet.get("one_line_intro"),
        core_message,
    )
    if role == "hook":
        return f"{product_problem}, 아직도 그냥 참고 계신가요?"
    if role == "problem":
        return f"{product_name}는 이 문제를 짧고 분명하게 해결하는 데 초점을 둡니다."
    if role == "demo":
        return f"{core_message or product_name}를 화면에서 바로 이해되게 보여줍니다."
    if role == "proof":
        return f"{proof_point} 같은 근거를 한 컷씩 압축해 신뢰를 만듭니다."
    if index == total:
        return f"이제 {cta_direction}로 자연스럽게 이어가세요."
    return core_message


def _build_scene_subtitle(
    *,
    role: str,
    product_name: str,
    core_message: str,
    fact_sheet: dict[str, Any],
    silent: bool,
) -> str:
    if silent:
        return ""
    if role == "hook":
        return _string_value(fact_sheet.get("core_problem"), "이 문제 아직 그대로 두시나요?")
    if role == "demo":
        return core_message or f"{product_name} 핵심 장점"
    if role == "proof":
        return _first_list_item(fact_sheet.get("proof_points")) or "핵심 근거 한 줄"
    if role == "cta":
        return _string_value(fact_sheet.get("cta_goal"), "지금 확인하기")
    return product_name


def _scene_shot_type(role: str, benchmark_dna: dict[str, Any]) -> str:
    if role == "hook":
        return "익스트림 클로즈업"
    if role == "cta":
        return "미디엄 샷"
    if _string_value(benchmark_dna.get("face_presence_model"), "") == "face-led":
        return "미디엄 클로즈업"
    return "클로즈업"


def _scene_camera_action(role: str, benchmark_dna: dict[str, Any]) -> str:
    if role == "hook":
        return "빠른 줌인"
    if role == "proof":
        return "고정샷 후 하드컷"
    if _string_value(benchmark_dna.get("edit_rhythm"), "").startswith("fast"):
        return "짧은 슬라이드 무빙"
    return "고정샷"


def _scene_subject(role: str, product_name: str, face_appears_in_video: bool) -> str:
    if face_appears_in_video and role in {"hook", "cta"}:
        return f"{product_name} 사용하는 인물"
    if role == "proof":
        return f"{product_name} 핵심 기능 클로즈업"
    return f"{product_name} 제품/손 디테일"


def _scene_emphasis_for_role(role: str, scene_emphasis: dict[str, Any], retention_devices: list[str]) -> str:
    explicit = _string_value(scene_emphasis.get(role), "")
    if explicit:
        return explicit
    if role == "hook" and retention_devices:
        return retention_devices[0]
    if role == "proof" and len(retention_devices) >= 2:
        return retention_devices[1]
    if role == "cta" and retention_devices:
        return retention_devices[-1]
    return ""


def _build_default_scene_must_show(role: str, product_name: str, fact_sheet: dict[str, Any]) -> list[str]:
    if role == "hook":
        return [_string_value(fact_sheet.get("core_problem"), "핵심 문제")]
    if role == "proof":
        return [_first_list_item(fact_sheet.get("proof_points")) or f"{product_name} proof"]
    if role == "cta":
        return [product_name, _string_value(fact_sheet.get("cta_goal"), "CTA")]
    return [product_name]


def _build_default_scene_must_say(
    role: str,
    hook_direction: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
) -> list[str]:
    if role == "hook":
        return [hook_direction]
    if role == "proof":
        return [_first_list_item(fact_sheet.get("proof_points")) or core_message]
    if role == "cta":
        return [cta_direction]
    return [core_message]


def _default_scene_emotion(role: str) -> str:
    return {
        "hook": "멈칫함",
        "problem": "공감",
        "demo": "이해",
        "proof": "신뢰",
        "cta": "즉시 행동",
    }.get(role, "이해")


def _default_scene_retention(role: str) -> str:
    return {
        "hook": "첫 문장 체류",
        "problem": "문제 공감",
        "demo": "해결 전환",
        "proof": "증거 납득",
        "cta": "행동 문장 고정",
    }.get(role, "리듬 유지")


def _default_scene_forbidden_moves(role: str) -> list[str]:
    return {
        "hook": ["길게 설명하지 않는다"],
        "problem": ["문제를 반복만 하지 않는다"],
        "demo": ["장점만 나열하지 않는다"],
        "proof": ["근거 없는 과장을 하지 않는다"],
        "cta": ["모호한 행동 유도로 닫지 않는다"],
    }.get(role, ["generic 문장으로 채우지 않는다"])


def _default_scene_line_budget(role: str, *, field_name: str) -> int:
    if field_name == "subtitle":
        return {"hook": 16, "problem": 18, "demo": 18, "proof": 14, "cta": 16}.get(role, 18)
    return {"hook": 34, "problem": 36, "demo": 38, "proof": 34, "cta": 30}.get(role, 36)


def _scene_director_note(
    *,
    role: str,
    hook_direction: str,
    reference_scene: dict[str, Any],
    strategy_context: dict[str, Any],
    face_appears_in_video: bool,
    cps: float,
) -> str:
    scene_point = _string_value(reference_scene.get("scene_point"), "")
    if role == "hook":
        return f"{hook_direction}을 첫 컷에서 명확히 보이게 하고 {cps:.1f} CPS 리듬을 넘기지 않습니다."
    if role == "proof":
        return scene_point or "근거 컷은 자막 한 줄과 기능 디테일을 동시에 보여줍니다."
    if role == "cta":
        return "마지막 컷은 행동 유도 문장을 크게 남기고 1초 이상 홀드합니다."
    if not face_appears_in_video:
        return "얼굴 대신 제품, 손, 텍스트 교차 컷으로만 리듬을 유지합니다."
    return _string_value(strategy_context.get("tone_rule"), "짧은 문장과 빠른 행동 단위로 장면을 설계합니다.")


def _format_time_range(start_sec: float, end_sec: float) -> str:
    return f"{_format_timestamp(start_sec)}~{_format_timestamp(end_sec)}"


def _format_timestamp(value: float) -> str:
    total = max(0.0, value)
    minutes = int(total // 60)
    seconds = total - (minutes * 60)
    return f"{minutes:02d}:{seconds:05.2f}"


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        _strip_internal_context_markers(str(item).strip())
        for item in value
        if item is not None and _strip_internal_context_markers(str(item).strip())
    ]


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


def _safe_int(value: Any, *, default: int | None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
