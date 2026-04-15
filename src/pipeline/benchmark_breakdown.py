"""
Benchmark breakdown assembly helpers.

This module previously included orchestration responsibilities.
The active project runtime now reuses only the breakdown-building helpers that
remain relevant to the benchmark pipeline.
"""

from __future__ import annotations

from typing import Any


def _summarize_text(value: str, limit: int = 120) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return f"{text[: limit - 1].rstrip()}…"


def _join_snippets(parts: list[str], limit: int = 120) -> str:
    return _summarize_text(" ".join(part for part in parts if part), limit)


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
        event_start = float(event.get("start_time_sec", event.get("time_sec", 0.0)) or 0.0)
        event_end = float(event.get("end_time_sec", event.get("time_sec", event_start)) or event_start)
        if event_end < start_sec or event_start > end_sec:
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


def _build_scene_visual_summary(role: str, subtitles: list[str], transcript: str, duration_sec: float) -> str:
    primary_text = subtitles[0] if subtitles else ""
    transcript_hint = _summarize_text(transcript, 48)

    if role == "hook":
        if primary_text:
            return f"첫 장면에서 '{primary_text}' 자막으로 주제를 바로 박는 도입 훅 장면"
        if transcript_hint:
            return f"첫 장면에서 '{transcript_hint}' 대사로 시선을 잡는 도입 훅 장면"
        return "도입 훅 장면"

    if role == "problem_setup":
        if transcript_hint:
            return f"'{transcript_hint}' 흐름으로 문제나 상황 맥락을 설명하는 장면"
        if primary_text:
            return f"'{primary_text}' 자막으로 문제/상황을 정리하는 장면"
        return "문제/상황 제시 장면"

    if role == "proof_or_demo":
        if primary_text:
            return f"'{primary_text}' 포인트를 화면 근거와 함께 보여주는 데모/증명 장면"
        if transcript_hint:
            return f"'{transcript_hint}' 메시지를 실제 화면 근거로 받쳐주는 데모 장면"
        return "기능/근거/데모 장면"

    if role == "cta":
        if primary_text:
            return f"'{primary_text}' 메시지로 마무리와 행동 유도를 고정하는 장면"
        if transcript_hint:
            return f"'{transcript_hint}' 흐름으로 마무리와 행동 유도를 붙이는 장면"
        return "마무리/CTA 장면"

    if transcript_hint:
        return f"'{transcript_hint}' 메시지로 전개를 이어가는 {duration_sec:.1f}초 연결 장면"
    if primary_text:
        return f"'{primary_text}' 자막을 중심으로 전개를 이어가는 장면"
    return "전개 장면"


def _infer_why_it_works(role: str, subtitles: list[str], transcript: str, duration_sec: float) -> str:
    has_dual_signal = bool(subtitles) and bool(transcript)
    if role == "hook":
        if has_dual_signal:
            return "첫 장면에서 자막과 대사가 같은 메시지를 동시에 밀어 넣어 이탈을 막는 역할을 합니다."
        return "첫 장면에서 질문이나 강한 정보 포인트를 던져 이탈을 막는 역할을 합니다."
    if role == "problem_setup":
        if subtitles:
            return "문제 상황을 자막으로 먼저 고정해 공감 포인트를 빠르게 잡아주는 역할을 합니다."
        return "시청자가 공감할 문제를 먼저 인식하게 만들어 뒤의 해결 장면 설득력을 높입니다."
    if role == "proof_or_demo":
        if transcript:
            return "설명과 화면 근거가 함께 붙어 '말만 하는 영상'으로 보이지 않게 막아줍니다."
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
    object_timeline: list[dict[str, Any]],
    scene_captures: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    evidence_items: list[dict[str, Any]] = []
    capture_by_scene = {
        int(capture.get("scene_number", 0) or 0): capture
        for capture in scene_captures or []
    }
    for index, cut in enumerate(cuts or []):
        start_sec = float(cut.get("start_time_sec", 0.0))
        end_sec = float(cut.get("end_time_sec", 0.0))
        overlapping_segments = []
        for segment in transcript_segments or []:
            seg_start = float(segment.get("start", 0.0))
            seg_end = float(segment.get("end", 0.0))
            if seg_end < start_sec or seg_start > end_sec:
                continue
            overlapping_segments.append(
                {
                    "start": round(seg_start, 3),
                    "end": round(seg_end, 3),
                    "text": " ".join(str(segment.get("text", "")).split()),
                }
            )

        overlapping_texts = []
        for event in text_events or []:
            event_start = float(event.get("start_time_sec", event.get("time_sec", 0.0)) or 0.0)
            event_end = float(event.get("end_time_sec", event.get("time_sec", event_start)) or event_start)
            if event_end < start_sec or event_start > end_sec:
                continue
            overlapping_texts.append(
                {
                    "time_sec": round(float(event.get("time_sec", event_start) or event_start), 3),
                    "start_time_sec": round(event_start, 3),
                    "end_time_sec": round(event_end, 3),
                    "duration_sec": round(float(event.get("duration_sec", max(event_end - event_start, 0.0)) or 0.0), 3),
                    "text": " ".join(str(event.get("text", "")).split()),
                    "zone": str(event.get("zone", "")).strip(),
                    "emphasis": str(event.get("emphasis", "")).strip(),
                    "area_ratio_max": round(float(event.get("area_ratio_max", 0.0) or 0.0), 5),
                    "area_ratio_avg": round(float(event.get("area_ratio_avg", 0.0) or 0.0), 5),
                    "text_height_ratio_max": round(float(event.get("text_height_ratio_max", 0.0) or 0.0), 5),
                    "large_text": bool(event.get("large_text")),
                    "has_number": bool(event.get("has_number")),
                    "number_tokens": list(event.get("number_tokens") or [])[:8],
                }
            )

        overlapping_objects = []
        for event in object_timeline or []:
            timestamp_sec = float(event.get("timestamp_sec", 0.0) or 0.0)
            if timestamp_sec < start_sec or timestamp_sec > end_sec:
                continue
            overlapping_objects.append(
                {
                    "timestamp_sec": round(timestamp_sec, 3),
                    "person_ratio": round(float(event.get("person_ratio", 0.0) or 0.0), 4),
                    "product_ratio": round(float(event.get("product_ratio", 0.0) or 0.0), 4),
                    "person_present": bool(event.get("person_present")),
                    "product_present": bool(event.get("product_present")),
                    "detected_labels": list(event.get("detected_labels") or []),
                    "track_ids": list(event.get("track_ids") or []),
                }
            )

        duration_sec = float(cut.get("duration_sec", max(end_sec - start_sec, 0.0)))
        evidence_items.append(
            {
                "scene_number": index + 1,
                "start_time_sec": round(start_sec, 3),
                "end_time_sec": round(end_sec, 3),
                "duration_sec": round(duration_sec, 3),
                "transcript_segments": overlapping_segments[:5],
                "ocr_events": overlapping_texts[:5],
                "object_events": overlapping_objects[:6],
                "object_summary": _summarize_scene_objects(overlapping_objects),
                "speech_density": round(min(1.0, len(overlapping_segments) / max(duration_sec, 1.0)), 3),
                "text_density": round(min(1.0, len(overlapping_texts) / max(duration_sec, 1.0)), 3),
                "capture": dict(capture_by_scene.get(index + 1) or {}),
            }
        )
    return evidence_items


def _clip_scene_summary_map(clip_classification: dict[str, Any]) -> dict[int, dict[str, Any]]:
    clip_summary = dict((clip_classification or {}).get("clip_evidence_summary") or {})
    scene_summaries = list(clip_summary.get("scene_label_summaries") or [])
    return {
        int(item.get("scene_number", 0) or 0): dict(item)
        for item in scene_summaries
        if int(item.get("scene_number", 0) or 0) > 0
    }


def _clip_motif_for_scene(scene_number: int, clip_classification: dict[str, Any]) -> str:
    clip_summary = dict((clip_classification or {}).get("clip_evidence_summary") or {})
    motif_clusters = list(clip_summary.get("visual_motif_clusters") or [])
    for cluster in motif_clusters:
        scene_numbers = [int(value) for value in list(cluster.get("scene_numbers") or []) if str(value).strip()]
        if scene_number in scene_numbers:
            return str(cluster.get("summary_line") or "").strip()
    return ""


def _local_vlm_scene_map(local_vlm_payload: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {
        int(item.get("sceneNumber", 0) or 0): dict(item)
        for item in list((local_vlm_payload or {}).get("sceneVisualSummaries") or [])
        if int(item.get("sceneNumber", 0) or 0) > 0
    }


def _summarize_scene_objects(object_events: list[dict[str, Any]]) -> str:
    if not object_events:
        return "오브젝트 근거가 아직 충분하지 않습니다."
    person_frames = sum(1 for event in object_events if event.get("person_present"))
    product_frames = sum(1 for event in object_events if event.get("product_present"))
    max_person_ratio = max(float(event.get("person_ratio", 0.0) or 0.0) for event in object_events)
    max_product_ratio = max(float(event.get("product_ratio", 0.0) or 0.0) for event in object_events)
    parts: list[str] = []
    if person_frames:
        parts.append(f"인물은 {person_frames}개 프레임에서 보이고 최대 화면 비중은 {round(max_person_ratio, 4)}입니다.")
    if product_frames:
        parts.append(
            f"제품/핸드헬드 오브젝트는 {product_frames}개 프레임에서 보이고 최대 비중은 {round(max_product_ratio, 4)}입니다."
        )
    if not parts:
        return "인물/제품 오브젝트 신호는 약합니다."
    return " ".join(parts)


def _scene_point_for_role(role: str, duration_sec: float, transcript: str, subtitles: list[str]) -> str:
    subtitle_flag = "자막" if subtitles else "무자막/약자막"
    narration_flag = "내레이션 동반" if transcript else "비주얼 중심"
    primary_text = subtitles[0] if subtitles else ""
    transcript_hint = _summarize_text(transcript, 56)
    if role == "hook":
        detail = primary_text or transcript_hint
        if detail:
            return f"첫 인상 구간입니다. '{detail}' 메시지를 전면에 두고 {subtitle_flag}와 {narration_flag}로 시선을 멈추게 만드는 장면입니다."
        return f"첫 인상 구간입니다. {subtitle_flag}와 {narration_flag}로 시선을 멈추게 만드는 장면으로 해석됩니다."
    if role == "problem_setup":
        detail = primary_text or transcript_hint
        if detail:
            return f"문제 상황을 인지시키는 구간입니다. '{detail}' 포인트를 반복하면서 {narration_flag}로 공감 포인트를 쌓는 장면입니다."
        return f"문제 상황을 인지시키는 구간입니다. {narration_flag}로 공감 포인트를 쌓는 장면입니다."
    if role == "proof_or_demo":
        detail = primary_text or transcript_hint
        if detail:
            return f"핵심 기능이나 근거를 보여주는 구간입니다. '{detail}'를 화면에서 확인시키는 컷 길이 {duration_sec:.1f}초의 데모/증명 장면입니다."
        return f"핵심 기능이나 근거를 보여주는 구간입니다. 컷 길이 {duration_sec:.1f}초 기준으로 데모/증명 장면으로 읽힙니다."
    if role == "cta":
        detail = primary_text or transcript_hint
        if detail:
            return f"마무리 구간입니다. '{detail}' 메시지로 전달 내용을 정리하고 행동 유도를 붙이는 장면입니다."
        return f"마무리 구간입니다. 전달한 메시지를 정리하고 행동 유도를 붙이는 장면으로 해석됩니다."
    detail = primary_text or transcript_hint
    if detail:
        return f"전개를 이어가는 중간 장면입니다. '{detail}'를 중심으로 컷 길이 {duration_sec:.1f}초의 리듬을 이어갑니다."
    return f"전개를 이어가는 중간 장면입니다. 컷 길이 {duration_sec:.1f}초로 리듬을 이어갑니다."


def build_benchmark_breakdown(
    *,
    cuts: list[dict[str, Any]],
    transcript_segments: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    vision_metrics: dict[str, Any],
    gemini_vision_result: dict[str, Any],
    benchmark_profile: dict[str, Any],
    voice_style_metrics: dict[str, Any],
    clip_classification: dict[str, Any] | None = None,
    local_vlm_payload: dict[str, Any] | None = None,
    scene_captures: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    scene_evidence = _build_scene_evidence(
        cuts=cuts,
        transcript_segments=transcript_segments,
        text_events=text_events,
        object_timeline=list((vision_metrics or {}).get("object_timeline") or []),
        scene_captures=scene_captures,
    )
    scenes_payload: list[dict[str, Any]] = []
    total_scenes = len(cuts or [])
    capture_by_scene = {
        int(capture.get("scene_number", 0) or 0): capture
        for capture in scene_captures or []
    }
    clip_scene_map = _clip_scene_summary_map(clip_classification or {})
    local_vlm_scene_summaries = _local_vlm_scene_map(local_vlm_payload or {})

    for index, cut in enumerate(cuts or []):
        start_sec = float(cut.get("start_time_sec", 0.0))
        end_sec = float(cut.get("end_time_sec", 0.0))
        duration_sec = float(cut.get("duration_sec", max(end_sec - start_sec, 0.0)))
        role = _derive_scene_role(index, total_scenes)
        transcript = _collect_scene_transcript(start_sec, end_sec, transcript_segments)
        subtitles = _collect_scene_texts(start_sec, end_sec, text_events)
        transition_type, transition_confidence = _infer_transition_type(duration_sec)
        confidence = round(
            min(
                0.92,
                0.45
                + (0.15 if transcript else 0.0)
                + (0.15 if subtitles else 0.0)
                + (0.12 if role in {"hook", "cta"} else 0.0),
            ),
            2,
        )
        clip_scene_summary = dict(clip_scene_map.get(index + 1) or {})
        clip_scene_motif = _clip_motif_for_scene(index + 1, clip_classification or {})
        local_vlm_scene = dict(local_vlm_scene_summaries.get(index + 1) or {})
        scenes_payload.append(
            {
                "scene_number": index + 1,
                "start_time_sec": round(start_sec, 3),
                "end_time_sec": round(end_sec, 3),
                "duration_sec": round(duration_sec, 3),
                "time_range": f"{start_sec:05.2f}s - {end_sec:05.2f}s",
                "scene_role": role,
                "visual_summary": _build_scene_visual_summary(role, subtitles, transcript, duration_sec),
                "camera_language": _infer_camera_language(role, bool(subtitles), bool(transcript)),
                "transition_type": transition_type,
                "transition_confidence": transition_confidence,
                "transition_hint": _infer_transition_hint(index, cuts or []),
                "subtitle_texts": subtitles,
                "subtitle_summary": _summarize_text(" / ".join(subtitles), 100) if subtitles else "",
                "narration_excerpt": transcript,
                "narration_summary": transcript or "뚜렷한 대사 힌트 없음",
                "object_summary": str(scene_evidence[index].get("object_summary") or ""),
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
                "clip_scene_label": str(clip_scene_summary.get("dominant_label") or "").strip(),
                "clip_scene_summary": str(clip_scene_summary.get("summary_line") or "").strip(),
                "clip_scene_motif": clip_scene_motif,
                "local_vlm_summary": str(local_vlm_scene.get("summary") or "").strip(),
                "local_vlm_hook_contribution": str(local_vlm_scene.get("hookContribution") or "").strip(),
                "local_vlm_visible_frame_ids": [
                    str(value).strip()
                    for value in list(local_vlm_scene.get("visibleEvidenceFrameIds") or [])
                    if str(value).strip()
                ][:3],
                "capture": dict(capture_by_scene.get(index + 1) or {}),
                "confidence": confidence,
            }
        )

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
