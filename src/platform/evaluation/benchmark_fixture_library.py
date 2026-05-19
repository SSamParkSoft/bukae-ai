from __future__ import annotations

from copy import deepcopy
from typing import Any
from urllib.parse import parse_qs, urlparse

from src.utils.artifact_validation import build_generation_validation_context

_DEFAULT_FIXTURE_ID = "product-hook-proof-fastcut"

_FIXTURE_LIBRARY: dict[str, dict[str, Any]] = {
    "product-hook-proof-fastcut": {
        "label": "상품 문제 제기 + proof 직결형",
        "platform_type": "FIXTURE",
        "content_classification": {
            "content_category": "상품홍보",
            "estimated_audience": "1인가구, 좁은 공간에서 빠르게 청소하려는 사용자",
        },
        "benchmark_profile": {
            "video_type": "PRODUCT_PROMOTION",
            "hook_summary": "문제를 먼저 찌르고 1초 안에 해결 데모로 전환",
            "edit_pace": "fast",
            "subtitle_style_summary": "하단 키워드 펀치형 자막",
            "narration_style_summary": "짧고 직설적인 생활 밀착형 멘트",
            "persuasion_structure": ["hook", "problem", "demo", "proof", "cta"],
            "target_audience_guess": "1인가구, 바쁜 직장인",
            "benchmark_cluster": "fast_problem_solution",
            "profile_summary": "빠른 문제 제기 뒤 즉시 proof를 붙여 전환을 만드는 상품홍보형",
            "recommended_focus_points": ["hook_idea", "proof", "cta", "subtitle_style"],
            "subtitle_density": "high",
        },
        "benchmark_dna": {
            "hook_model": "problem_first",
            "proof_style": "demo_proof",
            "cta_style": "click_through",
            "reference_risk_level": "low",
            "story_rhythm": "fast_cut",
        },
        "risk_report": {
            "copy_risk_level": "medium",
            "risk_items": [
                {"type": "copy", "description": "첫 훅 문장을 그대로 차용하지 않는다."},
                {"type": "copy", "description": "자막 단어 선택은 새로 작성한다."},
            ],
        },
        "generation_validation_context": {
            "total_cuts": 4,
            "cps": 5.2,
            "silence_ratio": 0.12,
            "face_appears_in_video": False,
            "video_type": "상품홍보",
        },
        "skeleton_data": {
            "scene_pacing_metrics": {"pace_label": "fast"},
            "sequence_pattern_metrics": {"pattern": "hook_demo_proof_cta"},
            "hook_signal_metrics": {"hook_cut_count": 2},
            "windowed_hook_metrics": {"first_window_energy": "high"},
            "text_rhythm_metrics": {"dominant_text_zone": "bottom", "text_density_level": "high"},
            "voice_style_metrics": {"speech_rhythm_type": "punchy"},
            "face_presence": {"face_appears_in_video": False},
            "total_cuts": 4,
            "gemini_vision_analysis": {
                "core_summary": "문제를 먼저 보여주고 데모로 즉시 해결을 증명하는 구조",
                "hook_strategy": "문제 장면 즉시 제시",
                "story_structure": "hook > problem > demo > proof > cta",
                "editing_points": ["빠른 컷 전환", "키워드 자막 강조"],
                "visual_style": "제품/손 클로즈업 중심",
                "estimated_audience": "1인가구, 바쁜 직장인",
                "viral_elements": ["빠른 컷 전환", "문제-해결 직결", "CTA 텍스트 고정"],
            },
            "benchmark_breakdown": {
                "overview": {
                    "core_summary": "문제 제기 뒤 즉시 데모로 해결감을 주는 빠른 상품홍보 구조",
                    "hook_strategy": "문제 장면 즉시 제시",
                    "story_structure": "hook > problem > demo > proof > cta",
                    "editing_style": ["빠른 컷 전환", "키워드 자막 강조"],
                    "visual_style": "제품/손 클로즈업 중심",
                    "estimated_audience": "1인가구, 바쁜 직장인",
                    "audio_style_guess": "짧은 직접 멘트 + 경쾌한 BGM",
                    "viral_elements": ["빠른 컷 전환", "문제-해결 직결", "CTA 텍스트 고정"],
                },
                "scene_evidence": [],
                "scenes": [
                    {
                        "scene_number": 1,
                        "time_range": "00.00s - 03.00s",
                        "scene_role": "hook",
                        "visual_summary": "무거운 제품을 꺼내다 망설이는 장면",
                        "camera_language": "제품/손 클로즈업",
                        "transition_type": "hard_cut",
                        "subtitle_summary": "꺼내기도 버거운 청소기",
                        "narration_summary": "무거워서 자꾸 미루게 되죠?",
                        "scene_point": "문제를 즉시 공감시킨다",
                        "why_it_works": "시청자가 자기 문제로 바로 인식한다",
                        "transfer_note": "동일한 문제 감정은 유지하되 문장과 제품은 바꾼다",
                    },
                    {
                        "scene_number": 2,
                        "time_range": "03.00s - 07.00s",
                        "scene_role": "proof_or_demo",
                        "visual_summary": "가볍게 들어 올리는 데모",
                        "camera_language": "제품/손 클로즈업",
                        "transition_type": "hard_cut",
                        "subtitle_summary": "초경량 설계",
                        "narration_summary": "초경량이라 바로 꺼내 쓰기 편합니다",
                        "scene_point": "문제 직후 해결감을 준다",
                        "why_it_works": "문제와 해결을 바로 연결해 이탈을 막는다",
                        "transfer_note": "proof 장면은 우리 제품의 실제 근거로 치환한다",
                    },
                    {
                        "scene_number": 3,
                        "time_range": "07.00s - 12.00s",
                        "scene_role": "proof_or_demo",
                        "visual_summary": "사용 맥락 속 짧은 증거 장면",
                        "camera_language": "짧은 하드컷 데모",
                        "transition_type": "hard_cut",
                        "subtitle_summary": "매일 꺼내 쓰는 루틴",
                        "narration_summary": "부담 없이 매일 꺼내 쓰게 됩니다",
                        "scene_point": "사용 맥락을 생활 장면으로 확장한다",
                        "why_it_works": "실제 사용 상상을 돕는다",
                        "transfer_note": "사용 맥락은 타깃 생활 루틴에 맞게 바꾼다",
                    },
                    {
                        "scene_number": 4,
                        "time_range": "12.00s - 16.00s",
                        "scene_role": "cta",
                        "visual_summary": "상세페이지 CTA 고정 장면",
                        "camera_language": "제품 히어로샷",
                        "transition_type": "hold",
                        "subtitle_summary": "지금 바로 확인하기",
                        "narration_summary": "상세페이지에서 바로 확인해 보세요",
                        "scene_point": "행동 유도를 고정한다",
                        "why_it_works": "행동 문장을 시청자 기억에 남긴다",
                        "transfer_note": "CTA 문구는 우리 오퍼와 랜딩 목적에 맞게 다시 쓴다",
                    },
                ],
            },
        },
    },
    "testimonial-demo-cta": {
        "label": "후기형 데모 + CTA",
        "platform_type": "FIXTURE",
        "content_classification": {
            "content_category": "상품홍보",
            "estimated_audience": "실사용 후기를 신뢰하는 구매 검토층",
        },
        "benchmark_profile": {
            "video_type": "PRODUCT_PROMOTION",
            "hook_summary": "짧은 사용 후기 문장으로 시작해 데모로 증명",
            "edit_pace": "medium_fast",
            "subtitle_style_summary": "후기 인용형 자막",
            "narration_style_summary": "담담하지만 확신 있는 후기 톤",
            "persuasion_structure": ["hook", "proof", "demo", "cta"],
            "target_audience_guess": "구매 검토층",
            "benchmark_cluster": "testimonial_demo",
            "profile_summary": "후기 신뢰감을 시작점으로 두는 상품홍보형",
            "recommended_focus_points": ["tone", "proof", "cta"],
            "subtitle_density": "medium",
        },
        "benchmark_dna": {
            "hook_model": "testimonial_first",
            "proof_style": "testimonial",
            "cta_style": "click_through",
            "reference_risk_level": "low",
            "story_rhythm": "medium_fast",
        },
        "risk_report": {
            "copy_risk_level": "medium",
            "risk_items": [
                {"type": "copy", "description": "후기 문장을 직접 베끼지 않는다."},
            ],
        },
        "generation_validation_context": {
            "total_cuts": 4,
            "cps": 4.4,
            "silence_ratio": 0.16,
            "face_appears_in_video": True,
            "video_type": "상품홍보",
        },
        "skeleton_data": {
            "scene_pacing_metrics": {"pace_label": "medium_fast"},
            "sequence_pattern_metrics": {"pattern": "testimonial_demo_cta"},
            "hook_signal_metrics": {"hook_cut_count": 1},
            "windowed_hook_metrics": {"first_window_energy": "medium_high"},
            "text_rhythm_metrics": {"dominant_text_zone": "bottom", "text_density_level": "medium"},
            "voice_style_metrics": {"speech_rhythm_type": "steady"},
            "face_presence": {"face_appears_in_video": True},
            "total_cuts": 4,
            "gemini_vision_analysis": {
                "core_summary": "짧은 후기 신뢰감을 시작점으로 두고 데모와 CTA로 닫는 구조",
                "hook_strategy": "후기 문장 즉시 제시",
                "story_structure": "hook > proof > demo > cta",
                "editing_points": ["짧은 후기 자막", "실사용 클립"],
                "visual_style": "인물 + 제품 혼합",
                "estimated_audience": "구매 검토층",
                "viral_elements": ["후기 한 줄", "실사용 데모", "제품 근거"],
            },
            "benchmark_breakdown": {
                "overview": {
                    "core_summary": "후기 신뢰감과 데모를 결합한 상품홍보 구조",
                    "hook_strategy": "후기 문장 즉시 제시",
                    "story_structure": "hook > proof > demo > cta",
                    "editing_style": ["짧은 후기 자막", "실사용 클립"],
                    "visual_style": "인물 + 제품 혼합",
                    "estimated_audience": "구매 검토층",
                    "audio_style_guess": "담담한 직접 멘트",
                    "viral_elements": ["후기 한 줄", "실사용 데모", "제품 근거"],
                },
                "scene_evidence": [],
                "scenes": [
                    {
                        "scene_number": 1,
                        "time_range": "00.00s - 04.00s",
                        "scene_role": "hook",
                        "visual_summary": "사용자 리액션 + 후기 한 줄",
                        "why_it_works": "신뢰를 먼저 만든다",
                        "transfer_note": "후기 내용은 실제 우리 근거로 바꾼다",
                    },
                    {
                        "scene_number": 2,
                        "time_range": "04.00s - 08.00s",
                        "scene_role": "proof_or_demo",
                        "visual_summary": "핵심 기능 데모",
                        "why_it_works": "후기를 시각 근거로 바꾼다",
                        "transfer_note": "핵심 기능을 우리 제품 proof로 교체한다",
                    },
                    {
                        "scene_number": 3,
                        "time_range": "08.00s - 12.00s",
                        "scene_role": "proof_or_demo",
                        "visual_summary": "생활 장면 데모",
                        "why_it_works": "실사용 맥락을 상상시킨다",
                        "transfer_note": "타깃 생활 맥락으로 재작성한다",
                    },
                    {
                        "scene_number": 4,
                        "time_range": "12.00s - 17.00s",
                        "scene_role": "cta",
                        "visual_summary": "CTA 고정 장면",
                        "why_it_works": "행동을 명확하게 닫는다",
                        "transfer_note": "랜딩 목적에 맞게 CTA를 바꾼다",
                    },
                ],
            },
        },
    },
    "talking-head-problem-solution": {
        "label": "말하는 인물 중심 문제-해결형",
        "platform_type": "FIXTURE",
        "content_classification": {
            "content_category": "자기서사",
            "estimated_audience": "정보형 숏폼을 선호하는 팔로워",
        },
        "benchmark_profile": {
            "video_type": "SELF_NARRATIVE",
            "hook_summary": "말하는 인물이 질문으로 문제를 던지는 talking-head 훅",
            "edit_pace": "medium",
            "subtitle_style_summary": "문장형 하단 자막",
            "narration_style_summary": "직접 설명형, 친근한 전문성",
            "persuasion_structure": ["hook", "problem", "solution", "cta"],
            "target_audience_guess": "정보형 숏폼 시청자",
            "benchmark_cluster": "talking_head_solution",
            "profile_summary": "인물 신뢰감을 중심으로 문제와 해결을 정리하는 자기서사형",
            "recommended_focus_points": ["hook_idea", "tone", "structure"],
            "subtitle_density": "medium",
        },
        "benchmark_dna": {
            "hook_model": "question_first",
            "proof_style": "authority_lite",
            "cta_style": "soft_engagement",
            "reference_risk_level": "low",
            "story_rhythm": "medium",
        },
        "risk_report": {
            "copy_risk_level": "low",
            "risk_items": [
                {"type": "copy", "description": "질문 문장 구조만 참고하고 실제 표현은 새로 작성한다."},
            ],
        },
        "generation_validation_context": {
            "total_cuts": 3,
            "cps": 3.8,
            "silence_ratio": 0.08,
            "face_appears_in_video": True,
            "video_type": "자기서사",
        },
        "skeleton_data": {
            "scene_pacing_metrics": {"pace_label": "medium"},
            "sequence_pattern_metrics": {"pattern": "question_solution_cta"},
            "hook_signal_metrics": {"hook_cut_count": 1},
            "windowed_hook_metrics": {"first_window_energy": "medium"},
            "text_rhythm_metrics": {"dominant_text_zone": "bottom", "text_density_level": "medium"},
            "voice_style_metrics": {"speech_rhythm_type": "steady_explanatory"},
            "face_presence": {"face_appears_in_video": True},
            "total_cuts": 3,
            "gemini_vision_analysis": {
                "core_summary": "질문으로 문제를 던진 뒤 바로 해결 원리를 설명하는 talking-head 구조",
                "hook_strategy": "질문형 훅",
                "story_structure": "hook > problem > solution > cta",
                "editing_points": ["문장형 자막", "빠르지 않은 컷 전환"],
                "visual_style": "인물 중심 미디엄 샷",
                "estimated_audience": "정보형 숏폼 시청자",
                "viral_elements": ["질문형 훅", "간결한 해결 설명"],
            },
            "benchmark_breakdown": {
                "overview": {
                    "core_summary": "질문형 훅으로 끌어들이는 talking-head 구조",
                    "hook_strategy": "질문형 훅",
                    "story_structure": "hook > problem > solution > cta",
                    "editing_style": ["문장형 자막", "완만한 컷 전환"],
                    "visual_style": "인물 중심 미디엄 샷",
                    "estimated_audience": "정보형 숏폼 시청자",
                    "audio_style_guess": "직접 설명형 멘트",
                    "viral_elements": ["질문형 훅", "간결한 해결 설명"],
                },
                "scene_evidence": [],
                "scenes": [
                    {
                        "scene_number": 1,
                        "time_range": "00.00s - 05.00s",
                        "scene_role": "hook",
                        "visual_summary": "인물 질문 훅",
                        "why_it_works": "문제 인식을 빠르게 만든다",
                        "transfer_note": "질문 논리만 유지하고 표현은 새로 쓴다",
                    },
                    {
                        "scene_number": 2,
                        "time_range": "05.00s - 11.00s",
                        "scene_role": "problem_setup",
                        "visual_summary": "문제 맥락 설명",
                        "why_it_works": "시청자가 자기 상황과 연결한다",
                        "transfer_note": "우리 타깃의 문제로 치환한다",
                    },
                    {
                        "scene_number": 3,
                        "time_range": "11.00s - 18.00s",
                        "scene_role": "cta",
                        "visual_summary": "해결 요약 + 팔로우 CTA",
                        "why_it_works": "전문성 인상을 남긴다",
                        "transfer_note": "우리 목적의 soft CTA로 바꾼다",
                    },
                ],
            },
        },
    },
}


def is_fixture_benchmark_request(context: dict[str, Any]) -> bool:
    platform_type = str(context.get("platformType", "")).strip().upper()
    normalized_source_url = str(context.get("normalizedSourceUrl") or context.get("sourceUrl") or "").strip()
    return platform_type == "FIXTURE" or normalized_source_url.startswith("fixture://")


def _ensure_fixture_scene_transcripts(skeleton_data: dict[str, Any]) -> dict[str, Any]:
    benchmark_breakdown = dict(skeleton_data.get("benchmark_breakdown") or {})
    scenes = list(benchmark_breakdown.get("scenes") or [])
    transcript_scenes: list[dict[str, Any]] = []

    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        spoken = str(scene.get("narration_summary") or "").strip()
        subtitle = str(scene.get("subtitle_summary") or "").strip()
        on_screen_text = [subtitle] if subtitle else []
        availability = "PRESENT" if spoken or on_screen_text else "NO_SPEECH_OR_TEXT"
        display_parts = [part for part in [spoken, *on_screen_text] if part]
        transcript = {
            "spoken_transcript": spoken,
            "on_screen_text": on_screen_text,
            "display_script": " / ".join(display_parts),
            "transcript_availability": availability,
            "confidence": "OBSERVED" if availability == "PRESENT" else "UNAVAILABLE",
            "notes": "fixture synthetic transcript",
        }
        scene["scene_transcript"] = transcript
        transcript_scenes.append(
            {
                "scene_number": scene.get("scene_number"),
                "scene_role": scene.get("scene_role"),
                "time_range": scene.get("time_range"),
                "visual_summary": scene.get("visual_summary"),
                **transcript,
            }
        )

    benchmark_breakdown["scenes"] = scenes
    skeleton_data["benchmark_breakdown"] = benchmark_breakdown
    return {
        "version": "benchmark_scene_transcripts.v1",
        "language": "ko",
        "source": "fixture_benchmark_analysis",
        "scene_count": len(transcript_scenes),
        "scenes": transcript_scenes,
    }


def build_fixture_benchmark_analysis(context: dict[str, Any]) -> dict[str, Any]:
    fixture_id = _resolve_fixture_id(context)
    fixture = deepcopy(_FIXTURE_LIBRARY[fixture_id])
    project_id = str(context.get("projectId") or "project")
    benchmark_submission_id = str(context.get("benchmarkSubmissionId") or project_id)
    normalized_source_url = str(context.get("normalizedSourceUrl") or context.get("sourceUrl") or "").strip()

    skeleton_data = dict(fixture.get("skeleton_data") or {})
    skeleton_data["content_classification"] = dict(fixture.get("content_classification") or {})
    skeleton_data["benchmark_profile"] = dict(fixture.get("benchmark_profile") or {})
    skeleton_data["benchmark_dna"] = dict(fixture.get("benchmark_dna") or {})

    benchmark_profile = dict(fixture.get("benchmark_profile") or {})
    benchmark_dna = dict(fixture.get("benchmark_dna") or {})
    risk_report = dict(fixture.get("risk_report") or {})
    analysis_evidence_summary = _summarize_fixture_analysis_evidence(skeleton_data)
    benchmark_scene_transcripts = _ensure_fixture_scene_transcripts(skeleton_data)
    generation_validation_context = dict(fixture.get("generation_validation_context") or {})
    if not generation_validation_context:
        generation_validation_context = build_generation_validation_context(
            total_cuts=int(skeleton_data.get("total_cuts", 3) or 3),
            cps=4.5,
            silence_ratio=0.15,
            face_appears_in_video=bool((skeleton_data.get("face_presence") or {}).get("face_appears_in_video")),
            video_type=str((fixture.get("content_classification") or {}).get("content_category", "미분류")),
        )

    analysis_raw_payload = {
        "source_url": normalized_source_url,
        "normalized_source_url": normalized_source_url,
        "platform_type": fixture.get("platform_type", "FIXTURE"),
        "content_classification": dict(fixture.get("content_classification") or {}),
        "analysis_evidence_summary": analysis_evidence_summary,
        "benchmark_scene_transcripts": benchmark_scene_transcripts,
        "benchmark_breakdown": dict(skeleton_data.get("benchmark_breakdown") or {}),
        "generation_validation_context": generation_validation_context,
        "skeleton_data": skeleton_data,
        "fixture_metadata": {
            "fixture_id": fixture_id,
            "fixture_label": fixture.get("label", fixture_id),
            "mode": "benchmark_fixture",
        },
        "deep_dive_analysis": {
            "schema_version": "2026.04.deep-dive.v1",
            "status": "DISABLED",
            "disabled_reason": "fixture_benchmark",
            "intrinsic_analysis": {
                "analysis_summary_long": "",
                "hook_breakdown": "",
                "plot_breakdown": "",
                "editing_breakdown": "",
                "audience_and_viral_breakdown": "",
                "scene_narratives": [],
            },
            "trend_overlay": {
                "trend_summary": "",
                "format_context": "",
                "hook_trend_context": "",
                "editing_trend_context": "",
                "cta_trend_context": "",
                "audience_trend_context": "",
            },
            "grounding": {
                "queries": [],
                "sources": [],
                "grounded_claims": [],
            },
            "final_deep_dive": {
                "analysis_summary_long": "",
                "benchmark_deep_dive_long": "",
                "applied_takeaways": [],
            },
        },
    }
    return {
        "analysisVersion": "temporal.benchmark.v2",
        "videoTypeGuess": str(benchmark_profile.get("video_type") or benchmark_profile.get("content_category") or ""),
        "hookSummary": str(benchmark_profile.get("hook_summary") or ""),
        "editPace": str(benchmark_profile.get("edit_pace") or ""),
        "subtitleStyleSummary": str(benchmark_profile.get("subtitle_style_summary") or ""),
        "narrationStyleSummary": str(benchmark_profile.get("narration_style_summary") or ""),
        "persuasionStructureSummary": " > ".join(
            str(item) for item in list(benchmark_profile.get("persuasion_structure") or []) if str(item).strip()
        ),
        "targetAudienceGuess": str(benchmark_profile.get("target_audience_guess") or ""),
        "adaptableElements": list(benchmark_dna.get("transfer_notes") or []),
        "doNotCopyElements": list(risk_report.get("do_not_copy") or []),
        "benchmarkProfile": benchmark_profile,
        "benchmarkDna": benchmark_dna,
        "riskReport": {
            **risk_report,
            "claim_risk_level": "low",
        },
        "analysisRawPayload": analysis_raw_payload,
    }


def fixture_benchmark_ids() -> list[str]:
    return sorted(_FIXTURE_LIBRARY.keys())


def _resolve_fixture_id(context: dict[str, Any]) -> str:
    normalized_source_url = str(context.get("normalizedSourceUrl") or context.get("sourceUrl") or "").strip()
    parsed = urlparse(normalized_source_url)
    fixture_id = (parsed.netloc or parsed.path.lstrip("/") or "").strip().lower()
    aliases = {
        "default": _DEFAULT_FIXTURE_ID,
        "product": "product-hook-proof-fastcut",
        "testimonial": "testimonial-demo-cta",
        "talking-head": "talking-head-problem-solution",
    }
    query_fixture_id = parse_qs(parsed.query).get("fixtureId", [""])[0].strip().lower()
    candidate = query_fixture_id or fixture_id or _DEFAULT_FIXTURE_ID
    candidate = aliases.get(candidate, candidate)
    if candidate in _FIXTURE_LIBRARY:
        return candidate
    raise ValueError(f"unknown benchmark fixture id: {candidate}. available={', '.join(fixture_benchmark_ids())}")


def _summarize_fixture_analysis_evidence(skeleton_data: dict[str, Any]) -> dict[str, Any]:
    benchmark_breakdown = dict(skeleton_data.get("benchmark_breakdown") or {})
    overview = dict(benchmark_breakdown.get("overview") or {})
    scenes = list(benchmark_breakdown.get("scenes") or [])
    key_points = [
        str(scene.get("why_it_works") or scene.get("scene_point") or "").strip()
        for scene in scenes
        if isinstance(scene, dict) and str(scene.get("why_it_works") or scene.get("scene_point") or "").strip()
    ][:5]
    return {
        "headline": str(overview.get("core_summary") or "").strip(),
        "hook_summary": str(overview.get("hook_strategy") or "").strip(),
        "editing_summary": ", ".join(str(item) for item in list(overview.get("editing_style") or []) if str(item).strip()),
        "subtitle_summary": str((skeleton_data.get("text_rhythm_metrics") or {}).get("text_density_level") or "").strip(),
        "audio_summary": str(overview.get("audio_style_guess") or "").strip(),
        "proof_summary": str(scenes[1].get("scene_point") if len(scenes) > 1 and isinstance(scenes[1], dict) else "").strip(),
        "cta_summary": str(scenes[-1].get("scene_point") if scenes and isinstance(scenes[-1], dict) else "").strip(),
        "key_points": key_points,
    }


__all__ = [
    "build_fixture_benchmark_analysis",
    "fixture_benchmark_ids",
    "is_fixture_benchmark_request",
]
