"""
Epic 3 Orchestrator: Analysis Controller
========================================
이 모듈은 소싱(Sourcing) 파이프라인이 완료되어 영상을 확보한 직후 호출되는,
인공지능 분석 파이프라인의 실질적인 진입점(Trigger Point)입니다.

[핵심 역할]
1. 각각 독립된 Ray 워커 노드(Vision 타스크, Audio/NLP 타스크)를 병렬로 스케줄링(방출).
2. 두 거대한 GPU 연산이 완전히 끝날 때까지 동기화(Join) 대기.
3. 2개의 각기 다른 결과(Metrics)를 하나의 `Skeleton.json` 으로 병합(Merge) 포맷팅.
4. 스프링 백엔드 API와의 통신(진행률 SSE 갱신 및 최종 DB 웹훅 콜백).
"""
import os
import json
import asyncio
import ray
import uuid
import tempfile
import requests
import numpy as np
from datetime import datetime, timezone
from typing import Dict, Any

from src.utils.settings import settings
from src.utils.status_logger import logger, status_logger, get_runtime_status_context, set_runtime_status_context
from src.pipeline.analysis_execution import run_analysis_tasks
from src.pipeline.analysis_lane_pool import get_analysis_lane_pool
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
)
from src.pipeline.storage import upload_to_supabase
from src.utils.storage_paths import build_artifact_storage_key

class NumpyEncoder(json.JSONEncoder):
    """
    Numpy의 데이터 타입들(예: float32, ndarray)을 내장 json 라이브러리가
    직렬화하지 못하고 크래시가 나는 것을 방어하는 커스텀 인코더입니다.
    """
    def default(self, obj):
        if isinstance(obj, np.integer):
            return int(obj)
        elif isinstance(obj, np.floating):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        return super(NumpyEncoder, self).default(obj)


def _summarize_text(value: str, limit: int = 120) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return f"{text[: limit - 1].rstrip()}…"


def _derive_scene_role(index: int, total_scenes: int) -> str:
    if total_scenes <= 0:
        return "scene"
    if index == 0:
        return "hook"
    if index == total_scenes - 1:
        return "cta"
    progress = (index + 1) / total_scenes
    if progress <= 0.35:
        return "problem_setup"
    if progress <= 0.7:
        return "proof_or_demo"
    return "payoff"


def _collect_scene_transcript(start_sec: float, end_sec: float, transcript_segments: list[dict[str, Any]]) -> str:
    snippets: list[str] = []
    for segment in transcript_segments or []:
        seg_start = float(segment.get("start", 0.0))
        seg_end = float(segment.get("end", 0.0))
        if seg_end < start_sec or seg_start > end_sec:
            continue
        text = " ".join(str(segment.get("text", "")).split())
        if text:
            snippets.append(text)
    return _summarize_text(" ".join(snippets), 140)


def _collect_scene_texts(start_sec: float, end_sec: float, text_events: list[dict[str, Any]]) -> list[str]:
    texts: list[str] = []
    seen = set()
    for event in text_events or []:
        time_sec = float(event.get("time_sec", 0.0))
        if time_sec < start_sec or time_sec > end_sec:
            continue
        text = " ".join(str(event.get("text", "")).split())
        if not text or text in seen:
            continue
        seen.add(text)
        texts.append(text)
    return texts[:3]


def _infer_transition_hint(index: int, scenes: list[dict[str, Any]]) -> str:
    if not scenes or index >= len(scenes):
        return "전환 추정 불가"
    duration = float(scenes[index].get("duration_sec", 0.0))
    if duration <= 1.5:
        return "매우 빠른 하드컷 전개 추정"
    if duration <= 3.5:
        return "하드컷 중심의 리듬 전환 추정"
    return "상대적으로 여유 있는 컷 전환 추정"


def _infer_transition_type(duration_sec: float) -> tuple[str, float]:
    if duration_sec <= 1.6:
        return "hard_cut", 0.72
    if duration_sec <= 3.5:
        return "hard_cut", 0.62
    return "unknown", 0.3


def _infer_camera_language(role: str, has_subtitles: bool, has_transcript: bool) -> str:
    if role == "hook":
        return "빠른 주제 진입용 임팩트 컷 구성이 유력합니다."
    if role == "proof_or_demo":
        return "기능/근거가 잘 보이는 클로즈업 또는 데모 컷 중심일 가능성이 높습니다."
    if role == "cta":
        return "메시지를 정리하는 정면/정보 전달 컷일 가능성이 높습니다."
    if has_subtitles and has_transcript:
        return "자막과 음성을 함께 쓰는 설명형 컷으로 보입니다."
    return "비주얼 중심의 전개 컷으로 보입니다."


def _infer_why_it_works(role: str, subtitles: list[str], transcript: str, duration_sec: float) -> str:
    if role == "hook":
        return "첫 장면에서 질문이나 강한 정보 포인트를 던져 이탈을 막는 역할을 합니다."
    if role == "problem_setup":
        return "시청자가 공감할 문제를 먼저 인식하게 만들어 뒤의 해결 장면 설득력을 높입니다."
    if role == "proof_or_demo":
        return "제품/주장의 근거를 보여줘 '말만 하는 영상'이 되지 않게 막아줍니다."
    if role == "cta":
        return "마지막 행동 유도를 붙여 메시지를 소비에서 행동으로 연결합니다."
    if subtitles or transcript:
        return f"길이 {duration_sec:.1f}초 안에 정보 전달을 이어가며 리듬을 유지하는 역할을 합니다."
    return "짧은 연결 컷으로 전체 리듬을 끊기지 않게 이어줍니다."


def _infer_transfer_note(role: str) -> str:
    if role == "hook":
        return "우리 영상도 첫 1~2컷 안에 질문형 훅이나 시각 충격 포인트를 배치하는 게 좋습니다."
    if role == "problem_setup":
        return "문제 제기 장면은 길게 끌지 말고 바로 해결 장면으로 넘기는 편이 좋습니다."
    if role == "proof_or_demo":
        return "근거 장면은 숫자, 기능, 후기 중 최소 하나가 화면에 직접 보여야 설득력이 생깁니다."
    if role == "cta":
        return "마지막 컷은 행동 유도나 핵심 메시지 고정용으로 쓰는 게 좋습니다."
    return "중간 전개 컷은 정보 한 가지에만 집중시키는 편이 좋습니다."


def _build_scene_evidence(
    *,
    cuts: list[dict[str, Any]],
    transcript_segments: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    evidence_items: list[dict[str, Any]] = []
    for index, cut in enumerate(cuts or []):
        start_sec = float(cut.get("start_time_sec", 0.0))
        end_sec = float(cut.get("end_time_sec", 0.0))
        overlapping_segments = []
        for segment in transcript_segments or []:
            seg_start = float(segment.get("start", 0.0))
            seg_end = float(segment.get("end", 0.0))
            if seg_end < start_sec or seg_start > end_sec:
                continue
            overlapping_segments.append({
                "start": round(seg_start, 3),
                "end": round(seg_end, 3),
                "text": " ".join(str(segment.get("text", "")).split()),
            })

        overlapping_texts = []
        for event in text_events or []:
            time_sec = float(event.get("time_sec", 0.0))
            if time_sec < start_sec or time_sec > end_sec:
                continue
            overlapping_texts.append({
                "time_sec": round(time_sec, 3),
                "text": " ".join(str(event.get("text", "")).split()),
                "zone": str(event.get("zone", "")).strip(),
            })

        duration_sec = float(cut.get("duration_sec", max(end_sec - start_sec, 0.0)))
        evidence_items.append({
            "scene_number": index + 1,
            "start_time_sec": round(start_sec, 3),
            "end_time_sec": round(end_sec, 3),
            "duration_sec": round(duration_sec, 3),
            "transcript_segments": overlapping_segments[:5],
            "ocr_events": overlapping_texts[:5],
            "speech_density": round(min(1.0, len(overlapping_segments) / max(duration_sec, 1.0)), 3),
            "text_density": round(min(1.0, len(overlapping_texts) / max(duration_sec, 1.0)), 3),
        })
    return evidence_items


def _scene_point_for_role(role: str, duration_sec: float, transcript: str, subtitles: list[str]) -> str:
    subtitle_flag = "자막" if subtitles else "무자막/약자막"
    narration_flag = "내레이션 동반" if transcript else "비주얼 중심"
    if role == "hook":
        return f"첫 인상 구간입니다. {subtitle_flag}와 {narration_flag}로 시선을 멈추게 만드는 장면으로 해석됩니다."
    if role == "problem_setup":
        return f"문제 상황을 인지시키는 구간입니다. {narration_flag}로 공감 포인트를 쌓는 장면입니다."
    if role == "proof_or_demo":
        return f"핵심 기능이나 근거를 보여주는 구간입니다. 컷 길이 {duration_sec:.1f}초 기준으로 데모/증명 장면으로 읽힙니다."
    if role == "cta":
        return f"마무리 구간입니다. 전달한 메시지를 정리하고 행동 유도를 붙이는 장면으로 해석됩니다."
    return f"전개를 이어가는 중간 장면입니다. 컷 길이 {duration_sec:.1f}초로 리듬을 이어갑니다."


def build_benchmark_breakdown(
    *,
    cuts: list[dict[str, Any]],
    transcript_segments: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    gemini_vision_result: dict[str, Any],
    benchmark_profile: dict[str, Any],
    voice_style_metrics: dict[str, Any],
) -> dict[str, Any]:
    scene_evidence = _build_scene_evidence(
        cuts=cuts,
        transcript_segments=transcript_segments,
        text_events=text_events,
    )
    scenes_payload: list[dict[str, Any]] = []
    total_scenes = len(cuts or [])

    for index, cut in enumerate(cuts or []):
        start_sec = float(cut.get("start_time_sec", 0.0))
        end_sec = float(cut.get("end_time_sec", 0.0))
        duration_sec = float(cut.get("duration_sec", max(end_sec - start_sec, 0.0)))
        role = _derive_scene_role(index, total_scenes)
        transcript = _collect_scene_transcript(start_sec, end_sec, transcript_segments)
        subtitles = _collect_scene_texts(start_sec, end_sec, text_events)
        transition_type, transition_confidence = _infer_transition_type(duration_sec)
        confidence = round(min(0.92, 0.45 + (0.15 if transcript else 0.0) + (0.15 if subtitles else 0.0) + (0.12 if role in {"hook", "cta"} else 0.0)), 2)
        scenes_payload.append({
            "scene_number": index + 1,
            "start_time_sec": round(start_sec, 3),
            "end_time_sec": round(end_sec, 3),
            "duration_sec": round(duration_sec, 3),
            "time_range": f"{start_sec:05.2f}s - {end_sec:05.2f}s",
            "scene_role": role,
            "visual_summary": (
                "도입 훅 장면" if role == "hook"
                else "문제/상황 제시 장면" if role == "problem_setup"
                else "기능/근거/데모 장면" if role == "proof_or_demo"
                else "마무리/CTA 장면" if role == "cta"
                else "전개 장면"
            ),
            "camera_language": _infer_camera_language(role, bool(subtitles), bool(transcript)),
            "transition_type": transition_type,
            "transition_confidence": transition_confidence,
            "transition_hint": _infer_transition_hint(index, cuts or []),
            "subtitle_texts": subtitles,
            "subtitle_summary": _summarize_text(" / ".join(subtitles), 100) if subtitles else "",
            "narration_excerpt": transcript,
            "narration_summary": transcript or "뚜렷한 대사 힌트 없음",
            "scene_point": _scene_point_for_role(role, duration_sec, transcript, subtitles),
            "why_it_works": _infer_why_it_works(role, subtitles, transcript, duration_sec),
            "transfer_note": _infer_transfer_note(role),
            "editing_takeaway": (
                "짧은 컷과 즉시 이해되는 메시지로 리텐션을 확보하는 역할"
                if role == "hook"
                else "문제와 해결 구조를 연결하는 브리지 역할"
                if role == "problem_setup"
                else "근거/기능을 빠르게 쌓아 설득력을 만드는 역할"
                if role == "proof_or_demo"
                else "행동 유도 또는 결론을 고정하는 역할"
            ),
            "confidence": confidence,
        })

    return {
        "overview": {
            "core_summary": gemini_vision_result.get("core_summary", ""),
            "hook_strategy": gemini_vision_result.get("hook_strategy", ""),
            "story_structure": gemini_vision_result.get("story_structure", ""),
            "editing_style": gemini_vision_result.get("editing_points", ""),
            "visual_style": gemini_vision_result.get("visual_style", ""),
            "estimated_audience": gemini_vision_result.get("estimated_audience", ""),
            "audio_style_guess": gemini_vision_result.get("audio_style_guess", ""),
            "benchmark_profile": benchmark_profile,
            "voice_style_metrics": voice_style_metrics,
            "viral_elements": gemini_vision_result.get("viral_elements", []),
            "detected_elements": gemini_vision_result.get("detected_elements", []),
        },
        "scene_evidence": scene_evidence,
        "scenes": scenes_payload,
    }


async def _run_post_analysis_llm(
    *,
    job_id: str,
    video_path: str,
    transcript_preview: str,
    llm_client,
    max_frames: int,
    clip_result: Dict[str, Any],
    analyze_video_with_gemini_vision,
) -> tuple[Dict[str, Any], str]:
    # Vision/Grounding을 하나의 event loop에서 처리해 transport 정리 시점을 안정화합니다.
    gemini_vision_result = await analyze_video_with_gemini_vision(
        video_path=video_path,
        transcript_preview=transcript_preview,
        llm_client=llm_client,
        max_frames=max_frames,
        precomputed_clip_result=clip_result,
    )
    logger.info(
        f"[{job_id}] 👁️‍🗨️ Gemini Vision 심층 분석 완료 → "
        f"콘텐츠: {gemini_vision_result.get('detected_content_type', '미상')}, "
        f"게임명: {gemini_vision_result.get('game_title_guess', '없음')}"
    )

    grounding_insight = ""
    grounding_query = gemini_vision_result.get("grounding_search_query", "")
    if grounding_query:
        logger.info(f"[{job_id}] 🔍 Google Grounding 검색 시작: {grounding_query}")
        grounding_insight = await llm_client.generate_grounded_content_async(
            prompt=(
                f"'{grounding_query}' 에 대한 유튜브 숏츠 트렌드를 3줄 이내로 한국어로 요약해줘. "
                f"알고리즘 친화도, 주요 트렌드, 주목할 연출 코드 중심으로."
            )
        )
        logger.info(f"[{job_id}] 🔍 Google Grounding 컨텍스트 확보 ({len(grounding_insight)}자)")

    return gemini_vision_result, grounding_insight


# 데코레이터를 붙이지 않은 일반 함수 (메인 컨트롤러 역할)
def orchestrate_analysis(
    job_id: str,
    video_path: str,
    product_info_text: str = None,
    product_info_url: str = None,
    *,
    state_snapshot: dict | None = None,
    state_version: int | None = None,
    command_version: int | None = None,
    workflow_version: str | None = None,
) -> None:
    """
    비전 모듈과 오디오/자막 모듈을 병렬 실행시키고, 결과물을 합산해 Spring에 보고합니다.
    (예외 발생 시에도 Spring 서버의 상태를 FAILED로 갱신하는 방어 로직 보유)
    
    :param job_id: 프론트엔드/백엔드에 등록된 UUID 식별자
    :param video_path: 이전 단계(소싱)에서 다운로드 해둔 비디오의 로컬 머신 경로
    """
    logger.info(f"[{job_id}] 🚀 [Epic 3 - Orchestrator] 13대 지표 파이프라인 융합 가동")
    if any(value is not None for value in (state_version, command_version, workflow_version)):
        set_runtime_status_context(
            state_version=state_version,
            command_version=command_version,
            workflow_version=workflow_version,
        )
    
    try:
        from src.pipeline.analysis_vision_task import run_vision_analysis
        from src.pipeline.analysis_audio_ocr_task import run_audio_ocr_analysis
        from src.pipeline.clip_classification_task import run_clip_classification
        from src.engine.vision.content_classifier import classify_content_category
        from src.engine.vision.gemini_vision_analyzer import analyze_video_with_gemini_vision

        if state_snapshot:
            product_info_text = product_info_text or state_snapshot.get("productInfoText")
            product_info_url = product_info_url or state_snapshot.get("productInfoUrl")

        is_empty_product = not product_info_text and not product_info_url
        if is_empty_product:
            actual_product_info = {
                "client_request": "아직 상품/서비스에 대한 구체적인 정보가 제공되지 않았습니다."
            }
        else:
            actual_product_info = {
                "client_request": product_info_text if product_info_text else "제공된 설명 없음",
                "reference_url": product_info_url if product_info_url else "제공된 링크 없음"
            }

        # 진행률 실시간 중계 (유저 프론트엔드 UI 화면 변경 유도)
        status_logger.push_log(
            job_id,
            "ANALYZING",
            "🧠 13대 지표 쌍끌이 분석 엔진 가동 (Vision/Audio/NLP)...",
            extra_data={
                "state_snapshot": {
                    "productInfo": actual_product_info,
                }
            },
        )
        
        # 1. 병렬 GPU 액터 방출 (Fan-out)
        # 8대의 RTX 2080 Ti(총 8개의 num_gpus 가용 자원) 중 2개를 각각 끌어다 백그라운드 연산 시작
        vision_results, audio_ocr_results = run_analysis_tasks(
            job_id,
            video_path,
            run_vision_analysis,
            run_audio_ocr_analysis,
        )

        # 3. 데이터 융합 및 Skeleton JSON 작성
        logger.info(f"[{job_id}] ✨ 병렬 AI 분석 100% 완료! Skeleton.json 병합 시작...")

        # [3-A] 콘텐츠 카테고리 자동 분류 (STT 키워드 기반)
        transcript_preview = audio_ocr_results.get("transcript_preview", "")
        detected_ocr_texts = audio_ocr_results.get("detected_texts", [])
        face_appears_in_video, face_presence_evidence = infer_face_presence(vision_results)
        scene_pacing_metrics = build_scene_pacing_metrics(vision_results.get("cuts", []))
        sequence_pattern_metrics = build_sequence_pattern_metrics(vision_results.get("cuts", []))
        hook_signal_metrics = build_hook_signal_metrics(
            vision_results.get("cuts", []),
            audio_ocr_results.get("speech_intervals", []),
        )
        text_rhythm_metrics = build_text_rhythm_metrics(
            detected_ocr_texts,
            top_ratio=audio_ocr_results.get("text_top_ratio", 0.0),
            mid_ratio=audio_ocr_results.get("text_mid_ratio", 0.0),
            bottom_ratio=audio_ocr_results.get("text_bottom_ratio", 0.0),
            total_detected_texts=audio_ocr_results.get("unique_detected_text_count", 0),
        )
        voice_style_metrics = build_voice_style_metrics(
            audio_ocr_results.get("speech_intervals", []),
            cps=audio_ocr_results.get("cps", 0.0),
            silence_ratio=audio_ocr_results.get("silence_ratio", 1.0),
            avg_segment_duration_sec=audio_ocr_results.get("avg_segment_duration_sec", 0.0),
            voice_type=audio_ocr_results.get("voice_type", "unknown"),
        )
        windowed_hook_metrics = build_windowed_hook_metrics(
            vision_results.get("cuts", []),
            audio_ocr_results.get("speech_intervals", []),
            detected_ocr_texts,
        )

        # [3-B] Gemini Vision 심층 분석 + Google Grounding
        # Ray 워커가 video_path를 삭제하기 전에 Vision 분석을 수행합니다.
        # Vision/Grounding 실패는 비치명적 오류 — 주 Skeleton 파이프라인은 차단없이 계속 진행합니다.
        gemini_vision_result: Dict[str, Any] = {}
        grounding_insight: str = ""

        clip_result: Dict[str, Any] = {}
        if os.path.exists(video_path):
            try:
                from src.agent.llm_client import llm_client as _llm_client

                status_logger.push_log(job_id, "ANALYZING", "🤖 Gemini Vision AI 영상 심층 분석 시작...")
                if settings.analysis_actor_pool_enabled:
                    clip_result = get_analysis_lane_pool().run_clip_classification(
                        job_id,
                        video_path,
                        settings.gemini_vision_max_frames,
                    )
                else:
                    clip_future = run_clip_classification.remote(
                        job_id,
                        video_path,
                        settings.gemini_vision_max_frames,
                    )
                    clip_result = ray.get(clip_future)

                gemini_vision_result, grounding_insight = asyncio.run(
                    _run_post_analysis_llm(
                        job_id=job_id,
                        video_path=video_path,
                        transcript_preview=transcript_preview,
                        llm_client=_llm_client,
                        max_frames=settings.gemini_vision_max_frames,
                        clip_result=clip_result,
                        analyze_video_with_gemini_vision=analyze_video_with_gemini_vision,
                    )
                )

            except Exception as vision_e:
                # Vision/Grounding 실패는 비치명적 — 기본 Skeleton으로만 계속 진행
                logger.warning(
                    f"[{job_id}] ⚠️ Gemini Vision/Grounding 실패 (건너뜀): {vision_e}. "
                    "기본 Skeleton으로만 진행합니다."
                )
        else:
            logger.warning(f"[{job_id}] 영상 파일 없음 → Gemini Vision 분석 건너뜀")

        content_classification = classify_content_category(
            transcript_preview=transcript_preview,
            ocr_texts=detected_ocr_texts,
            clip_category=clip_result.get("clip_category", "미분류"),
            clip_confidence=clip_result.get("clip_confidence", 0.0),
        )
        benchmark_profile = build_benchmark_profile(
            content_classification,
            scene_pacing_metrics,
            sequence_pattern_metrics,
            text_rhythm_metrics,
            voice_style_metrics,
            {"face_appears_in_video": face_appears_in_video, "evidence": face_presence_evidence},
            gemini_vision_result,
        )
        benchmark_dna = build_benchmark_dna_from_analysis(
            benchmark_profile=benchmark_profile,
            content_classification=content_classification,
            gemini_vision_analysis=gemini_vision_result,
            face_appears_in_video=face_appears_in_video,
        )
        risk_report = build_risk_report(
            benchmark_dna=benchmark_dna,
            gemini_vision_analysis=gemini_vision_result,
        )
        logger.info(
            f"[{job_id}] 🏷️ 콘텐츠 카테고리 자동 분류: {content_classification['content_category']} "
            f"(신뢰도: {content_classification['category_confidence']:.2f})"
        )

        benchmark_breakdown = build_benchmark_breakdown(
            cuts=vision_results.get("cuts", []),
            transcript_segments=audio_ocr_results.get("transcript_segments", []),
            text_events=audio_ocr_results.get("text_events", []),
            gemini_vision_result=gemini_vision_result,
            benchmark_profile=benchmark_profile,
            voice_style_metrics=voice_style_metrics,
        )
        breakdown_storage_key = build_artifact_storage_key(job_id, "skeleton.json")

        skeleton_payload = {
            "job_id": job_id,
            "total_cuts": vision_results.get("total_cuts", 0),
            "vision_metrics": {
                "person_ratio": vision_results.get("person_ratio", 0.0),
                "product_ratio": vision_results.get("product_ratio", 0.0),
                "person_detected_frame_ratio": vision_results.get("person_detected_frame_ratio", 0.0),
                "max_person_ratio": vision_results.get("max_person_ratio", 0.0),
                "scenes": vision_results.get("cuts", []),
            },
            "face_presence": {
                "face_appears_in_video": face_appears_in_video,
                "evidence": face_presence_evidence,
            },
            "scene_pacing_metrics": scene_pacing_metrics,
            "sequence_pattern_metrics": sequence_pattern_metrics,
            "hook_signal_metrics": hook_signal_metrics,
            "windowed_hook_metrics": windowed_hook_metrics,
            "audio_metrics": {
                # 기존 13대 지표 (변경 없음)
                "cps_speed": audio_ocr_results.get("cps", 0.0),
                "silence_ratio": audio_ocr_results.get("silence_ratio", 1.0),
                "speech_intervals": audio_ocr_results.get("speech_intervals", []),
                "transcript_segments": audio_ocr_results.get("transcript_segments", []),
                # [신규] STT 고도화 지표 — Gemini가 영상 소재를 파악하는 핵심 정보
                "detected_language": audio_ocr_results.get("detected_language", ""),
                "language_probability": audio_ocr_results.get("language_probability", 0.0),
                "avg_segment_duration_sec": audio_ocr_results.get("avg_segment_duration_sec", 0.0),
                "transcript_preview": transcript_preview,
            },
            "nlp_layout_metrics": {
                "top_ratio": audio_ocr_results.get("text_top_ratio", 0.0),
                "mid_ratio": audio_ocr_results.get("text_mid_ratio", 0.0),
                "bottom_ratio": audio_ocr_results.get("text_bottom_ratio", 0.0),
                "detected_texts": detected_ocr_texts,
                "text_events": audio_ocr_results.get("text_events", []),
                "unique_detected_text_count": audio_ocr_results.get("unique_detected_text_count", 0),
            },
            "text_rhythm_metrics": text_rhythm_metrics,
            "voice_style_metrics": voice_style_metrics,
            "benchmark_profile": benchmark_profile,
            "benchmark_dna": benchmark_dna,
            "risk_report": risk_report,
            # 콘텐츠 자동 분류 블록 (STT 키워드 기반 + CLIP 보강)
            "content_classification": {
                "content_category": content_classification.get("content_category", "미분류"),
                "detected_keywords": content_classification.get("detected_keywords", []),
                "category_confidence": content_classification.get("category_confidence", 0.0),
                "matched_transcript_keywords": content_classification.get("matched_transcript_keywords", []),
                "matched_ocr_keywords": content_classification.get("matched_ocr_keywords", []),
                "signal_sources": content_classification.get("signal_sources", []),
                "clip_boost": content_classification.get("clip_boost", 0.0),
                "voice_type": audio_ocr_results.get("voice_type", "unknown"),
                "voice_type_confidence": audio_ocr_results.get("voice_type_confidence", 0.0),
                "voice_type_reason": audio_ocr_results.get("voice_type_reason", ""),
                # CLIP 분류 결과 (gemini_vision_analyzer 내에서 수행)
                "clip_category": gemini_vision_result.get("clip_category", "미분류"),
                "clip_confidence": gemini_vision_result.get("clip_confidence", 0.0),
            },
            # [신규] Gemini Vision 심층 분석 블록 — 실제 영상 화면을 AI가 보고 생성한 분석
            "gemini_vision_analysis": {
                "detected_content_type": gemini_vision_result.get("detected_content_type", ""),
                "game_title_guess": gemini_vision_result.get("game_title_guess", ""),
                "core_summary": gemini_vision_result.get("core_summary", ""),
                "hook_strategy": gemini_vision_result.get("hook_strategy", ""),
                "story_structure": gemini_vision_result.get("story_structure", ""),
                "viral_elements": gemini_vision_result.get("viral_elements", []),
                "editing_points": gemini_vision_result.get("editing_points", ""),
                "visual_style": gemini_vision_result.get("visual_style", ""),
                "detected_elements": gemini_vision_result.get("detected_elements", []),
                "audio_style_guess": gemini_vision_result.get("audio_style_guess", ""),
                "estimated_audience": gemini_vision_result.get("estimated_audience", ""),
            },
            # [신규] Google Search Grounding 트렌드 인사이트
            "grounding_insight": grounding_insight,
            "benchmark_breakdown": benchmark_breakdown,
            "benchmark_analysis": {},
            "analyzed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        }
        analysis_raw_payload = dict(skeleton_payload)
        analysis_raw_payload.pop("benchmark_analysis", None)
        skeleton_payload["benchmark_analysis"] = build_benchmark_analysis_response(
            job_id=job_id,
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            risk_report=risk_report,
            analysis_raw_payload=analysis_raw_payload,
            breakdown_storage_key=breakdown_storage_key,
        )
        
        # Numpy 타입들이 포함된 skeleton_payload를 순수 파이썬 dict로 세척 (Sanitization for SQLiteSaver)
        json_dumps_str = json.dumps(skeleton_payload, ensure_ascii=False, cls=NumpyEncoder)
        safe_skeleton_payload = json.loads(json_dumps_str)
        
        # 4. JSON 파일화 및 Supabase 아티팩트 보관소 업로드
        # 메모리에 있는 dict를 로컬 임시파일로 쓰고 -> Supabase Storage에 던지고 -> 임시파일 삭제
        with tempfile.TemporaryDirectory() as temp_dir_path:
            json_filename = f"{job_id}_skeleton.json"
            json_local_path = os.path.join(temp_dir_path, json_filename)
            
            with open(json_local_path, "w", encoding="utf-8") as f:
                f.write(json_dumps_str)
                
            logger.info(f"[{job_id}] 📦 Supabase {settings.supabase_bucket_name} Storage로 분석 지표 업로드...")
            skeleton_public_url = upload_to_supabase(
                json_local_path,
                breakdown_storage_key,
            )
            
        # 원본 비디오 파일 클린업 (선택: 용량 관리를 위해 분석이 끝난 소스 영상 파기)
        if os.path.exists(video_path):
            try:
                os.remove(video_path)
            except Exception as remove_e:
                logger.warning(f"[{job_id}] 타겟 비디오 삭제 실패: {remove_e}")
                
        # 프론트엔드로 전달할 요약 리포트 메세지 조립
        summary_msg = (
            f"📊 13대 지표 분석 완료! AI 메인 PD가 촬영 기획안을 구상합니다...\\n"
            f"(컷수: {skeleton_payload['total_cuts']}컷, "
            f"인물 비중: {skeleton_payload['vision_metrics']['person_ratio'] * 100:.1f}%, "
            f"침묵 비중: {skeleton_payload['audio_metrics']['silence_ratio'] * 100:.1f}%)"
        )
            
        status_logger.push_log(
            job_id, 
            "ANALYZING", 
            summary_msg, 
            extra_data={
                "skeletonUrl": skeleton_public_url,
                "state_snapshot": {
                    "skeletonData": safe_skeleton_payload,
                    "benchmarkAnalysis": safe_skeleton_payload.get("benchmark_analysis", {}),
                    "productInfo": actual_product_info,
                    "chatHistory": [],
                    "missingGaps": [],
                    "skeletonUrl": skeleton_public_url,
                    "videoType": safe_skeleton_payload.get("benchmark_analysis", {}).get("video_type_guess"),
                    "riskReport": safe_skeleton_payload.get("risk_report", {}),
                    "totalCuts": skeleton_payload["total_cuts"],
                },
            }
        )
        
        # -------------------------------------------------------------
        # Epic 4: LangGraph 기반 AI 코어(Gemini) 호출 트리거
        # 여기서 백엔드로 완료 웹훅을 쏘지 않고, 그래프 엔진으로 제어권을 바로 넘김
        # -------------------------------------------------------------
        from src.agent.workflow import start_agent_workflow
        runtime_context = get_runtime_status_context()
        
        # 에러 방지를 위해 세척된 safe_skeleton_payload를 주입합니다.
        start_agent_workflow(
            job_id,
            safe_skeleton_payload,
            actual_product_info,
            runtime_context.get("state_version"),
            runtime_context.get("command_version"),
            runtime_context.get("workflow_version"),
        )

    except Exception as e:
        logger.error(f"[{job_id}] ⚠️ 오케스트레이션 중 치명적 오류 파생 (Fall-back 시도): {str(e)}")
        # 실패 처리 로직: 프론트엔드 유저의 무한 로딩 빙글빙글(Hang)을 방지
        status_logger.push_log(job_id, "FAILED", f"❌ AI 분석 파이프라인 처리 중 오류가 발생했습니다. ({str(e)})")
        logger.info(f"[{job_id}] 시스템 FAILED RabbitMQ 복구 콜백 전송 완료")
