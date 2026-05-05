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
    clip_classification: dict[str, Any],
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
            clip_classification=clip_classification,
            hook_signal_metrics=hook_signal_metrics,
            scene_pacing_metrics=scene_pacing_metrics,
            transcript_segments=transcript_segments,
            text_events=text_events,
        ),
        "structure": _build_structure_tab(
            overview=overview,
            scenes=scenes,
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            clip_classification=clip_classification,
            content_classification=content_classification,
            text_rhythm_metrics=text_rhythm_metrics,
            scene_pacing_metrics=scene_pacing_metrics,
            voice_style_metrics=voice_style_metrics,
            face_presence=face_presence,
            text_events=text_events,
            transcript_segments=transcript_segments,
        ),
    }


def enrich_normalized_tabs_with_deep_dive_audience(
    normalized_tabs: dict[str, Any],
    deep_dive_analysis: dict[str, Any],
) -> dict[str, Any]:
    tabs = dict(normalized_tabs or {})
    structure = dict(tabs.get("structure") or {})
    intrinsic = dict((deep_dive_analysis or {}).get("intrinsic_analysis") or {})
    audience_profile = _string(intrinsic.get("target_audience_profile"))
    if audience_profile:
        structure["targetAudience"] = _target_audience_sentence(audience_profile)
    keywords = _normalize_target_audience_keywords(
        intrinsic.get("target_audience_keywords"),
        structure.get("targetAudience"),
    )
    if keywords:
        structure["targetAudienceKeywords"] = keywords
    tabs["structure"] = structure
    return tabs


def enrich_normalized_tabs_with_deep_dive_viral_points(
    normalized_tabs: dict[str, Any],
    deep_dive_analysis: dict[str, Any],
) -> dict[str, Any]:
    tabs = dict(normalized_tabs or {})
    structure = dict(tabs.get("structure") or {})
    intrinsic = dict((deep_dive_analysis or {}).get("intrinsic_analysis") or {})
    cards = _normalize_viral_point_cards_for_structure(
        intrinsic.get("viral_point_cards"),
        fallback_points=structure.get("viralPoints"),
    )
    if cards:
        structure["viralPointCards"] = cards
        structure["viralPoints"] = [
            f"{card['title']}: {card['summary']}"
            for card in cards
            if card.get("summary")
        ]
    tabs["structure"] = structure
    return tabs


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
    }


def _build_hook_tab(
    *,
    first_scene: dict[str, Any],
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    clip_classification: dict[str, Any],
    hook_signal_metrics: dict[str, Any],
    scene_pacing_metrics: dict[str, Any],
    transcript_segments: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
) -> dict[str, Any]:
    hook_range = f"0~{float(hook_signal_metrics.get('hook_window_sec', 3.0) or 3.0):.0f}초"
    first_sentence = _first_transcript(transcript_segments)
    visual_hook = _string(first_scene.get("visual_summary") or first_scene.get("scene_point"))
    opening_type = _string(benchmark_dna.get("hook_model") or benchmark_profile.get("hook_summary"))
    hook_text_hint = _hook_text_signal_summary(text_events)
    clip_hint = _clip_hook_signal_summary(clip_classification)
    object_hint = _scene_object_summary(first_scene)
    object_evidence = f"초반 오브젝트 신호: {object_hint}" if object_hint else ""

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
            _join_non_empty(
                [
                    visual_hook or _string(benchmark_profile.get("hook_summary")),
                    hook_text_hint,
                    clip_hint,
                    object_hint,
                ],
                fallback="초반 3초 안에 컷, 자막, 대사 중 하나로 시청 이유를 먼저 고정하는 구조입니다.",
            )
        ),
        "evidence": [
            f"초반 훅 컷 수: {hook_signal_metrics.get('hook_cut_count', 0)}",
            f"초반 평균 컷 길이: {hook_signal_metrics.get('hook_avg_cut_duration_sec', 0.0)}초",
            f"전체 컷 밀도: {scene_pacing_metrics.get('cut_density_per_10_sec', 0.0)} cuts/10s",
            f"첫 자막: {_first_text(text_events) or '감지 없음'}",
            f"초반 자막 이벤트: {_hook_text_event_count(text_events)}개",
            f"초반 시각 문법: {_clip_hook_evidence_label(clip_classification)}",
        ]
        + ([object_evidence] if object_evidence else []),
    }


def _build_structure_tab(
    *,
    overview: dict[str, Any],
    scenes: list[dict[str, Any]],
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    clip_classification: dict[str, Any],
    content_classification: dict[str, Any],
    text_rhythm_metrics: dict[str, Any],
    scene_pacing_metrics: dict[str, Any],
    voice_style_metrics: dict[str, Any],
    face_presence: dict[str, Any],
    text_events: list[dict[str, Any]],
    transcript_segments: list[dict[str, Any]],
) -> dict[str, Any]:
    category = _category_label(
        content_classification.get("content_category")
        or benchmark_profile.get("content_category")
        or benchmark_profile.get("video_type_guess")
    )
    pace = _pace_label(benchmark_profile.get("edit_pace") or scene_pacing_metrics.get("pacing_type"))
    subtitle_density = _density_label(
        text_rhythm_metrics.get("text_density_level")
        or benchmark_profile.get("subtitle_density")
    )
    narration = _voice_rhythm_label(voice_style_metrics.get("speech_rhythm_type") or benchmark_profile.get("narration_pattern"))
    face = "얼굴 노출이 확인됩니다" if face_presence.get("face_appears_in_video") else "얼굴 노출은 제한적이거나 감지되지 않았습니다"
    story_structure = _story_structure_text(overview.get("story_structure") or benchmark_dna.get("story_arc"))
    object_flow_hint = _object_flow_summary(scenes)
    story_segments = _build_story_segments(scenes, category=category)
    display_scenes = _story_segments_to_structure_scenes(story_segments, raw_scenes=scenes)
    cta_analysis = _detect_cta_analysis(
        text_events=text_events,
        transcript_segments=transcript_segments,
        scenes=scenes,
    )
    editing_directions = _build_editing_directions(
        overview=overview,
        scene_pacing_metrics=scene_pacing_metrics,
        voice_style_metrics=voice_style_metrics,
        subtitle_density=subtitle_density,
        narration=narration,
        clip_classification=clip_classification,
        text_events=text_events,
        object_flow_hint=object_flow_hint,
    )
    return {
        "status": "ready",
        "overview": _structure_overview(
            overview=overview,
            benchmark_profile=benchmark_profile,
            category=category,
            pace=pace,
            subtitle_density=subtitle_density,
            narration=narration,
            face=face,
            clip_classification=clip_classification,
            text_events=text_events,
            object_flow_hint=object_flow_hint,
        ),
        "storyStructure": story_structure,
        "storySegments": story_segments,
        "editingPoints": _editing_points(
            overview,
            scene_pacing_metrics,
            voice_style_metrics,
            subtitle_density=subtitle_density,
            narration=narration,
            clip_classification=clip_classification,
            text_events=text_events,
            object_flow_hint=object_flow_hint,
        ),
        "editingDirections": editing_directions,
        "targetAudience": _target_audience_text(
            overview=overview,
            benchmark_profile=benchmark_profile,
            category=category,
            story_structure=story_structure,
            subtitle_density=subtitle_density,
        ),
        "targetAudienceKeywords": _normalize_target_audience_keywords(
            overview.get("target_audience_keywords") or benchmark_profile.get("target_audience_keywords"),
            overview.get("estimated_audience") or benchmark_profile.get("target_audience_guess"),
        ),
        "viralPoints": _viral_point_details(
            overview,
            benchmark_profile,
            scene_pacing_metrics,
            text_rhythm_metrics,
            clip_classification=clip_classification,
            object_flow_hint=object_flow_hint,
        ),
        "trendContext": _trend_context(
            content_classification=content_classification,
            benchmark_profile=benchmark_profile,
            pace=pace,
            subtitle_density=subtitle_density,
            clip_classification=clip_classification,
            text_events=text_events,
            object_flow_hint=object_flow_hint,
        ),
        "ctaStrategy": _cta_strategy_text(
            benchmark_dna.get("cta_style") or benchmark_profile.get("cta_style"),
            text_events=text_events,
            cta_analysis=cta_analysis,
        ),
        "ctaAnalysis": cta_analysis,
        "scenes": display_scenes,
        "rawScenes": scenes,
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
    max_area = _round_float(text_rhythm_metrics.get("max_text_area_ratio"), 0.0)
    if max_area > 0:
        return round(max(0.0, min(1.0, max_area)), 3)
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
    *,
    subtitle_density: str,
    narration: str,
    clip_classification: dict[str, Any],
    text_events: list[dict[str, Any]],
    object_flow_hint: str,
) -> str:
    explicit = overview.get("editing_style")
    explicit_text = ""
    if explicit:
        if isinstance(explicit, list):
            explicit_text = " / ".join(str(item) for item in explicit if item)
        else:
            explicit_text = _string(explicit)
    avg_cut = _round_float(scene_pacing_metrics.get("avg_cut_duration_sec"), 0.0)
    cut_density = _round_float(scene_pacing_metrics.get("cut_density_per_10_sec"), 0.0)
    speed_hint = (
        "빠른 장면 전환으로 시청자가 이탈하기 전에 근거를 계속 공급합니다"
        if cut_density >= 5
        else "컷 전환을 과도하게 몰아치기보다 핵심 장면을 이해할 시간을 남깁니다"
        if cut_density >= 2
        else "장면을 길게 유지해 분위기와 맥락을 천천히 설득하는 편입니다"
    )
    base = (
        f"평균 컷 길이는 약 {avg_cut}초, 10초당 컷 밀도는 약 {cut_density}회입니다. "
        f"{speed_hint}. 자막은 {subtitle_density}이고, 내레이션은 {narration}이라 화면 정보와 음성 정보가 함께 리듬을 만듭니다."
    )
    density_metric_hint = _subtitle_density_metric_hint(text_events=text_events, text_rhythm_metrics={})
    emphasis_hint = _structure_text_flow_hint(text_events)
    clip_hint = _clip_visual_summary(clip_classification)
    if explicit_text:
        return _join_non_empty([f"{explicit_text}.", base, emphasis_hint, density_metric_hint, clip_hint, object_flow_hint], fallback=base)
    return _join_non_empty([base, emphasis_hint, density_metric_hint, clip_hint, object_flow_hint], fallback=base)


def _trend_context(
    *,
    content_classification: dict[str, Any],
    benchmark_profile: dict[str, Any],
    pace: str,
    subtitle_density: str,
    clip_classification: dict[str, Any],
    text_events: list[dict[str, Any]],
    object_flow_hint: str,
) -> str:
    category = _string(content_classification.get("content_category") or benchmark_profile.get("content_category"))
    category_label = _category_label(category)
    return _join_non_empty(
        [
            (
        f"{category_label} 레퍼런스에서는 초반 이해 속도가 중요합니다. "
        f"이 영상은 {pace}와 {subtitle_density}을 조합해 음소거 시청자도 내용을 따라가게 만들고, "
        "짧은 시간 안에 문제 인식, 해결 기대, 행동 유도까지 압축하는 숏폼 문법을 사용합니다."
            ),
            _structure_text_flow_hint(text_events),
            _clip_visual_summary(clip_classification),
            object_flow_hint,
        ]
    )


def _structure_overview(
    *,
    overview: dict[str, Any],
    benchmark_profile: dict[str, Any],
    category: str,
    pace: str,
    subtitle_density: str,
    narration: str,
    face: str,
    clip_classification: dict[str, Any],
    text_events: list[dict[str, Any]],
    object_flow_hint: str,
) -> str:
    summary = _string(overview.get("core_summary") or benchmark_profile.get("profile_summary"))
    if summary and len(summary) >= 80:
        return summary
    prefix = f"{summary}. " if summary else ""
    return _join_non_empty(
        [
            (
        f"{prefix}{category} 성격의 레퍼런스로, {pace}, {subtitle_density}, {narration}을 함께 사용합니다. "
        f"{face}. 사용자는 초반에 이 영상이 어떤 문제를 해결하거나 어떤 결과를 보여줄지 빠르게 이해하고, "
        "중반부에서는 장면 증거를 통해 신뢰를 쌓은 뒤 마지막 CTA로 이동하도록 설계된 구조입니다."
            ),
            _structure_text_flow_hint(text_events),
            _clip_visual_summary(clip_classification),
            object_flow_hint,
        ]
    )


def _story_structure_text(value: Any) -> str:
    raw_items: list[str]
    if isinstance(value, list):
        raw_items = [_string(item) for item in value if _string(item)]
    else:
        raw = _string(value)
        raw_items = [part.strip() for part in raw.replace("→", ">").split(">") if part.strip()]
    if not raw_items:
        raw_items = ["hook", "problem", "demo", "proof", "cta"]

    labels = [_story_step_label(item) for item in raw_items]
    explanation = _story_step_explanation(labels)
    return f"{' → '.join(labels)}. {explanation}"


def _story_step_label(value: str) -> str:
    normalized = value.lower().replace("_", "-").replace(" ", "-")
    mapping = {
        "hook": "훅",
        "problem": "문제 제기",
        "problem-setup": "문제 제기",
        "solution": "해결 제안",
        "demo": "사용 장면/데모",
        "proof": "근거 제시",
        "proof-or-demo": "근거/데모",
        "cta": "행동 유도",
        "climax": "결정적 장면",
        "resolution": "마무리",
        "story": "서사 전개",
    }
    return mapping.get(normalized, _string(value))


def _story_step_explanation(labels: list[str]) -> str:
    if "문제 제기" in labels and any(label in labels for label in ("사용 장면/데모", "근거/데모")):
        return "처음에는 시청자가 겪을 법한 문제를 바로 고정하고, 이어서 실제 장면이나 데모로 해결 가능성을 보여준 뒤 근거와 행동 유도로 닫는 흐름입니다."
    if "훅" in labels and "근거 제시" in labels:
        return "초반 시선 확보 후 근거를 빠르게 쌓아 신뢰를 만드는 설득형 흐름입니다."
    return "각 구간이 시청자의 이해, 몰입, 행동을 순서대로 밀어주는 구조입니다."


def _build_story_segments(scenes: list[dict[str, Any]], *, category: str = "") -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    food_like = _is_food_or_recipe_category(category)
    total = len(scenes or [])
    for index, scene in enumerate(scenes or []):
        role = _normalize_story_role(scene.get("scene_role"))
        if food_like:
            role = _normalize_food_story_role(role, index=index, total=total)
        start_sec = _scene_start_sec(scene)
        end_sec = _scene_end_sec(scene)
        summary = _scene_segment_summary(scene, role)
        text_hint = _scene_text_hint(scene)
        if merged and merged[-1]["role"] == role:
            current = merged[-1]
            current["endSec"] = max(float(current["endSec"]), end_sec)
            current["sceneCount"] = int(current["sceneCount"]) + 1
            if text_hint and text_hint not in current["representativeTexts"]:
                current["representativeTexts"].append(text_hint)
            continue
        merged.append(
            {
                "role": role,
                "label": _story_segment_label(role),
                "startSec": start_sec,
                "endSec": end_sec,
                "sceneCount": 1,
                "representativeTexts": [text_hint] if text_hint else [],
                "summary": summary,
            }
        )

    for segment in merged:
        segment["summary"] = _merged_story_segment_summary(segment)
        segment["representativeTexts"] = list(segment.get("representativeTexts") or [])[:3]
    return _limit_story_segments(merged)


def _is_food_or_recipe_category(category: Any) -> bool:
    text = _string(category).lower()
    return any(token in text for token in ("음식", "먹방", "푸드", "요리", "레시피", "food", "recipe", "cooking"))


def _normalize_food_story_role(role: str, *, index: int, total: int) -> str:
    if role == "hook":
        return "hook"
    if role == "cta":
        return "cta"
    if role == "problem":
        return "proof"
    if role == "payoff":
        return "payoff"
    if role == "proof":
        return "proof"
    if total and index >= total - 2:
        return "payoff"
    return "proof"


def _story_segments_to_structure_scenes(
    segments: list[dict[str, Any]],
    *,
    raw_scenes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    display: list[dict[str, Any]] = []
    for index, segment in enumerate(segments):
        role = _string(segment.get("role"))
        start_sec = _round_float(segment.get("startSec"), 0.0)
        end_sec = _round_float(segment.get("endSec"), start_sec)
        summary = _string(segment.get("summary"))
        representative_texts = list(segment.get("representativeTexts") or [])
        source_scenes = _source_scenes_for_segment(segment, raw_scenes)
        display.append(
            {
                "scene_number": index + 1,
                "scene_role": _scene_role_for_frontend(role),
                "time_range": f"{start_sec:05.2f}s - {end_sec:05.2f}s",
                "scene_point": summary,
                "visual_summary": summary,
                "why_it_works": _segment_why_it_works(role, int(segment.get("sceneCount", 1) or 1), representative_texts),
                "transfer_note": _segment_transfer_note(role),
                "duration_sec": round(max(0.0, end_sec - start_sec), 3),
                "start_time_sec": start_sec,
                "end_time_sec": end_sec,
                "editing_takeaway": _segment_editing_takeaway(role),
                "representative_texts": representative_texts[:3],
                "source_scene_numbers": [
                    int(scene.get("scene_number", 0) or 0)
                    for scene in source_scenes
                    if int(scene.get("scene_number", 0) or 0) > 0
                ],
                "capture": _first_capture(source_scenes),
            }
        )
    return display


def _source_scenes_for_segment(segment: dict[str, Any], raw_scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    start_sec = _round_float(segment.get("startSec"), 0.0)
    end_sec = _round_float(segment.get("endSec"), start_sec)
    matched = []
    for scene in raw_scenes or []:
        scene_start = _scene_start_sec(scene)
        scene_end = _scene_end_sec(scene)
        if scene_end < start_sec or scene_start > end_sec:
            continue
        matched.append(scene)
    return matched


def _scene_role_for_frontend(role: str) -> str:
    if role == "hook":
        return "hook"
    if role == "proof":
        return "proof_or_demo"
    if role == "payoff":
        return "resolution"
    if role == "cta":
        return "cta"
    return "problem_setup"


def _first_capture(scenes: list[dict[str, Any]]) -> dict[str, Any]:
    for scene in scenes or []:
        capture = dict(scene.get("capture") or {})
        if capture:
            return capture
    return {}


def _segment_why_it_works(role: str, scene_count: int, texts: list[str]) -> str:
    text_hint = f" 대표 신호는 '{texts[0]}'입니다." if texts else ""
    if role == "hook":
        return f"첫 구간에서 볼 이유를 빠르게 제시해 이탈 전에 시선을 붙잡습니다.{text_hint}"
    if role == "problem":
        return f"{scene_count}개 컷을 한 문제 인식 흐름으로 묶어 뒤 해결 장면의 필요성을 만듭니다.{text_hint}"
    if role == "proof":
        return f"{scene_count}개 컷에서 실제 과정이나 화면 근거를 이어 보여줘 말뿐인 설명으로 보이지 않게 합니다.{text_hint}"
    if role == "payoff":
        return f"{scene_count}개 컷으로 앞선 과정의 결과와 감정적 보상을 회수합니다.{text_hint}"
    if role == "cta":
        return f"마지막 구간에서 메시지를 닫고 저장, 댓글, 구매 같은 다음 행동 여지를 만듭니다.{text_hint}"
    return f"{scene_count}개 컷을 하나의 전개 장치로 묶어 리듬을 유지합니다.{text_hint}"


def _segment_transfer_note(role: str) -> str:
    if role == "hook":
        return "우리 영상도 첫 1~2초 안에 결과, 질문, 반전 중 하나를 먼저 보여주는 편이 좋습니다."
    if role == "proof":
        return "과정 컷은 설명보다 손동작, 제품, 전후 차이가 화면에 직접 보이도록 설계합니다."
    if role == "payoff":
        return "결과 구간은 완성샷, 반응, 비교 중 하나로 시청자가 얻는 보상을 명확히 보여줍니다."
    if role == "cta":
        return "마지막은 저장, 댓글, 구매 등 한 가지 행동만 남기도록 좁힙니다."
    return "중간 전개는 한 장면에 한 정보만 담아 이해 속도를 유지합니다."


def _segment_editing_takeaway(role: str) -> str:
    if role == "hook":
        return "초반 정지 장치"
    if role == "proof":
        return "과정/근거 압축"
    if role == "payoff":
        return "결과 보상 회수"
    if role == "cta":
        return "행동 유도 또는 반응형 마무리"
    return "맥락 연결"


def _normalize_story_role(value: Any) -> str:
    raw = _string(value).lower().replace("-", "_").replace(" ", "_")
    if raw in {"hook", "intro", "opening"}:
        return "hook"
    if raw in {"problem", "problem_setup", "pain", "pain_point"}:
        return "problem"
    if raw in {"proof", "demo", "proof_or_demo", "solution", "evidence", "demonstration"}:
        return "proof"
    if raw in {"payoff", "bridge", "middle", "body", "resolution", "climax", "story"}:
        return "payoff"
    if raw in {"cta", "call_to_action", "ending", "outro"}:
        return "cta"
    return raw or "payoff"


def _story_segment_label(role: str) -> str:
    return {
        "hook": "HOOK",
        "problem": "PROBLEM",
        "proof": "PROOF",
        "payoff": "PAYOFF",
        "cta": "CTA",
    }.get(role, role.upper())


def _scene_start_sec(scene: dict[str, Any]) -> float:
    value = scene.get("start_time_sec", scene.get("startSec"))
    if value is None:
        value = scene.get("start")
    parsed = _round_float(value, -1.0)
    if parsed >= 0:
        return parsed
    return _time_range_part(scene, 0)


def _scene_end_sec(scene: dict[str, Any]) -> float:
    value = scene.get("end_time_sec", scene.get("endSec"))
    if value is None:
        value = scene.get("end")
    parsed = _round_float(value, -1.0)
    if parsed >= 0:
        return parsed
    return _time_range_part(scene, 1)


def _time_range_part(scene: dict[str, Any], index: int) -> float:
    raw = _string(scene.get("time_range") or scene.get("timeRange"))
    if not raw:
        return 0.0
    parts = raw.replace("초", "s").split("-")
    if len(parts) <= index:
        return 0.0
    cleaned = parts[index].strip().lower().replace("s", "")
    return _round_float(cleaned, 0.0)


def _scene_text_hint(scene: dict[str, Any]) -> str:
    subtitle_texts = scene.get("subtitle_texts") or scene.get("subtitleTexts") or []
    if isinstance(subtitle_texts, list):
        for item in subtitle_texts:
            text = _string(item)
            if text:
                return text
    return _string(scene.get("narration_excerpt") or scene.get("narration_summary") or scene.get("visual_summary"))


def _scene_segment_summary(scene: dict[str, Any], role: str) -> str:
    return _string(scene.get("scene_point") or scene.get("visual_summary")) or _default_story_segment_summary(role, 1, [])


def _merged_story_segment_summary(segment: dict[str, Any]) -> str:
    role = _string(segment.get("role"))
    scene_count = int(segment.get("sceneCount", 0) or 0)
    texts = list(segment.get("representativeTexts") or [])
    return _default_story_segment_summary(role, scene_count, texts)


def _default_story_segment_summary(role: str, scene_count: int, texts: list[str]) -> str:
    text_hint = f" 대표 신호는 '{texts[0]}'입니다." if texts else ""
    if role == "hook":
        return f"첫 인상 구간입니다. 핵심 메시지를 전면에 두고 시선을 멈추게 만듭니다.{text_hint}"
    if role == "problem":
        return f"문제 인지 구간입니다. {scene_count}개 장면을 통해 불편함과 맥락을 반복 자막/내레이션으로 각인시킵니다.{text_hint}"
    if role == "proof":
        return f"근거 제시 구간입니다. {scene_count}개 장면에서 실제 장면, 데모, 비교 근거로 주장을 확인시킵니다.{text_hint}"
    if role == "payoff":
        return f"전개 회수 구간입니다. {scene_count}개 장면으로 앞선 문제와 근거를 트렌드/결론 메시지로 연결합니다.{text_hint}"
    if role == "cta":
        return f"마무리 구간입니다. 핵심 메시지를 정리하고 시청자가 취할 행동을 좁힙니다.{text_hint}"
    return f"{scene_count}개 장면을 하나의 전개 구간으로 묶어 보여줍니다.{text_hint}"


def _limit_story_segments(segments: list[dict[str, Any]], limit: int = 6) -> list[dict[str, Any]]:
    if len(segments) <= limit:
        return segments
    compact: list[dict[str, Any]] = []
    middle: dict[str, Any] | None = None
    for segment in segments:
        role = _string(segment.get("role"))
        if role in {"hook", "cta"}:
            compact.append(segment)
            continue
        if middle is None:
            middle = dict(segment)
            middle["role"] = "payoff" if role == "payoff" else role
            middle["label"] = _story_segment_label(_string(middle["role"]))
            middle["representativeTexts"] = list(segment.get("representativeTexts") or [])
            continue
        if middle["role"] == role or len(compact) >= limit - 2:
            middle["endSec"] = max(float(middle["endSec"]), float(segment.get("endSec", 0.0) or 0.0))
            middle["sceneCount"] = int(middle.get("sceneCount", 0) or 0) + int(segment.get("sceneCount", 0) or 0)
            middle["representativeTexts"] = (list(middle.get("representativeTexts") or []) + list(segment.get("representativeTexts") or []))[:3]
            middle["summary"] = _merged_story_segment_summary(middle)
        else:
            compact.append(middle)
            middle = dict(segment)
    if middle is not None:
        compact.append(middle)
    return compact[:limit]


def _build_editing_directions(
    *,
    overview: dict[str, Any],
    scene_pacing_metrics: dict[str, Any],
    voice_style_metrics: dict[str, Any],
    subtitle_density: str,
    narration: str,
    clip_classification: dict[str, Any],
    text_events: list[dict[str, Any]],
    object_flow_hint: str,
) -> list[dict[str, str]]:
    avg_cut = _round_float(scene_pacing_metrics.get("avg_cut_duration_sec"), 0.0)
    cut_density = _round_float(scene_pacing_metrics.get("cut_density_per_10_sec"), 0.0)
    explicit = overview.get("editing_style")
    explicit_text = " / ".join(str(item) for item in explicit if item) if isinstance(explicit, list) else _string(explicit)
    graphic_hint = _structure_text_flow_hint(text_events) or f"자막은 {subtitle_density}로 운용됩니다."
    bgm_hint = f"내레이션은 {narration}입니다."
    if voice_style_metrics.get("silence_ratio") is not None:
        bgm_hint += f" 무음 비율은 약 {_round_float(voice_style_metrics.get('silence_ratio'), 0.0)}입니다."
    emphasis_hint = _join_non_empty([
        _subtitle_density_metric_hint(text_events=text_events, text_rhythm_metrics={}),
        _clip_visual_summary(clip_classification),
        object_flow_hint,
    ], fallback="반복 자막, 대표 프레임, 핵심 오브젝트로 강조점을 만듭니다.")
    return [
        {
            "key": "cut",
            "title": "컷",
            "summary": f"평균 컷 길이는 약 {avg_cut}초, 10초당 컷 밀도는 약 {cut_density}회입니다.",
        },
        {
            "key": "graphic",
            "title": "그래픽",
            "summary": _join_non_empty([explicit_text, graphic_hint], fallback="자막과 화면 텍스트로 핵심 메시지를 보강합니다."),
        },
        {
            "key": "bgm",
            "title": "BGM",
            "summary": bgm_hint,
        },
        {
            "key": "emphasis",
            "title": "강조",
            "summary": emphasis_hint,
        },
    ]


def _target_audience_text(
    *,
    overview: dict[str, Any],
    benchmark_profile: dict[str, Any],
    category: str,
    story_structure: str,
    subtitle_density: str,
) -> str:
    explicit = _string(overview.get("estimated_audience") or benchmark_profile.get("target_audience_guess"))
    if explicit and "아직" not in explicit:
        return _target_audience_sentence(
            f"{explicit} 중 {subtitle_density}과 {story_structure.split('.')[0]} 구조에 반응하는 시청자"
        )
    return (
        f"{category}에 관심이 있고, 스크롤 중 짧은 시간 안에 효용이나 결과를 확인하려는 시청자가 핵심 타겟입니다. "
        f"{subtitle_density} 때문에 소리 없이 보는 사용자도 메시지를 따라가기 쉽고, 문제 제기형 전개에 반응하는 실용 지향 시청자에게 특히 맞습니다."
    )


def _target_audience_sentence(value: Any) -> str:
    text = _string(value)
    if not text:
        return ""
    if text.endswith(("입니다.", "합니다.", "맞습니다.", "좋습니다.", "층입니다.", "군입니다.")):
        return text
    return f"{text}에게 가장 잘 맞는 숏폼입니다."


def _normalize_target_audience_keywords(value: Any, fallback_text: Any = "") -> list[str]:
    raw_items: list[str] = []
    if isinstance(value, list):
        raw_items = [_string(item) for item in value]
    else:
        text = _string(value)
        if text:
            raw_items = [part.strip() for part in text.replace("·", ",").split(",")]
    if not raw_items:
        fallback = _string(fallback_text)
        raw_items = [part.strip() for part in fallback.replace("·", ",").split(",")]
    keywords: list[str] = []
    for item in raw_items:
        cleaned = _clean_audience_keyword(item)
        if cleaned and cleaned not in keywords:
            keywords.append(cleaned)
        if len(keywords) >= 4:
            break
    return keywords


def _clean_audience_keyword(value: str) -> str:
    text = _string(value)
    if not text:
        return ""
    stop_phrases = [
        "핵심 시청자로 봅니다",
        "핵심 타겟입니다",
        "가장 잘 맞는 숏폼입니다",
        "시청자",
    ]
    for phrase in stop_phrases:
        text = text.replace(phrase, "")
    text = text.strip(" .")
    if len(text) > 24:
        text = text[:24].rstrip()
    return text


def _normalize_viral_point_cards_for_structure(
    value: Any,
    *,
    fallback_points: Any = None,
) -> list[dict[str, str]]:
    cards: list[dict[str, str]] = []
    if isinstance(value, list):
        for item in value:
            if not isinstance(item, dict):
                continue
            title = _truncate_text(item.get("title"), 18) or "바이럴 포인트"
            mechanism = _truncate_text(item.get("mechanism"), 80)
            summary = _truncate_text(item.get("summary"), 120)
            evidence = _truncate_text(item.get("evidence"), 140)
            if not any((mechanism, summary, evidence)):
                continue
            cards.append(
                {
                    "title": title,
                    "mechanism": mechanism or "반응 유도 메커니즘",
                    "summary": summary or evidence,
                    "evidence": evidence or summary,
                }
            )
            if len(cards) >= 5:
                break
    if cards:
        return cards

    fallback_items = fallback_points if isinstance(fallback_points, list) else []
    for index, item in enumerate(fallback_items[:3]):
        text = _truncate_text(item, 140)
        if not text:
            continue
        title, summary = _split_viral_point_text(text)
        cards.append(
            {
                "title": title or f"포인트 {index + 1}",
                "mechanism": "기존 분석 근거 기반 반응 장치",
                "summary": summary or text,
                "evidence": text,
            }
        )
    return cards


def _split_viral_point_text(value: str) -> tuple[str, str]:
    text = _string(value)
    if ":" not in text:
        return "", text
    title, summary = text.split(":", 1)
    return _truncate_text(title, 18), _truncate_text(summary, 120)


def _truncate_text(value: Any, max_len: int) -> str:
    text = " ".join(str(value or "").split()).strip()
    if len(text) > max_len:
        text = text[:max_len].rstrip()
    return text


def _viral_point_details(
    overview: dict[str, Any],
    benchmark_profile: dict[str, Any],
    scene_pacing_metrics: dict[str, Any],
    text_rhythm_metrics: dict[str, Any],
    *,
    clip_classification: dict[str, Any],
    object_flow_hint: str,
) -> list[str]:
    raw_points = [str(item).strip() for item in list(overview.get("viral_elements") or []) if str(item).strip()]
    if not raw_points:
        raw_points = ["초반 문제 제기", "짧은 자막 강조", "장면 근거 압축"]

    details: list[str] = []
    cut_density = _round_float(scene_pacing_metrics.get("cut_density_per_10_sec"), 0.0)
    text_density = _density_label(text_rhythm_metrics.get("text_density_level") or benchmark_profile.get("subtitle_density"))
    for point in raw_points[:5]:
        lowered = point.lower()
        if any(token in lowered for token in ("컷", "전환", "cut")):
            details.append(f"{point}: 10초당 약 {cut_density}회의 컷 변화가 있어 화면 정체감을 줄이고 다음 장면을 계속 기대하게 만듭니다.")
        elif any(token in lowered for token in ("자막", "텍스트", "subtitle")):
            details.append(f"{point}: {text_density}으로 핵심 문장을 화면에 고정해 음소거 시청자도 즉시 이해하게 만듭니다.")
        elif any(token in lowered for token in ("문제", "hook", "훅")):
            details.append(f"{point}: 시작하자마자 해결해야 할 상황을 던져 시청자가 그냥 넘기기 전에 이유를 제공합니다.")
        else:
            details.append(f"{point}: 단순 장식이 아니라 시청자가 '왜 계속 봐야 하는지'를 보강하는 반응 유도 장치로 작동합니다.")
    clip_hint = _clip_visual_summary(clip_classification)
    if clip_hint:
        details.append(f"시각 문법 반복: {clip_hint}")
    if object_flow_hint:
        details.append(f"오브젝트 반복: {object_flow_hint}")
    return details


def _clip_visual_summary(clip_classification: dict[str, Any]) -> str:
    clip_summary = dict(clip_classification.get("clip_evidence_summary") or {})
    dominant_label = _string(clip_summary.get("dominant_label") or clip_classification.get("clip_category"))
    if not dominant_label or dominant_label == "미분류":
        return ""
    dominant_frame_count = int(clip_summary.get("dominant_frame_count", 0) or 0)
    frame_count = int(clip_classification.get("clip_frame_count", 0) or 0)
    representative_frames = list(clip_summary.get("representative_frames") or [])
    lead = representative_frames[0] if representative_frames else {}
    lead_time = _round_float(lead.get("timestamp_sec"), -1.0)
    lead_text = (
        f"가장 강한 장면은 {lead_time}초 부근입니다."
        if lead_time >= 0.0
        else ""
    )
    scene_label_summaries = list(clip_summary.get("scene_label_summaries") or [])
    motif_clusters = list(clip_summary.get("visual_motif_clusters") or [])
    scene_hint = ""
    if scene_label_summaries:
        lead_scene = scene_label_summaries[0]
        scene_hint = (
            f"씬 단위로는 {len(scene_label_summaries)}개 구간 라벨이 정리되며 "
            f"첫 구간은 '{_string(lead_scene.get('dominant_label'))}'로 읽힙니다."
        )
    motif_hint = ""
    if motif_clusters:
        lead_motif = motif_clusters[0]
        motif_hint = (
            f"반복 모티프는 '{_string(lead_motif.get('label'))}' 계열로 "
            f"{int(lead_motif.get('frame_count', 0) or 0)}개 프레임에서 이어집니다."
        )
    if frame_count and dominant_frame_count:
        return _join_non_empty(
            [
                f"시각 프레임 기준으로는 '{dominant_label}' 문법이 우세합니다.",
                f"대표 프레임 {frame_count}장 중 {dominant_frame_count}장이 같은 방향으로 수렴합니다.",
                lead_text,
                scene_hint,
                motif_hint,
            ]
        )
    return _join_non_empty(
        [f"시각 프레임 기준으로는 '{dominant_label}' 문법이 우세합니다.", lead_text, scene_hint, motif_hint]
    )


def _clip_hook_signal_summary(clip_classification: dict[str, Any]) -> str:
    clip_summary = dict(clip_classification.get("clip_evidence_summary") or {})
    hook_frame_count = int(clip_summary.get("hook_frame_count", 0) or 0)
    dominant_label = _string(clip_summary.get("dominant_label") or clip_classification.get("clip_category"))
    if not hook_frame_count or not dominant_label or dominant_label == "미분류":
        return ""
    return f"초반/전환 프레임 {hook_frame_count}장도 '{dominant_label}' 문법으로 반복되어 첫인상을 더 강하게 고정합니다."


def _clip_hook_evidence_label(clip_classification: dict[str, Any]) -> str:
    clip_summary = dict(clip_classification.get("clip_evidence_summary") or {})
    dominant_label = _string(clip_summary.get("dominant_label") or clip_classification.get("clip_category"))
    hook_frame_count = int(clip_summary.get("hook_frame_count", 0) or 0)
    if not dominant_label or dominant_label == "미분류":
        return "미분류"
    if hook_frame_count:
        return f"{dominant_label} 반복 ({hook_frame_count}장)"
    return dominant_label


def _scene_object_summary(scene: dict[str, Any]) -> str:
    summary = _string(scene.get("object_summary"))
    if summary and "아직 충분하지" not in summary:
        return summary

    evidence = dict(scene.get("evidence") or {})
    object_events = list(scene.get("object_events") or evidence.get("object_events") or [])
    if not object_events:
        return ""

    person_frames = sum(1 for event in object_events if event.get("person_present"))
    product_frames = sum(1 for event in object_events if event.get("product_present"))
    max_person_ratio = max((float(event.get("person_ratio", 0.0) or 0.0) for event in object_events), default=0.0)
    max_product_ratio = max((float(event.get("product_ratio", 0.0) or 0.0) for event in object_events), default=0.0)
    parts: list[str] = []
    if person_frames:
        parts.append(f"인물 {person_frames}프레임, 최대 화면 비중 {round(max_person_ratio, 4)}")
    if product_frames:
        parts.append(f"제품/핸드헬드 오브젝트 {product_frames}프레임, 최대 화면 비중 {round(max_product_ratio, 4)}")
    if parts:
        return "오브젝트 타임라인에서 " + " / ".join(parts) + "가 확인됩니다."
    return ""


def _object_flow_summary(scenes: list[dict[str, Any]]) -> str:
    scene_summaries: list[str] = []
    for scene in scenes or []:
        summary = _scene_object_summary(scene)
        if not summary:
            continue
        scene_number = int(scene.get("scene_number", len(scene_summaries) + 1) or len(scene_summaries) + 1)
        role = _story_step_label(_string(scene.get("scene_role") or "scene"))
        scene_summaries.append(f"{scene_number}번 {role}: {summary}")

    if not scene_summaries:
        return ""
    return "오브젝트 타임라인 기준 " + " / ".join(scene_summaries[:4])


def _cta_strategy_text(
    value: Any,
    *,
    text_events: list[dict[str, Any]],
    cta_analysis: dict[str, Any] | None = None,
) -> str:
    analysis = dict(cta_analysis or {})
    summary = _string(analysis.get("summary"))
    evidence = [
        _string(item)
        for item in list(analysis.get("evidence") or [])
        if _string(item)
    ]
    if summary:
        return _join_non_empty([summary, " ".join(evidence[:2])])

    return ""


def _detect_cta_analysis(
    *,
    text_events: list[dict[str, Any]],
    transcript_segments: list[dict[str, Any]],
    scenes: list[dict[str, Any]],
) -> dict[str, Any]:
    duration_sec = _analysis_duration_sec(text_events=text_events, transcript_segments=transcript_segments, scenes=scenes)
    text_candidates = _last_window_text_candidates(text_events=text_events, duration_sec=duration_sec)
    transcript_candidates = _last_window_transcript_candidates(
        transcript_segments=transcript_segments,
        duration_sec=duration_sec,
    )
    scene_candidates = _last_scene_text_candidates(scenes)
    candidates = _dedupe_texts([*text_candidates, *transcript_candidates, *scene_candidates])

    explicit = [text for text in candidates if _has_explicit_cta_keyword(text)]
    if explicit:
        detected = _clean_display_text(explicit[-1])
        cta_type = _cta_type_from_text(detected)
        number_hint = " 숫자 강조가 포함됩니다." if _has_numberish_token(detected) else ""
        return {
            "type": cta_type,
            "explicit": True,
            "confidence": 0.86 if text_candidates else 0.74,
            "detectedText": detected,
            "summary": f"명시적 CTA가 감지됐습니다. 마지막 구간에서 '{detected}' 흐름으로 시청자의 다음 행동을 직접 요청합니다.{number_hint}",
            "evidence": _cta_evidence_lines(text_candidates=text_candidates, transcript_candidates=transcript_candidates, scene_candidates=scene_candidates),
        }

    implicit = [text for text in candidates if _has_implicit_closing_signal(text)]
    if implicit:
        return {
            "type": "implicit_closing",
            "explicit": False,
            "confidence": 0.58,
            "detectedText": "",
            "summary": "명시적 구매/댓글/저장 요청은 약합니다. 대신 마지막 반응형 멘트로 따라 해보고 싶은 저장 욕구를 간접적으로 만듭니다.",
            "evidence": _cta_evidence_lines(text_candidates=text_candidates, transcript_candidates=transcript_candidates, scene_candidates=scene_candidates),
        }

    return {
        "type": "none_detected",
        "explicit": False,
        "confidence": 0.28,
        "detectedText": "",
        "summary": "명시적 CTA는 감지되지 않았습니다. 댓글, 저장, 공유, 구매, 팔로우 같은 직접 행동 요청 문구가 없어 CTA가 약한 레퍼런스로 보는 편이 안전합니다.",
        "evidence": _cta_evidence_lines(text_candidates=text_candidates, transcript_candidates=transcript_candidates, scene_candidates=scene_candidates)
        or ["마지막 구간에서 댓글, 저장, 공유, 구매, 팔로우 등 직접 행동 요청 문구가 확인되지 않았습니다."],
    }


def _analysis_duration_sec(
    *,
    text_events: list[dict[str, Any]],
    transcript_segments: list[dict[str, Any]],
    scenes: list[dict[str, Any]],
) -> float:
    values: list[float] = []
    for event in text_events or []:
        values.append(_round_float(event.get("end_time_sec", event.get("time_sec")), 0.0))
    for segment in transcript_segments or []:
        values.append(_round_float(segment.get("end"), 0.0))
    for scene in scenes or []:
        values.append(_scene_end_sec(scene))
    return max(values, default=0.0)


def _last_window_start(duration_sec: float) -> float:
    if duration_sec <= 0:
        return 0.0
    return max(0.0, duration_sec - min(5.0, max(1.5, duration_sec * 0.28)))


def _last_window_text_candidates(*, text_events: list[dict[str, Any]], duration_sec: float) -> list[str]:
    start = _last_window_start(duration_sec)
    candidates = []
    for event in text_events or []:
        event_start = _round_float(event.get("start_time_sec", event.get("time_sec")), 0.0)
        emphasis = _text_event_emphasis(event)
        if event_start < start and emphasis != "cta":
            continue
        text = _clean_display_text(event.get("text"))
        if text:
            candidates.append(text)
    return candidates[-5:]


def _last_window_transcript_candidates(*, transcript_segments: list[dict[str, Any]], duration_sec: float) -> list[str]:
    start = _last_window_start(duration_sec)
    candidates = []
    for segment in transcript_segments or []:
        seg_end = _round_float(segment.get("end"), 0.0)
        if seg_end < start:
            continue
        text = _clean_display_text(segment.get("text"))
        if text:
            candidates.append(text)
    return candidates[-4:]


def _last_scene_text_candidates(scenes: list[dict[str, Any]]) -> list[str]:
    if not scenes:
        return []
    scene = dict(scenes[-1] or {})
    candidates = []
    for key in ("narration_summary", "narration_excerpt", "subtitle_summary", "scene_point", "visual_summary"):
        text = _clean_display_text(scene.get(key))
        if text:
            candidates.append(text)
    for item in list(scene.get("subtitle_texts") or [])[-3:]:
        text = _clean_display_text(item)
        if text:
            candidates.append(text)
    return candidates[-5:]


def _dedupe_texts(values: list[str]) -> list[str]:
    deduped = []
    for value in values:
        text = _clean_display_text(value)
        if not text or text in deduped:
            continue
        deduped.append(text)
    return deduped


_EXPLICIT_CTA_KEYWORDS = (
    "댓글",
    "저장",
    "공유",
    "팔로우",
    "구독",
    "구매",
    "주문",
    "링크",
    "확인",
    "문의",
    "신청",
    "예약",
    "dm",
    "DM",
    "프로필",
    "더보기",
    "클릭",
    "눌러",
    "남겨",
)


_IMPLICIT_CLOSING_KEYWORDS = (
    "먹으려고",
    "먹어보",
    "해보",
    "추천",
    "좋다",
    "괜찮",
    "앞으로",
    "이렇게",
    "한번",
    "마지막",
)


def _has_explicit_cta_keyword(value: Any) -> bool:
    text = _string(value)
    return any(keyword in text for keyword in _EXPLICIT_CTA_KEYWORDS)


def _has_implicit_closing_signal(value: Any) -> bool:
    text = _string(value)
    if not text:
        return False
    return any(keyword in text for keyword in _IMPLICIT_CLOSING_KEYWORDS)


def _has_numberish_token(value: Any) -> bool:
    return any(ch.isdigit() for ch in _string(value))


def _cta_type_from_text(value: Any) -> str:
    text = _string(value).lower()
    if any(keyword in text for keyword in ("댓글", "comment", "남겨")):
        return "comment"
    if any(keyword in text for keyword in ("저장", "공유", "share")):
        return "save_share"
    if any(keyword in text for keyword in ("팔로우", "구독", "follow", "subscribe")):
        return "follow"
    if any(keyword in text for keyword in ("구매", "주문", "링크", "확인", "문의", "신청", "예약", "클릭", "프로필", "더보기", "dm")):
        return "visit_or_purchase"
    return "explicit_cta"


def _cta_evidence_lines(
    *,
    text_candidates: list[str],
    transcript_candidates: list[str],
    scene_candidates: list[str],
) -> list[str]:
    lines = []
    if text_candidates:
        lines.append(f"마지막 구간 자막 후보: {_summarize_cta_candidate(text_candidates[-1])}")
    if transcript_candidates:
        lines.append(f"마지막 내레이션 후보: {_summarize_cta_candidate(transcript_candidates[-1])}")
    elif scene_candidates:
        lines.append(f"마지막 장면 후보: {_summarize_cta_candidate(scene_candidates[-1])}")
    return lines[:2]


def _summarize_cta_candidate(value: Any) -> str:
    text = _clean_display_text(value)
    if not text:
        return "감지 없음"
    if len(text) > 48:
        text = text[:48].rstrip() + "..."
    return f"'{text}'"


def _clean_display_text(value: Any) -> str:
    text = " ".join(_string(value).split())
    if not text:
        return ""
    if len(text) <= 1:
        return ""
    return text


def _category_label(value: Any) -> str:
    raw = _string(value)
    normalized = raw.lower().replace("_", "-").replace(" ", "-")
    mapping = {
        "product-promo": "상품 홍보형",
        "product-promotion": "상품 홍보형",
        "information": "정보 전달형",
        "review": "후기/리뷰형",
        "vlog": "브이로그형",
        "self-narrative": "자기서사형",
        "challenge-meme": "챌린지/밈 활용형",
        "interview-talk": "인터뷰/토크형",
        "tutorial": "튜토리얼형",
    }
    return mapping.get(normalized, raw or "숏폼")


def _pace_label(value: Any) -> str:
    normalized = _string(value).lower().replace("-", "_")
    if normalized in {"fast", "fast_pacing", "rapid", "high"}:
        return "빠른 템포"
    if normalized in {"slow", "slow_pacing", "low"}:
        return "느린 템포"
    if normalized in {"balanced", "balanced_pacing", "medium", "moderate"}:
        return "균형형 템포"
    return "균형형 템포"


def _density_label(value: Any) -> str:
    normalized = _string(value).lower().replace("-", "_")
    if normalized in {"high", "dense", "text_driven"}:
        return "높은 자막 밀도"
    if normalized in {"low", "sparse"}:
        return "낮은 자막 밀도"
    if normalized in {"medium", "balanced"}:
        return "중간 자막 밀도"
    return "중간 자막 밀도"


def _voice_rhythm_label(value: Any) -> str:
    normalized = _string(value).lower().replace("-", "_")
    if normalized in {"dense", "dense_voiceover", "fast_voiceover"}:
        return "고밀도 보이스오버"
    if normalized in {"dialogue", "conversational"}:
        return "대화형 내레이션"
    if normalized in {"silent", "none"}:
        return "무음/자막 중심 진행"
    if normalized in {"slow", "calm"}:
        return "차분한 내레이션"
    return "정보 전달형 내레이션"


def _cta_label(value: str) -> str:
    normalized = _string(value).lower().replace("-", "_")
    mapping = {
        "click_through": "클릭/상세 이동 유도",
        "purchase": "구매 유도",
        "buy": "구매 유도",
        "save_share": "저장/공유 유도",
        "share": "저장/공유 유도",
        "comment": "댓글 참여 유도",
        "follow": "팔로우 유도",
        "soft_engagement": "가벼운 반응 유도",
        "next_episode": "다음 편 기대 유도",
    }
    return mapping.get(normalized, _string(value) or "가벼운 반응 유도")


def _round_float(value: Any, default: float) -> float:
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return default


def _join_non_empty(parts: list[str], fallback: str = "") -> str:
    values = [str(part).strip() for part in parts if str(part).strip()]
    if values:
        return " ".join(values)
    return fallback


def _hook_text_event_count(text_events: list[dict[str, Any]]) -> int:
    return sum(1 for event in text_events or [] if _text_event_emphasis(event) == "hook")


def _cta_text_event_count(text_events: list[dict[str, Any]]) -> int:
    return sum(1 for event in text_events or [] if _text_event_emphasis(event) == "cta")


def _body_text_event_count(text_events: list[dict[str, Any]]) -> int:
    return sum(1 for event in text_events or [] if _text_event_emphasis(event) == "body")


def _hook_text_signal_summary(text_events: list[dict[str, Any]]) -> str:
    hook_events = [event for event in text_events or [] if _text_event_emphasis(event) == "hook"]
    if not hook_events:
        return ""
    lead = hook_events[0]
    lead_text = _string(lead.get("text"))
    lead_duration = _round_float(lead.get("duration_sec"), 0.0)
    if len(hook_events) >= 2:
        return (
            f"초반 자막도 강하게 개입합니다. 훅 구간 자막 이벤트가 {len(hook_events)}개 잡히고, "
            f"대표 문구는 '{lead_text or '감지된 첫 자막'}'이며 화면에 약 {lead_duration}초 이상 유지됩니다."
            f"{_text_visual_weight_sentence(lead)}"
        )
    return (
        f"초반 자막이 단독 훅 보조 역할을 합니다. 대표 문구는 '{lead_text or '감지된 첫 자막'}'이고 "
        f"약 {lead_duration}초 동안 시선을 붙잡습니다.{_text_visual_weight_sentence(lead)}"
    )


def _cta_text_signal_summary(text_events: list[dict[str, Any]]) -> str:
    cta_events = [event for event in text_events or [] if _text_event_emphasis(event) == "cta"]
    if not cta_events:
        return ""
    lead = cta_events[-1]
    lead_text = _string(lead.get("text"))
    occurrence_count = int(lead.get("occurrence_count", 1) or 1)
    duration = _round_float(lead.get("duration_sec"), 0.0)
    return (
        f"마지막 자막도 CTA를 받쳐줍니다. '{lead_text or '행동 유도 자막'}' 문구가 "
        f"{occurrence_count}회 포착됐고 약 {duration}초 동안 남아 행동 방향을 고정합니다."
        f"{_text_visual_weight_sentence(lead)}"
    )


def _structure_text_flow_hint(text_events: list[dict[str, Any]]) -> str:
    hook_count = _hook_text_event_count(text_events)
    body_count = _body_text_event_count(text_events)
    cta_count = _cta_text_event_count(text_events)
    hints: list[str] = []
    if hook_count:
        hints.append(f"초반에는 훅 자막 이벤트 {hook_count}개로 메시지를 빠르게 박습니다.")
    if body_count:
        hints.append(f"중반에는 설명/근거 자막 이벤트 {body_count}개로 이해를 밀어줍니다.")
    if cta_count:
        hints.append(f"마지막에는 CTA 자막 이벤트 {cta_count}개로 행동 유도를 다시 고정합니다.")
    large_count = sum(1 for event in text_events or [] if event.get("large_text"))
    number_count = sum(1 for event in text_events or [] if event.get("has_number"))
    if large_count:
        max_area = max((float(event.get("area_ratio_max", 0.0) or 0.0) for event in text_events or []), default=0.0)
        hints.append(f"대형 자막 이벤트 {large_count}개가 있고 최대 화면 점유율은 약 {round(max_area * 100, 1)}%입니다.")
    if number_count:
        tokens = _collect_text_number_tokens(text_events)
        token_hint = f" ({', '.join(tokens[:4])})" if tokens else ""
        hints.append(f"숫자 강조 자막 이벤트 {number_count}개가 포착됩니다{token_hint}.")
    return " ".join(hints)


def _subtitle_density_metric_hint(
    *,
    text_events: list[dict[str, Any]],
    text_rhythm_metrics: dict[str, Any],
) -> str:
    event_density = _round_float(text_rhythm_metrics.get("text_event_density_per_10_sec"), -1.0)
    pressure_score = _round_float(text_rhythm_metrics.get("subtitle_screen_pressure_score"), -1.0)
    if event_density < 0:
        max_end = max(
            (
                float(event.get("end_time_sec", event.get("time_sec", 0.0)) or 0.0)
                for event in text_events or []
            ),
            default=0.0,
        )
        if max_end > 0:
            event_density = round((len(text_events or []) / max(max_end, 1.0)) * 10.0, 3)
    if pressure_score < 0:
        pressure = 0.0
        max_end = max(
            (
                float(event.get("end_time_sec", event.get("time_sec", 0.0)) or 0.0)
                for event in text_events or []
            ),
            default=0.0,
        )
        for event in text_events or []:
            event_duration = max(float(event.get("duration_sec", 0.0) or 0.0), 0.25)
            event_area = float(event.get("area_ratio_avg", event.get("area_ratio_max", 0.0)) or 0.0)
            pressure += event_duration * event_area
        if max_end > 0:
            pressure_score = round(min(1.0, pressure / max(max_end, 1.0)), 5)
    if event_density < 0 and pressure_score < 0:
        return ""
    return (
        f"자막 밀도 지표는 10초당 약 {max(event_density, 0.0)}개 이벤트, "
        f"화면 압박도 {max(pressure_score, 0.0)}로 계산됩니다."
    )


def _text_event_emphasis(event: dict[str, Any]) -> str:
    return _string(event.get("emphasis")).lower()


def _text_visual_weight_sentence(event: dict[str, Any]) -> str:
    hints: list[str] = []
    area_ratio = _round_float(event.get("area_ratio_max"), 0.0)
    if area_ratio > 0:
        hints.append(f" 화면 점유율은 최대 약 {round(area_ratio * 100, 1)}%입니다.")
    if event.get("large_text"):
        hints.append(" 대형 자막으로 분류됩니다.")
    if event.get("has_number"):
        tokens = [str(token).strip() for token in list(event.get("number_tokens") or []) if str(token).strip()]
        token_hint = f"({', '.join(tokens[:4])})" if tokens else ""
        hints.append(f" 숫자 강조가 포함됩니다{token_hint}.")
    return "".join(hints)


def _collect_text_number_tokens(text_events: list[dict[str, Any]]) -> list[str]:
    tokens: list[str] = []
    for event in text_events or []:
        for token in list(event.get("number_tokens") or []):
            text = str(token).strip()
            if text and text not in tokens:
                tokens.append(text)
    return tokens
