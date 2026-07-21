from __future__ import annotations

import math
import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse


class GeminiFrontendAnalysisNormalizationError(ValueError):
    """Raised when Gemini analysis cannot be safely converted to the public DTO."""


_TRANSCRIPT_AVAILABILITY_VALUES = {"PRESENT", "NO_SPEECH_OR_TEXT", "UNCLEAR"}
_TRANSCRIPT_CONFIDENCE_VALUES = {"OBSERVED", "PARTIAL", "UNAVAILABLE"}
_TRANSCRIPT_AVAILABILITY_ALIASES = {
    "AVAILABLE": "PRESENT",
    "OBSERVED": "PRESENT",
    "DETECTED": "PRESENT",
    "NO_SPEECH": "NO_SPEECH_OR_TEXT",
    "NO_TEXT": "NO_SPEECH_OR_TEXT",
    "NONE": "NO_SPEECH_OR_TEXT",
    "UNAVAILABLE": "UNCLEAR",
    "AMBIGUOUS": "UNCLEAR",
}
_SCENE_MIN_COUNT_RULES_BY_DURATION_SEC: tuple[tuple[float, int], ...] = (
    (60.0, 8),
    (40.0, 6),
    (30.0, 4),
    (20.0, 3),
)
_SCENE_COVERAGE_TOLERANCE_SEC = 2.0
_DENSE_SCENE_MIN_DURATION_SEC = 12.0
_DENSE_SCENE_FRAGMENT_THRESHOLD = 6
_DENSE_LONG_SCENE_MIN_DURATION_SEC = 20.0
_DENSE_LONG_SCENE_FRAGMENT_THRESHOLD = 4
_DENSE_SCENE_TEXT_CHAR_THRESHOLD = 220
_SCENE_TARGET_DURATION_SEC = 10.0
_SCENE_RECOMMENDED_MIN_DURATION_SEC = 7.0
_SCENE_RECOMMENDED_MAX_DURATION_SEC = 13.0


@dataclass(frozen=True)
class BenchmarkSceneValidationIssue:
    kind: str
    message: str
    scene_number: int | None = None
    start_time_sec: float | None = None
    end_time_sec: float | None = None
    expected_time_sec: float | None = None
    fragment_count: int | None = None


@dataclass(frozen=True)
class BenchmarkSceneValidationResult:
    passed: bool
    duration_sec: float
    first_start_time_sec: float
    last_end_time_sec: float
    issues: tuple[BenchmarkSceneValidationIssue, ...]
    quality_issues: tuple[BenchmarkSceneValidationIssue, ...] = ()


_KOREAN_COLOR_HEX_ALIASES = {
    "검은색": "#111111",
    "검정색": "#111111",
    "흰색": "#FFFFFF",
    "하얀색": "#FFFFFF",
    "빨간색": "#EF4444",
    "붉은색": "#EF4444",
    "파란색": "#3B82F6",
    "푸른색": "#3B82F6",
    "초록색": "#22C55E",
    "녹색": "#22C55E",
    "노란색": "#FACC15",
    "보라색": "#A855F7",
    "분홍색": "#EC4899",
    "핑크색": "#EC4899",
    "주황색": "#F97316",
    "회색": "#9CA3AF",
    "은색": "#D1D5DB",
    "금색": "#F59E0B",
    "갈색": "#92400E",
    "베이지색": "#D6B98C",
}


def _normalize_hex_color(value: Any) -> str:
    text = _string(value).strip()
    if not text:
        return ""

    hex_match = re.fullmatch(r"#?([0-9a-fA-F]{6})", text)
    if hex_match:
        return f"#{hex_match.group(1).upper()}"

    short_hex_match = re.fullmatch(r"#?([0-9a-fA-F]{3})", text)
    if short_hex_match:
        short = short_hex_match.group(1).upper()
        return "#" + "".join(char * 2 for char in short)

    return _KOREAN_COLOR_HEX_ALIASES.get(text, "")


def _normalize_thumbnail_colors(value: Any) -> list[str]:
    normalized: list[str] = []
    for item in _string_list(value):
        color = _normalize_hex_color(item)
        if color and color not in normalized:
            normalized.append(color)
    return normalized


def normalize_gemini_frontend_analysis(
    raw_payload: dict[str, Any],
    *,
    source_url: str,
    source_duration_sec: float | None = None,
) -> dict[str, Any]:
    """Normalize Gemini structured analysis into the existing benchmark-analysis DTO.

    This function only normalizes contract values that Gemini can format
    inconsistently. It does not invent missing analysis content.
    """

    payload = deepcopy(raw_payload or {})
    tabs = _required_dict(payload, "normalized_analysis_tabs")
    tabs["version"] = "benchmark_analysis_tabs.v1"
    payload["analysisVersion"] = "temporal.benchmark.v3"
    if source_duration_sec is not None:
        _set_source_duration(tabs, source_duration_sec)

    _normalize_source(tabs, source_url=source_url)
    _normalize_hook(tabs)
    _normalize_thumbnail(tabs)
    _normalize_structure(tabs)
    _validate_user_supplied_average_cut_claims(tabs)
    _inject_hook_pacing_evidence(tabs)
    _normalize_top_level(payload, tabs)

    payload["normalized_analysis_tabs"] = tabs
    return payload


def validate_gemini_frontend_analysis_scene_contract(
    raw_payload: dict[str, Any],
    *,
    source_url: str,
    source_duration_sec: float | None = None,
    transcript_payload: dict[str, Any] | None = None,
) -> BenchmarkSceneValidationResult:
    payload = deepcopy(raw_payload or {})
    tabs = _required_dict(payload, "normalized_analysis_tabs")
    tabs["version"] = "benchmark_analysis_tabs.v1"
    if source_duration_sec is not None:
        _set_source_duration(tabs, source_duration_sec)
    _normalize_source(tabs, source_url=source_url)
    _normalize_structure(tabs, validate_scene_contract=False)
    scenes = list((tabs.get("structure") or {}).get("scenes") or [])
    return _validate_normalized_scene_contract(tabs, scenes, transcript_payload=transcript_payload)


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
    benchmark_scene_transcripts = _normalized_benchmark_scene_transcripts(normalized_payload, scenes)
    scene_script_resolution_debug = normalized_payload.get("scene_script_resolution_debug")
    visual_motion_analysis = (
        dict(normalized_payload.get("visual_motion_analysis") or {})
        if isinstance(normalized_payload.get("visual_motion_analysis"), dict)
        else {}
    )
    structure = dict(tabs.get("structure") or {})
    structure["pacingMetrics"] = {
        "avgCutDurationSec": scene_pacing_metrics["avg_cut_duration_sec"],
        "cutDensityPer10Sec": scene_pacing_metrics["cut_density_per_10_sec"],
        "cutCount": scene_pacing_metrics["cut_count"],
        "durationSec": scene_pacing_metrics["duration_sec"],
        "basis": scene_pacing_metrics["basis"],
    }
    tabs["structure"] = structure

    raw_payload = {
        "source_url": source_url,
        "normalized_source_url": source_url,
        "platform_type": platform_type,
        "normalized_analysis_tabs": tabs,
        "scene_pacing_metrics": scene_pacing_metrics,
        "benchmark_scene_transcripts": benchmark_scene_transcripts,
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
                "visual_motion_scene_count": len(list(visual_motion_analysis.get("scenes") or [])),
                "visual_motion_sampled_frame_count": visual_motion_analysis.get("sampled_frame_count", 0),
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
    if isinstance(scene_script_resolution_debug, dict):
        raw_payload["scene_script_resolution_debug"] = scene_script_resolution_debug
    if visual_motion_analysis:
        raw_payload["visual_motion_analysis"] = visual_motion_analysis
    return raw_payload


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


def _set_source_duration(tabs: dict[str, Any], duration_sec: float) -> None:
    source = dict(tabs.get("source") or {})
    metadata = dict(source.get("metadata") or {})
    metadata["duration_sec"] = float(duration_sec or 0.0)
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
    thumbnail["colors"] = _normalize_thumbnail_colors(thumbnail.get("colors"))
    for key in ("facePresence", "emotionTrigger", "layoutComposition"):
        if key in thumbnail:
            thumbnail[key] = _korean_display_label(thumbnail.get(key))
    tabs["thumbnail"] = thumbnail


def _normalize_structure(tabs: dict[str, Any], *, validate_scene_contract: bool = True) -> None:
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
    if len(structure["scenes"]) < 2:
        raise GeminiFrontendAnalysisNormalizationError(
            "normalized_analysis_tabs.structure.scenes requires at least 2 items"
        )
    if validate_scene_contract:
        validation = _validate_normalized_scene_contract(tabs, structure["scenes"])
        if not validation.passed:
            raise GeminiFrontendAnalysisNormalizationError(validation.issues[0].message)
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
    for key in (
        "scene_point",
        "why_it_works",
        "transfer_note",
        "visual_summary",
        "narration_excerpt",
        "editing_takeaway",
    ):
        result[key] = _string(result.get(key))
    result["scene_transcript"] = _normalize_scene_transcript(result.get("scene_transcript"))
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


def _normalize_scene_transcript(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise GeminiFrontendAnalysisNormalizationError("structure.scenes.scene_transcript is required")
    result = {
        "spoken_transcript": _string(value.get("spoken_transcript")),
        "on_screen_text": _string_list(value.get("on_screen_text")),
        "display_script": _string(value.get("display_script")),
        "transcript_availability": _normalize_scene_transcript_enum(
            value.get("transcript_availability"),
            _TRANSCRIPT_AVAILABILITY_VALUES,
            "scene_transcript.transcript_availability",
        ),
        "confidence": _normalize_scene_transcript_enum(
            value.get("confidence"),
            _TRANSCRIPT_CONFIDENCE_VALUES,
            "scene_transcript.confidence",
        ),
        "notes": _string(value.get("notes")),
    }
    if not result["display_script"]:
        result["display_script"] = _join_sentence_parts(
            result["on_screen_text"]
        )
    if result["transcript_availability"] == "PRESENT" and not (
        result["spoken_transcript"] or result["on_screen_text"]
    ):
        raise GeminiFrontendAnalysisNormalizationError(
            "scene_transcript marked PRESENT requires spoken_transcript or on_screen_text"
        )
    if result["transcript_availability"] != "PRESENT" and not (
        result["spoken_transcript"] or result["on_screen_text"]
    ):
        result["display_script"] = ""
    return result


def _normalize_scene_transcript_enum(value: Any, allowed: set[str], key: str) -> str:
    normalized = _string(value).upper().replace("-", "_").replace(" ", "_")
    if key == "scene_transcript.transcript_availability":
        normalized = _TRANSCRIPT_AVAILABILITY_ALIASES.get(normalized, normalized)
    if normalized not in allowed:
        raise GeminiFrontendAnalysisNormalizationError(f"unsupported {key}: {value}")
    return normalized


def _validate_normalized_scene_contract(
    tabs: dict[str, Any],
    scenes: list[dict[str, Any]],
    *,
    transcript_payload: dict[str, Any] | None = None,
) -> BenchmarkSceneValidationResult:
    duration_sec = _analysis_duration_sec(tabs, scenes)
    source_metadata = dict((tabs.get("source") or {}).get("metadata") or {})
    issues: list[BenchmarkSceneValidationIssue] = []
    quality_issues: list[BenchmarkSceneValidationIssue] = []

    if not math.isfinite(duration_sec):
        issues.append(
            BenchmarkSceneValidationIssue(
                kind="timeline_non_finite",
                message="source duration_sec must be finite",
                expected_time_sec=None,
            )
        )
        duration_sec = 0.0
    elif "duration_sec" in source_metadata and not math.isfinite(_number(source_metadata.get("duration_sec"))):
        issues.append(
            BenchmarkSceneValidationIssue(
                kind="timeline_non_finite",
                message="source duration_sec must be finite",
                expected_time_sec=None,
            )
        )

    finite_scenes: list[dict[str, Any]] = []
    for scene in scenes:
        start_time_sec = _number(scene.get("start_time_sec"))
        end_time_sec = _number(scene.get("end_time_sec"))
        scene_duration_sec = _number(scene.get("duration_sec"))
        if not all(math.isfinite(value) for value in (start_time_sec, end_time_sec, scene_duration_sec)):
            issues.append(
                BenchmarkSceneValidationIssue(
                    kind="timeline_non_finite",
                    message="scene start/end/duration values must be finite",
                    scene_number=int(_number(scene.get("scene_number")) or 0) or None,
                    start_time_sec=start_time_sec if math.isfinite(start_time_sec) else None,
                    end_time_sec=end_time_sec if math.isfinite(end_time_sec) else None,
                )
            )
            continue
        finite_scenes.append(scene)
        if start_time_sec < -_SCENE_COVERAGE_TOLERANCE_SEC:
            issues.append(
                BenchmarkSceneValidationIssue(
                    kind="coverage_start",
                    message="scene start_time_sec is before the source start",
                    scene_number=int(_number(scene.get("scene_number")) or 0) or None,
                    start_time_sec=start_time_sec,
                    expected_time_sec=0.0,
                )
            )
        if duration_sec > 0 and end_time_sec > duration_sec + _SCENE_COVERAGE_TOLERANCE_SEC:
            issues.append(
                BenchmarkSceneValidationIssue(
                    kind="coverage_end",
                    message="scene end_time_sec exceeds source duration beyond tolerance",
                    scene_number=int(_number(scene.get("scene_number")) or 0) or None,
                    end_time_sec=end_time_sec,
                    expected_time_sec=duration_sec,
                )
            )

    first_start_time_sec = min((_number(scene.get("start_time_sec")) for scene in finite_scenes), default=0.0)
    last_end_time_sec = max((_number(scene.get("end_time_sec")) for scene in finite_scenes), default=0.0)

    required_count = _minimum_scene_count_for_duration(duration_sec)
    if len(scenes) < required_count:
        quality_issues.append(
            BenchmarkSceneValidationIssue(
                kind="scene_count",
                message=(
                    "normalized_analysis_tabs.structure.scenes requires at least "
                    f"{required_count} items for {round(duration_sec, 3)}s source"
                ),
                expected_time_sec=duration_sec,
            )
        )

    if duration_sec > 0 and first_start_time_sec > _SCENE_COVERAGE_TOLERANCE_SEC:
        issues.append(
            BenchmarkSceneValidationIssue(
                kind="coverage_start",
                message=(
                    "normalized_analysis_tabs.structure.scenes must start within "
                    f"{_SCENE_COVERAGE_TOLERANCE_SEC}s of source start; "
                    f"first_start_time_sec={round(first_start_time_sec, 3)}"
                ),
                start_time_sec=first_start_time_sec,
                expected_time_sec=0.0,
            )
        )

    if duration_sec > 0 and duration_sec - last_end_time_sec > _SCENE_COVERAGE_TOLERANCE_SEC:
        issues.append(
            BenchmarkSceneValidationIssue(
                kind="coverage_end",
                message=(
                    "normalized_analysis_tabs.structure.scenes must cover source duration within "
                    f"{_SCENE_COVERAGE_TOLERANCE_SEC}s; "
                    f"duration_sec={round(duration_sec, 3)} last_end_time_sec={round(last_end_time_sec, 3)}"
                ),
                end_time_sec=last_end_time_sec,
                expected_time_sec=duration_sec,
            )
        )

    for previous_scene, current_scene in zip(finite_scenes, finite_scenes[1:], strict=False):
        previous_start_time_sec = _number(previous_scene.get("start_time_sec"))
        previous_end_time_sec = _number(previous_scene.get("end_time_sec"))
        current_start_time_sec = _number(current_scene.get("start_time_sec"))
        if current_start_time_sec < previous_start_time_sec:
            issues.append(
                BenchmarkSceneValidationIssue(
                    kind="timeline_order",
                    message="normalized_analysis_tabs.structure.scenes must be chronological",
                    scene_number=int(_number(current_scene.get("scene_number")) or 0) or None,
                    start_time_sec=current_start_time_sec,
                    end_time_sec=previous_start_time_sec,
                )
            )
        if current_start_time_sec < previous_end_time_sec:
            issues.append(
                BenchmarkSceneValidationIssue(
                    kind="timeline_overlap",
                    message="normalized_analysis_tabs.structure.scenes contains overlapping ranges",
                    scene_number=int(_number(current_scene.get("scene_number")) or 0) or None,
                    start_time_sec=current_start_time_sec,
                    end_time_sec=previous_end_time_sec,
                )
            )
        if current_start_time_sec - previous_end_time_sec > _SCENE_COVERAGE_TOLERANCE_SEC:
            issues.append(
                BenchmarkSceneValidationIssue(
                    kind="timeline_gap",
                    message=(
                        "normalized_analysis_tabs.structure.scenes has an uncovered timeline gap greater than "
                        f"{_SCENE_COVERAGE_TOLERANCE_SEC}s; "
                        f"previous_end_time_sec={round(previous_end_time_sec, 3)} "
                        f"current_start_time_sec={round(current_start_time_sec, 3)}"
                    ),
                    scene_number=int(_number(current_scene.get("scene_number")) or 0) or None,
                    start_time_sec=current_start_time_sec,
                    end_time_sec=previous_end_time_sec,
                )
            )

    for scene in scenes:
        max_duration_issue = _max_duration_scene_issue(scene)
        if max_duration_issue is not None:
            quality_issues.append(max_duration_issue)
        density_issue = _dense_scene_issue(scene, transcript_payload=transcript_payload)
        if density_issue is not None:
            quality_issues.append(density_issue)

    return BenchmarkSceneValidationResult(
        passed=not issues,
        duration_sec=round(duration_sec, 3),
        first_start_time_sec=round(first_start_time_sec, 3),
        last_end_time_sec=round(last_end_time_sec, 3),
        issues=tuple(issues),
        quality_issues=tuple(quality_issues),
    )


def _minimum_scene_count_for_duration(duration_sec: float) -> int:
    for threshold_sec, scene_count in _SCENE_MIN_COUNT_RULES_BY_DURATION_SEC:
        if duration_sec >= threshold_sec:
            return scene_count
    return 2


def _analysis_duration_sec(tabs: dict[str, Any], scenes: list[dict[str, Any]]) -> float:
    source_metadata = dict((tabs.get("source") or {}).get("metadata") or {})
    duration_sec = _number(source_metadata.get("duration_sec"))
    if not math.isfinite(duration_sec) or duration_sec <= 0:
        finite_ends = [
            _number(scene.get("end_time_sec"))
            for scene in scenes
            if math.isfinite(_number(scene.get("end_time_sec")))
        ]
        if finite_ends:
            duration_sec = max(finite_ends)
    if duration_sec <= 0 and scenes:
        duration_sec = sum(
            _number(scene.get("duration_sec"))
            for scene in scenes
            if math.isfinite(_number(scene.get("duration_sec")))
        )
    return duration_sec


def _scenes_by_time(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(scenes, key=lambda scene: (_number(scene.get("start_time_sec")), _number(scene.get("scene_number"))))


def _max_duration_scene_issue(scene: dict[str, Any]) -> BenchmarkSceneValidationIssue | None:
    duration_sec = _number(scene.get("duration_sec"))
    if _SCENE_RECOMMENDED_MIN_DURATION_SEC <= duration_sec <= _SCENE_RECOMMENDED_MAX_DURATION_SEC:
        return None
    scene_number = int(_number(scene.get("scene_number")) or 0) or None
    return BenchmarkSceneValidationIssue(
        kind="scene_duration",
        message=(
            "normalized_analysis_tabs.structure.scenes scene duration is outside the recommended range; "
            f"scene_number={scene_number} duration_sec={round(duration_sec, 3)} "
            f"recommended_range_sec={_SCENE_RECOMMENDED_MIN_DURATION_SEC:g}~{_SCENE_RECOMMENDED_MAX_DURATION_SEC:g}"
        ),
        scene_number=scene_number,
        start_time_sec=_number(scene.get("start_time_sec")),
        end_time_sec=_number(scene.get("end_time_sec")),
        expected_time_sec=_SCENE_TARGET_DURATION_SEC,
    )


def _dense_scene_issue(
    scene: dict[str, Any],
    *,
    transcript_payload: dict[str, Any] | None = None,
) -> BenchmarkSceneValidationIssue | None:
    duration_sec = _number(scene.get("duration_sec"))
    transcript = dict(scene.get("scene_transcript") or {})
    spoken_transcript = _string(transcript.get("spoken_transcript"))
    on_screen_text = _string_list(transcript.get("on_screen_text"))
    display_script = _string(transcript.get("display_script"))
    combined_text = " ".join([spoken_transcript, display_script, *on_screen_text]).strip()
    scene_fragment_count = _scene_text_fragment_count(spoken_transcript) + len(on_screen_text)
    transcript_fragment_count = _transcript_fragment_count_for_scene(scene, transcript_payload)
    fragment_count = max(scene_fragment_count, transcript_fragment_count)
    scene_number = int(_number(scene.get("scene_number")) or 0) or None
    is_dense = duration_sec >= _DENSE_SCENE_MIN_DURATION_SEC and (
        fragment_count >= _DENSE_SCENE_FRAGMENT_THRESHOLD
        or len(combined_text) >= _DENSE_SCENE_TEXT_CHAR_THRESHOLD
    )
    is_dense_long_scene = (
        duration_sec >= _DENSE_LONG_SCENE_MIN_DURATION_SEC
        and fragment_count >= _DENSE_LONG_SCENE_FRAGMENT_THRESHOLD
    )
    if not is_dense and not is_dense_long_scene:
        return None
    return BenchmarkSceneValidationIssue(
        kind="dense_scene",
        message=(
            "normalized_analysis_tabs.structure.scenes has a packed scene that must be split; "
            f"scene_number={scene_number} duration_sec={round(duration_sec, 3)} "
            f"fragment_count={fragment_count} "
            f"scene_fragment_count={scene_fragment_count} "
            f"transcript_fragment_count={transcript_fragment_count}"
        ),
        scene_number=scene_number,
        start_time_sec=_number(scene.get("start_time_sec")),
        end_time_sec=_number(scene.get("end_time_sec")),
        fragment_count=fragment_count,
    )


def _scene_text_fragment_count(value: str) -> int:
    text = _string(value)
    if not text:
        return 0
    fragments = [fragment.strip() for fragment in re.split(r"[.!?。！？…]+|\n+", text) if fragment.strip()]
    if fragments:
        return len(fragments)
    return 1


def _transcript_fragment_count_for_scene(
    scene: dict[str, Any],
    transcript_payload: dict[str, Any] | None,
) -> int:
    if not isinstance(transcript_payload, dict):
        return 0
    scene_start = _number(scene.get("start_time_sec"))
    scene_end = _number(scene.get("end_time_sec"))
    if scene_end <= scene_start:
        return 0

    count = 0
    for segment in list(transcript_payload.get("segments") or []):
        if not isinstance(segment, dict):
            continue
        segment_type = _string(segment.get("type")).upper()
        if segment_type not in {"SPEECH", "ON_SCREEN_TEXT"}:
            continue
        if segment_type == "ON_SCREEN_TEXT" and _is_density_ignored_overlay(segment):
            continue
        segment_start = _number(segment.get("start_time_sec"))
        segment_end = _number(segment.get("end_time_sec"))
        if segment_end <= segment_start:
            continue
        overlap = min(scene_end, segment_end) - max(scene_start, segment_start)
        if overlap <= 0.05:
            continue
        text = _string(segment.get("text"))
        if not text:
            continue
        count += max(1, _scene_text_fragment_count(text))
    return count


def _is_density_ignored_overlay(segment: dict[str, Any]) -> bool:
    if not bool(segment.get("is_overlay")):
        return False
    subtitle_role = _string(segment.get("subtitle_role"))
    overlay_type = _string(segment.get("overlay_type"))
    return subtitle_role == "persistent_title" or overlay_type == "persistent"


def _build_benchmark_scene_transcripts(scenes: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "version": "benchmark_scene_transcripts.v1",
        "language": "ko",
        "source": "gemini_direct_video_analysis",
        "scene_count": len(scenes),
        "scenes": [
            {
                "scene_number": scene.get("scene_number"),
                "scene_role": scene.get("scene_role"),
                "time_range": scene.get("time_range"),
                "start_time_sec": scene.get("start_time_sec"),
                "end_time_sec": scene.get("end_time_sec"),
                "duration_sec": scene.get("duration_sec"),
                "visual_summary": _string(scene.get("visual_summary")),
                **dict(scene.get("scene_transcript") or {}),
            }
            for scene in scenes
        ],
    }


def _normalized_benchmark_scene_transcripts(
    normalized_payload: dict[str, Any],
    scenes: list[dict[str, Any]],
) -> dict[str, Any]:
    value = normalized_payload.get("benchmark_scene_transcripts")
    if isinstance(value, dict) and _map_list(value.get("scenes")):
        result = dict(value)
        result["scene_count"] = int(_number(result.get("scene_count")) or len(_map_list(result.get("scenes"))))
        if not _string(result.get("language")):
            result["language"] = "ko"
        if not _string(result.get("version")):
            result["version"] = "benchmark_scene_transcripts.v2"
        return result
    return _build_benchmark_scene_transcripts(scenes)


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
    editing_summary = _summarize_directions(directions)
    subtitle_summary = _summarize_directions(directions)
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


def _summarize_directions(directions: list[Any]) -> str:
    matched: list[str] = []
    for item in directions:
        if not isinstance(item, dict):
            continue
        matched.append(_string(item.get("summary")))
    return _join_sentence_parts(matched[:2])


def _visible_audio_summary(tabs: dict[str, Any]) -> str:
    structure = dict(tabs.get("structure") or {})
    directions = list(structure.get("editingDirections") or [])
    audio_summary = _summarize_directions(directions)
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
    structure = dict(tabs.get("structure") or {})
    scenes = list(structure.get("scenes") or [])
    story_segments = list(structure.get("storySegments") or [])

    duration_sec = _analysis_duration_sec(tabs, scenes)
    segment_cut_count = sum(
        int(_number(segment.get("sceneCount")))
        for segment in story_segments
        if isinstance(segment, dict)
    )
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
            transcript = dict(scene.get("scene_transcript") or {})
            texts.append(_string(transcript.get("spoken_transcript")))
            texts.extend(_string_list(transcript.get("on_screen_text")))
            texts.append(_string(transcript.get("display_script")))
    return [text for text in texts if text]


def _normalize_pacing(value: Any) -> str:
    return _string(value)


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
        "intro": "hook",
        "opening": "hook",
        "context": "problem_setup",
        "setup": "problem_setup",
        "problem": "problem_setup",
        "problem_setup": "problem_setup",
        "problem_context": "problem_setup",
        "proof": "proof_or_demo",
        "demo": "proof_or_demo",
        "demonstration": "proof_or_demo",
        "explanation": "proof_or_demo",
        "information": "proof_or_demo",
        "info": "proof_or_demo",
        "proof_or_demo": "proof_or_demo",
        "payoff": "payoff",
        "result": "payoff",
        "cta": "cta",
        "call_to_action": "cta",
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
    mapping = {
        "cut": "cut",
        "graphic": "graphic",
        "bgm": "bgm",
        "camera": "camera",
        "color": "color",
        "emphasis": "emphasis",
        "custom": "custom",
    }
    return mapping.get(text) or text or "custom"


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


def _map_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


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
