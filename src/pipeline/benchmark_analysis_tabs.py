from __future__ import annotations

from typing import Any

from src.pipeline.downloader import SourceDownloadResult


def build_normalized_analysis_tabs(
    *,
    source_metadata: SourceDownloadResult,
    source_asset: dict[str, Any],
    thumbnail_asset: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    content_classification: dict[str, Any],
    text_rhythm_metrics: dict[str, Any],
    voice_style_metrics: dict[str, Any],
    hook_signal_metrics: dict[str, Any],
    scene_pacing_metrics: dict[str, Any],
    face_presence: dict[str, Any],
    text_events: list[dict[str, Any]],
    transcript_segments: list[dict[str, Any]],
    thumbnail_analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    scenes = list(benchmark_breakdown.get("scenes") or [])
    first_scene = scenes[0] if scenes else {}
    overview = dict(benchmark_breakdown.get("overview") or {})
    source_payload = source_metadata.to_public_dict()

    return {
        "version": "benchmark_analysis_tabs.v1",
        "source": {
            "video": source_asset,
            "metadata": source_payload,
        },
        "thumbnail": _build_thumbnail_tab(
            thumbnail_asset=thumbnail_asset,
            thumbnail_analysis=thumbnail_analysis or {},
            benchmark_profile=benchmark_profile,
            text_rhythm_metrics=text_rhythm_metrics,
            face_presence=face_presence,
            text_events=text_events,
        ),
        "hook": _build_hook_tab(
            first_scene=first_scene,
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            hook_signal_metrics=hook_signal_metrics,
            scene_pacing_metrics=scene_pacing_metrics,
            transcript_segments=transcript_segments,
            text_events=text_events,
        ),
        "comment": _build_comment_tab(
            source_metadata=source_metadata,
            benchmark_profile=benchmark_profile,
        ),
        "structure": _build_structure_tab(
            overview=overview,
            scenes=scenes,
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            content_classification=content_classification,
            scene_pacing_metrics=scene_pacing_metrics,
            voice_style_metrics=voice_style_metrics,
        ),
    }


def _build_thumbnail_tab(
    *,
    thumbnail_asset: dict[str, Any],
    thumbnail_analysis: dict[str, Any],
    benchmark_profile: dict[str, Any],
    text_rhythm_metrics: dict[str, Any],
    face_presence: dict[str, Any],
    text_events: list[dict[str, Any]],
) -> dict[str, Any]:
    primary_text = _string(thumbnail_analysis.get("mainText")) or _first_text(text_events)
    text_ratio = _float_or_default(
        thumbnail_analysis.get("textRatio"),
        _text_ratio_estimate(text_rhythm_metrics),
    )
    face_label = _string(thumbnail_analysis.get("facePresence"))
    face_appears = face_label in {"있음", "부분"} if face_label else bool(face_presence.get("face_appears_in_video"))
    colors = list(thumbnail_asset.get("dominant_colors") or [])
    hook_summary = _string(benchmark_profile.get("hook_summary"))
    status = _string(thumbnail_analysis.get("status"))

    return {
        "status": status or ("ready" if thumbnail_asset.get("public_url") else "fallback"),
        "imageUrl": _string(thumbnail_asset.get("public_url") or thumbnail_asset.get("original_url")),
        "source": _string(thumbnail_asset.get("source") or thumbnail_analysis.get("source")),
        "attemptedSources": list(thumbnail_asset.get("attempted_sources") or []),
        "fallbackUsed": bool(thumbnail_asset.get("fallback_used")),
        "mainText": primary_text,
        "textRatio": text_ratio,
        "layoutComposition": _string(thumbnail_analysis.get("layoutComposition")) or _layout_composition(text_rhythm_metrics),
        "ctrGrade": _string(thumbnail_analysis.get("ctrGrade")) or _ctr_grade(text_ratio=text_ratio, has_text=bool(primary_text), has_face=face_appears),
        "colors": colors,
        "facePresence": face_label or ("있음" if face_appears else "없음"),
        "numberEmphasis": bool(thumbnail_analysis.get("numberEmphasis")) or _has_number(primary_text),
        "emotionTrigger": _string(thumbnail_analysis.get("emotionTrigger")) or _emotion_from_hook(hook_summary),
        "coreAnalysis": _string(thumbnail_analysis.get("coreAnalysis")) or _thumbnail_core_analysis(primary_text, text_ratio, hook_summary),
        "evidence": list(thumbnail_analysis.get("evidence") or [])
        or _thumbnail_evidence(thumbnail_asset, primary_text, text_rhythm_metrics),
        "visualElements": list(thumbnail_analysis.get("visualElements") or []),
        "imageSize": dict(thumbnail_analysis.get("imageSize") or {}),
        "crossValidation": {
            "match": False,
            "evidence": "댓글 본문 수집은 준비 중이라 썸네일-댓글 교차 검증은 아직 비활성화되어 있습니다.",
        },
    }


def _build_hook_tab(
    *,
    first_scene: dict[str, Any],
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    hook_signal_metrics: dict[str, Any],
    scene_pacing_metrics: dict[str, Any],
    transcript_segments: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
) -> dict[str, Any]:
    hook_range = f"0~{float(hook_signal_metrics.get('hook_window_sec', 3.0) or 3.0):.0f}초"
    first_sentence = _first_transcript(transcript_segments)
    visual_hook = _string(first_scene.get("visual_summary") or first_scene.get("scene_point"))
    opening_type = _string(benchmark_dna.get("hook_model") or benchmark_profile.get("hook_summary"))

    return {
        "status": "ready",
        "coreCard": {
            "hookRange": hook_range,
            "openingType": opening_type,
            "emotionTrigger": _emotion_from_hook(opening_type),
            "pacing": _string(benchmark_profile.get("edit_pace")),
        },
        "insightBox": {
            "viewerPositioning": _string(benchmark_profile.get("target_audience_guess") or "초반 문제에 반응하는 시청자"),
            "visualHook": visual_hook,
            "firstSentence": first_sentence,
        },
        "coreAnalysis": (
            visual_hook
            or _string(benchmark_profile.get("hook_summary"))
            or "초반 3초 안에 컷, 자막, 대사 중 하나로 시청 이유를 먼저 고정하는 구조입니다."
        ),
        "evidence": [
            f"초반 훅 컷 수: {hook_signal_metrics.get('hook_cut_count', 0)}",
            f"초반 평균 컷 길이: {hook_signal_metrics.get('hook_avg_cut_duration_sec', 0.0)}초",
            f"전체 컷 밀도: {scene_pacing_metrics.get('cut_density_per_10_sec', 0.0)} cuts/10s",
            f"첫 자막: {_first_text(text_events) or '감지 없음'}",
        ],
        "crossValidation": {
            "match": False,
            "evidence": "댓글 본문 수집은 준비 중이라 훅-댓글 반응 교차 검증은 아직 비활성화되어 있습니다.",
        },
    }


def _build_comment_tab(
    *,
    source_metadata: SourceDownloadResult,
    benchmark_profile: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": "preparing",
        "targetAudienceSignal": _string(benchmark_profile.get("target_audience_guess") or "댓글 본문 수집 준비 중"),
        "sentimentRatio": {"positive": 0.0, "negative": 0.0, "neutral": 1.0},
        "conversionComments": 0,
        "topThemes": [],
        "keywords": [],
        "requestPatterns": [],
        "confusionPoints": [],
        "availableMetrics": {
            "commentCount": source_metadata.comment_count,
            "likeCount": source_metadata.like_count,
            "viewCount": source_metadata.view_count,
        },
        "coreAnalysis": "댓글 본문 수집은 플랫폼별 인증/정책 차이가 커서 현재 UI에는 준비 중으로 표시합니다.",
        "evidence": [
            "현재 단계에서는 영상 메타데이터의 댓글 수/좋아요 수/조회수만 보조 지표로 사용합니다.",
            "댓글 원문 기반 감성/전환/요청 패턴 분석은 별도 수집 경로가 확정된 뒤 활성화합니다.",
        ],
    }


def _build_structure_tab(
    *,
    overview: dict[str, Any],
    scenes: list[dict[str, Any]],
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    content_classification: dict[str, Any],
    scene_pacing_metrics: dict[str, Any],
    voice_style_metrics: dict[str, Any],
) -> dict[str, Any]:
    return {
        "status": "ready",
        "overview": _string(overview.get("core_summary") or benchmark_profile.get("profile_summary")),
        "storyStructure": _string(overview.get("story_structure") or benchmark_dna.get("story_arc")),
        "editingPoints": _editing_points(overview, scene_pacing_metrics, voice_style_metrics),
        "targetAudience": _string(overview.get("estimated_audience") or benchmark_profile.get("target_audience_guess")),
        "viralPoints": list(overview.get("viral_elements") or []),
        "trendContext": _trend_context(content_classification, benchmark_profile),
        "ctaStrategy": _string(benchmark_dna.get("cta_style") or "soft_engagement"),
        "scenes": scenes,
    }


def _string(value: Any) -> str:
    return str(value or "").strip()


def _float_or_default(value: Any, default: float) -> float:
    try:
        return round(max(0.0, min(1.0, float(value))), 3)
    except (TypeError, ValueError):
        return default


def _first_text(text_events: list[dict[str, Any]]) -> str:
    for event in text_events or []:
        text = _string(event.get("text"))
        if text:
            return text
    return ""


def _first_transcript(transcript_segments: list[dict[str, Any]]) -> str:
    for segment in transcript_segments or []:
        text = _string(segment.get("text"))
        if text:
            return text
    return ""


def _text_ratio_estimate(text_rhythm_metrics: dict[str, Any]) -> float:
    density = _string(text_rhythm_metrics.get("text_density_level"))
    if density == "high":
        return 0.68
    if density == "medium":
        return 0.42
    if density == "low":
        return 0.18
    return 0.0


def _layout_composition(text_rhythm_metrics: dict[str, Any]) -> str:
    zone = _string(text_rhythm_metrics.get("dominant_text_zone")) or "unknown"
    if zone == "top":
        return "상단 텍스트 강조형"
    if zone == "mid":
        return "중앙 메시지 고정형"
    if zone == "bottom":
        return "하단 캡션 안정형"
    return "비주얼 중심형"


def _ctr_grade(*, text_ratio: float, has_text: bool, has_face: bool) -> str:
    score = 0.0
    score += 0.4 if has_text else 0.0
    score += 0.25 if has_face else 0.0
    score += 0.25 if 0.25 <= text_ratio <= 0.7 else 0.1 if text_ratio > 0.0 else 0.0
    if score >= 0.75:
        return "A"
    if score >= 0.5:
        return "B"
    return "C"


def _has_number(text: str) -> bool:
    return any(char.isdigit() for char in text or "")


def _emotion_from_hook(text: str) -> str:
    lowered = (text or "").lower()
    if any(token in lowered for token in ("문제", "problem", "경고", "손해")):
        return "문제 해결 기대감"
    if any(token in lowered for token in ("결과", "성과", "before", "전후")):
        return "성과/반전 기대감"
    if any(token in lowered for token in ("질문", "궁금", "?")):
        return "호기심"
    return "흥미 유발"


def _thumbnail_core_analysis(primary_text: str, text_ratio: float, hook_summary: str) -> str:
    if primary_text:
        return f"썸네일/첫 화면은 '{primary_text}' 메시지를 중심으로 초반 이해를 빠르게 고정합니다."
    if hook_summary:
        return f"명시 텍스트보다 영상 훅 자체가 강한 편이며, '{hook_summary}' 흐름으로 진입합니다."
    if text_ratio > 0:
        return "텍스트 존재감은 있으나 핵심 문구가 뚜렷하게 추출되지는 않았습니다."
    return "썸네일 분석은 이미지 자산 중심으로 제공되며, OCR 근거는 제한적입니다."


def _thumbnail_evidence(
    thumbnail_asset: dict[str, Any],
    primary_text: str,
    text_rhythm_metrics: dict[str, Any],
) -> list[str]:
    return [
        f"썸네일 소스: {thumbnail_asset.get('source', 'unknown')}",
        f"대표 텍스트: {primary_text or '감지 없음'}",
        f"텍스트 밀도: {text_rhythm_metrics.get('text_density_level', 'unknown')}",
        f"주요 색상: {', '.join(thumbnail_asset.get('dominant_colors') or []) or '추출 실패'}",
    ]


def _editing_points(
    overview: dict[str, Any],
    scene_pacing_metrics: dict[str, Any],
    voice_style_metrics: dict[str, Any],
) -> str:
    explicit = overview.get("editing_style")
    if explicit:
        if isinstance(explicit, list):
            return " / ".join(str(item) for item in explicit if item)
        return _string(explicit)
    return (
        f"평균 컷 {scene_pacing_metrics.get('avg_cut_duration_sec', 0.0)}초, "
        f"10초당 컷 밀도 {scene_pacing_metrics.get('cut_density_per_10_sec', 0.0)}, "
        f"보이스 리듬 {voice_style_metrics.get('speech_rhythm_type', 'unknown')}"
    )


def _trend_context(content_classification: dict[str, Any], benchmark_profile: dict[str, Any]) -> str:
    category = _string(content_classification.get("content_category") or benchmark_profile.get("content_category"))
    pace = _string(benchmark_profile.get("edit_pace"))
    subtitle_density = _string(benchmark_profile.get("subtitle_density"))
    return f"{category or '숏폼'} 카테고리에서 {pace or 'balanced'} 템포와 {subtitle_density or 'medium'} 자막 밀도를 활용한 레퍼런스입니다."
