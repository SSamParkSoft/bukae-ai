from typing import Any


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
) -> dict[str, Any]:
    normalized_texts = [text.strip() for text in detected_texts if text and text.strip()]
    if not normalized_texts:
        return {
            "avg_text_length": 0.0,
            "max_text_length": 0,
            "text_density_level": "low",
            "dominant_text_zone": "unknown",
            "unique_text_ratio": 0.0,
        }

    lengths = [len(text.replace(" ", "")) for text in normalized_texts]
    avg_length = sum(lengths) / len(lengths)
    max_length = max(lengths)
    total_hits = max(total_detected_texts, len(normalized_texts))
    unique_ratio = min(1.0, len(normalized_texts) / max(total_hits, 1))

    if avg_length >= 18 or total_hits >= 12:
        density_level = "high"
    elif avg_length >= 8 or total_hits >= 6:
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
) -> dict[str, Any]:
    content_category = content_classification.get("content_category", "미분류")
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

    return {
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


def summarize_analysis_evidence(skeleton_data: dict[str, Any]) -> dict[str, Any]:
    benchmark_profile = skeleton_data.get("benchmark_profile", {})
    scene_pacing_metrics = skeleton_data.get("scene_pacing_metrics", {})
    text_rhythm_metrics = skeleton_data.get("text_rhythm_metrics", {})
    voice_style_metrics = skeleton_data.get("voice_style_metrics", {})
    hook_signal_metrics = skeleton_data.get("hook_signal_metrics", {})
    content_classification = skeleton_data.get("content_classification", {})

    summary_lines = [
        f"콘텐츠 카테고리: {content_classification.get('content_category', '미분류')}",
        f"벤치마크 클러스터: {benchmark_profile.get('benchmark_cluster', 'unknown')}",
        f"초반 훅 컷 수: {hook_signal_metrics.get('hook_cut_count', 0)}",
        f"텍스트 밀도: {text_rhythm_metrics.get('text_density_level', 'unknown')}",
        f"보이스 리듬: {voice_style_metrics.get('speech_rhythm_type', 'unknown')}",
    ]

    return {
        "headline": benchmark_profile.get("profile_summary", "분석 근거 요약 없음"),
        "summary_lines": summary_lines,
        "focus_points": benchmark_profile.get("recommended_focus_points", []),
    }
