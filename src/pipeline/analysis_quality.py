from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from src.platform.category_profiles import analysis_video_type_from_content_category


def map_project_video_type(raw_category: str | None) -> str:
    return analysis_video_type_from_content_category(raw_category)


def build_scene_pacing_metrics(cuts: list[dict[str, Any]]) -> dict[str, Any]:
    if not cuts:
        return {
            "avg_cut_duration_sec": 0.0,
            "cut_density_per_10_sec": 0.0,
            "hook_cut_count_first_3_sec": 0,
            "hook_cut_density_per_3_sec": 0.0,
        }

    total_duration = max((cut.get("end_time_sec", 0.0) for cut in cuts), default=0.0)
    total_duration = max(float(total_duration), 0.001)
    avg_cut_duration = sum(float(cut.get("duration_sec", 0.0)) for cut in cuts) / len(cuts)
    hook_cut_count = sum(1 for cut in cuts if float(cut.get("start_time_sec", 0.0)) < 3.0)

    return {
        "avg_cut_duration_sec": round(avg_cut_duration, 3),
        "cut_density_per_10_sec": round((len(cuts) / total_duration) * 10.0, 3),
        "hook_cut_count_first_3_sec": hook_cut_count,
        "hook_cut_density_per_3_sec": round(hook_cut_count / 3.0, 3),
    }


def build_hook_signal_metrics(
    cuts: list[dict[str, Any]],
    speech_intervals: list[dict[str, Any]],
    *,
    hook_window_sec: float = 3.0,
) -> dict[str, Any]:
    if hook_window_sec <= 0:
        hook_window_sec = 3.0

    hook_cuts = [cut for cut in cuts if float(cut.get("start_time_sec", 0.0)) < hook_window_sec]
    hook_cut_durations = [float(cut.get("duration_sec", 0.0)) for cut in hook_cuts]

    speech_coverage = 0.0
    for interval in speech_intervals:
        start = max(0.0, float(interval.get("start", 0.0)))
        end = min(hook_window_sec, float(interval.get("end", 0.0)))
        if end > start:
            speech_coverage += end - start

    return {
        "hook_window_sec": round(hook_window_sec, 3),
        "hook_cut_count": len(hook_cuts),
        "hook_avg_cut_duration_sec": round(sum(hook_cut_durations) / len(hook_cut_durations), 3)
        if hook_cut_durations else 0.0,
        "hook_speech_coverage_ratio": round(min(1.0, speech_coverage / hook_window_sec), 3),
        "hook_is_fast_paced": len(hook_cuts) >= 3,
    }


def infer_face_presence(vision_metrics: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    avg_person_ratio = float(vision_metrics.get("person_ratio", 0.0))
    max_person_ratio = float(vision_metrics.get("max_person_ratio", 0.0))
    detected_frame_ratio = float(vision_metrics.get("person_detected_frame_ratio", 0.0))

    face_present = (
        detected_frame_ratio >= 0.15
        or max_person_ratio >= 0.08
        or avg_person_ratio >= 0.03
    )

    return face_present, {
        "avg_person_ratio": round(avg_person_ratio, 4),
        "max_person_ratio": round(max_person_ratio, 4),
        "person_detected_frame_ratio": round(detected_frame_ratio, 4),
        "rule": "detected_frame_ratio>=0.15 or max_person_ratio>=0.08 or avg_person_ratio>=0.03",
    }


def build_sequence_pattern_metrics(cuts: list[dict[str, Any]]) -> dict[str, Any]:
    if not cuts:
        return {
            "micro_cut_ratio": 0.0,
            "long_take_ratio": 0.0,
            "cut_duration_stddev_sec": 0.0,
            "pace_change_score": 0.0,
        }

    durations = [max(float(cut.get("duration_sec", 0.0)), 0.0) for cut in cuts]
    micro_cut_count = sum(1 for duration in durations if duration <= 1.0)
    long_take_count = sum(1 for duration in durations if duration >= 2.5)

    avg_duration = sum(durations) / len(durations)
    variance = sum((duration - avg_duration) ** 2 for duration in durations) / len(durations)
    stddev = variance ** 0.5

    pace_change_score = 0.0
    if len(durations) >= 2:
        deltas = [abs(durations[index] - durations[index - 1]) for index in range(1, len(durations))]
        pace_change_score = sum(deltas) / len(deltas)

    return {
        "micro_cut_ratio": round(micro_cut_count / len(durations), 3),
        "long_take_ratio": round(long_take_count / len(durations), 3),
        "cut_duration_stddev_sec": round(stddev, 3),
        "pace_change_score": round(pace_change_score, 3),
    }


def build_text_rhythm_metrics(
    detected_texts: list[str],
    *,
    top_ratio: float = 0.0,
    mid_ratio: float = 0.0,
    bottom_ratio: float = 0.0,
    total_detected_texts: int = 0,
    text_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    text_events = list(text_events or [])
    event_texts = [str(event.get("text", "")).strip() for event in text_events if str(event.get("text", "")).strip()]
    normalized_texts = [text.strip() for text in [*detected_texts, *event_texts] if text and text.strip()]
    event_metrics = _build_text_event_density_metrics(text_events)
    if not normalized_texts:
        return {
            "avg_text_length": 0.0,
            "max_text_length": 0,
            "text_density_level": "low",
            "dominant_text_zone": "unknown",
            "unique_text_ratio": 0.0,
            **event_metrics,
        }

    unique_normalized_texts = list(dict.fromkeys(normalized_texts))
    lengths = [len(text.replace(" ", "")) for text in unique_normalized_texts]
    avg_length = sum(lengths) / len(lengths)
    max_length = max(lengths)
    total_hits = max(total_detected_texts, len(unique_normalized_texts), len(text_events))
    unique_ratio = min(1.0, len(unique_normalized_texts) / max(total_hits, 1))

    event_density = float(event_metrics.get("text_event_density_per_10_sec", 0.0) or 0.0)
    pressure_score = float(event_metrics.get("subtitle_screen_pressure_score", 0.0) or 0.0)
    large_ratio = float(event_metrics.get("large_text_event_ratio", 0.0) or 0.0)

    if avg_length >= 18 or total_hits >= 12 or event_density >= 4.0 or pressure_score >= 0.14:
        density_level = "high"
    elif avg_length >= 8 or total_hits >= 6 or event_density >= 1.8 or pressure_score >= 0.05 or large_ratio >= 0.35:
        density_level = "medium"
    else:
        density_level = "low"

    zone_scores = {
        "top": float(top_ratio),
        "mid": float(mid_ratio),
        "bottom": float(bottom_ratio),
    }
    dominant_zone = max(zone_scores, key=zone_scores.get) if any(zone_scores.values()) else "unknown"

    return {
        "avg_text_length": round(avg_length, 2),
        "max_text_length": max_length,
        "text_density_level": density_level,
        "dominant_text_zone": dominant_zone,
        "unique_text_ratio": round(unique_ratio, 3),
        **event_metrics,
    }


def _build_text_event_density_metrics(text_events: list[dict[str, Any]]) -> dict[str, Any]:
    if not text_events:
        return {
            "text_event_count": 0,
            "text_event_density_per_10_sec": 0.0,
            "subtitle_screen_pressure_score": 0.0,
            "max_text_area_ratio": 0.0,
            "avg_text_area_ratio": 0.0,
            "large_text_event_ratio": 0.0,
            "number_emphasis_ratio": 0.0,
        }

    event_count = len(text_events)
    end_sec = max(
        float(event.get("end_time_sec", event.get("time_sec", 0.0)) or 0.0)
        for event in text_events
    )
    duration_sec = max(end_sec, 1.0)
    areas = [float(event.get("area_ratio_max", 0.0) or 0.0) for event in text_events]
    avg_areas = [float(event.get("area_ratio_avg", event.get("area_ratio_max", 0.0)) or 0.0) for event in text_events]
    pressure = 0.0
    for event in text_events:
        event_duration = float(event.get("duration_sec", 0.0) or 0.0)
        event_duration = max(event_duration, 0.25)
        event_area = float(event.get("area_ratio_avg", event.get("area_ratio_max", 0.0)) or 0.0)
        pressure += event_area * event_duration

    return {
        "text_event_count": event_count,
        "text_event_density_per_10_sec": round((event_count / duration_sec) * 10.0, 3),
        "subtitle_screen_pressure_score": round(min(1.0, pressure / duration_sec), 5),
        "max_text_area_ratio": round(max(areas, default=0.0), 5),
        "avg_text_area_ratio": round(sum(avg_areas) / max(len(avg_areas), 1), 5),
        "large_text_event_ratio": round(
            sum(1 for event in text_events if event.get("large_text")) / event_count,
            3,
        ),
        "number_emphasis_ratio": round(
            sum(1 for event in text_events if event.get("has_number")) / event_count,
            3,
        ),
    }


def build_voice_style_metrics(
    speech_intervals: list[dict[str, Any]],
    *,
    cps: float = 0.0,
    silence_ratio: float = 1.0,
    avg_segment_duration_sec: float = 0.0,
    voice_type: str = "unknown",
) -> dict[str, Any]:
    if not speech_intervals:
        return {
            "speech_onset_sec": None,
            "speech_interval_count": 0,
            "avg_speech_burst_sec": 0.0,
            "speech_burst_variance_sec": 0.0,
            "speech_rhythm_type": "silent",
            "voice_type": voice_type,
        }

    bursts = []
    for interval in speech_intervals:
        start = float(interval.get("start", 0.0))
        end = float(interval.get("end", 0.0))
        if end > start:
            bursts.append(end - start)

    if not bursts:
        return {
            "speech_onset_sec": None,
            "speech_interval_count": 0,
            "avg_speech_burst_sec": 0.0,
            "speech_burst_variance_sec": 0.0,
            "speech_rhythm_type": "silent",
            "voice_type": voice_type,
        }

    avg_burst = sum(bursts) / len(bursts)
    variance = sum((burst - avg_burst) ** 2 for burst in bursts) / len(bursts)
    onset = min(float(interval.get("start", 0.0)) for interval in speech_intervals)

    if silence_ratio <= 0.2 and cps >= 5.0:
        rhythm_type = "dense"
    elif avg_segment_duration_sec >= 2.5 or avg_burst >= 2.5:
        rhythm_type = "steady"
    else:
        rhythm_type = "punctuated"

    return {
        "speech_onset_sec": round(onset, 3),
        "speech_interval_count": len(bursts),
        "avg_speech_burst_sec": round(avg_burst, 3),
        "speech_burst_variance_sec": round(variance, 3),
        "speech_rhythm_type": rhythm_type,
        "voice_type": voice_type,
    }


def build_windowed_hook_metrics(
    cuts: list[dict[str, Any]],
    speech_intervals: list[dict[str, Any]],
    detected_texts: list[str],
) -> dict[str, Any]:
    return {
        "first_1_sec": build_hook_signal_metrics(cuts, speech_intervals, hook_window_sec=1.0),
        "first_3_sec": build_hook_signal_metrics(cuts, speech_intervals, hook_window_sec=3.0),
        "first_5_sec": {
            **build_hook_signal_metrics(cuts, speech_intervals, hook_window_sec=5.0),
            "text_hint_count": len(detected_texts[:5]),
        },
    }


def build_benchmark_profile(
    content_classification: dict[str, Any],
    scene_pacing_metrics: dict[str, Any],
    sequence_pattern_metrics: dict[str, Any],
    text_rhythm_metrics: dict[str, Any],
    voice_style_metrics: dict[str, Any],
    face_presence: dict[str, Any],
    gemini_vision_analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    content_category = content_classification.get("content_category", "미분류")
    gemini_vision_analysis = gemini_vision_analysis or {}
    hook_density = float(scene_pacing_metrics.get("hook_cut_density_per_3_sec", 0.0))
    cut_density = float(scene_pacing_metrics.get("cut_density_per_10_sec", 0.0))
    micro_cut_ratio = float(sequence_pattern_metrics.get("micro_cut_ratio", 0.0))
    long_take_ratio = float(sequence_pattern_metrics.get("long_take_ratio", 0.0))
    text_density_level = text_rhythm_metrics.get("text_density_level", "low")
    dominant_text_zone = text_rhythm_metrics.get("dominant_text_zone", "unknown")
    speech_rhythm_type = voice_style_metrics.get("speech_rhythm_type", "silent")
    face_appears = bool(face_presence.get("face_appears_in_video", False))

    if hook_density >= 1.2 or micro_cut_ratio >= 0.55:
        pacing_cluster = "fast_hook"
    elif long_take_ratio >= 0.35:
        pacing_cluster = "slow_build"
    else:
        pacing_cluster = "balanced_pacing"

    if text_density_level == "high":
        subtitle_cluster = "text_driven"
    elif dominant_text_zone == "bottom":
        subtitle_cluster = "caption_bottom"
    else:
        subtitle_cluster = "visual_led"

    if speech_rhythm_type == "dense":
        narration_cluster = "dense_voiceover"
    elif speech_rhythm_type == "steady":
        narration_cluster = "steady_explainer"
    elif speech_rhythm_type == "punctuated":
        narration_cluster = "punctuated_talk"
    else:
        narration_cluster = "music_or_visual_first"

    cluster_parts = [content_category, pacing_cluster, subtitle_cluster, narration_cluster]
    if face_appears:
        cluster_parts.append("face_on")
    else:
        cluster_parts.append("face_off")

    profile_summary = (
        f"{content_category} 카테고리 기반이며, 템포는 {pacing_cluster}, "
        f"자막 성향은 {subtitle_cluster}, 내레이션 패턴은 {narration_cluster}, "
        f"얼굴 노출은 {'있음' if face_appears else '없음'}."
    )

    if pacing_cluster == "fast_hook":
        edit_pace = "fast"
    elif pacing_cluster == "slow_build":
        edit_pace = "slow"
    else:
        edit_pace = "medium"

    if subtitle_cluster == "text_driven":
        subtitle_density = "high"
        subtitle_style_summary = "텍스트 주도형 자막 밀도가 높고 메시지 강조가 강합니다."
    elif subtitle_cluster == "caption_bottom":
        subtitle_density = "medium"
        subtitle_style_summary = "하단 캡션형 자막을 중심으로 안정적으로 정보를 전달합니다."
    else:
        subtitle_density = "low"
        subtitle_style_summary = "비주얼 중심 전개이며 자막은 보조적입니다."

    if narration_cluster == "dense_voiceover":
        narration_mode = "voiceover"
        narration_style_summary = "빠른 보이스오버 중심으로 정보량을 밀어 넣는 편입니다."
    elif narration_cluster == "steady_explainer":
        narration_mode = "voiceover"
        narration_style_summary = "설명형 보이스오버가 일정한 리듬으로 이어집니다."
    elif narration_cluster == "punctuated_talk":
        narration_mode = "talking_head"
        narration_style_summary = "말과 컷 전환이 번갈아 강조되는 전달 방식입니다."
    else:
        narration_mode = "visual_first"
        narration_style_summary = "음성보다 화면과 편집 리듬이 주도하는 구성입니다."

    persuasion_structure = _infer_persuasion_structure(gemini_vision_analysis)
    hook_summary = (
        str(gemini_vision_analysis.get("hook_strategy", "")).strip()
        or f"{content_category} 문법의 초반 훅이 강하게 작동합니다."
    )
    target_audience_guess = str(gemini_vision_analysis.get("estimated_audience", "")).strip() or None

    return {
        "video_type": map_project_video_type(content_category),
        "hook_summary": hook_summary,
        "edit_pace": edit_pace,
        "subtitle_density": subtitle_density,
        "narration_mode": narration_mode,
        "persuasion_structure": persuasion_structure,
        "target_audience_guess": target_audience_guess,
        "subtitle_style_summary": subtitle_style_summary,
        "narration_style_summary": narration_style_summary,
        "benchmark_cluster": "::".join(cluster_parts),
        "pacing_cluster": pacing_cluster,
        "subtitle_cluster": subtitle_cluster,
        "narration_cluster": narration_cluster,
        "content_category": content_category,
        "profile_summary": profile_summary,
        "recommended_focus_points": [
            f"hook_density={hook_density}",
            f"cut_density={cut_density}",
            f"text_density={text_density_level}",
            f"speech_rhythm={speech_rhythm_type}",
        ],
    }


def build_benchmark_dna_from_analysis(
    *,
    benchmark_profile: dict[str, Any],
    content_classification: dict[str, Any],
    gemini_vision_analysis: dict[str, Any],
    face_appears_in_video: bool,
) -> dict[str, Any]:
    pacing_cluster = benchmark_profile.get("pacing_cluster", "balanced_pacing")
    subtitle_cluster = benchmark_profile.get("subtitle_cluster", "visual_led")
    narration_cluster = benchmark_profile.get("narration_cluster", "music_or_visual_first")
    voice_type = content_classification.get("voice_type", "unknown")

    return {
        "hook_model": _compact_hook_model(gemini_vision_analysis.get("hook_strategy", "")),
        "story_arc": gemini_vision_analysis.get("story_structure", ""),
        "edit_rhythm": pacing_cluster,
        "subtitle_style": subtitle_cluster,
        "subtitle_density": benchmark_profile.get("subtitle_density", "balanced"),
        "voice_style": voice_type,
        "visual_formula": gemini_vision_analysis.get("visual_style", ""),
        "face_presence_model": "face-led" if face_appears_in_video else "product-led",
        "reference_content_type": gemini_vision_analysis.get("detected_content_type", ""),
        "narration_cluster": narration_cluster,
        "proof_style": _infer_proof_style(gemini_vision_analysis, subtitle_cluster),
        "cta_style": _infer_cta_style(gemini_vision_analysis, content_classification),
        "reference_risk_level": _infer_reference_risk_level(gemini_vision_analysis),
        "public_figure_context": _infer_public_figure_context(gemini_vision_analysis),
    }


def build_risk_report(
    *,
    benchmark_dna: dict[str, Any],
    gemini_vision_analysis: dict[str, Any],
) -> dict[str, Any]:
    copy_risk_level = str(benchmark_dna.get("reference_risk_level") or "low")
    risk_items: list[dict[str, Any]] = []

    if copy_risk_level in {"medium", "high"}:
        risk_items.append(
            {
                "type": "structure_similarity",
                "severity": copy_risk_level,
                "description": "레퍼런스의 훅-전개-마무리 순서를 그대로 따라가면 복제 인상이 강해질 수 있습니다.",
            }
        )

    if str(gemini_vision_analysis.get("detected_content_type", "")).strip():
        risk_items.append(
            {
                "type": "content_context_lockin",
                "severity": "medium" if copy_risk_level == "high" else "low",
                "description": "레퍼런스 맥락에 너무 묶이면 우리 상품/메시지와 어긋날 수 있습니다.",
            }
        )

    if str(gemini_vision_analysis.get("estimated_audience", "")).strip():
        risk_items.append(
            {
                "type": "audience_mismatch",
                "severity": "low",
                "description": "레퍼런스의 타겟층 추정을 그대로 가져오지 말고 우리 타겟에 맞게 재조정해야 합니다.",
            }
        )

    safe_borrowing_rules = [
        "템포와 컷 리듬은 참고하되 훅 문장과 장면 컨셉은 다시 설계합니다.",
        "자막 밀도와 강조 방식은 참고하되 실제 카피 문구는 재사용하지 않습니다.",
    ]
    if benchmark_dna.get("public_figure_context"):
        safe_borrowing_rules.append("공인/유명인 맥락은 직접 인용하지 말고 일반화된 메시지로 바꿉니다.")

    return {
        "copy_risk_level": copy_risk_level,
        "risk_items": risk_items,
        "safe_borrowing_rules": safe_borrowing_rules,
    }


def build_benchmark_analysis_response(
    *,
    job_id: str,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    risk_report: dict[str, Any],
    analysis_raw_payload: dict[str, Any],
    breakdown_storage_key: str,
) -> dict[str, Any]:
    adaptable_elements = [
        f"hook:{benchmark_profile.get('hook_summary', '')}",
        f"pace:{benchmark_profile.get('edit_pace', '')}",
        f"subtitle:{benchmark_profile.get('subtitle_style_summary', '')}",
        f"narration:{benchmark_profile.get('narration_style_summary', '')}",
    ]
    adaptable_elements = [item for item in adaptable_elements if not item.endswith(":")]

    do_not_copy_elements = [
        item.get("description", "")
        for item in risk_report.get("risk_items", [])
        if item.get("description")
    ]

    return {
        "benchmark_analysis_id": job_id,
        "analysis_version": "2026.03.worker.v1",
        "status": "COMPLETED",
        "video_type_guess": benchmark_profile.get("video_type", "UNCLASSIFIED"),
        "hook_summary": benchmark_profile.get("hook_summary"),
        "edit_pace": benchmark_profile.get("edit_pace"),
        "subtitle_style_summary": benchmark_profile.get("subtitle_style_summary"),
        "narration_style_summary": benchmark_profile.get("narration_style_summary"),
        "persuasion_structure_summary": " -> ".join(benchmark_profile.get("persuasion_structure", []) or []),
        "target_audience_guess": benchmark_profile.get("target_audience_guess"),
        "adaptable_elements": adaptable_elements,
        "do_not_copy_elements": do_not_copy_elements,
        "benchmark_profile": benchmark_profile,
        "benchmark_dna": benchmark_dna,
        "risk_report": risk_report,
        "analysis_raw_payload": analysis_raw_payload,
        "breakdown_storage_key": breakdown_storage_key,
        "completed_at": datetime.now(tz=ZoneInfo("Asia/Seoul")).isoformat(),
    }


def summarize_analysis_evidence(skeleton_data: dict[str, Any]) -> dict[str, Any]:
    benchmark_profile = skeleton_data.get("benchmark_profile", {})
    scene_pacing_metrics = skeleton_data.get("scene_pacing_metrics", {})
    text_rhythm_metrics = skeleton_data.get("text_rhythm_metrics", {})
    voice_style_metrics = skeleton_data.get("voice_style_metrics", {})
    hook_signal_metrics = skeleton_data.get("hook_signal_metrics", {})
    content_classification = skeleton_data.get("content_classification", {})
    audio_metrics = skeleton_data.get("audio_metrics", {})
    clip_classification = skeleton_data.get("clip_classification", {})
    benchmark_breakdown = skeleton_data.get("benchmark_breakdown", {})
    text_events = list(audio_metrics.get("text_events", []) or [])
    clip_summary = dict(clip_classification.get("clip_evidence_summary") or {})
    clip_summary_line = " ".join(str(clip_summary.get("summary_line", "")).split()).strip()
    clip_category = str(clip_classification.get("clip_category", "미분류") or "미분류")
    clip_confidence = round(float(clip_classification.get("clip_confidence", 0.0) or 0.0), 4)
    object_summary_line = _analysis_object_summary_line(benchmark_breakdown)

    hook_text_count = sum(1 for event in text_events if str(event.get("emphasis", "")).strip().lower() == "hook")
    body_text_count = sum(1 for event in text_events if str(event.get("emphasis", "")).strip().lower() == "body")
    cta_text_count = sum(1 for event in text_events if str(event.get("emphasis", "")).strip().lower() == "cta")
    large_text_count = sum(1 for event in text_events if event.get("large_text"))
    number_text_count = sum(1 for event in text_events if event.get("has_number"))
    max_text_area_ratio = max((float(event.get("area_ratio_max", 0.0) or 0.0) for event in text_events), default=0.0)
    number_tokens = _collect_number_tokens(text_events)
    hook_text = _first_event_text(text_events, "hook")
    cta_text = _last_event_text(text_events, "cta")

    summary_lines = [
        f"콘텐츠 카테고리: {content_classification.get('content_category', '미분류')}",
        f"벤치마크 클러스터: {benchmark_profile.get('benchmark_cluster', 'unknown')}",
        f"초반 훅 컷 수: {hook_signal_metrics.get('hook_cut_count', 0)}",
        (
            f"텍스트 밀도: {text_rhythm_metrics.get('text_density_level', 'unknown')} "
            f"(10초당 이벤트 {text_rhythm_metrics.get('text_event_density_per_10_sec', 0.0)}, "
            f"화면 압박도 {text_rhythm_metrics.get('subtitle_screen_pressure_score', 0.0)})"
        ),
        f"보이스 리듬: {voice_style_metrics.get('speech_rhythm_type', 'unknown')}",
    ]
    if audio_metrics.get("ocr_engine"):
        summary_lines.append(
            f"OCR 엔진: {audio_metrics.get('ocr_engine')} (요청: {audio_metrics.get('ocr_engine_requested', audio_metrics.get('ocr_engine'))})"
        )
    if clip_category and clip_category != "미분류":
        summary_lines.append(f"시각 프레임 분류: {clip_category} ({clip_confidence})")
    if hook_text_count:
        summary_lines.append(f"초반 훅 자막 이벤트: {hook_text_count}개")
    if cta_text_count:
        summary_lines.append(f"마지막 CTA 자막 이벤트: {cta_text_count}개")
    if large_text_count:
        summary_lines.append(f"대형 자막 이벤트: {large_text_count}개, 최대 화면 점유율: {round(max_text_area_ratio, 5)}")
    if number_text_count:
        summary_lines.append(f"숫자 강조 자막 이벤트: {number_text_count}개 ({', '.join(number_tokens[:5])})")
    if clip_summary_line:
        summary_lines.append(clip_summary_line)
    if object_summary_line:
        summary_lines.append(object_summary_line)

    key_points = [
        f"초반 {hook_signal_metrics.get('hook_cut_count', 0)}컷 안에 주제를 고정합니다.",
        (
            f"자막 밀도는 {text_rhythm_metrics.get('text_density_level', 'unknown')} 수준이며 "
            f"10초당 이벤트는 {text_rhythm_metrics.get('text_event_density_per_10_sec', 0.0)}개입니다."
        ),
        f"보이스 리듬은 {voice_style_metrics.get('speech_rhythm_type', 'unknown')} 유형입니다.",
    ]
    if hook_text:
        key_points.append(f"대표 훅 자막은 '{hook_text}'입니다.")
    if body_text_count:
        key_points.append(f"중반 설명/근거 자막 이벤트가 {body_text_count}개 이어집니다.")
    if cta_text:
        key_points.append(f"마지막 CTA 자막은 '{cta_text}'입니다.")
    if large_text_count:
        key_points.append(f"가장 큰 자막은 화면의 약 {round(max_text_area_ratio * 100, 1)}%를 차지합니다.")
    if number_text_count:
        key_points.append(f"숫자 강조 토큰은 {', '.join(number_tokens[:5])}입니다.")
    if clip_summary_line:
        key_points.append(clip_summary_line)
    if object_summary_line:
        key_points.append(object_summary_line)

    return {
        "headline": benchmark_profile.get("profile_summary", "분석 근거 요약 없음"),
        "summary_lines": summary_lines,
        "focus_points": benchmark_profile.get("recommended_focus_points", []),
        "key_points": key_points[:6],
        "visual_summary": clip_summary_line,
        "object_summary": object_summary_line,
        "text_area_summary": {
            "max_text_area_ratio": round(max_text_area_ratio, 5),
            "large_text_event_count": large_text_count,
            "number_emphasis_count": number_text_count,
            "number_tokens": number_tokens[:12],
        },
        "hook_summary": (
            f"초반 훅 컷 {hook_signal_metrics.get('hook_cut_count', 0)}개와 "
            f"자막 이벤트 {hook_text_count}개로 첫 메시지를 고정합니다."
        ),
        "proof_summary": (
            f"중반 설명/근거 자막 이벤트 {body_text_count}개와 "
            f"{voice_style_metrics.get('speech_rhythm_type', 'unknown')} 보이스 리듬으로 이해를 밀어줍니다."
        ),
        "cta_summary": (
            f"마지막 CTA 자막 이벤트 {cta_text_count}개"
            + (f", 대표 문구는 '{cta_text}'입니다." if cta_text else "가 감지됐습니다.")
        ),
    }


def _analysis_object_summary_line(benchmark_breakdown: dict[str, Any]) -> str:
    scene_evidence = list((benchmark_breakdown or {}).get("scene_evidence") or [])
    scenes = list((benchmark_breakdown or {}).get("scenes") or [])
    candidates = scene_evidence or scenes
    usable_summaries = []
    for index, scene in enumerate(candidates):
        summary = " ".join(str((scene or {}).get("object_summary") or "").split()).strip()
        if not summary or "아직 충분하지" in summary or "신호는 약합니다" in summary:
            continue
        scene_number = int((scene or {}).get("scene_number", index + 1) or index + 1)
        usable_summaries.append(f"{scene_number}번 씬: {summary}")
    if not usable_summaries:
        return ""
    return "오브젝트 타임라인 근거: " + " / ".join(usable_summaries[:3])


def _collect_number_tokens(text_events: list[dict[str, Any]]) -> list[str]:
    tokens: list[str] = []
    for event in text_events or []:
        for token in list(event.get("number_tokens") or []):
            text = str(token).strip()
            if text and text not in tokens:
                tokens.append(text)
    return tokens


def _first_event_text(text_events: list[dict[str, Any]], emphasis: str) -> str:
    for event in text_events or []:
        if str(event.get("emphasis", "")).strip().lower() != emphasis:
            continue
        text = str(event.get("text", "")).strip()
        if text:
            return text
    return ""


def _last_event_text(text_events: list[dict[str, Any]], emphasis: str) -> str:
    for event in reversed(text_events or []):
        if str(event.get("emphasis", "")).strip().lower() != emphasis:
            continue
        text = str(event.get("text", "")).strip()
        if text:
            return text
    return ""


def _infer_persuasion_structure(gemini_vision_analysis: dict[str, Any]) -> list[str]:
    story = str(gemini_vision_analysis.get("story_structure", "")).lower()
    if "problem" in story and "proof" in story:
        return ["hook", "problem", "demo", "proof", "cta"]
    if "질문" in story or "hook" in story:
        return ["hook", "demo", "cta"]
    return ["hook", "problem", "demo", "cta"]


def _compact_hook_model(raw_hook: str | None) -> str:
    text = str(raw_hook or "").strip()
    if not text:
        return "문제 제기형 훅"
    if "질문" in text or "문제" in text:
        return "문제 제기형 훅"
    if "비교" in text:
        return "비교형 훅"
    if "전후" in text or "before" in text.lower():
        return "전후 대비형 훅"
    return text


def _infer_proof_style(gemini_vision_analysis: dict[str, Any], subtitle_cluster: str) -> str:
    editing_points = " ".join(gemini_vision_analysis.get("editing_points", []) or [])
    visual_style = str(gemini_vision_analysis.get("visual_style", ""))
    text = f"{editing_points} {visual_style}".lower()
    if "후기" in text or "review" in text:
        return "testimonial"
    if subtitle_cluster == "text_driven":
        return "caption_proof"
    return "demo_proof"


def _infer_cta_style(gemini_vision_analysis: dict[str, Any], content_classification: dict[str, Any]) -> str:
    viral_elements = " ".join(gemini_vision_analysis.get("viral_elements", []) or []).lower()
    content_category = str(content_classification.get("content_category", "")).strip()
    if "댓글" in viral_elements or "comment" in viral_elements:
        return "engagement"
    if content_category == "상품홍보":
        return "click_through"
    return "soft_engagement"


def _infer_reference_risk_level(gemini_vision_analysis: dict[str, Any]) -> str:
    public_context = _infer_public_figure_context(gemini_vision_analysis)
    if public_context:
        return "high"
    detected_type = str(gemini_vision_analysis.get("detected_content_type", "")).lower()
    if any(keyword in detected_type for keyword in ("광고", "review", "정치", "뉴스")):
        return "medium"
    return "low"


def _infer_public_figure_context(gemini_vision_analysis: dict[str, Any]) -> str:
    texts = [
        str(gemini_vision_analysis.get("core_summary", "")),
        str(gemini_vision_analysis.get("hook_strategy", "")),
        str(gemini_vision_analysis.get("story_structure", "")),
    ]
    joined = " ".join(texts).lower()
    if any(keyword in joined for keyword in ("대통령", "정치", "연설", "국회의원", "public figure")):
        return "public_figure_or_political_context"
    return ""
