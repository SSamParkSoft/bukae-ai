from __future__ import annotations

import re
from copy import deepcopy
from typing import Any
from urllib.parse import urlparse


class GeminiFrontendAnalysisNormalizationError(ValueError):
    """Raised when Gemini analysis cannot be safely converted to the public DTO."""


_ALLOWED_CTA_TYPES = {"explicit", "implicit_closing", "none_detected"}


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
    _normalize_structure(tabs)
    _normalize_top_level(payload, tabs)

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
    source_metadata = dict((tabs.get("source") or {}).get("metadata") or {})
    benchmark_profile = dict(normalized_payload.get("benchmarkProfile") or {})
    benchmark_dna = dict(normalized_payload.get("benchmarkDna") or {})
    risk_report = dict(normalized_payload.get("riskReport") or {})
    analysis_evidence_summary = _build_analysis_evidence_summary(normalized_payload, tabs)
    scenes = list((tabs.get("structure") or {}).get("scenes") or [])

    return {
        "source_url": source_url,
        "normalized_source_url": source_url,
        "platform_type": platform_type,
        "source_metadata": source_metadata,
        "normalized_analysis_tabs": tabs,
        "content_classification": {
            "content_category": _string(benchmark_profile.get("content_category"))
            or _string(normalized_payload.get("videoTypeGuess")),
        },
        "benchmark_profile": benchmark_profile,
        "benchmark_dna": benchmark_dna,
        "risk_report": risk_report,
        "analysis_evidence_summary": analysis_evidence_summary,
        "benchmark_breakdown": {
            "overview": {
                "core_summary": _string((tabs.get("structure") or {}).get("overview")),
                "story_structure": _string((tabs.get("structure") or {}).get("storyStructure")),
            },
            "scenes": scenes,
        },
        "skeleton_data": {
            "normalized_analysis_tabs": tabs,
            "analysis_evidence_summary": analysis_evidence_summary,
            "audio_metrics": {
                "narration_summary": _string(
                    ((tabs.get("structure") or {}).get("audioNarrationAnalysis") or {}).get("speechRole")
                ),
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
            "total_cuts": max(1, len(scenes)),
            "cps": 0.0,
            "silence_ratio": 0.0,
            "face_appears_in_video": _face_appears(tabs),
            "video_type": _string(benchmark_profile.get("content_category"))
            or _string(normalized_payload.get("videoTypeGuess")),
        },
        "gemini_direct_frontend_analysis": normalized_payload,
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
    hook["coreCard"] = core_card
    tabs["hook"] = hook


def _normalize_structure(tabs: dict[str, Any]) -> None:
    structure = _required_dict(tabs, "structure")
    cta_analysis = _normalize_cta_analysis(structure.get("ctaAnalysis"))
    structure["ctaAnalysis"] = cta_analysis
    structure["ctaStrategy"] = _normalize_cta_strategy(structure.get("ctaStrategy"), cta_analysis)
    structure["directorComment"] = _normalize_required_detail_text(
        structure.get("directorComment"),
        field_name="normalized_analysis_tabs.structure.directorComment",
        min_length=30,
    )
    structure["editingAnalysis"] = _normalize_detail_object(
        structure.get("editingAnalysis"),
        field_name="normalized_analysis_tabs.structure.editingAnalysis",
        required_keys=("cutRhythm", "cameraComposition", "visualFocus", "transitionStyle"),
    )
    structure["subtitleAnalysis"] = _normalize_detail_object(
        structure.get("subtitleAnalysis"),
        field_name="normalized_analysis_tabs.structure.subtitleAnalysis",
        required_keys=("style", "density", "placement", "emphasisMethod"),
    )
    structure["audioNarrationAnalysis"] = _normalize_detail_object(
        structure.get("audioNarrationAnalysis"),
        field_name="normalized_analysis_tabs.structure.audioNarrationAnalysis",
        required_keys=("mode", "pace", "tone", "speechRole", "soundOrBgmRole"),
        allow_short_keys=("mode",),
    )
    structure["editingDirections"] = _normalize_editing_directions(structure.get("editingDirections"))
    structure["scenes"] = [_normalize_scene(scene) for scene in list(structure.get("scenes") or [])]
    if not structure["scenes"]:
        raise GeminiFrontendAnalysisNormalizationError("normalized_analysis_tabs.structure.scenes is required")
    tabs["structure"] = structure


def _normalize_top_level(payload: dict[str, Any], tabs: dict[str, Any]) -> None:
    benchmark_profile = dict(payload.get("benchmarkProfile") or {})
    if "edit_pace" in benchmark_profile:
        benchmark_profile["edit_pace"] = _normalize_pacing(benchmark_profile.get("edit_pace"))
    payload["benchmarkProfile"] = benchmark_profile

    if "editPace" in payload:
        payload["editPace"] = _normalize_pacing(payload.get("editPace"))

    benchmark_dna = dict(payload.get("benchmarkDna") or {})
    structure = dict(tabs.get("structure") or {})
    cta_analysis = dict(structure.get("ctaAnalysis") or {})
    if cta_analysis.get("type"):
        benchmark_dna["cta_style"] = cta_analysis["type"]
    payload["benchmarkDna"] = benchmark_dna

    structure = dict(tabs.get("structure") or {})
    payload["directorComment"] = _normalize_required_detail_text(
        payload.get("directorComment") or structure.get("directorComment"),
        field_name="directorComment",
        min_length=30,
    )


def _normalize_cta_analysis(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise GeminiFrontendAnalysisNormalizationError("normalized_analysis_tabs.structure.ctaAnalysis is required")
    result = dict(value)
    cta_type = _string(result.get("type")).lower()
    if cta_type in {"implicit", "soft", "soft_closing"}:
        cta_type = "implicit_closing"
    if cta_type in {"none", "no_cta", "undetected"}:
        cta_type = "none_detected"
    if cta_type not in _ALLOWED_CTA_TYPES:
        raise GeminiFrontendAnalysisNormalizationError(f"unsupported ctaAnalysis.type: {result.get('type')}")
    result["type"] = cta_type
    result["explicit"] = cta_type == "explicit"
    result["observedText"] = _string_list(result.get("observedText") or result.get("observed_text"))
    result["summary"] = _string(result.get("summary"))
    result["recommendedAction"] = _string(result.get("recommendedAction") or result.get("recommended_action"))
    result["evidence"] = _string_list(result.get("evidence"))
    return result


def _normalize_cta_strategy(value: Any, cta_analysis: dict[str, Any]) -> str:
    text = _string(value)
    cta_type = _string(cta_analysis.get("type"))
    summary = _string(cta_analysis.get("summary"))
    action = _string(cta_analysis.get("recommendedAction"))

    if text and text not in _ALLOWED_CTA_TYPES:
        return text
    if cta_type == "explicit":
        return _join_sentence_parts(["명시적인 행동 유도 중심의 CTA입니다", summary, action])
    if cta_type == "implicit_closing":
        return _join_sentence_parts(["직접 요청보다 마지막 문장과 결과 장면으로 행동을 암시하는 CTA입니다", summary, action])
    if cta_type == "none_detected":
        return _join_sentence_parts(["명확한 CTA는 감지되지 않았습니다", summary])
    return text


def _normalize_editing_directions(value: Any) -> list[dict[str, str]]:
    directions: list[dict[str, str]] = []
    for item in list(value or []):
        if not isinstance(item, dict):
            continue
        key = _normalize_editing_key(item.get("key") or item.get("title"))
        title = _string(item.get("title"))
        summary = _string(item.get("summary"))
        if not title or not summary:
            raise GeminiFrontendAnalysisNormalizationError("editingDirections items require title and summary")
        directions.append({"key": key, "title": title, "summary": summary})
    if not directions:
        raise GeminiFrontendAnalysisNormalizationError("normalized_analysis_tabs.structure.editingDirections is required")
    if len(directions) < 4:
        raise GeminiFrontendAnalysisNormalizationError(
            "normalized_analysis_tabs.structure.editingDirections requires at least 4 detailed items"
        )
    return directions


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
    return result


def _normalize_required_detail_text(value: Any, *, field_name: str, min_length: int) -> str:
    text = _string(value)
    if not text:
        raise GeminiFrontendAnalysisNormalizationError(f"{field_name} is required")
    if len(text) < min_length and " " not in text and "/" not in text:
        raise GeminiFrontendAnalysisNormalizationError(f"{field_name} is too short for detailed analysis")
    return text


def _normalize_detail_object(
    value: Any,
    *,
    field_name: str,
    required_keys: tuple[str, ...],
    allow_short_keys: tuple[str, ...] = (),
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise GeminiFrontendAnalysisNormalizationError(f"{field_name} is required")
    result = dict(value)
    for key in required_keys:
        if key in allow_short_keys:
            text = _string(result.get(key))
            if not text:
                raise GeminiFrontendAnalysisNormalizationError(f"{field_name}.{key} is required")
            result[key] = text
            continue
        result[key] = _normalize_required_detail_text(
            result.get(key),
            field_name=f"{field_name}.{key}",
            min_length=8,
        )
    result["evidence"] = _string_list(result.get("evidence"))
    if not result["evidence"]:
        raise GeminiFrontendAnalysisNormalizationError(f"{field_name}.evidence is required")
    total_detail_length = sum(len(_string(result.get(key))) for key in required_keys) + sum(
        len(_string(item)) for item in result["evidence"]
    )
    if total_detail_length < 80:
        raise GeminiFrontendAnalysisNormalizationError(f"{field_name} is too thin for detailed analysis")
    return result


def _build_analysis_evidence_summary(normalized_payload: dict[str, Any], tabs: dict[str, Any]) -> dict[str, Any]:
    provided = dict(normalized_payload.get("analysisEvidenceSummary") or {})
    structure = dict(tabs.get("structure") or {})
    hook = dict(tabs.get("hook") or {})
    editing_analysis = dict(structure.get("editingAnalysis") or {})
    subtitle_analysis = dict(structure.get("subtitleAnalysis") or {})
    audio_analysis = dict(structure.get("audioNarrationAnalysis") or {})
    cta_analysis = dict(structure.get("ctaAnalysis") or {})
    viral_cards = list(structure.get("viralPointCards") or [])
    scenes = list(structure.get("scenes") or [])

    headline = _string(provided.get("headline")) or _string(normalized_payload.get("directorComment"))
    hook_summary = _string(provided.get("hook_summary")) or _string(hook.get("coreAnalysis"))
    editing_summary = _string(provided.get("editing_summary")) or _join_sentence_parts(
        [
            _string(editing_analysis.get("cutRhythm")),
            _string(editing_analysis.get("cameraComposition")),
            _string(editing_analysis.get("transitionStyle")),
        ]
    )
    subtitle_summary = _string(provided.get("subtitle_summary")) or _join_sentence_parts(
        [
            _string(subtitle_analysis.get("style")),
            _string(subtitle_analysis.get("density")),
            _string(subtitle_analysis.get("emphasisMethod")),
        ]
    )
    audio_summary = _string(provided.get("audio_summary")) or _join_sentence_parts(
        [
            _string(audio_analysis.get("mode")),
            _string(audio_analysis.get("pace")),
            _string(audio_analysis.get("speechRole")),
        ]
    )
    proof_summary = _string(provided.get("proof_summary")) or _join_sentence_parts(
        [_string(scene.get("why_it_works")) for scene in scenes[:3]]
    )
    cta_summary = _string(provided.get("cta_summary")) or _string(cta_analysis.get("summary"))
    key_points = _string_list(provided.get("key_points"))
    if not key_points:
        key_points = [
            _string(card.get("summary") or card.get("mechanism"))
            for card in viral_cards
            if isinstance(card, dict) and _string(card.get("summary") or card.get("mechanism"))
        ][:5]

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
                raise GeminiFrontendAnalysisNormalizationError("analysisEvidenceSummary.key_points is required")
        elif not _string(value):
            raise GeminiFrontendAnalysisNormalizationError(f"analysisEvidenceSummary.{key} is required")
    return result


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
    if any(token in text for token in ("emphasis", "강조", "focus", "visual")):
        return "emphasis"
    return text or "custom"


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
