"""
Temporal project activity에서 사용하는 실행 로직.
"""
from __future__ import annotations

import os
from typing import Any

import ray

from src.agent.planning_schema import build_planning_state_payload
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
    payload = build_planning_state_payload(state)
    output = dict(payload.get("planning_output_payload") or {})
    product_name = _string_value((context.get("productFactSheet") or {}).get("product_name"), "상품")
    planning_status = _string_value(output.get("planning_status"), "WAITING_FOR_USER")
    ready_for_approval = bool(output.get("ready_for_approval"))
    planning_summary = _string_value(output.get("planning_summary"), f"{product_name} planning 초안이 준비되었습니다.")

    return {
        "planningSessionId": context.get("planningSessionId"),
        "planningMode": planning_mode,
        "planningStatus": planning_status,
        "latestSummary": planning_summary,
        "candidateAngles": list(output.get("candidate_angles") or []),
        "decisionCards": list(output.get("decision_cards") or []),
        "clarifyingQuestions": list(output.get("clarifying_questions") or []),
        "briefTitle": f"{product_name} 브리프",
        "projectBrief": dict(output.get("updated_brief_draft") or {}),
        "adaptationRules": dict(output.get("updated_adaptation_rules") or {}),
        "riskReport": dict(output.get("updated_risk_report") or {}),
        "planningSummary": planning_summary,
        "readyForApproval": ready_for_approval,
        "sourceType": "planning_schema_bridge",
        "assistantMessage": _build_planning_assistant_message(planning_status, ready_for_approval, planning_summary),
    }


def build_generation_result(context: dict[str, Any]) -> dict[str, Any]:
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

    filming_guide = _build_filming_guide(
        context=context,
        validation_context=validation_context,
        strategy_context=strategy_context,
        benchmark_breakdown=benchmark_breakdown,
    )
    script_content = _build_script_markdown(filming_guide)
    validate_generated_outputs(
        filming_guide,
        script_content,
        validation_context=validation_context,
    )

    guide_content = {
        "filming_guide": filming_guide,
        "generation_strategy_context": strategy_context,
        "generation_validation_context": validation_context,
    }
    return {
        "guideContent": guide_content,
        "scriptContent": script_content,
    }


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

    if planning_mode in {"revise", "refresh"} and messages:
        latest_text = _string_value(messages[-1].get("content"), "")
        if latest_text:
            project_brief["revision_note"] = latest_text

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
        "creative_brief": creative_brief,
        "creative_brief_review": _build_creative_brief_review(
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            project_brief=project_brief,
            fact_sheet=fact_sheet,
            planning_mode=planning_mode,
        ),
        "benchmark_dna": benchmark_dna,
        "analysis_evidence_summary": dict(analysis_raw_payload.get("analysis_evidence_summary") or {}),
        "claim_safety_report": _to_claim_safety_report(risk_report),
        "skeleton_data": {
            "benchmark_profile": benchmark_profile,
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
        "brief_review_feedback": _extract_revision_note(messages) if planning_mode == "revise" else None,
    }
    return state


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

    scenes = []
    durations = _build_scene_durations(total_cuts, target_duration_sec)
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
                "time_range": _format_time_range(sum(durations[: index - 1]), sum(durations[:index])),
                "duration_sec": duration_sec,
                "shot_type": _scene_shot_type(role, benchmark_dna),
                "camera_action": _scene_camera_action(role, benchmark_dna),
                "subject": _scene_subject(role, product_name, face_appears_in_video),
                "narration": narration,
                "subtitle_text": subtitle_text,
                "transition": "hard_cut" if role != "cta" else "hold",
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
            "recommended_cut_count": total_cuts,
            "person_appears": face_appears_in_video,
        },
        "camera_guide": {
            "primary_angle": "인물 중심 미디엄 샷" if face_appears_in_video else "제품/손 클로즈업 중심",
            "movement": "빠른 하드컷과 짧은 슬라이드 무빙",
            "face_instruction": (
                "벤치마크처럼 얼굴 반응 컷을 적절히 배치합니다."
                if face_appears_in_video
                else "얼굴/인물/표정 노출은 절대 금지하고 제품, 손, 텍스트만 사용합니다."
            ),
        },
        "layout_guide": {
            "subtitle_zone": subtitle_zone,
            "text_density": f"{subtitle_density} 밀도 기준으로 한 컷당 1문장 이내 유지",
        },
        "differentiation": {
            "inspired_from_reference": _string_value(benchmark_profile.get("profile_summary"), "벤치마크의 리듬과 구조"),
            "unique_to_creator": _string_value(project_brief.get("tone_direction"), "현재 상품의 핵심 문제와 혜택을 기준으로 새로 작성"),
            "target_audience": _string_value(project_brief.get("target_audience"), strategy_context.get("target_audience_hint") or "핵심 타겟 시청자"),
            "core_message": core_message,
            "cta": cta_direction,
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
) -> list[str]:
    hook_model = _string_value(project_brief.get("hook_direction"), benchmark_dna.get("hook_model") or "문제 제기형 훅")
    proof_point = _first_list_item(fact_sheet.get("proof_points")) or _string_value(fact_sheet.get("one_line_intro"), "핵심 장점")
    product_problem = _string_value(fact_sheet.get("core_problem"), "고객의 불편")
    cta_goal = _string_value(fact_sheet.get("cta_goal"), "행동 유도")
    product_name = product_name or "상품"
    target_audience = target_audience or _string_value(benchmark_profile.get("target_audience_guess"), "핵심 타겟 시청자")
    return _dedupe(
        [
            f"{hook_model}을 앞세워 {target_audience}이 겪는 '{product_problem}'를 먼저 보여준 뒤 {product_name} 해결 컷으로 전환",
            f"{product_name}의 '{proof_point}'를 첫 데모 컷에서 바로 드러내고 {cta_goal}로 연결",
            f"{_string_value(benchmark_profile.get('profile_summary'), '벤치마크 리듬')}을 유지하되 카피와 장면 문맥은 우리 제품에 맞게 재작성",
        ]
    )[:3]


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
) -> dict[str, Any]:
    return {
        "audience_frame": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
        "core_promise": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "hook_line": _string_value(project_brief.get("hook_direction"), benchmark_dna.get("hook_model") or ""),
        "final_angle": _string_value(project_brief.get("hook_direction"), benchmark_profile.get("hook_summary") or ""),
        "tone_direction": _string_value(project_brief.get("tone_direction"), benchmark_profile.get("profile_summary") or ""),
        "shot_focus": _string_value(benchmark_dna.get("proof_style"), benchmark_profile.get("subtitle_style_summary") or ""),
        "must_keep_signals": _string_value(benchmark_dna.get("edit_rhythm"), "문제-해결 구조 유지"),
        "differentiation_note": "카피와 제품 맥락은 현재 프로젝트 기준으로 다시 작성",
        "proposed_summary": (
            "기존 브리프를 기준으로 수정 포인트를 반영했습니다."
            if planning_mode == "revise"
            else ""
        ),
        "risk_checks": list((project_brief.get("risk_memo") or [])[:3]) if isinstance(project_brief.get("risk_memo"), list) else [],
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


def _extract_revision_note(messages: list[dict[str, Any]]) -> str | None:
    if not messages:
        return None
    latest_text = _string_value(messages[-1].get("content"), "")
    return latest_text or None


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return _dedupe([str(item).strip() for item in value if item is not None and str(item).strip()])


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


def _safe_int(value: Any, *, default: int) -> int:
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
