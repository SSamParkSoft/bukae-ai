from __future__ import annotations

import re
from copy import deepcopy
from typing import Any
from urllib.parse import urlparse


class GeminiFrontendAnalysisNormalizationError(ValueError):
    """Raised when Gemini analysis cannot be safely converted to the public DTO."""


def normalize_gemini_frontend_analysis(
    raw_payload: dict[str, Any],
    *,
    source_url: str,
) -> dict[str, Any]:
    """Normalize Gemini structured analysis into the existing benchmark-analysis DTO.

    This function only normalizes contract values that Gemini can format
    inconsistently. It does not invent missing analysis content.
    """

    payload = deepcopy(raw_payload or {})
    tabs = _required_dict(payload, "normalized_analysis_tabs")
    tabs["version"] = "benchmark_analysis_tabs.v1"
    payload["analysisVersion"] = _string(payload.get("analysisVersion")) or "gemini_direct_frontend_analysis.v1"

    _normalize_source(tabs, source_url=source_url)
    _normalize_hook(tabs)
    _normalize_thumbnail(tabs)
    _normalize_structure(tabs)
    _validate_user_supplied_average_cut_claims(tabs)
    _inject_hook_pacing_evidence(tabs)
    _normalize_top_level(payload, tabs)
    _validate_visible_analysis_quality(payload, tabs)

    payload["normalized_analysis_tabs"] = tabs
    return payload


def build_gemini_direct_analysis_raw_payload(
    normalized_payload: dict[str, Any],
    *,
    source_url: str,
    token_probe: dict[str, Any] | None = None,
) -> dict[str, Any]:
    tabs = _required_dict(normalized_payload, "normalized_analysis_tabs")
    platform_type = _platform_from_url(source_url)
    benchmark_profile = dict(normalized_payload.get("benchmarkProfile") or {})
    analysis_evidence_summary = _build_analysis_evidence_summary(normalized_payload, tabs)
    scenes = list((tabs.get("structure") or {}).get("scenes") or [])
    scene_pacing_metrics = _derive_scene_pacing_metrics(tabs)
    structure = dict(tabs.get("structure") or {})
    structure["pacingMetrics"] = {
        "avgCutDurationSec": scene_pacing_metrics["avg_cut_duration_sec"],
        "cutDensityPer10Sec": scene_pacing_metrics["cut_density_per_10_sec"],
        "cutCount": scene_pacing_metrics["cut_count"],
        "durationSec": scene_pacing_metrics["duration_sec"],
        "basis": scene_pacing_metrics["basis"],
    }
    tabs["structure"] = structure

    return {
        "source_url": source_url,
        "normalized_source_url": source_url,
        "platform_type": platform_type,
        "normalized_analysis_tabs": tabs,
        "scene_pacing_metrics": scene_pacing_metrics,
        "analysis_evidence_summary": analysis_evidence_summary,
        "benchmark_breakdown": {
            "overview": {
                "core_summary": _string((tabs.get("structure") or {}).get("overview")),
                "story_structure": _string((tabs.get("structure") or {}).get("storyStructure")),
            },
            "scenes": scenes,
        },
        "skeleton_data": {
            "audio_metrics": {
                "narration_summary": _visible_audio_summary(tabs),
                "transcript_preview": _join_sentence_parts(
                    [_string(scene.get("narration_excerpt")) for scene in scenes[:5]]
                ),
                "transcript_segments": [
                    {
                        "start": scene.get("start_time_sec"),
                        "end": scene.get("end_time_sec"),
                        "text": _string(scene.get("narration_excerpt")),
                    }
                    for scene in scenes
                    if _string(scene.get("narration_excerpt"))
                ],
                "text_events": [],
            },
            "vision_metrics": {
                "scene_count": len(scenes),
                "object_timeline": [],
            },
            "clip_classification": {
                "clip_category": _string(benchmark_profile.get("content_category"))
                or _string(normalized_payload.get("videoTypeGuess")),
                "clip_frame_evidence": [],
            },
        },
        "generation_validation_context": {
            "total_cuts": max(1, int(scene_pacing_metrics.get("cut_count") or len(scenes) or 1)),
            "cps": 0.0,
            "silence_ratio": 0.0,
            "face_appears_in_video": _face_appears(tabs),
            "video_type": _string(benchmark_profile.get("content_category"))
            or _string(normalized_payload.get("videoTypeGuess")),
        },
        "token_probe": dict(token_probe or {}),
    }


def _normalize_source(tabs: dict[str, Any], *, source_url: str) -> None:
    source = dict(tabs.get("source") or {})
    video = dict(source.get("video") or {})
    metadata = dict(source.get("metadata") or {})

    video["status"] = _string(video.get("status")) or "ready"
    video["public_url"] = _string(video.get("public_url"))
    metadata["source_url"] = source_url
    metadata["platform_type"] = _platform_from_url(source_url)
    metadata["title"] = _string(metadata.get("title"))
    metadata["uploader"] = _string(metadata.get("uploader"))
    metadata["thumbnail_url"] = _string(metadata.get("thumbnail_url"))
    metadata["duration_sec"] = _number(metadata.get("duration_sec"))
    metadata["view_count"] = _number(metadata.get("view_count"))
    metadata["like_count"] = _number(metadata.get("like_count"))
    metadata["comment_count"] = _number(metadata.get("comment_count"))

    source["video"] = video
    source["metadata"] = metadata
    tabs["source"] = source


def _normalize_hook(tabs: dict[str, Any]) -> None:
    hook = _required_dict(tabs, "hook")
    core_card = _required_dict(hook, "coreCard")

    core_card["pacing"] = _normalize_pacing(core_card.get("pacing"))
    core_card["hookRange"] = _normalize_hook_range(core_card.get("hookRange"))
    core_card["openingType"] = _korean_display_label(core_card.get("openingType"))
    core_card["emotionTrigger"] = _korean_display_label(core_card.get("emotionTrigger"))
    hook["coreCard"] = core_card
    hook["coreAnalysis"] = _required_text(hook.get("coreAnalysis"), "normalized_analysis_tabs.hook.coreAnalysis")
    hook["evidence"] = _required_string_list(hook.get("evidence"), "normalized_analysis_tabs.hook.evidence")
    insight_box = dict(hook.get("insightBox") or {})
    for key in ("viewerPositioning", "visualHook", "firstSentence"):
        if key in insight_box:
            insight_box[key] = _korean_display_label(insight_box.get(key))
    hook["insightBox"] = insight_box
    tabs["hook"] = hook


def _normalize_thumbnail(tabs: dict[str, Any]) -> None:
    thumbnail = _required_dict(tabs, "thumbnail")
    thumbnail["coreAnalysis"] = _required_text(
        thumbnail.get("coreAnalysis"),
        "normalized_analysis_tabs.thumbnail.coreAnalysis",
    )
    thumbnail["evidence"] = _required_string_list(
        thumbnail.get("evidence"),
        "normalized_analysis_tabs.thumbnail.evidence",
    )
    for key in ("facePresence", "emotionTrigger", "layoutComposition"):
        if key in thumbnail:
            thumbnail[key] = _korean_display_label(thumbnail.get(key))
    tabs["thumbnail"] = thumbnail


def _normalize_structure(tabs: dict[str, Any]) -> None:
    structure = _required_dict(tabs, "structure")
    structure["overview"] = _required_text(
        structure.get("overview"),
        "normalized_analysis_tabs.structure.overview",
    )
    structure["directorComment"] = _required_text(
        structure.get("directorComment"),
        "normalized_analysis_tabs.structure.directorComment",
    )
    structure["storyStructure"] = _required_text(
        structure.get("storyStructure"),
        "normalized_analysis_tabs.structure.storyStructure",
    )
    structure["targetAudience"] = _required_text(
        structure.get("targetAudience"),
        "normalized_analysis_tabs.structure.targetAudience",
    )
    structure["trendContext"] = _required_text(
        structure.get("trendContext"),
        "normalized_analysis_tabs.structure.trendContext",
    )
    structure["ctaStrategy"] = _required_text(
        structure.get("ctaStrategy"),
        "normalized_analysis_tabs.structure.ctaStrategy",
    )
    structure["editingDirections"] = _normalize_editing_directions(structure.get("editingDirections"))
    structure["viralPointCards"] = _normalize_viral_point_cards(structure.get("viralPointCards"))
    structure["scenes"] = [_normalize_scene(scene) for scene in list(structure.get("scenes") or [])]
    if len(structure["scenes"]) < 3:
        raise GeminiFrontendAnalysisNormalizationError(
            "normalized_analysis_tabs.structure.scenes requires at least 3 items"
        )
    tabs["structure"] = structure


def _normalize_top_level(payload: dict[str, Any], tabs: dict[str, Any]) -> None:
    benchmark_profile = dict(payload.get("benchmarkProfile") or {})
    if "edit_pace" in benchmark_profile:
        benchmark_profile["edit_pace"] = _normalize_pacing(benchmark_profile.get("edit_pace"))
    payload["benchmarkProfile"] = benchmark_profile

    if "editPace" in payload:
        payload["editPace"] = _normalize_pacing(payload.get("editPace"))

    payload["benchmarkDna"] = dict(payload.get("benchmarkDna") or {})

    structure = dict(tabs.get("structure") or {})
    payload["directorComment"] = _required_text(
        payload.get("directorComment") or structure.get("directorComment"),
        "directorComment",
    )


def _normalize_editing_directions(value: Any) -> list[dict[str, str]]:
    directions: list[dict[str, str]] = []
    for item in list(value or []):
        if not isinstance(item, dict):
            continue
        key = _normalize_editing_key(item.get("key") or item.get("title"))
        title = _string(item.get("title"))
        summary = _required_text(item.get("summary"), "editingDirections.summary")
        if not title or not summary:
            raise GeminiFrontendAnalysisNormalizationError("editingDirections items require title and summary")
        directions.append({"key": key, "title": title, "summary": summary})
    if len(directions) < 5:
        raise GeminiFrontendAnalysisNormalizationError(
            "normalized_analysis_tabs.structure.editingDirections requires at least 5 items"
        )
    return directions


def _normalize_viral_point_cards(value: Any) -> list[dict[str, str]]:
    cards: list[dict[str, str]] = []
    for item in list(value or []):
        if not isinstance(item, dict):
            continue
        title = _string(item.get("title"))
        summary = _required_text(item.get("summary"), "viralPointCards.summary")
        if not title or not summary:
            raise GeminiFrontendAnalysisNormalizationError("viralPointCards items require title and summary")
        cards.append({"title": title, "summary": summary})
    if len(cards) < 4:
        raise GeminiFrontendAnalysisNormalizationError(
            "normalized_analysis_tabs.structure.viralPointCards requires at least 4 items"
        )
    return cards


def _normalize_scene(scene: Any) -> dict[str, Any]:
    if not isinstance(scene, dict):
        raise GeminiFrontendAnalysisNormalizationError("structure.scenes items must be objects")
    result = dict(scene)
    result["scene_number"] = int(_number(result.get("scene_number")) or 0)
    result["scene_role"] = _normalize_scene_role(result.get("scene_role"))
    result["start_time_sec"] = _number(result.get("start_time_sec"))
    result["end_time_sec"] = _number(result.get("end_time_sec"))
    result["duration_sec"] = _number(result.get("duration_sec"))
    if not _string(result.get("time_range")):
        result["time_range"] = _format_time_range(result["start_time_sec"], result["end_time_sec"])
    for key in ("scene_point", "why_it_works", "transfer_note", "visual_summary", "narration_excerpt", "editing_takeaway"):
        result[key] = _string(result.get(key))
    if result["scene_number"] <= 0:
        raise GeminiFrontendAnalysisNormalizationError("scene_number must be positive")
    for key in ("scene_point", "why_it_works"):
        if not result[key]:
            raise GeminiFrontendAnalysisNormalizationError(f"structure.scenes items require {key}")
    _required_text(result["scene_point"], "structure.scenes.scene_point")
    _required_text(result["why_it_works"], "structure.scenes.why_it_works")
    result["transfer_note"] = _required_text(
        result.get("transfer_note"),
        "structure.scenes.transfer_note",
    )
    return result


def _normalize_detail_object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    result = dict(value)
    for key, item in list(result.items()):
        if key == "evidence":
            result[key] = [_korean_display_label(text) for text in _string_list(item)]
        elif isinstance(item, str):
            result[key] = _korean_display_label(item)
    return result


def _build_analysis_evidence_summary(normalized_payload: dict[str, Any], tabs: dict[str, Any]) -> dict[str, Any]:
    structure = dict(tabs.get("structure") or {})
    hook = dict(tabs.get("hook") or {})
    viral_cards = list(structure.get("viralPointCards") or [])
    scenes = list(structure.get("scenes") or [])
    directions = list(structure.get("editingDirections") or [])

    headline = _string(normalized_payload.get("directorComment")) or _string(structure.get("directorComment"))
    hook_summary = _string(hook.get("coreAnalysis"))
    editing_summary = _summarize_directions(directions, ("cut", "emphasis", "camera", "visual", "전환", "구도", "강조"))
    subtitle_summary = _summarize_directions(directions, ("graphic", "subtitle", "text", "자막", "그래픽", "텍스트"))
    audio_summary = _visible_audio_summary(tabs)
    proof_summary = _join_sentence_parts(
        [_string(scene.get("why_it_works")) for scene in scenes[:3]]
    )
    cta_summary = _string(structure.get("ctaStrategy"))
    key_points = [_string(card.get("summary")) for card in viral_cards if isinstance(card, dict)][:5]

    result = {
        "headline": headline,
        "hook_summary": hook_summary,
        "editing_summary": editing_summary,
        "subtitle_summary": subtitle_summary,
        "audio_summary": audio_summary,
        "proof_summary": proof_summary,
        "cta_summary": cta_summary,
        "key_points": key_points,
    }
    for key, value in result.items():
        if key == "key_points":
            if not value:
                raise GeminiFrontendAnalysisNormalizationError("visible analysis key_points is required")
        elif not _string(value):
            raise GeminiFrontendAnalysisNormalizationError(f"visible analysis {key} is required")
    return result


def _summarize_directions(directions: list[Any], keywords: tuple[str, ...]) -> str:
    matched: list[str] = []
    for item in directions:
        if not isinstance(item, dict):
            continue
        haystack = " ".join([_string(item.get("key")), _string(item.get("title")), _string(item.get("summary"))]).lower()
        if any(keyword.lower() in haystack for keyword in keywords):
            matched.append(_string(item.get("summary")))
    if not matched:
        matched = [_string(item.get("summary")) for item in directions if isinstance(item, dict)]
    return _join_sentence_parts(matched[:2])


def _visible_audio_summary(tabs: dict[str, Any]) -> str:
    structure = dict(tabs.get("structure") or {})
    directions = list(structure.get("editingDirections") or [])
    audio_summary = _summarize_directions(
        directions,
        ("bgm", "audio", "voice", "sound", "오디오", "음성", "내레이션", "효과음", "소리"),
    )
    if audio_summary:
        return audio_summary
    scenes = list(structure.get("scenes") or [])
    return _join_sentence_parts([_string(scene.get("narration_excerpt")) for scene in scenes[:3]])


def _inject_hook_pacing_evidence(tabs: dict[str, Any]) -> None:
    hook = dict(tabs.get("hook") or {})
    evidence = _string_list(hook.get("evidence"))
    if any("평균 컷 길이" in item for item in evidence):
        hook["evidence"] = evidence
        tabs["hook"] = hook
        return
    metrics = _derive_scene_pacing_metrics(tabs)
    if metrics["basis"] != "story_segments":
        hook["evidence"] = evidence
        tabs["hook"] = hook
        return
    evidence.append(f"평균 컷 길이: {metrics['avg_cut_duration_sec']}초")
    hook["evidence"] = evidence
    tabs["hook"] = hook


def _derive_scene_pacing_metrics(tabs: dict[str, Any]) -> dict[str, Any]:
    source_metadata = dict((tabs.get("source") or {}).get("metadata") or {})
    structure = dict(tabs.get("structure") or {})
    scenes = list(structure.get("scenes") or [])
    story_segments = list(structure.get("storySegments") or [])

    duration_sec = _number(source_metadata.get("duration_sec"))
    if duration_sec <= 0 and scenes:
        duration_sec = max(_number(scene.get("end_time_sec")) for scene in scenes)
    if duration_sec <= 0 and scenes:
        duration_sec = sum(_number(scene.get("duration_sec")) for scene in scenes)

    segment_cut_count = sum(int(_number(segment.get("sceneCount"))) for segment in story_segments if isinstance(segment, dict))
    cut_count = segment_cut_count if segment_cut_count > 0 else len(scenes)
    basis = "story_segments" if segment_cut_count > 0 else "scenes"

    if duration_sec <= 0 or cut_count <= 0:
        raise GeminiFrontendAnalysisNormalizationError("duration_sec and scene count are required for pacing metrics")

    return {
        "avg_cut_duration_sec": round(duration_sec / cut_count, 3),
        "cut_density_per_10_sec": round((cut_count / duration_sec) * 10, 3),
        "cut_count": int(cut_count),
        "duration_sec": round(duration_sec, 3),
        "basis": basis,
    }


def _validate_user_supplied_average_cut_claims(tabs: dict[str, Any]) -> None:
    metrics = _derive_scene_pacing_metrics(tabs)
    claims: list[float] = []
    for text in _visible_analysis_texts(tabs):
        if "평균 컷 길이" not in text:
            continue
        claims.extend(float(match) for match in re.findall(r"(\d+(?:\.\d+)?)\s*초", text))
    if not claims:
        return
    if metrics["basis"] != "story_segments":
        raise GeminiFrontendAnalysisNormalizationError(
            "average cut length evidence requires storySegments sceneCount"
        )
    expected = float(metrics["avg_cut_duration_sec"])
    for value in claims:
        if abs(value - expected) > 0.15:
            raise GeminiFrontendAnalysisNormalizationError(
                f"average cut length evidence is inconsistent with storySegments: expected {expected}, got {value}"
            )


def _validate_visible_analysis_quality(payload: dict[str, Any], tabs: dict[str, Any]) -> None:
    thumbnail = dict(tabs.get("thumbnail") or {})
    hook = dict(tabs.get("hook") or {})
    structure = dict(tabs.get("structure") or {})

    _require_text_density(
        thumbnail.get("coreAnalysis"),
        "normalized_analysis_tabs.thumbnail.coreAnalysis",
        min_chars=45,
        min_sentences=2,
    )
    _require_text_density(
        hook.get("coreAnalysis"),
        "normalized_analysis_tabs.hook.coreAnalysis",
        min_chars=55,
        min_sentences=2,
    )
    _require_text_density(
        structure.get("overview"),
        "normalized_analysis_tabs.structure.overview",
        min_chars=55,
        min_sentences=1,
    )
    _require_text_density(
        structure.get("directorComment"),
        "normalized_analysis_tabs.structure.directorComment",
        min_chars=140,
        min_sentences=3,
    )
    _require_transfer_language(
        structure.get("directorComment"),
        "normalized_analysis_tabs.structure.directorComment",
    )
    _require_text_density(
        structure.get("trendContext"),
        "normalized_analysis_tabs.structure.trendContext",
        min_chars=90,
        min_sentences=2,
    )
    _require_text_density(
        structure.get("ctaStrategy"),
        "normalized_analysis_tabs.structure.ctaStrategy",
        min_chars=85,
        min_sentences=2,
    )

    for index, item in enumerate(list(structure.get("editingDirections") or []), start=1):
        if not isinstance(item, dict):
            continue
        summary = _require_text_density(
            item.get("summary"),
            f"normalized_analysis_tabs.structure.editingDirections[{index}].summary",
            min_chars=45,
            min_sentences=1,
        )
        title = _string(item.get("title"))
        if title and summary.replace(" ", "") == title.replace(" ", ""):
            raise GeminiFrontendAnalysisNormalizationError(
                f"editingDirections[{index}].summary repeats title without analysis"
            )

    for index, item in enumerate(list(structure.get("viralPointCards") or []), start=1):
        if not isinstance(item, dict):
            continue
        _require_text_density(
            item.get("summary"),
            f"normalized_analysis_tabs.structure.viralPointCards[{index}].summary",
            min_chars=55,
            min_sentences=1,
        )

    for index, scene in enumerate(list(structure.get("scenes") or []), start=1):
        if not isinstance(scene, dict):
            continue
        _require_text_density(
            scene.get("scene_point"),
            f"normalized_analysis_tabs.structure.scenes[{index}].scene_point",
            min_chars=55,
            min_sentences=1,
        )
        _require_text_density(
            scene.get("why_it_works"),
            f"normalized_analysis_tabs.structure.scenes[{index}].why_it_works",
            min_chars=70,
            min_sentences=2,
        )
        _require_text_density(
            scene.get("transfer_note"),
            f"normalized_analysis_tabs.structure.scenes[{index}].transfer_note",
            min_chars=30,
            min_sentences=1,
        )

    _require_text_density(
        payload.get("directorComment"),
        "directorComment",
        min_chars=140,
        min_sentences=3,
    )
    _require_transfer_language(payload.get("directorComment"), "directorComment")


def _require_text_density(value: Any, key: str, *, min_chars: int, min_sentences: int) -> str:
    text = _required_text(value, key)
    if len(text) < min_chars:
        raise GeminiFrontendAnalysisNormalizationError(
            f"{key} is too thin: requires at least {min_chars} chars"
        )
    sentence_count = _sentence_count(text)
    if sentence_count < min_sentences:
        raise GeminiFrontendAnalysisNormalizationError(
            f"{key} is too thin: requires at least {min_sentences} sentences"
        )
    _reject_low_context_generic_text(text, key)
    return text


def _require_transfer_language(value: Any, key: str) -> None:
    text = _string(value)
    transfer_markers = (
        "다음 기획",
        "다음 콘텐츠",
        "새 영상",
        "새 콘텐츠",
        "다른 영상",
        "가져가",
        "활용",
        "적용",
        "복제",
        "그대로",
        "바꿔",
        "옮겨",
        "변환",
        "주의",
        "전이",
    )
    if not any(marker in text for marker in transfer_markers):
        raise GeminiFrontendAnalysisNormalizationError(
            f"{key} requires transferable strategy language"
        )


def _reject_low_context_generic_text(text: str, key: str) -> None:
    generic_phrases = (
        "호기심을 유발",
        "몰입감을 높",
        "이탈을 방지",
        "신뢰감을 줍",
        "구매 욕구를 자극",
        "시각적으로 증명",
        "전문성을 부여",
        "바이럴 요소",
    )
    concrete_markers = (
        "자막",
        "문구",
        "화면",
        "장면",
        "구도",
        "색",
        "소리",
        "효과음",
        "컷",
        "제품",
        "가격",
        "얼굴",
        "표정",
        "손",
        "댓글",
        "저장",
        "구매",
        "방문",
        "팔로우",
        "00:",
        "초",
    )
    if any(phrase in text for phrase in generic_phrases) and not any(marker in text for marker in concrete_markers):
        raise GeminiFrontendAnalysisNormalizationError(f"{key} uses generic analysis without visible evidence")
    if any(phrase in text for phrase in generic_phrases) and len(text) < 65:
        raise GeminiFrontendAnalysisNormalizationError(f"{key} uses generic analysis without enough context")


def _visible_analysis_texts(tabs: dict[str, Any]) -> list[str]:
    texts: list[str] = []
    thumbnail = dict(tabs.get("thumbnail") or {})
    hook = dict(tabs.get("hook") or {})
    structure = dict(tabs.get("structure") or {})

    for key in ("mainText", "layoutComposition", "ctrGrade", "facePresence", "emotionTrigger", "coreAnalysis"):
        texts.append(_string(thumbnail.get(key)))
    texts.extend(_string_list(thumbnail.get("evidence")))
    texts.extend(_string_list(thumbnail.get("visualElements")))

    core_card = dict(hook.get("coreCard") or {})
    insight_box = dict(hook.get("insightBox") or {})
    for key in ("hookRange", "openingType", "emotionTrigger", "pacing"):
        texts.append(_string(core_card.get(key)))
    for key in ("viewerPositioning", "visualHook", "firstSentence"):
        texts.append(_string(insight_box.get(key)))
    texts.append(_string(hook.get("coreAnalysis")))
    texts.extend(_string_list(hook.get("evidence")))

    for key in ("overview", "directorComment", "storyStructure", "targetAudience", "trendContext", "ctaStrategy"):
        texts.append(_string(structure.get(key)))
    texts.extend(_string_list(structure.get("targetAudienceKeywords")))
    texts.extend(_string_list(structure.get("viralPoints")))
    for item in list(structure.get("storySegments") or []):
        if isinstance(item, dict):
            for key in ("role", "label", "summary"):
                texts.append(_string(item.get(key)))
            texts.extend(_string_list(item.get("representativeTexts")))
    for item in list(structure.get("editingDirections") or []):
        if isinstance(item, dict):
            for key in ("title", "summary"):
                texts.append(_string(item.get(key)))
    for item in list(structure.get("viralPointCards") or []):
        if isinstance(item, dict):
            for key in ("title", "summary"):
                texts.append(_string(item.get(key)))
    for scene in list(structure.get("scenes") or []):
        if isinstance(scene, dict):
            for key in (
                "time_range",
                "scene_point",
                "why_it_works",
                "transfer_note",
                "visual_summary",
                "narration_excerpt",
                "editing_takeaway",
            ):
                texts.append(_string(scene.get(key)))
    return [text for text in texts if text]


def _sentence_count(text: str) -> int:
    parts = [part.strip() for part in re.split(r"[.!?。！？\n]+", text) if part.strip()]
    if parts:
        return len(parts)
    return 1 if _string(text) else 0


def _normalize_pacing(value: Any) -> str:
    text = _string(value).lower()
    if any(token in text for token in ("fast", "빠름", "빠른", "고속", "high", "dense")):
        return "fast"
    if any(token in text for token in ("medium", "중간", "보통", "balanced", "균형")):
        return "medium"
    if any(token in text for token in ("slow", "느림", "느린", "낮은")):
        return "slow"
    raise GeminiFrontendAnalysisNormalizationError(f"unsupported pacing value: {value}")


def _normalize_hook_range(value: Any) -> str:
    text = _string(value)
    numbers = [float(match) for match in re.findall(r"\d+(?:\.\d+)?", text)]
    if not numbers:
        raise GeminiFrontendAnalysisNormalizationError(f"unsupported hookRange value: {value}")
    start = numbers[0] if len(numbers) >= 2 else 0.0
    end = numbers[-1]
    if len(numbers) >= 4 and ":" in text:
        start = numbers[0] * 60 + numbers[1]
        end = numbers[2] * 60 + numbers[3]
    if end <= start:
        end = max(start + 1.0, end)
    return f"{_format_sec(start)}~{_format_sec(end)}초"


def _normalize_scene_role(value: Any) -> str:
    text = _string(value).lower().replace("-", "_").replace(" ", "_")
    mapping = {
        "hook": "hook",
        "problem": "problem_setup",
        "problem_setup": "problem_setup",
        "proof": "proof_or_demo",
        "demo": "proof_or_demo",
        "proof_or_demo": "proof_or_demo",
        "payoff": "payoff",
        "cta": "cta",
        "closing": "cta",
        "resolution": "resolution",
        "outro": "resolution",
    }
    normalized = mapping.get(text)
    if not normalized:
        raise GeminiFrontendAnalysisNormalizationError(f"unsupported scene_role value: {value}")
    return normalized


def _normalize_editing_key(value: Any) -> str:
    text = _string(value).lower()
    if any(token in text for token in ("cut", "컷", "전환", "rhythm")):
        return "cut"
    if any(token in text for token in ("graphic", "subtitle", "자막", "그래픽", "text")):
        return "graphic"
    if any(token in text for token in ("bgm", "audio", "voice", "오디오", "음성", "내레이션")):
        return "bgm"
    if any(token in text for token in ("camera", "composition", "angle", "카메라", "구도", "앵글", "클로즈업")):
        return "camera"
    if any(token in text for token in ("color", "space", "background", "색", "공간", "배경")):
        return "color"
    if any(token in text for token in ("emphasis", "강조", "focus", "visual")):
        return "emphasis"
    return text or "custom"


def _korean_display_label(value: Any) -> str:
    text = _string(value)
    normalized = text.strip().lower().replace("_", "-")
    mapping = {
        "curiosity": "호기심 자극",
        "appetite": "식욕 자극",
        "result-first": "결과 선공개형",
        "result first": "결과 선공개형",
        "result_first": "결과 선공개형",
        "visual-hook": "비주얼 후킹형",
        "visual hook": "비주얼 후킹형",
        "voiceover": "빠른 설명형 내레이션",
        "voice-over": "빠른 설명형 내레이션",
        "fast": "빠른 전개",
        "medium": "중간 템포",
        "slow": "느린 전개",
        "energetic": "활기찬 추천 톤",
        "friendly": "친근한 추천 톤",
        "none": "없음",
        "no face": "얼굴 노출 없음",
        "no-face": "얼굴 노출 없음",
        "absent": "없음",
        "present": "있음",
        "partial": "일부 노출",
    }
    return mapping.get(normalized, text)


def _platform_from_url(url: str) -> str:
    host = urlparse(url or "").netloc.lower()
    if "youtube.com" in host or "youtu.be" in host:
        return "YOUTUBE"
    if "instagram.com" in host:
        return "INSTAGRAM"
    if "tiktok.com" in host:
        return "TIKTOK"
    return "UNKNOWN"


def _face_appears(tabs: dict[str, Any]) -> bool:
    thumbnail = dict(tabs.get("thumbnail") or {})
    value = _string(thumbnail.get("facePresence")).lower()
    return value in {"있음", "yes", "true", "partial", "부분"}


def _required_dict(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise GeminiFrontendAnalysisNormalizationError(f"{key} is required")
    return dict(value)


def _required_text(value: Any, key: str) -> str:
    text = _string(value)
    if not text:
        raise GeminiFrontendAnalysisNormalizationError(f"{key} is required")
    return text


def _required_string_list(value: Any, key: str) -> list[str]:
    items = _string_list(value)
    if not items:
        raise GeminiFrontendAnalysisNormalizationError(f"{key} is required")
    return items


def _string(value: Any) -> str:
    return str(value or "").strip()


def _string_list(value: Any) -> list[str]:
    return [_string(item) for item in list(value or []) if _string(item)]


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _format_sec(value: float) -> str:
    if abs(value - round(value)) < 0.001:
        return str(int(round(value)))
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _format_time_range(start: float, end: float) -> str:
    return f"{_format_sec(start)}~{_format_sec(end)}초"


def _join_sentence_parts(parts: list[str]) -> str:
    cleaned = [_string(part).rstrip(".") for part in parts if _string(part)]
    return ". ".join(cleaned) + ("." if cleaned else "")
