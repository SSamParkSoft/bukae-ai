"""
Temporal project activity에서 사용하는 실행 로직.
"""
from __future__ import annotations

import asyncio
import json
import os
from copy import deepcopy
from typing import Any

import ray

from src.agent.planning_schema import build_planning_state_payload
from src.platform.benchmark_fixture_library import (
    build_fixture_benchmark_analysis,
    is_fixture_benchmark_request,
)
from src.platform.generation_llm_engine import maybe_run_generation_quality_loop
from src.platform.planning_llm_engine import maybe_run_llm_planning_pipeline
from src.pipeline.analysis_quality import (
    build_benchmark_analysis_response,
    build_benchmark_dna_from_analysis,
    build_benchmark_profile,
    build_hook_signal_metrics,
    build_risk_report,
    build_scene_pacing_metrics,
    build_sequence_pattern_metrics,
    build_text_rhythm_metrics,
    build_voice_style_metrics,
    build_windowed_hook_metrics,
    infer_face_presence,
    summarize_analysis_evidence,
)
from src.pipeline.analysis_execution import run_analysis_tasks
from src.pipeline.downloader import download_video
from src.pipeline.sourcing_task import build_local_source_video_path
from src.utils.artifact_validation import (
    build_generation_strategy_context,
    build_generation_validation_context,
    validate_generated_outputs,
)
from src.utils.settings import settings


def build_benchmark_analysis(context: dict[str, Any]) -> dict[str, Any]:
    project_id = _string_value(context.get("projectId"), "project")
    benchmark_submission_id = _string_value(context.get("benchmarkSubmissionId"), project_id)
    source_url = _string_value(context.get("normalizedSourceUrl"), _string_value(context.get("sourceUrl"), ""))
    if not source_url:
        raise ValueError("benchmark source url is required")

    if is_fixture_benchmark_request(context):
        return build_fixture_benchmark_analysis(context)

    platform_type = _string_value(context.get("platformType"), "OTHER")
    requested_points = list(context.get("requestedReferencePoints") or [])
    local_video_path = build_local_source_video_path(benchmark_submission_id)

    try:
        download_video(source_url, local_video_path)
        _ensure_ray_initialized()

        from src.engine.vision.content_classifier import classify_content_category
        from src.pipeline.analysis_vision_task import run_vision_analysis
        from src.pipeline.analysis_audio_ocr_task import run_audio_ocr_analysis
        from src.pipeline.analysis_orchestrator import build_benchmark_breakdown

        vision_results, audio_ocr_results = run_analysis_tasks(
            benchmark_submission_id,
            local_video_path,
            run_vision_analysis,
            run_audio_ocr_analysis,
        )

        clip_result = _maybe_run_clip_classification(benchmark_submission_id, local_video_path)
        content_classification = classify_content_category(
            transcript_preview=str(audio_ocr_results.get("transcript_preview", "")),
            ocr_texts=list(audio_ocr_results.get("detected_texts", []) or []),
            clip_category=str(clip_result.get("clip_category", "미분류")),
            clip_confidence=float(clip_result.get("clip_confidence", 0.0) or 0.0),
        )

        gemini_vision_analysis = _build_gemini_fallback(
            content_classification=content_classification,
            platform_type=platform_type,
            requested_points=requested_points,
        )

        cuts = list(vision_results.get("cuts", []) or [])
        speech_intervals = list(audio_ocr_results.get("speech_intervals", []) or [])
        detected_texts = list(audio_ocr_results.get("detected_texts", []) or [])
        face_appears_in_video, face_presence = infer_face_presence(vision_results)
        scene_pacing_metrics = build_scene_pacing_metrics(cuts)
        sequence_pattern_metrics = build_sequence_pattern_metrics(cuts)
        hook_signal_metrics = build_hook_signal_metrics(cuts, speech_intervals)
        text_rhythm_metrics = build_text_rhythm_metrics(
            detected_texts,
            top_ratio=float(audio_ocr_results.get("text_top_ratio", 0.0) or 0.0),
            mid_ratio=float(audio_ocr_results.get("text_mid_ratio", 0.0) or 0.0),
            bottom_ratio=float(audio_ocr_results.get("text_bottom_ratio", 0.0) or 0.0),
            total_detected_texts=int(audio_ocr_results.get("unique_detected_text_count", 0) or 0),
        )
        voice_style_metrics = build_voice_style_metrics(
            speech_intervals,
            cps=float(audio_ocr_results.get("cps", 0.0) or 0.0),
            silence_ratio=float(audio_ocr_results.get("silence_ratio", 1.0) or 1.0),
            avg_segment_duration_sec=float(audio_ocr_results.get("avg_segment_duration_sec", 0.0) or 0.0),
            voice_type=str(audio_ocr_results.get("voice_type", "unknown")),
        )
        windowed_hook_metrics = build_windowed_hook_metrics(cuts, speech_intervals, detected_texts)

        benchmark_profile = build_benchmark_profile(
            content_classification,
            scene_pacing_metrics,
            sequence_pattern_metrics,
            text_rhythm_metrics,
            voice_style_metrics,
            {
                **face_presence,
                "face_appears_in_video": face_appears_in_video,
            },
            gemini_vision_analysis=gemini_vision_analysis,
        )
        benchmark_dna = build_benchmark_dna_from_analysis(
            benchmark_profile=benchmark_profile,
            content_classification=content_classification,
            gemini_vision_analysis=gemini_vision_analysis,
            face_appears_in_video=face_appears_in_video,
        )
        risk_report = build_risk_report(
            benchmark_dna=benchmark_dna,
            gemini_vision_analysis=gemini_vision_analysis,
        )

        benchmark_breakdown = build_benchmark_breakdown(
            cuts=cuts,
            transcript_segments=list(audio_ocr_results.get("transcript_segments", []) or []),
            text_events=list(audio_ocr_results.get("text_events", []) or []),
            gemini_vision_result=gemini_vision_analysis,
            benchmark_profile=benchmark_profile,
            voice_style_metrics=voice_style_metrics,
        )

        skeleton_data = {
            "vision_metrics": vision_results,
            "audio_metrics": audio_ocr_results,
            "content_classification": content_classification,
            "benchmark_profile": benchmark_profile,
            "benchmark_dna": benchmark_dna,
            "benchmark_breakdown": benchmark_breakdown,
            "scene_pacing_metrics": scene_pacing_metrics,
            "sequence_pattern_metrics": sequence_pattern_metrics,
            "hook_signal_metrics": hook_signal_metrics,
            "windowed_hook_metrics": windowed_hook_metrics,
            "text_rhythm_metrics": text_rhythm_metrics,
            "voice_style_metrics": voice_style_metrics,
            "face_presence": {
                **face_presence,
                "face_appears_in_video": face_appears_in_video,
            },
            "gemini_vision_analysis": gemini_vision_analysis,
            "clip_classification": clip_result,
            "total_cuts": len(cuts),
        }
        analysis_evidence_summary = summarize_analysis_evidence(skeleton_data)
        generation_validation_context = build_generation_validation_context(
            total_cuts=len(cuts),
            cps=float(audio_ocr_results.get("cps", 0.0) or 0.0),
            silence_ratio=float(audio_ocr_results.get("silence_ratio", 1.0) or 1.0),
            face_appears_in_video=face_appears_in_video,
            video_type=str(content_classification.get("content_category", "미분류")),
        )

        analysis_raw_payload = {
            "source_url": source_url,
            "normalized_source_url": source_url,
            "platform_type": platform_type,
            "requested_reference_points": requested_points,
            "content_classification": content_classification,
            "analysis_evidence_summary": analysis_evidence_summary,
            "benchmark_breakdown": benchmark_breakdown,
            "generation_validation_context": generation_validation_context,
            "skeleton_data": skeleton_data,
        }
        analysis_response = build_benchmark_analysis_response(
            job_id=benchmark_submission_id,
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            risk_report=risk_report,
            analysis_raw_payload=analysis_raw_payload,
            breakdown_storage_key=f"projects/{project_id}/benchmarks/{benchmark_submission_id}/breakdown.json",
        )
        return {
            "analysisVersion": analysis_response["analysis_version"],
            "videoTypeGuess": analysis_response["video_type_guess"],
            "hookSummary": analysis_response["hook_summary"],
            "editPace": analysis_response["edit_pace"],
            "subtitleStyleSummary": analysis_response["subtitle_style_summary"],
            "narrationStyleSummary": analysis_response["narration_style_summary"],
            "persuasionStructureSummary": analysis_response["persuasion_structure_summary"],
            "targetAudienceGuess": analysis_response["target_audience_guess"],
            "adaptableElements": list(analysis_response.get("adaptable_elements") or []),
            "doNotCopyElements": list(analysis_response.get("do_not_copy_elements") or []),
            "benchmarkProfile": dict(analysis_response.get("benchmark_profile") or {}),
            "benchmarkDna": dict(analysis_response.get("benchmark_dna") or {}),
            "riskReport": {
                **dict(analysis_response.get("risk_report") or {}),
                "claim_risk_level": "low",
            },
            "analysisRawPayload": dict(analysis_response.get("analysis_raw_payload") or {}),
        }
    finally:
        if local_video_path and os.path.exists(local_video_path):
            try:
                os.remove(local_video_path)
            except OSError:
                pass


def build_planning_result(context: dict[str, Any], planning_mode: str, force_ready: bool = False) -> dict[str, Any]:
    state = _build_planning_bridge_state(context, planning_mode=planning_mode, force_ready=force_ready)
    return _render_planning_result(context, planning_mode=planning_mode, state=state)


async def build_planning_result_async(
    context: dict[str, Any],
    planning_mode: str,
    force_ready: bool = False,
) -> dict[str, Any]:
    state = _build_planning_bridge_state(context, planning_mode=planning_mode, force_ready=force_ready)
    llm_updates = await maybe_run_llm_planning_pipeline(state)
    if llm_updates:
        state = _merge_planning_state(state, llm_updates)
    return _render_planning_result(context, planning_mode=planning_mode, state=state)


def _render_planning_result(
    context: dict[str, Any],
    *,
    planning_mode: str,
    state: dict[str, Any],
) -> dict[str, Any]:
    payload = build_planning_state_payload(state)
    output = dict(payload.get("planning_output_payload") or {})
    planning_artifacts = dict(output.get("planning_artifacts") or {})
    project_brief = dict(output.get("updated_brief_draft") or {})
    adaptation_rules = dict(output.get("updated_adaptation_rules") or {})
    risk_report = dict(output.get("updated_risk_report") or {})

    if planning_artifacts:
        project_brief["winning_angle"] = dict(planning_artifacts.get("winning_angle") or {})
        project_brief["storyboard_rewrite_plan"] = list(planning_artifacts.get("storyboard_rewrite_plan") or [])
        project_brief["filming_guide_blueprint"] = dict(planning_artifacts.get("filming_guide_blueprint") or {})
        project_brief["script_blueprint"] = dict(planning_artifacts.get("script_blueprint") or {})
        project_brief["quality_scores"] = dict(planning_artifacts.get("quality_scores") or {})
        project_brief["approval_blockers"] = list(planning_artifacts.get("approval_blockers") or [])
        adaptation_rules["selection_policy"] = dict(planning_artifacts.get("selection_policy") or {})
        adaptation_rules["reference_dimension_cards"] = list(planning_artifacts.get("reference_dimension_cards") or [])
        adaptation_rules["evidence_pack"] = list(planning_artifacts.get("evidence_pack") or [])
        adaptation_rules["angle_scorecard"] = list(planning_artifacts.get("angle_scorecard") or [])
        risk_report["approval_blockers"] = list(planning_artifacts.get("approval_blockers") or [])
        risk_report["quality_scores"] = dict(planning_artifacts.get("quality_scores") or {})

    product_name = _string_value((context.get("productFactSheet") or {}).get("product_name"), "상품")
    planning_status = _string_value(output.get("planning_status"), "WAITING_FOR_USER")
    ready_for_approval = bool(output.get("ready_for_approval"))
    planning_summary = _string_value(output.get("planning_summary"), f"{product_name} planning 초안이 준비되었습니다.")
    planning_surface = _build_planning_surface(
        project_brief=project_brief,
        adaptation_rules=adaptation_rules,
        planning_artifacts=planning_artifacts,
        planning_summary=planning_summary,
        ready_for_approval=ready_for_approval,
    )

    return {
        "planningSessionId": context.get("planningSessionId"),
        "planningMode": planning_mode,
        "planningStatus": planning_status,
        "latestSummary": planning_summary,
        "candidateAngles": list(output.get("candidate_angles") or []),
        "decisionCards": list(output.get("decision_cards") or []),
        "clarifyingQuestions": list(output.get("clarifying_questions") or []),
        "planningArtifacts": planning_artifacts,
        "briefTitle": f"{product_name} 브리프",
        "projectBrief": project_brief,
        "adaptationRules": adaptation_rules,
        "riskReport": risk_report,
        "planningSummary": planning_summary,
        "readyForApproval": ready_for_approval,
        "sourceType": "planning_schema_bridge",
        "assistantMessage": _build_planning_assistant_message(planning_status, ready_for_approval, planning_summary),
        "planningSurface": planning_surface,
    }


def build_generation_result(context: dict[str, Any]) -> dict[str, Any]:
    return _render_generation_result(context)


async def build_generation_result_async(context: dict[str, Any]) -> dict[str, Any]:
    variant_candidates = _render_generation_variant_candidates(context)
    reviewed_candidates = await _review_generation_variant_candidates(context, variant_candidates)
    return _finalize_generation_variant_candidates(context, reviewed_candidates)


def _render_generation_result(context: dict[str, Any]) -> dict[str, Any]:
    variant_candidates = _render_generation_variant_candidates(context)
    return _finalize_generation_variant_candidates(context, variant_candidates)


def _render_generation_variant_candidates(context: dict[str, Any]) -> list[dict[str, Any]]:
    variant_specs = _build_generation_variant_specs(context)
    candidates: list[dict[str, Any]] = []
    for variant_spec in variant_specs:
        variant_context = _apply_generation_variant_profile(context, variant_spec)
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
                "overall_score": _generation_variant_default_score(int(variant_spec["priority"])),
            }
        )
    return candidates


async def _review_generation_variant_candidates(
    context: dict[str, Any],
    variant_candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not variant_candidates:
        return []

    job_id = _string_value(context.get("generationRequestId"), _string_value(context.get("projectId"), "generation"))
    tasks = []
    for candidate in variant_candidates:
        guide_content = dict(candidate.get("guide_content") or {})
        tasks.append(
            maybe_run_generation_quality_loop(
                job_id=f"{job_id}:{candidate['variant_id']}",
                filming_guide=dict(guide_content.get("filming_guide") or {}),
                script_markdown=str(candidate.get("script_content") or ""),
                generation_strategy_context=dict(guide_content.get("generation_strategy_context") or {}),
                validation_context=dict(guide_content.get("generation_validation_context") or {}),
            )
        )
    results = await asyncio.gather(*tasks)

    reviewed_candidates: list[dict[str, Any]] = []
    for candidate, (reviewed_guide, reviewed_script, quality_review) in zip(variant_candidates, results):
        reviewed_candidate = dict(candidate)
        guide_content = dict(reviewed_candidate.get("guide_content") or {})
        script_payload = _build_script_payload(reviewed_guide, reviewed_script)
        output_audit_report = _build_output_audit_report(
            filming_guide=reviewed_guide,
            script_payload=script_payload,
            generation_strategy_context=dict(guide_content.get("generation_strategy_context") or {}),
            validation_context=dict(guide_content.get("generation_validation_context") or {}),
        )
        guide_content["filming_guide"] = reviewed_guide
        guide_content["script_payload"] = script_payload
        guide_content["output_audit_report"] = output_audit_report
        reviewed_candidate["guide_content"] = guide_content
        reviewed_candidate["script_content"] = reviewed_script
        reviewed_candidate["quality_review"] = quality_review or {}
        reviewed_candidate["overall_score"] = _generation_variant_score(
            quality_review,
            reviewed_candidate["priority"],
            output_audit_report=output_audit_report,
        )
        reviewed_candidates.append(reviewed_candidate)
    return reviewed_candidates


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
    guide_content["generation_quality_review"] = dict(primary_candidate.get("quality_review") or {})
    guide_content["generation_scorecard"] = _build_variant_scorecard(primary_candidate)
    guide_content["production_surface"] = _build_generation_production_surface(primary_candidate)

    if len(ranked_candidates) > 1:
        variant_scorecards = [_build_variant_scorecard(candidate) for candidate in ranked_candidates]
        guide_content["variant_bundle"] = {
            "generation_mode": _string_value(context.get("generationMode"), "single"),
            "requested_variant_count": max(1, int(context.get("variantCount") or 1)),
            "selected_variant_id": primary_candidate["variant_id"],
            "comparison_summary": _build_variant_comparison_summary(ranked_candidates),
            "selected_variant_scorecard": _build_variant_scorecard(primary_candidate),
            "variant_scorecards": variant_scorecards,
            "variants": [
                {
                    "variant_id": candidate["variant_id"],
                    "title": candidate["title"],
                    "focus": candidate["focus"],
                    "priority": candidate["priority"],
                    "overall_score": round(float(candidate.get("overall_score", 0.0) or 0.0), 3),
                    "quality_review": dict(candidate.get("quality_review") or {}),
                    "scorecard": _build_variant_scorecard(candidate),
                    "output_audit_report": dict((candidate.get("guide_content") or {}).get("output_audit_report") or {}),
                    "production_surface": _build_generation_production_surface(candidate),
                    "filming_guide": dict((candidate.get("guide_content") or {}).get("filming_guide") or {}),
                    "script_payload": dict((candidate.get("guide_content") or {}).get("script_payload") or {}),
                    "script_markdown": str(candidate.get("script_content") or ""),
                }
                for candidate in ranked_candidates
            ],
        }

    return {
        "guideContent": guide_content,
        "scriptContent": str(primary_candidate.get("script_content") or ""),
    }


def _render_single_generation_result(context: dict[str, Any]) -> dict[str, Any]:
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    validation_context = dict(analysis_raw_payload.get("generation_validation_context") or {})
    if not validation_context:
        validation_context = _derive_generation_validation_context(context)

    benchmark_breakdown = dict(analysis_raw_payload.get("benchmark_breakdown") or {})
    analysis_evidence_summary = dict(analysis_raw_payload.get("analysis_evidence_summary") or {})
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    project_brief = dict(context.get("projectBrief") or {})
    adaptation_rules = dict(context.get("adaptationRules") or {})
    risk_report = dict(context.get("riskReport") or {})
    product_fact_sheet = dict(context.get("productFactSheet") or {})

    video_type = _video_type_label_from_context(context, validation_context)
    filled_slots = _build_filled_slots_from_context(context)
    strategy_context = build_generation_strategy_context(
        video_type=video_type,
        benchmark_profile=benchmark_profile,
        analysis_evidence_summary=analysis_evidence_summary,
        filled_slots=filled_slots,
        creative_brief=_to_legacy_creative_brief(project_brief, product_fact_sheet),
        creative_brief_review={},
        benchmark_dna=benchmark_dna,
        benchmark_breakdown=benchmark_breakdown,
        candidate_angles=[],
        product_facts=_to_generation_product_facts(product_fact_sheet),
        claim_safety_report=_to_claim_safety_report(risk_report),
        shot_strategy={},
        brand_persona={},
        session_memory={},
        long_term_memory={},
        person_identity_hint={},
    )
    strategy_context["selection_policy"] = dict(adaptation_rules.get("selection_policy") or {})
    strategy_context["reference_dimension_cards"] = list(adaptation_rules.get("reference_dimension_cards") or [])
    strategy_context["winning_angle"] = dict(project_brief.get("winning_angle") or {})
    strategy_context["evidence_pack"] = list(adaptation_rules.get("evidence_pack") or [])

    filming_guide = _build_filming_guide(
        context=context,
        validation_context=validation_context,
        strategy_context=strategy_context,
        benchmark_breakdown=benchmark_breakdown,
    )
    script_content = _build_script_markdown(filming_guide)
    script_payload = _build_script_payload(filming_guide, script_content)
    output_audit_report = _build_output_audit_report(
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
        "output_audit_report": output_audit_report,
        "generation_strategy_context": strategy_context,
        "generation_validation_context": validation_context,
    }
    guide_content["production_surface"] = _build_generation_production_surface(
        {
            "variant_id": "balanced",
            "title": "균형형",
            "focus": "reference-balanced",
            "priority": 1,
            "overall_score": output_audit_report.get("audit_score", 0.0),
            "quality_review": {},
            "guide_content": guide_content,
            "script_content": script_content,
        }
    )
    return {
        "guideContent": guide_content,
        "scriptContent": script_content,
    }


def _build_generation_variant_specs(context: dict[str, Any]) -> list[dict[str, Any]]:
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


def _prioritize_generation_variant(specs: list[dict[str, Any]], variant_id: str) -> list[dict[str, Any]]:
    prioritized = sorted(specs, key=lambda item: 0 if item["variant_id"] == variant_id else item["priority"])
    for index, spec in enumerate(prioritized, start=1):
        spec["priority"] = index
    return prioritized


def _apply_generation_variant_profile(context: dict[str, Any], variant_spec: dict[str, Any]) -> dict[str, Any]:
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
    hook_candidates = [str(item).strip() for item in script_blueprint.get("hook_line_candidates", []) if str(item).strip()]
    cta_variants = [str(item).strip() for item in script_blueprint.get("cta_variants", []) if str(item).strip()]
    proof_point = _first_list_item(product_fact_sheet.get("proof_points")) or _string_value(project_brief.get("core_message"), "")

    if variant_spec["variant_id"] == "hook_push":
        hook_line = hook_candidates[0] if hook_candidates else _string_value(project_brief.get("hook_direction"), "문제를 더 직접적으로 던진다")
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
                "subtitle_intent": _compact_variant_line(proof_point or _string_value(storyboard_plan[1].get("subtitle_intent"), "")),
                "proof_insertion": proof_point or _string_value(storyboard_plan[1].get("proof_insertion"), ""),
                "reference_dimensions": _dedupe([*(storyboard_plan[1].get("reference_dimensions") or []), "proof"]),
            }
        if len(script_outline) > 1:
            script_outline[1] = {
                **script_outline[1],
                "spoken_intent": proof_point or _string_value(script_outline[1].get("spoken_intent"), ""),
                "subtitle_intent": _compact_variant_line(proof_point or _string_value(script_outline[1].get("subtitle_intent"), "")),
            }
    elif variant_spec["variant_id"] == "cta_push":
        cta_line = cta_variants[0] if cta_variants else _build_direct_cta_line(_string_value(project_brief.get("cta_direction"), "지금 바로 확인하기"))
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


def _generation_variant_score(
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
        default_score = _generation_variant_default_score(priority)
        return round(max(0.0, min(1.0, (default_score * 0.7) + (audit_score * 0.3))), 3)
    return _generation_variant_default_score(priority)


def _generation_variant_default_score(priority: int) -> float:
    return round(max(0.55, 0.82 - ((max(priority, 1) - 1) * 0.03)), 3)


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


def _build_planning_bridge_state(
    context: dict[str, Any],
    *,
    planning_mode: str,
    force_ready: bool,
) -> dict[str, Any]:
    fact_sheet = dict(context.get("productFactSheet") or {})
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    risk_report = dict(context.get("benchmarkRiskReport") or {})
    intake_context = dict(context.get("intakeContext") or {})
    latest_brief = dict(context.get("latestBrief") or {})
    messages = list(context.get("messages") or [])
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    latest_generation_feedback = dict(context.get("latestGenerationFeedback") or {})
    revision_focus = _build_revision_focus(
        messages=messages,
        latest_generation_feedback=latest_generation_feedback,
        planning_mode=planning_mode,
    )

    product_name = _string_value(fact_sheet.get("product_name"), "")
    target_audience = _string_value(fact_sheet.get("target_customer"), "")
    core_message = _string_value(fact_sheet.get("one_line_intro"), "")
    product_problem = _string_value(fact_sheet.get("core_problem"), "")
    product_proof = _first_list_item(fact_sheet.get("proof_points"))
    cta_intent = _string_value(fact_sheet.get("cta_goal"), "")
    style_preference = _string_value(benchmark_profile.get("profile_summary"), "")

    project_brief = dict(latest_brief.get("project_brief") or {})
    filled_slots = {
        "product_name": product_name,
        "target_audience": target_audience or _string_value(project_brief.get("target_audience"), ""),
        "core_message": core_message or _string_value(project_brief.get("core_message"), ""),
        "product_problem": product_problem,
        "product_proof": product_proof,
        "cta_intent": cta_intent or _string_value(project_brief.get("cta_direction"), ""),
        "style_preference": style_preference or _string_value(project_brief.get("tone_direction"), ""),
        "face_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
        "narration_type": _string_value(fact_sheet.get("narration_style"), ""),
        "target_duration_sec": fact_sheet.get("target_duration_sec"),
        "product_url": _string_value(fact_sheet.get("product_url"), ""),
    }
    filled_slots = {key: value for key, value in filled_slots.items() if value not in (None, "")}

    candidate_angles = _build_candidate_angle_summaries(
        product_name=product_name,
        target_audience=target_audience,
        benchmark_profile=benchmark_profile,
        benchmark_dna=benchmark_dna,
        project_brief=project_brief,
        fact_sheet=fact_sheet,
        revision_focus=revision_focus,
    )

    required_slots = [
        "product_name",
        "target_audience",
        "core_message",
        "cta_intent",
    ]
    if not force_ready:
        required_slots.extend(["product_problem", "product_proof"])
    missing_slots = [slot for slot in required_slots if not filled_slots.get(slot)]
    open_decisions = [] if force_ready else _build_open_decisions(missing_slots)

    if planning_mode in {"revise", "refresh"} and _string_value(revision_focus.get("combined_note"), ""):
        project_brief["revision_note"] = _string_value(revision_focus.get("combined_note"), "")

    creative_brief = _to_legacy_creative_brief(project_brief, fact_sheet)
    product_info = {
        "category": _string_value(context.get("category"), "PRODUCT_PROMOTION"),
        "client_request": _string_value(intake_context.get("raw_input_summary"), core_message or product_problem),
        "reference_url": _string_value(fact_sheet.get("product_url"), ""),
        "user_id": None,
        "locale": "ko-KR",
        "timezone": "Asia/Seoul",
    }
    state = {
        "project_id": _string_value(context.get("projectId"), "project"),
        "planning_session_id": context.get("planningSessionId"),
        "planning_mode": planning_mode,
        "current_stage": _string_value(context.get("currentStep"), "PLANNING"),
        "video_type": _video_type_label_from_category(_string_value(context.get("category"), "")),
        "product_info": product_info,
        "product_facts": _to_generation_product_facts(fact_sheet),
        "reference_selection": _build_runtime_reference_selection(context),
        "creative_brief": creative_brief,
        "creative_brief_review": _build_creative_brief_review(
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            project_brief=project_brief,
            fact_sheet=fact_sheet,
            planning_mode=planning_mode,
            latest_generation_feedback=latest_generation_feedback,
            revision_focus=revision_focus,
        ),
        "benchmark_dna": benchmark_dna,
        "analysis_evidence_summary": dict(analysis_raw_payload.get("analysis_evidence_summary") or {}),
        "claim_safety_report": _to_claim_safety_report(risk_report),
        "latest_generation_feedback": latest_generation_feedback,
        "revision_focus": revision_focus,
        "skeleton_data": {
            **dict(analysis_raw_payload.get("skeleton_data") or {}),
            "benchmark_profile": benchmark_profile,
            "benchmark_breakdown": dict(analysis_raw_payload.get("benchmark_breakdown") or {}),
        },
        "filled_slots": filled_slots,
        "required_slots": [] if force_ready else required_slots,
        "candidate_angles": candidate_angles,
        "decision_cards": _build_decision_cards(open_decisions),
        "open_decisions": open_decisions,
        "current_question": None,
        "current_target_slots": [open_decisions[0]["slot"]] if open_decisions else [],
        "chat_history": messages,
        "ready_for_approval": force_ready and not missing_slots,
        "planning_status": "READY_FOR_APPROVAL" if force_ready and not missing_slots else None,
        "brief_review_feedback": _string_value(revision_focus.get("combined_note"), "") if planning_mode == "revise" else None,
    }
    return state


def _merge_planning_state(state: dict[str, Any], llm_updates: dict[str, Any]) -> dict[str, Any]:
    merged = dict(state)
    for key in ("candidate_angles", "planning_llm_artifacts"):
        if key in llm_updates:
            merged[key] = llm_updates[key]

    if "creative_brief_review" in llm_updates:
        merged["creative_brief_review"] = {
            **dict(state.get("creative_brief_review", {}) or {}),
            **dict(llm_updates.get("creative_brief_review", {}) or {}),
        }

    if "reference_selection" in llm_updates:
        merged["reference_selection"] = {
            **dict(state.get("reference_selection", {}) or {}),
            **dict(llm_updates.get("reference_selection", {}) or {}),
            }
    return merged


def _build_runtime_reference_selection(context: dict[str, Any]) -> dict[str, Any]:
    selected_dimensions = [
        str(item).strip() for item in list(context.get("selectedDimensions") or []) if str(item).strip()
    ]
    preferred_dimensions = [
        str(item).strip() for item in list(context.get("preferredDimensions") or []) if str(item).strip()
    ] or list(selected_dimensions)
    avoided_dimensions = [
        str(item).strip() for item in list(context.get("avoidedDimensions") or []) if str(item).strip()
    ]
    explicit_priorities = dict(context.get("dimensionPriorities") or {})
    explicit_strengths = dict(context.get("dimensionStrengths") or {})
    selection_notes = _string_value(context.get("selectionNotes"), "")
    return {
        "selected_dimensions": selected_dimensions,
        "selection_notes": selection_notes,
        "preferred_dimensions": [item for item in preferred_dimensions if item not in avoided_dimensions],
        "avoided_dimensions": [item for item in avoided_dimensions if item not in preferred_dimensions],
        "dimension_priorities": {
            str(key): int(value)
            for key, value in explicit_priorities.items()
            if str(key).strip() and _safe_int(value, default=None) is not None
        } or {dimension: index for index, dimension in enumerate(selected_dimensions, start=1)},
        "dimension_strengths": {
            str(key): _normalize_strength_label(value)
            for key, value in explicit_strengths.items()
            if str(key).strip()
        } or {
            dimension: ("high" if index <= 2 and "강하게" in selection_notes else "medium")
            for index, dimension in enumerate(selected_dimensions, start=1)
        },
        "selection_rationale_cards": list(context.get("selectionRationaleCards") or []),
    }


def _build_filming_guide(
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
    total_cuts = max(1, int(validation_context.get("total_cuts") or 6))
    cps = max(0.1, float(validation_context.get("cps") or 4.5))
    silence_ratio = min(0.95, max(0.0, float(validation_context.get("silence_ratio") or 0.15)))
    face_appears_in_video = bool(validation_context.get("face_appears_in_video"))
    silent_scene_count = max(0, round(total_cuts * silence_ratio))
    benchmark_scenes = list(benchmark_breakdown.get("scenes") or [])
    hook_direction = _string_value(project_brief.get("hook_direction"), benchmark_profile.get("hook_summary") or "문제 제기형")
    core_message = _string_value(project_brief.get("core_message"), strategy_context.get("core_message_hint") or f"{product_name} 핵심 메시지")
    cta_direction = _string_value(project_brief.get("cta_direction"), strategy_context.get("cta_hint") or "상세페이지 클릭 유도")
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
    execution_contract = list(filming_guide_blueprint.get("execution_contract") or script_blueprint.get("execution_contract") or [])

    scenes = []
    beat_count = len(storyboard_plan) if storyboard_plan else total_cuts
    durations = _build_scene_durations(max(1, beat_count), target_duration_sec)
    if storyboard_plan:
        script_outline = list(script_blueprint.get("beat_script_outline") or [])
        for index, duration_sec in enumerate(durations, start=1):
            beat = storyboard_plan[index - 1] if index - 1 < len(storyboard_plan) else {}
            beat_id = _string_value(beat.get("beat_id"), f"beat_{index}")
            role = beat_id.split("_")[-1]
            reference_scene = benchmark_scenes[index - 1] if index - 1 < len(benchmark_scenes) else {}
            script_item = script_outline[index - 1] if index - 1 < len(script_outline) else {}
            narration = _string_value(script_item.get("spoken_intent"), _string_value(beat.get("spoken_intent"), core_message))
            subtitle_text = _string_value(script_item.get("subtitle_intent"), _string_value(beat.get("subtitle_intent"), core_message))
            scenes.append(
                {
                    "scene_number": index,
                    "beat_id": beat_id,
                    "scene_role": role,
                    "time_range": _format_time_range(sum(durations[: index - 1]), sum(durations[:index])),
                    "duration_sec": duration_sec,
                    "shot_type": _scene_shot_type(role, benchmark_dna),
                    "camera_action": _scene_camera_action(role, benchmark_dna),
                    "subject": _string_value(beat.get("visual_intent"), _scene_subject(role, product_name, face_appears_in_video)),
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
                    "must_say": _build_default_scene_must_say(role, hook_direction, core_message, cta_direction, fact_sheet),
                    "emotion_target": _default_scene_emotion(role),
                    "retention_trigger": _default_scene_retention(role),
                    "proof_requirement": _first_list_item(fact_sheet.get("proof_points")) if role == "proof" else "",
                    "forbidden_moves": _default_scene_forbidden_moves(role),
                    "line_budget_chars": _default_scene_line_budget(role, field_name="narration"),
                    "subtitle_budget_chars": _default_scene_line_budget(role, field_name="subtitle"),
                    "scene_emphasis": _scene_emphasis_for_role(role, scene_emphasis, retention_devices),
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

    subtitle_density = _string_value(benchmark_profile.get("subtitle_density"), "medium")
    dominant_zone = _string_value(
        ((context.get("analysisRawPayload") or {}).get("skeleton_data", {}) or {}).get("text_rhythm_metrics", {}).get("dominant_text_zone"),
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
        "viral_point": _string_value(strategy_context.get("analysis_headline"), benchmark_profile.get("profile_summary") or "첫 3초 리듬 유지"),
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
            "inspired_from_reference": _string_value(benchmark_profile.get("profile_summary"), "벤치마크의 리듬과 구조"),
            "unique_to_creator": _string_value(project_brief.get("tone_direction"), "현재 상품의 핵심 문제와 혜택을 기준으로 새로 작성"),
            "target_audience": _string_value(project_brief.get("target_audience"), strategy_context.get("target_audience_hint") or "핵심 타겟 시청자"),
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


def _build_script_markdown(filming_guide: dict[str, Any]) -> str:
    rows = [
        "| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for scene in filming_guide.get("scenes", []) or []:
        rows.append(
            "| {time_range} | {subject} / {shot_type} | {subtitle} | {narration} | {note} |".format(
                time_range=_markdown_cell(scene.get("time_range")),
                subject=_markdown_cell(scene.get("subject")),
                shot_type=_markdown_cell(scene.get("shot_type")),
                subtitle=_markdown_cell(scene.get("subtitle_text")),
                narration=_markdown_cell(scene.get("narration") or "(무음/BGM)"),
                note=_markdown_cell(scene.get("director_note")),
            )
        )
    return "\n".join(rows)


def _build_script_payload(filming_guide: dict[str, Any], script_markdown: str) -> dict[str, Any]:
    scenes = list(filming_guide.get("scenes") or [])
    delivery_strategy = dict(filming_guide.get("delivery_strategy") or {})
    beats = [
        {
            "scene_number": int(scene.get("scene_number", 0) or 0),
            "beat_id": _string_value(scene.get("beat_id"), ""),
            "scene_role": _string_value(scene.get("scene_role"), ""),
            "time_range": _string_value(scene.get("time_range"), ""),
            "duration_sec": scene.get("duration_sec"),
            "subject": _string_value(scene.get("subject"), ""),
            "shot_type": _string_value(scene.get("shot_type"), ""),
            "camera_action": _string_value(scene.get("camera_action"), ""),
            "narration": _string_value(scene.get("narration"), ""),
            "subtitle_text": _string_value(scene.get("subtitle_text"), ""),
            "transition": _string_value(scene.get("transition"), ""),
            "reference_dimensions": list(scene.get("reference_dimensions") or []),
            "proof_insertion": _string_value(scene.get("proof_insertion"), ""),
            "must_show": list(scene.get("must_show") or []),
            "must_say": list(scene.get("must_say") or []),
            "emotion_target": _string_value(scene.get("emotion_target"), ""),
            "retention_trigger": _string_value(scene.get("retention_trigger"), ""),
            "proof_requirement": _string_value(scene.get("proof_requirement"), ""),
            "forbidden_moves": list(scene.get("forbidden_moves") or []),
            "line_budget_chars": scene.get("line_budget_chars"),
            "subtitle_budget_chars": scene.get("subtitle_budget_chars"),
            "scene_emphasis": _string_value(scene.get("scene_emphasis"), ""),
        }
        for scene in scenes
    ]
    narration_track = [
        {
            "scene_number": beat["scene_number"],
            "time_range": beat["time_range"],
            "text": beat["narration"],
        }
        for beat in beats
        if beat["narration"]
    ]
    subtitle_track = [
        {
            "scene_number": beat["scene_number"],
            "time_range": beat["time_range"],
            "text": beat["subtitle_text"],
        }
        for beat in beats
        if beat["subtitle_text"]
    ]
    return {
        "format_version": "scene_table.v1",
        "scene_count": len(beats),
        "hook_line": narration_track[0]["text"] if narration_track else "",
        "cta_line": narration_track[-1]["text"] if narration_track else "",
        "beats": beats,
        "narration_track": narration_track,
        "subtitle_track": subtitle_track,
        "delivery_strategy": delivery_strategy,
        "message_ladder": dict(delivery_strategy.get("message_ladder") or {}),
        "subtitle_keywords": list(delivery_strategy.get("subtitle_keywords") or []),
        "proof_bridge_lines": list(delivery_strategy.get("proof_bridge_lines") or []),
        "cta_close_variants": list(delivery_strategy.get("cta_close_variants") or []),
        "tone_anchors": list(delivery_strategy.get("tone_anchors") or []),
        "execution_guardrails": list(delivery_strategy.get("execution_guardrails") or []),
        "execution_contract": list(delivery_strategy.get("execution_contract") or []),
        "markdown_table": script_markdown,
    }


def _build_output_audit_report(
    *,
    filming_guide: dict[str, Any],
    script_payload: dict[str, Any],
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
) -> dict[str, Any]:
    beats = list(script_payload.get("beats") or [])
    rendered_text = "\n".join(
        [
            json.dumps(filming_guide, ensure_ascii=False),
            json.dumps(script_payload, ensure_ascii=False),
        ]
    )
    passed_checks: list[str] = []
    failed_checks: list[str] = []
    warnings: list[str] = []

    if any(_string_value(beat.get("scene_role"), "") == "hook" for beat in beats):
        passed_checks.append("hook_scene_present")
    else:
        failed_checks.append("hook_scene_missing")

    if any(_string_value(beat.get("scene_role"), "") == "cta" for beat in beats):
        passed_checks.append("cta_scene_present")
    else:
        failed_checks.append("cta_scene_missing")

    requires_proof = bool(
        (generation_strategy_context.get("selection_policy", {}) or {}).get("priority_dimensions")
        and "proof" in list((generation_strategy_context.get("selection_policy", {}) or {}).get("priority_dimensions") or [])
    ) or bool((generation_strategy_context.get("product_facts", {}) or {}).get("proof_points"))
    if requires_proof:
        proof_present = any(
            _string_value(beat.get("scene_role"), "") == "proof"
            or _string_value(beat.get("proof_insertion"), "")
            or _string_value(beat.get("proof_requirement"), "")
            for beat in beats
        )
        if proof_present:
            passed_checks.append("proof_scene_present")
        else:
            failed_checks.append("proof_scene_missing")

    must_show_missing = []
    must_say_missing = []
    budget_violations = []
    forbidden_violations = []
    for beat in beats:
        scene_number = int(beat.get("scene_number", 0) or 0)
        scene_text = " ".join(
            [
                _string_value(beat.get("subject"), ""),
                _string_value(beat.get("narration"), ""),
                _string_value(beat.get("subtitle_text"), ""),
            ]
        )
        for token in beat.get("must_show", []) or []:
            token_text = _string_value(token, "")
            if token_text and token_text not in scene_text:
                must_show_missing.append(f"{scene_number}:{token_text}")
        for token in beat.get("must_say", []) or []:
            token_text = _string_value(token, "")
            if token_text and token_text not in scene_text:
                must_say_missing.append(f"{scene_number}:{token_text}")
        line_budget = _safe_int(beat.get("line_budget_chars"), default=None)
        subtitle_budget = _safe_int(beat.get("subtitle_budget_chars"), default=None)
        if line_budget and len(_string_value(beat.get("narration"), "")) > line_budget:
            budget_violations.append(f"{scene_number}:narration")
        if subtitle_budget and len(_string_value(beat.get("subtitle_text"), "")) > subtitle_budget:
            budget_violations.append(f"{scene_number}:subtitle")
        for forbidden in beat.get("forbidden_moves", []) or []:
            forbidden_text = _string_value(forbidden, "")
            if forbidden_text and any(keyword in scene_text for keyword in _extract_audit_keywords(forbidden_text)):
                forbidden_violations.append(f"{scene_number}:{forbidden_text}")

    if must_show_missing:
        failed_checks.append("must_show_coverage")
        warnings.append(f"누락된 must_show: {', '.join(must_show_missing[:4])}")
    else:
        passed_checks.append("must_show_coverage")

    if must_say_missing:
        failed_checks.append("must_say_coverage")
        warnings.append(f"누락된 must_say: {', '.join(must_say_missing[:4])}")
    else:
        passed_checks.append("must_say_coverage")

    if budget_violations:
        failed_checks.append("line_budget")
        warnings.append(f"예산 초과 라인: {', '.join(budget_violations[:4])}")
    else:
        passed_checks.append("line_budget")

    if forbidden_violations:
        failed_checks.append("forbidden_moves")
        warnings.append(f"금지 규칙 위반 가능성: {', '.join(forbidden_violations[:4])}")
    else:
        passed_checks.append("forbidden_moves")

    product_facts = dict(generation_strategy_context.get("product_facts", {}) or {})
    fact_tokens = _dedupe(
        [
            _string_value(product_facts.get("product_name"), ""),
            _first_list_item(product_facts.get("primary_benefits")),
            _first_list_item(product_facts.get("proof_points")),
        ]
    )
    if any(token and token in rendered_text for token in fact_tokens):
        passed_checks.append("product_fact_surface")
    else:
        failed_checks.append("product_fact_surface")

    generic_risk_terms = ["좋아요", "한 번 써보세요", "추천합니다"]
    generic_hits = [term for term in generic_risk_terms if term and term in rendered_text]
    if generic_hits:
        warnings.append(f"generic phrase risk: {', '.join(generic_hits)}")

    total_checks = len(passed_checks) + len(failed_checks)
    audit_score = round(len(passed_checks) / max(1, total_checks), 3)
    return {
        "audit_score": audit_score,
        "passed_checks": passed_checks,
        "failed_checks": failed_checks,
        "warnings": warnings,
        "coverage": {
            "scene_count": len(beats),
            "required_cut_count": int(validation_context.get("total_cuts") or 0),
            "fact_tokens_checked": fact_tokens,
        },
    }


def _build_generation_production_surface(candidate: dict[str, Any]) -> dict[str, Any]:
    guide_content = dict(candidate.get("guide_content") or {})
    guide = dict(guide_content.get("filming_guide") or {})
    strategy_context = dict(guide_content.get("generation_strategy_context") or {})
    quality_review = dict(candidate.get("quality_review") or {})
    audit_report = dict(guide_content.get("output_audit_report") or {})
    scorecard = _build_variant_scorecard({**candidate, "guide_content": guide_content})
    return {
        "variant": {
            "variant_id": candidate.get("variant_id"),
            "title": candidate.get("title"),
            "focus": candidate.get("focus"),
            "overall_score": round(float(candidate.get("overall_score", 0.0) or 0.0), 3),
        },
        "selection_trace": {
            "priority_dimensions": list((strategy_context.get("selection_policy") or {}).get("priority_dimensions") or []),
            "winning_angle": _string_value((strategy_context.get("winning_angle") or {}).get("title"), ""),
        },
        "polish_trace": list(quality_review.get("polish_trace") or []),
        "quality_review": {
            "approved": bool(quality_review.get("approved", False)),
            "verdict": _string_value(quality_review.get("verdict"), ""),
            "repair_count": int(quality_review.get("repair_count", 0) or 0),
        },
        "output_audit": audit_report,
        "delivery_summary": {
            "visual_motif": _string_value((guide.get("delivery_strategy") or {}).get("visual_motif"), ""),
            "retention_devices": list((guide.get("delivery_strategy") or {}).get("retention_devices") or []),
            "execution_guardrails": list((guide.get("delivery_strategy") or {}).get("execution_guardrails") or []),
        },
        "scorecard_preview": {
            "audit_score": scorecard.get("audit_score"),
            "strengths": list(scorecard.get("strengths") or []),
            "weaknesses": list(scorecard.get("weaknesses") or []),
        },
    }


def _build_planning_surface(
    *,
    project_brief: dict[str, Any],
    adaptation_rules: dict[str, Any],
    planning_artifacts: dict[str, Any],
    planning_summary: str,
    ready_for_approval: bool,
) -> dict[str, Any]:
    selection_policy = dict(planning_artifacts.get("selection_policy") or adaptation_rules.get("selection_policy") or {})
    winning_angle = dict(planning_artifacts.get("winning_angle") or project_brief.get("winning_angle") or {})
    return {
        "summary": planning_summary,
        "ready_for_approval": ready_for_approval,
        "selection_profile": {
            "priority_dimensions": list(selection_policy.get("priority_dimensions") or []),
            "preferred_dimensions": list(selection_policy.get("preferred_dimensions") or []),
            "avoided_dimensions": list(selection_policy.get("avoided_dimensions") or []),
            "dimension_strengths": dict(selection_policy.get("dimension_strengths") or {}),
        },
        "winning_angle": {
            "title": _string_value(winning_angle.get("title"), ""),
            "summary": _string_value(winning_angle.get("summary"), ""),
        },
        "quality_gate": {
            "quality_scores": dict(planning_artifacts.get("quality_scores") or {}),
            "approval_blockers": list(planning_artifacts.get("approval_blockers") or []),
        },
        "planning_trace": dict(planning_artifacts.get("planning_trace") or {}),
    }


def _build_variant_scorecard(candidate: dict[str, Any]) -> dict[str, Any]:
    guide_content = dict(candidate.get("guide_content") or {})
    filming_guide = dict(guide_content.get("filming_guide") or {})
    strategy_context = dict(guide_content.get("generation_strategy_context") or {})
    quality_review = dict(candidate.get("quality_review") or {})
    output_audit_report = dict(guide_content.get("output_audit_report") or {})
    selection_policy = dict(strategy_context.get("selection_policy") or {})
    winning_angle = dict(strategy_context.get("winning_angle") or {})
    scenes = list(filming_guide.get("scenes") or [])
    metric_scores = {
        "benchmark_fit_score": int(quality_review.get("benchmark_fit_score", 0) or 0),
        "claim_safety_score": int(quality_review.get("claim_safety_score", 0) or 0),
        "shootability_score": int(quality_review.get("shootability_score", 0) or 0),
        "script_alignment_score": int(quality_review.get("script_alignment_score", 0) or 0),
        "cta_clarity_score": int(quality_review.get("cta_clarity_score", 0) or 0),
    }
    selected_reference_dimensions = _dedupe(
        [
            *[str(item).strip() for scene in scenes for item in scene.get("reference_dimensions", []) or [] if str(item).strip()],
            *[str(item).strip() for item in selection_policy.get("priority_dimensions", []) or [] if str(item).strip()],
        ]
    )
    proof_scene_count = sum(
        1 for scene in scenes
        if _string_value(scene.get("scene_role"), "") == "proof" or _string_value(scene.get("proof_insertion"), "")
    )
    strengths = _dedupe(
        [
            f"{candidate.get('focus')} 중심 전략이 분명합니다." if candidate.get("focus") else "",
            "레퍼런스 적합도가 높습니다." if metric_scores["benchmark_fit_score"] >= 4 else "",
            "촬영 지시가 비교적 선명합니다." if metric_scores["shootability_score"] >= 4 else "",
            "CTA가 명확합니다." if metric_scores["cta_clarity_score"] >= 4 else "",
            "proof가 앞쪽에 충분히 배치됐습니다." if proof_scene_count >= 1 and "proof" in selected_reference_dimensions else "",
        ]
    )[:4]
    weaknesses = _dedupe(
        [
            *[str(item).strip() for item in quality_review.get("corrective_actions", []) or [] if str(item).strip()],
            "레퍼런스 적합도 보강 필요" if 0 < metric_scores["benchmark_fit_score"] <= 2 else "",
            "촬영성 보강 필요" if 0 < metric_scores["shootability_score"] <= 2 else "",
            "CTA 선명도 보강 필요" if 0 < metric_scores["cta_clarity_score"] <= 2 else "",
        ]
    )[:4]
    return {
        "variant_id": candidate.get("variant_id"),
        "title": candidate.get("title"),
        "focus": candidate.get("focus"),
        "overall_score": round(float(candidate.get("overall_score", 0.0) or 0.0), 3),
        "audit_score": round(float(output_audit_report.get("audit_score", 0.0) or 0.0), 3),
        "approved": bool(quality_review.get("approved", False)),
        "verdict": _string_value(quality_review.get("verdict"), ""),
        "metric_scores": metric_scores,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "audit_summary": {
            "passed_checks": list(output_audit_report.get("passed_checks") or []),
            "failed_checks": list(output_audit_report.get("failed_checks") or []),
            "warnings": list(output_audit_report.get("warnings") or []),
        },
        "traceability": {
            "priority_dimensions": list(selection_policy.get("priority_dimensions") or []),
            "selected_reference_dimensions": selected_reference_dimensions,
            "winning_angle": _string_value(winning_angle.get("title"), ""),
            "hook_line": _string_value((scenes[0] if scenes else {}).get("narration"), ""),
            "cta_line": _string_value((scenes[-1] if scenes else {}).get("narration"), ""),
            "proof_scene_count": proof_scene_count,
        },
    }


def _build_variant_comparison_summary(ranked_candidates: list[dict[str, Any]]) -> str:
    if not ranked_candidates:
        return ""
    primary = ranked_candidates[0]
    primary_score = _build_variant_scorecard(primary)
    summary = (
        f"대표안은 {primary.get('title')}({primary.get('variant_id')})로, "
        f"{primary.get('focus')} 방향을 가장 안정적으로 살렸습니다."
    )
    weaknesses = list(primary_score.get("weaknesses") or [])
    if weaknesses:
        summary += f" 남은 보완 포인트는 {weaknesses[0]}입니다."
    if len(ranked_candidates) > 1:
        runner_up = ranked_candidates[1]
        summary += f" 차선안은 {runner_up.get('title')}({runner_up.get('variant_id')})였습니다."
    return summary


def _ensure_ray_initialized() -> None:
    if not ray.is_initialized():
        ray.init(ignore_reinit_error=True, num_gpus=settings.ray_num_gpus or None)


def _maybe_run_clip_classification(job_id: str, video_path: str) -> dict[str, Any]:
    try:
        from src.pipeline.analysis_lane_pool import get_analysis_lane_pool

        pool = get_analysis_lane_pool()
        return dict(pool.run_clip_classification(job_id, video_path, settings.gemini_vision_max_frames) or {})
    except Exception:
        return {}


def _build_gemini_fallback(
    *,
    content_classification: dict[str, Any],
    platform_type: str,
    requested_points: list[str],
) -> dict[str, Any]:
    content_category = _string_value(content_classification.get("content_category"), "미분류")
    estimated_audience = _string_value(content_classification.get("estimated_audience"), "")
    hook_strategy = {
        "INSTAGRAM": "문제 장면을 먼저 던지고 해결 컷으로 바로 전환",
        "YOUTUBE": "문제 제기 후 데모로 빠르게 진입",
        "TIKTOK": "사용 맥락을 먼저 보여주고 자막으로 문제를 보강",
    }.get(platform_type, "문제 제기 후 해결 장면으로 빠르게 이동")
    story_structure = "hook > problem > demo > proof > cta"
    if requested_points:
        story_structure = "hook > demo > proof > cta"

    return {
        "detected_content_type": content_category,
        "estimated_audience": estimated_audience,
        "hook_strategy": hook_strategy,
        "story_structure": story_structure,
        "visual_style": f"{platform_type.lower()} 기반 숏폼 편집 리듬",
        "editing_points": requested_points,
        "viral_elements": ["빠른 컷 전환", "짧은 자막 강조"],
    }


def _build_candidate_angle_summaries(
    *,
    product_name: str,
    target_audience: str,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    project_brief: dict[str, Any],
    fact_sheet: dict[str, Any],
    revision_focus: dict[str, Any] | None = None,
) -> list[str]:
    hook_model = _string_value(project_brief.get("hook_direction"), benchmark_dna.get("hook_model") or "문제 제기형 훅")
    proof_point = _first_list_item(fact_sheet.get("proof_points")) or _string_value(fact_sheet.get("one_line_intro"), "핵심 장점")
    product_problem = _string_value(fact_sheet.get("core_problem"), "고객의 불편")
    cta_goal = _string_value(fact_sheet.get("cta_goal"), "행동 유도")
    product_name = product_name or "상품"
    target_audience = target_audience or _string_value(benchmark_profile.get("target_audience_guess"), "핵심 타겟 시청자")
    candidates = [
        f"{hook_model}을 앞세워 {target_audience}이 겪는 '{product_problem}'를 먼저 보여준 뒤 {product_name} 해결 컷으로 전환",
        f"{product_name}의 '{proof_point}'를 첫 데모 컷에서 바로 드러내고 {cta_goal}로 연결",
        f"{_string_value(benchmark_profile.get('profile_summary'), '벤치마크 리듬')}을 유지하되 카피와 장면 문맥은 우리 제품에 맞게 재작성",
    ]
    revision_targets = _normalize_string_list((revision_focus or {}).get("carryover_targets"))
    if revision_targets:
        candidates.insert(
            0,
            f"직전 generation 검수에서 지적된 '{revision_targets[0]}'를 먼저 해소하면서도 레퍼런스 구조는 유지하는 보정형 angle",
        )
    return _dedupe(candidates)[:4]


def _build_open_decisions(missing_slots: list[str]) -> list[dict[str, Any]]:
    question_map = {
        "product_name": "상품명을 확정해야 훅과 자막을 실제 제품 기준으로 재작성할 수 있습니다.",
        "target_audience": "누구에게 꽂히는 영상인지 정해야 훅과 소구점이 선명해집니다.",
        "core_message": "영상 끝에 시청자가 기억해야 할 핵심 메시지가 필요합니다.",
        "cta_intent": "영상 마지막 행동 유도 방향을 정해야 CTA가 또렷해집니다.",
        "product_problem": "상품이 해결하는 핵심 불편이 있어야 공감형 훅을 설계할 수 있습니다.",
        "product_proof": "숫자, 기능, 후기 같은 근거가 있어야 데모와 proof 컷이 살아납니다.",
    }
    return [
        {
            "slot": slot,
            "question": question_map.get(slot, f"{slot} 결정을 내려야 합니다."),
            "reason": question_map.get(slot, f"{slot} 결정을 내려야 합니다."),
            "priority": index + 1,
        }
        for index, slot in enumerate(missing_slots)
    ]


def _build_decision_cards(open_decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cards = []
    for item in open_decisions[:4]:
        slot = _string_value(item.get("slot"), "planning")
        reason = _string_value(item.get("reason"), f"{slot} 결정 필요")
        cards.append(
            {
                "decision_id": f"decision:{slot}",
                "slot": slot,
                "goal": reason,
                "why_needed": reason,
                "status": "needs_input",
            }
        )
    return cards


def _build_creative_brief_review(
    *,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    project_brief: dict[str, Any],
    fact_sheet: dict[str, Any],
    planning_mode: str,
    latest_generation_feedback: dict[str, Any] | None = None,
    revision_focus: dict[str, Any] | None = None,
) -> dict[str, Any]:
    latest_generation_feedback = latest_generation_feedback or {}
    revision_focus = revision_focus or {}
    generation_quality_review = dict(latest_generation_feedback.get("generation_quality_review") or {})
    selected_variant_summary = dict(latest_generation_feedback.get("selected_variant_summary") or {})
    corrective_actions = _normalize_string_list(generation_quality_review.get("corrective_actions"))
    risk_flags = _normalize_string_list(generation_quality_review.get("risk_flags"))
    reviewer_verdict = _string_value(generation_quality_review.get("verdict"), "")
    selected_variant_focus = _string_value(selected_variant_summary.get("focus"), "")
    proposed_summary = ""
    if planning_mode == "revise" and reviewer_verdict:
        proposed_summary = f"직전 generation reviewer verdict를 반영해 '{reviewer_verdict}' 보완 방향으로 수정합니다."
    elif planning_mode == "revise":
        proposed_summary = "기존 브리프를 기준으로 수정 포인트를 반영했습니다."

    return {
        "audience_frame": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
        "core_promise": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "hook_line": _string_value(project_brief.get("hook_direction"), benchmark_dna.get("hook_model") or ""),
        "final_angle": _string_value(project_brief.get("hook_direction"), benchmark_profile.get("hook_summary") or ""),
        "tone_direction": _string_value(project_brief.get("tone_direction"), benchmark_profile.get("profile_summary") or ""),
        "shot_focus": _string_value(benchmark_dna.get("proof_style"), benchmark_profile.get("subtitle_style_summary") or ""),
        "must_keep_signals": _dedupe(
            [
                _string_value(benchmark_dna.get("edit_rhythm"), ""),
                "문제-해결 구조 유지",
                selected_variant_focus,
            ]
        ),
        "differentiation_note": (
            f"{selected_variant_focus} 쪽 강점은 유지하되 카피와 제품 맥락은 현재 프로젝트 기준으로 다시 작성"
            if selected_variant_focus
            else "카피와 제품 맥락은 현재 프로젝트 기준으로 다시 작성"
        ),
        "proposed_summary": proposed_summary,
        "risk_checks": _dedupe(
            [
                *([item for item in (project_brief.get("risk_memo") or [])[:3]] if isinstance(project_brief.get("risk_memo"), list) else []),
                *corrective_actions[:3],
                *risk_flags[:2],
            ]
        ),
        "reviewer_verdict": reviewer_verdict,
        "reviewer_corrective_actions": corrective_actions[:4],
        "selected_variant_focus": selected_variant_focus,
        "revision_focus_summary": _string_value(revision_focus.get("summary"), ""),
    }


def _to_legacy_creative_brief(project_brief: dict[str, Any], fact_sheet: dict[str, Any]) -> dict[str, Any]:
    return {
        "product_name": _string_value(fact_sheet.get("product_name"), ""),
        "product_url": _string_value(fact_sheet.get("product_url"), ""),
        "target_audience": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
        "core_message": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "hook_model": _string_value(project_brief.get("hook_direction"), ""),
        "style_preference": _string_value(project_brief.get("tone_direction"), ""),
        "cta_intent": _string_value(project_brief.get("cta_direction"), fact_sheet.get("cta_goal") or ""),
        "product_problem": _string_value(fact_sheet.get("core_problem"), ""),
        "product_proof": _first_list_item(fact_sheet.get("proof_points")),
        "face_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
        "narration_type": _string_value(fact_sheet.get("narration_style"), ""),
        "target_duration_sec": fact_sheet.get("target_duration_sec"),
    }


def _to_generation_product_facts(fact_sheet: dict[str, Any]) -> dict[str, Any]:
    return {
        "product_name": _string_value(fact_sheet.get("product_name"), ""),
        "reference_url": _string_value(fact_sheet.get("product_url"), ""),
        "summary": _string_value(fact_sheet.get("one_line_intro"), ""),
        "problem_statement": _string_value(fact_sheet.get("core_problem"), ""),
        "primary_benefits": _normalize_string_list(fact_sheet.get("core_benefits")),
        "proof_points": _normalize_string_list(fact_sheet.get("proof_points")),
        "price_points": [_string_value(fact_sheet.get("price_or_offer"), "")] if fact_sheet.get("price_or_offer") else [],
        "target_audience_hint": _string_value(fact_sheet.get("target_customer"), ""),
        "cta_goal": _string_value(fact_sheet.get("cta_goal"), ""),
    }


def _to_claim_safety_report(risk_report: dict[str, Any]) -> dict[str, Any]:
    claim_items = [
        _string_value(item.get("description"), "")
        for item in list(risk_report.get("risk_items") or [])
        if _string_value(item.get("type"), "") == "claim_risk" and _string_value(item.get("description"), "")
    ]
    return {
        "risk_level": _string_value(risk_report.get("claim_risk_level"), "low"),
        "risky_claims": claim_items,
        "safe_usage_instruction": _string_value(
            (risk_report.get("safe_borrowing_rules") or [""])[0] if isinstance(risk_report.get("safe_borrowing_rules"), list) else "",
            "",
        ),
    }


def _build_filled_slots_from_context(context: dict[str, Any]) -> dict[str, Any]:
    fact_sheet = dict(context.get("productFactSheet") or {})
    project_brief = dict(context.get("projectBrief") or {})
    slots = {
        "product_name": _string_value(fact_sheet.get("product_name"), ""),
        "target_audience": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
        "core_message": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "cta_intent": _string_value(project_brief.get("cta_direction"), fact_sheet.get("cta_goal") or ""),
        "style_preference": _string_value(project_brief.get("tone_direction"), ""),
    }
    return {key: value for key, value in slots.items() if value}


def _derive_generation_validation_context(context: dict[str, Any]) -> dict[str, Any]:
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    total_cuts = 6 if _string_value(benchmark_profile.get("edit_pace"), "medium") == "fast" else 5
    cps = 5.0 if _string_value(benchmark_profile.get("narration_mode"), "voiceover") == "voiceover" else 3.5
    silence_ratio = 0.12 if _string_value(benchmark_profile.get("narration_mode"), "voiceover") == "voiceover" else 0.25
    face_appears_in_video = _string_value(benchmark_dna.get("face_presence_model"), "") == "face-led"
    return build_generation_validation_context(
        total_cuts=total_cuts,
        cps=cps,
        silence_ratio=silence_ratio,
        face_appears_in_video=face_appears_in_video,
        video_type=_video_type_label_from_context(context, {}),
    )


def _video_type_label_from_context(context: dict[str, Any], validation_context: dict[str, Any]) -> str:
    category = _video_type_label_from_category(_string_value(context.get("category"), ""))
    if category != "미분류":
        return category
    validation_video_type = _string_value(validation_context.get("video_type"), "")
    if validation_video_type:
        return validation_video_type
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    raw = _string_value(benchmark_profile.get("content_category"), "")
    return raw or "미분류"


def _video_type_label_from_category(raw_category: str) -> str:
    mapping = {
        "PRODUCT_PROMOTION": "상품홍보",
        "REVIEW": "후기리뷰",
        "TUTORIAL": "정보튜토리얼",
        "VLOG": "일상브이로그",
        "PERSONAL_BRANDING": "개인브랜딩",
        "VENUE_PROMOTION": "이벤트장소홍보",
        "ENTERTAINMENT": "엔터테인먼트",
    }
    normalized = raw_category.strip().upper()
    return mapping.get(normalized, "미분류")


def _build_scene_durations(total_cuts: int, target_duration_sec: int) -> list[float]:
    base = round(target_duration_sec / max(total_cuts, 1), 2)
    durations = [base for _ in range(total_cuts)]
    current_total = round(sum(durations), 2)
    durations[-1] = round(durations[-1] + (target_duration_sec - current_total), 2)
    return durations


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
    proof_point = _first_list_item(fact_sheet.get("proof_points")) or _string_value(fact_sheet.get("one_line_intro"), core_message)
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


def _scene_emphasis_for_role(
    role: str,
    scene_emphasis: dict[str, Any],
    retention_devices: list[str],
) -> str:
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


def _build_planning_assistant_message(planning_status: str, ready_for_approval: bool, planning_summary: str) -> str:
    if ready_for_approval or planning_status == "READY_FOR_APPROVAL":
        return "기획과 브리프를 승인 가능한 수준으로 정리했습니다. 브리프 검토로 넘어가면 됩니다."
    return f"planning 결과를 갱신했습니다. {planning_summary}"


def _build_revision_focus(
    *,
    messages: list[dict[str, Any]],
    latest_generation_feedback: dict[str, Any],
    planning_mode: str,
) -> dict[str, Any]:
    user_revision_note = _extract_revision_note(messages)
    generation_quality_review = dict(latest_generation_feedback.get("generation_quality_review") or {})
    selected_variant_summary = dict(latest_generation_feedback.get("selected_variant_summary") or {})
    corrective_actions = _normalize_string_list(generation_quality_review.get("corrective_actions"))
    risk_flags = _normalize_string_list(generation_quality_review.get("risk_flags"))
    reviewer_verdict = _string_value(generation_quality_review.get("verdict"), "")
    selected_variant_focus = _string_value(selected_variant_summary.get("focus"), "")
    carryover_targets = _dedupe(
        [
            *corrective_actions[:4],
            *risk_flags[:2],
            reviewer_verdict,
        ]
    )
    summary_parts = []
    if user_revision_note:
        summary_parts.append(f"사용자 수정 요청: {user_revision_note}")
    if reviewer_verdict:
        summary_parts.append(f"직전 generation reviewer verdict: {reviewer_verdict}")
    if corrective_actions:
        summary_parts.append(f"보완 포인트: {'; '.join(corrective_actions[:3])}")
    combined_note = " / ".join(summary_parts).strip()
    return {
        "planning_mode": planning_mode,
        "user_revision_note": user_revision_note,
        "reviewer_verdict": reviewer_verdict,
        "corrective_actions": corrective_actions,
        "risk_flags": risk_flags,
        "selected_variant_focus": selected_variant_focus,
        "variant_scorecard": list(latest_generation_feedback.get("variant_scorecard") or []),
        "carryover_targets": carryover_targets,
        "summary": combined_note or reviewer_verdict or user_revision_note or "",
        "combined_note": combined_note or user_revision_note or reviewer_verdict or "",
    }


def _extract_revision_note(messages: list[dict[str, Any]]) -> str | None:
    if not messages:
        return None
    latest_text = _string_value(messages[-1].get("content"), "")
    return latest_text or None


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return _dedupe([str(item).strip() for item in value if item is not None and str(item).strip()])


def _normalize_strength_label(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {"soft", "light", "low"}:
        return "low"
    if normalized in {"strong", "hard", "high", "critical"}:
        return "high"
    return "medium"


def _extract_audit_keywords(text: str) -> list[str]:
    keywords = []
    for token in ["설명", "반복", "나열", "과장", "모호", "generic"]:
        if token in text:
            keywords.append(token)
    return keywords or [text]


def _first_list_item(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for value in values:
        normalized = str(value).strip()
        if normalized:
            return normalized
    return ""


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = str(value).strip()
    return normalized or fallback


def _safe_int(value: Any, *, default: int | None) -> int | None:
    try:
        return int(value)
    except Exception:
        return default


def _dedupe(values: list[str]) -> list[str]:
    seen: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.append(value)
    return seen


def _markdown_cell(value: Any) -> str:
    return str(value or "").replace("\n", " ").replace("|", "/").strip()
