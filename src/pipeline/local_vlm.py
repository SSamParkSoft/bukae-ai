from __future__ import annotations

import asyncio
import os
from time import perf_counter
from typing import Any

from src.utils.settings import settings
from src.utils.runtime_logger import logger

LOCAL_VLM_PROMPT_VERSION = "2026-04-16.scene-summary.v1"
LOCAL_VLM_CONTRACT_VERSION = "2026-04-16.local-vlm-contract.v1"


def build_scene_keyframe_packs(
    *,
    frame_bank: dict[str, Any],
    cuts: list[dict[str, Any]],
    max_keyframes_per_scene: int | None = None,
) -> dict[str, Any]:
    frames = list(frame_bank.get("frames") or [])
    if not frames or not cuts:
        return {
            "status": "empty",
            "max_keyframes_per_scene": int(max_keyframes_per_scene or settings.local_vlm_max_keyframes_per_scene or 6),
            "sceneKeyframePacks": [],
        }

    limit = max(1, int(max_keyframes_per_scene or settings.local_vlm_max_keyframes_per_scene or 6))
    scene_packs: list[dict[str, Any]] = []
    for index, cut in enumerate(cuts or []):
        scene_number = index + 1
        start_sec = float(cut.get("start_time_sec", 0.0) or 0.0)
        end_sec = float(cut.get("end_time_sec", start_sec) or start_sec)
        scene_frames = [
            dict(frame)
            for frame in frames
            if int(frame.get("scene_number", 0) or 0) == scene_number
            or (start_sec <= float(frame.get("timestamp_sec", 0.0) or 0.0) <= end_sec)
        ]
        selected_frames = _select_scene_keyframes(scene_frames, limit)
        scene_packs.append(
            {
                "sceneNumber": scene_number,
                "startSec": round(start_sec, 3),
                "endSec": round(end_sec, 3),
                "durationSec": round(float(cut.get("duration_sec", max(end_sec - start_sec, 0.0)) or 0.0), 3),
                "frameCount": len(selected_frames),
                "frameIds": [str(frame.get("frame_id") or "").strip() for frame in selected_frames if str(frame.get("frame_id") or "").strip()],
                "keyframes": [
                    {
                        "frameId": str(frame.get("frame_id") or "").strip(),
                        "timestampSec": round(float(frame.get("timestamp_sec", 0.0) or 0.0), 3),
                        "samplingReasons": list(frame.get("sampling_reasons") or []),
                        "qualityScore": round(float(frame.get("quality_score", 0.0) or 0.0), 4),
                        "qualityGrade": str(frame.get("quality_grade", "") or "").strip(),
                    }
                    for frame in selected_frames
                ],
            }
        )

    return {
        "status": "ready",
        "max_keyframes_per_scene": limit,
        "sceneKeyframePacks": scene_packs,
    }


def summarize_scenes_with_local_vlm(
    *,
    scene_keyframe_packs: dict[str, Any],
    cuts: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    object_timeline: list[dict[str, Any]],
    clip_classification: dict[str, Any],
    frame_bank: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return asyncio.run(
        summarize_scenes_with_local_vlm_async(
            scene_keyframe_packs=scene_keyframe_packs,
            cuts=cuts,
            text_events=text_events,
            object_timeline=object_timeline,
            clip_classification=clip_classification,
            frame_bank=frame_bank,
        )
    )


async def summarize_scenes_with_local_vlm_async(
    *,
    scene_keyframe_packs: dict[str, Any],
    cuts: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    object_timeline: list[dict[str, Any]],
    clip_classification: dict[str, Any],
    frame_bank: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build per-scene visual summaries.

    The function name and payload contract still use "local_vlm" for backward
    compatibility, but the primary production path is Gemini scene summary.
    A configured local VLM is only an optional backend; heuristic fallback is
    treated by the benchmark runtime as a quality failure for paid outputs.
    """
    started_at = perf_counter()
    requested_model = str(settings.local_vlm_model_name or "").strip()
    model_family = _resolve_local_vlm_model_family(requested_model)
    frame_path_map = _frame_path_map(frame_bank)
    scene_prompt_packets = _build_scene_prompt_packets(
        scene_keyframe_packs=scene_keyframe_packs,
        cuts=cuts,
        text_events=text_events,
        object_timeline=object_timeline,
        clip_classification=clip_classification,
        model_family=model_family,
        frame_path_map=frame_path_map,
    )
    packs = list(scene_keyframe_packs.get("sceneKeyframePacks") or [])
    if not packs:
        adapter_requests = build_local_vlm_adapter_requests(
            scene_prompt_packets=scene_prompt_packets,
            model_family=model_family,
            requested_model=requested_model,
        )
        return _disabled_payload(
            "empty",
            scene_keyframe_packs,
            requested_model,
            model_family=model_family,
            elapsed_ms=_elapsed_ms(started_at),
            scene_prompt_packets=scene_prompt_packets,
            adapter_requests=adapter_requests,
            adapter_plan=_build_adapter_plan(
                requested_model=requested_model,
                model_family=model_family,
                scene_prompt_packets=scene_prompt_packets,
                backend_meta=_fallback_backend_meta(requested_model, model_family, attempted=False),
            ),
        )

    if _gemini_scene_summary_enabled():
        sampling_plan = _build_scene_summary_sampling_plan(
            scene_prompt_packets=scene_prompt_packets,
            cuts=cuts,
            text_events=text_events,
            object_timeline=object_timeline,
            max_scenes=int(settings.benchmark_scene_summary_max_scenes or 0),
        )
        sampled_scene_prompt_packets = list(sampling_plan.get("selectedPackets") or scene_prompt_packets)
        adapter_requests = build_local_vlm_adapter_requests(
            scene_prompt_packets=sampled_scene_prompt_packets,
            model_family=model_family,
            requested_model=requested_model,
        )
        try:
            return await _gemini_scene_payload(
                scene_keyframe_packs=scene_keyframe_packs,
                cuts=cuts,
                text_events=text_events,
                object_timeline=object_timeline,
                clip_classification=clip_classification,
                requested_model=requested_model,
                model_family=model_family,
                scene_prompt_packets=scene_prompt_packets,
                sampled_scene_prompt_packets=sampled_scene_prompt_packets,
                adapter_requests=adapter_requests,
                sampling_plan=sampling_plan,
                started_at=started_at,
            )
        except Exception as exc:
            logger.warning(f"[SceneSummary] Gemini scene summary failed; falling back: {exc}")

    adapter_requests = build_local_vlm_adapter_requests(
        scene_prompt_packets=scene_prompt_packets,
        model_family=model_family,
        requested_model=requested_model,
    )
    if not bool(settings.local_vlm_enabled):
        return _heuristic_scene_payload(
            scene_keyframe_packs=scene_keyframe_packs,
            cuts=cuts,
            text_events=text_events,
            object_timeline=object_timeline,
            clip_classification=clip_classification,
            requested_model=requested_model,
            model_family=model_family or "gemini_api",
            status="fallback_heuristic",
            fallback_reason="gemini_unavailable_and_local_vlm_disabled",
            backend_meta={
                "backendType": "heuristic",
                "attemptedBackendLoad": False,
                "modelFamily": model_family or "gemini_api",
                "heuristicOnly": True,
                "adapterType": "heuristic_messages",
                "messageFormat": "none",
                "supportsMultiImage": False,
                "supportsVideoInputs": False,
            },
            adapter_plan=_build_adapter_plan(
                requested_model=requested_model,
                model_family=model_family,
                scene_prompt_packets=scene_prompt_packets,
                backend_meta=_fallback_backend_meta(requested_model, model_family, attempted=False),
            ),
            scene_prompt_packets=scene_prompt_packets,
            adapter_requests=adapter_requests,
            elapsed_ms=_elapsed_ms(started_at),
        )

    try:
        # The first implementation keeps the lane optional and safe:
        # we try to initialize a local VLM stack only when configured,
        # otherwise we immediately fall back to a heuristic scene summarizer.
        if not requested_model:
            raise RuntimeError("local_vlm_model_not_configured")
        backend_meta = _maybe_preload_local_vlm_backend(requested_model)
        adapter_plan = _build_adapter_plan(
            requested_model=requested_model,
            model_family=model_family,
            scene_prompt_packets=scene_prompt_packets,
            backend_meta=backend_meta,
        )
        return _heuristic_scene_payload(
            scene_keyframe_packs=scene_keyframe_packs,
            cuts=cuts,
            text_events=text_events,
            object_timeline=object_timeline,
            clip_classification=clip_classification,
            requested_model=requested_model,
            model_family=model_family,
            status="backend_ready_heuristic",
            fallback_reason="backend_stub_active",
            backend_meta=backend_meta,
            adapter_plan=adapter_plan,
            scene_prompt_packets=scene_prompt_packets,
            adapter_requests=adapter_requests,
            elapsed_ms=_elapsed_ms(started_at),
        )
    except RuntimeError as exc:
        message = str(exc).lower()
        if "out of memory" in message or "oom" in message or "cuda" in message:
            logger.warning(f"[SceneSummary] OOM fallback activated: {exc}")
            return _heuristic_scene_payload(
                scene_keyframe_packs=scene_keyframe_packs,
                cuts=cuts,
                text_events=text_events,
                object_timeline=object_timeline,
                clip_classification=clip_classification,
                requested_model=requested_model,
                model_family=model_family,
                status="oom_fallback",
                fallback_reason=str(exc),
                backend_meta=_fallback_backend_meta(requested_model, model_family, attempted=True),
                adapter_plan=_build_adapter_plan(
                    requested_model=requested_model,
                    model_family=model_family,
                    scene_prompt_packets=scene_prompt_packets,
                    backend_meta=_fallback_backend_meta(requested_model, model_family, attempted=True),
                ),
                scene_prompt_packets=scene_prompt_packets,
                adapter_requests=adapter_requests,
                elapsed_ms=_elapsed_ms(started_at),
            )
        logger.info(f"[SceneSummary] backend unavailable, using heuristic payload: {exc}")
        return _heuristic_scene_payload(
            scene_keyframe_packs=scene_keyframe_packs,
            cuts=cuts,
            text_events=text_events,
            object_timeline=object_timeline,
            clip_classification=clip_classification,
            requested_model=requested_model,
            model_family=model_family,
            status="fallback_heuristic",
            fallback_reason=str(exc),
            backend_meta=_fallback_backend_meta(requested_model, model_family, attempted=True),
            adapter_plan=_build_adapter_plan(
                requested_model=requested_model,
                model_family=model_family,
                scene_prompt_packets=scene_prompt_packets,
                backend_meta=_fallback_backend_meta(requested_model, model_family, attempted=True),
            ),
            scene_prompt_packets=scene_prompt_packets,
            adapter_requests=adapter_requests,
            elapsed_ms=_elapsed_ms(started_at),
        )
    except Exception as exc:
        logger.warning(f"[SceneSummary] unexpected fallback: {exc}")
        return _heuristic_scene_payload(
            scene_keyframe_packs=scene_keyframe_packs,
            cuts=cuts,
            text_events=text_events,
            object_timeline=object_timeline,
            clip_classification=clip_classification,
            requested_model=requested_model,
            model_family=model_family,
            status="fallback_heuristic",
            fallback_reason=str(exc),
            backend_meta=_fallback_backend_meta(requested_model, model_family, attempted=True),
            adapter_plan=_build_adapter_plan(
                requested_model=requested_model,
                model_family=model_family,
                scene_prompt_packets=scene_prompt_packets,
                backend_meta=_fallback_backend_meta(requested_model, model_family, attempted=True),
            ),
            scene_prompt_packets=scene_prompt_packets,
            adapter_requests=adapter_requests,
            elapsed_ms=_elapsed_ms(started_at),
        )


async def _gemini_scene_payload(
    *,
    scene_keyframe_packs: dict[str, Any],
    cuts: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    object_timeline: list[dict[str, Any]],
    clip_classification: dict[str, Any],
    requested_model: str,
    model_family: str,
    scene_prompt_packets: list[dict[str, Any]],
    sampled_scene_prompt_packets: list[dict[str, Any]],
    adapter_requests: list[dict[str, Any]],
    sampling_plan: dict[str, Any],
    started_at: float,
) -> dict[str, Any]:
    from src.agent.llm_client import llm_client

    backend_meta = {
        "backendType": "gemini_api",
        "attemptedBackendLoad": True,
        "modelFamily": "gemini_api",
        "heuristicOnly": False,
        "adapterType": "gemini_multimodal_json",
        "messageFormat": "gemini_generate_content",
        "supportsMultiImage": True,
        "supportsVideoInputs": False,
    }
    scene_packs = list(scene_keyframe_packs.get("sceneKeyframePacks") or [])
    clip_summary = dict((clip_classification or {}).get("clip_evidence_summary") or {})
    clip_scene_map = {
        int(item.get("scene_number", 0) or 0): dict(item)
        for item in list(clip_summary.get("scene_label_summaries") or [])
        if int(item.get("scene_number", 0) or 0) > 0
    }

    async def summarize_packet(packet: dict[str, Any]) -> dict[str, Any]:
        scene_number = int(packet.get("sceneNumber", 0) or 0)
        keyframes = list(packet.get("frames") or [])
        image_bytes_list = _load_scene_image_bytes(keyframes)
        if not image_bytes_list:
            raise RuntimeError(f"scene_{scene_number}_no_images")
        result = await llm_client.generate_scene_visual_summary_async(
            scene_number=scene_number,
            frame_bytes_list=image_bytes_list,
            scene_prompt=str(packet.get("prompt") or "").strip(),
            dominant_visual_label=str(packet.get("dominantVisualLabel") or "").strip(),
            time_range=dict(packet.get("timeRange") or {}),
        )
        visible_ids = [
            str(frame.get("frameId") or "").strip()
            for frame in keyframes
            if str(frame.get("frameId") or "").strip()
        ][:3]
        return {
            "sceneNumber": scene_number,
            "summary": str(result.get("summary") or "").strip(),
            "hookContribution": str(result.get("hookContribution") or "").strip(),
            "visibleEvidenceFrameIds": visible_ids,
            "dominantVisualLabel": str(result.get("dominantVisualLabel") or packet.get("dominantVisualLabel") or "").strip(),
            "summarySource": "gemini_scene_summary",
            "evidence": [str(item).strip() for item in list(result.get("evidence") or []) if str(item).strip()][:4],
        }

    semaphore = asyncio.Semaphore(3)

    async def run_with_guard(packet: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            return await summarize_packet(packet)

    tasks = [run_with_guard(packet) for packet in sampled_scene_prompt_packets]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    gemini_result_map: dict[int, dict[str, Any]] = {}
    fallback_count = 0
    for packet, result in zip(sampled_scene_prompt_packets, results):
        scene_number = int(packet.get("sceneNumber", 0) or 0)
        if isinstance(result, Exception):
            fallback_count += 1
            gemini_result_map[scene_number] = _heuristic_summary_for_packet(
                packet=packet,
                cuts=cuts,
                text_events=text_events,
                object_timeline=object_timeline,
                clip_classification=clip_classification,
                clip_scene_map=clip_scene_map,
                summary_source="heuristic_fallback",
            )
        else:
            gemini_result_map[scene_number] = result

    scene_visual_summaries: list[dict[str, Any]] = []
    for packet in scene_prompt_packets:
        scene_number = int(packet.get("sceneNumber", 0) or 0)
        if scene_number in gemini_result_map:
            scene_visual_summaries.append(gemini_result_map[scene_number])
            continue
        scene_visual_summaries.append(
            _heuristic_summary_for_packet(
                packet=packet,
                cuts=cuts,
                text_events=text_events,
                object_timeline=object_timeline,
                clip_classification=clip_classification,
                clip_scene_map=clip_scene_map,
                summary_source="heuristic_unsampled",
            )
        )

    model_used = str(settings.gemini_fast_model_name or settings.gemini_model_name or "").strip()
    input_metrics = _scene_summary_input_metrics(scene_prompt_packets)
    gemini_input_metrics = _scene_summary_input_metrics(sampled_scene_prompt_packets)
    successful_gemini_count = max(0, len(sampled_scene_prompt_packets) - fallback_count)
    return {
        "status": "ready" if fallback_count == 0 else "partial_fallback",
        "enabled": True,
        "mode": "gemini_api",
        "modelRequested": requested_model or model_used,
        "modelUsed": model_used,
        "modelFamily": "gemini_api",
        "backendType": "gemini_api",
        "attemptedBackendLoad": True,
        "heuristicOnly": successful_gemini_count == 0,
        "promptVersion": LOCAL_VLM_PROMPT_VERSION,
        "contractVersion": LOCAL_VLM_CONTRACT_VERSION,
        "sceneCount": len(scene_packs),
        "keyframeCount": _count_scene_keyframes(scene_packs),
        "summaryCount": len(scene_visual_summaries),
        "latencyMs": _elapsed_ms(started_at),
        "inputMetrics": input_metrics,
        "geminiInputMetrics": gemini_input_metrics,
        "adapterPlan": {
            "contractVersion": LOCAL_VLM_CONTRACT_VERSION,
            "requestedModel": requested_model,
            "modelFamily": "gemini_api",
            "adapterType": "gemini_multimodal_json",
            "messageFormat": "gemini_generate_content",
            "supportsMultiImage": True,
            "supportsVideoInputs": False,
            "scenePromptCount": len(sampled_scene_prompt_packets),
            "totalScenePromptCount": len(scene_prompt_packets),
            "inputImageCount": sum(int(packet.get("inputImageCount", 0) or 0) for packet in sampled_scene_prompt_packets),
            "inputTransportReady": True,
        },
        "sceneSummarySampling": _public_sampling_plan(sampling_plan),
        "scenePromptPackets": scene_prompt_packets,
        "adapterRequests": adapter_requests,
        "sceneVisualSummaries": scene_visual_summaries,
        "sceneKeyframePacks": scene_packs,
        "fallbackReason": "" if fallback_count == 0 else f"scene_gemini_partial_fallback:{fallback_count}",
    }


def _build_scene_summary_sampling_plan(
    *,
    scene_prompt_packets: list[dict[str, Any]],
    cuts: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    object_timeline: list[dict[str, Any]],
    max_scenes: int,
) -> dict[str, Any]:
    total_count = len(scene_prompt_packets)
    max_count = max(0, int(max_scenes or 0))
    if max_count <= 0 or total_count <= max_count:
        return {
            "enabled": False,
            "totalSceneCount": total_count,
            "selectedSceneCount": total_count,
            "maxSceneCount": max_count,
            "selectedSceneNumbers": [
                int(packet.get("sceneNumber", 0) or 0)
                for packet in scene_prompt_packets
                if int(packet.get("sceneNumber", 0) or 0) > 0
            ],
            "selectionReasons": {
                str(int(packet.get("sceneNumber", 0) or 0)): ["all_scenes_within_limit"]
                for packet in scene_prompt_packets
                if int(packet.get("sceneNumber", 0) or 0) > 0
            },
            "selectedPackets": scene_prompt_packets,
        }

    reasons: dict[int, list[str]] = {}
    scores: dict[int, float] = {}
    packet_by_scene: dict[int, dict[str, Any]] = {}
    selected: set[int] = set()
    last_scene_start = max(1, total_count - 1)

    def add_reason(scene_number: int, reason: str, points: float) -> None:
        if scene_number <= 0:
            return
        reasons.setdefault(scene_number, [])
        if reason not in reasons[scene_number]:
            reasons[scene_number].append(reason)
        scores[scene_number] = scores.get(scene_number, 0.0) + float(points)

    for packet in scene_prompt_packets:
        scene_number = int(packet.get("sceneNumber", 0) or 0)
        if scene_number <= 0:
            continue
        packet_by_scene[scene_number] = packet
        time_range = dict(packet.get("timeRange") or {})
        start_sec = float(time_range.get("startSec", 0.0) or 0.0)
        end_sec = float(time_range.get("endSec", start_sec) or start_sec)
        cue_text = _first_scene_text(text_events, start_sec, end_sec)
        text_score = min(len(cue_text) / 6.0, 40.0)
        if text_score >= 8.0:
            add_reason(scene_number, "high_text_density", text_score)
        object_score = _scene_object_activity_score(object_timeline, start_sec, end_sec)
        if object_score > 0:
            add_reason(scene_number, "visual_evidence_activity", min(object_score * 6.0, 36.0))
        quality_score = _average_frame_quality(list(packet.get("frames") or []))
        if quality_score > 0:
            add_reason(scene_number, "frame_quality", quality_score * 20.0)
        if _has_cta_terms(cue_text):
            add_reason(scene_number, "cta_terms", 90.0)
        if _has_problem_terms(cue_text):
            add_reason(scene_number, "problem_terms", 50.0)
        if _has_transition_signal(packet, scene_number, cuts):
            add_reason(scene_number, "transition_signal", 25.0)
        if scene_number <= 3:
            add_reason(scene_number, "hook_window", 120.0)
            selected.add(scene_number)
        if scene_number >= last_scene_start:
            add_reason(scene_number, "closing_window", 95.0)
            selected.add(scene_number)

    ranked_scene_numbers = sorted(
        packet_by_scene,
        key=lambda scene_number: (scores.get(scene_number, 0.0), -scene_number),
        reverse=True,
    )
    for scene_number in ranked_scene_numbers:
        if len(selected) >= max_count:
            break
        selected.add(scene_number)

    for scene_number in _coverage_scene_numbers(total_count, max_count):
        if len(selected) >= max_count:
            break
        if scene_number in packet_by_scene:
            add_reason(scene_number, "coverage_sample", 18.0)
            selected.add(scene_number)

    selected_numbers = sorted(selected)[:max_count]
    return {
        "enabled": True,
        "totalSceneCount": total_count,
        "selectedSceneCount": len(selected_numbers),
        "maxSceneCount": max_count,
        "selectedSceneNumbers": selected_numbers,
        "selectionReasons": {str(scene_number): reasons.get(scene_number, []) for scene_number in selected_numbers},
        "selectedPackets": [packet_by_scene[scene_number] for scene_number in selected_numbers if scene_number in packet_by_scene],
    }


def _public_sampling_plan(sampling_plan: dict[str, Any]) -> dict[str, Any]:
    public = dict(sampling_plan or {})
    public.pop("selectedPackets", None)
    return public


def _coverage_scene_numbers(total_count: int, max_count: int) -> list[int]:
    if total_count <= 0 or max_count <= 0:
        return []
    if max_count == 1:
        return [1]
    return [
        min(total_count, max(1, round(1 + index * (total_count - 1) / max(1, max_count - 1))))
        for index in range(max_count)
    ]


def _heuristic_summary_for_packet(
    *,
    packet: dict[str, Any],
    cuts: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    object_timeline: list[dict[str, Any]],
    clip_classification: dict[str, Any],
    clip_scene_map: dict[int, dict[str, Any]],
    summary_source: str,
) -> dict[str, Any]:
    scene_number = int(packet.get("sceneNumber", 0) or 0)
    start_sec = float(((packet.get("timeRange") or {}).get("startSec")) or 0.0)
    end_sec = float(((packet.get("timeRange") or {}).get("endSec")) or start_sec)
    cue_text = _first_scene_text(text_events, start_sec, end_sec)
    object_hint = _scene_object_hint(object_timeline, start_sec, end_sec)
    clip_scene = dict(clip_scene_map.get(scene_number) or {})
    dominant_label = str(clip_scene.get("dominant_label") or packet.get("dominantVisualLabel") or (clip_classification or {}).get("clip_category") or "").strip()
    quality_hint = _scene_quality_hint(list(packet.get("frames") or []))
    return {
        "sceneNumber": scene_number,
        "summary": _compose_scene_summary(
            scene_number=scene_number,
            cue_text=cue_text,
            dominant_label=dominant_label,
            object_hint=object_hint,
            quality_hint=quality_hint,
        ),
        "hookContribution": _hook_contribution(scene_number, cuts, cue_text, dominant_label),
        "visibleEvidenceFrameIds": [
            str(frame.get("frameId") or "").strip()
            for frame in list(packet.get("frames") or [])
            if str(frame.get("frameId") or "").strip()
        ][:3],
        "dominantVisualLabel": dominant_label,
        "summarySource": summary_source,
    }


def _scene_object_activity_score(object_timeline: list[dict[str, Any]], start_sec: float, end_sec: float) -> float:
    score = 0.0
    for event in object_timeline:
        timestamp = float(event.get("timestamp_sec", event.get("time_sec", 0.0)) or 0.0)
        if not (start_sec <= timestamp <= end_sec):
            continue
        if bool(event.get("product_present")):
            score += 2.0
        if bool(event.get("person_present")):
            score += 1.0
        score += min(float(event.get("object_count", event.get("detected_object_count", 0)) or 0.0), 4.0) * 0.5
    return score


def _average_frame_quality(frames: list[dict[str, Any]]) -> float:
    values = [float(frame.get("qualityScore", 0.0) or 0.0) for frame in frames]
    if not values:
        return 0.0
    return sum(values) / len(values)


def _has_cta_terms(text: str) -> bool:
    lowered = str(text or "").lower()
    terms = ["댓글", "저장", "공유", "구매", "문의", "팔로우", "링크", "프로필", "신청", "확인", "comment", "save", "follow", "link", "buy"]
    return any(term in lowered for term in terms)


def _has_problem_terms(text: str) -> bool:
    lowered = str(text or "").lower()
    terms = ["아직도", "문제", "불편", "실패", "손해", "고민", "모르면", "왜", "안되는", "안 되는", "problem", "wrong", "fail"]
    return any(term in lowered for term in terms)


def _has_transition_signal(packet: dict[str, Any], scene_number: int, cuts: list[dict[str, Any]]) -> bool:
    frames = list(packet.get("frames") or [])
    frame_reasons = {
        str(reason).strip()
        for frame in frames
        for reason in list(frame.get("samplingReasons") or [])
    }
    if frame_reasons.intersection({"transition_dense", "cut_boundary"}):
        return True
    cut = _cut_for_scene(cuts, scene_number)
    return bool(cut.get("transition_type") or cut.get("transition_label"))


def build_local_vlm_adapter_requests(
    *,
    scene_prompt_packets: list[dict[str, Any]],
    model_family: str,
    requested_model: str,
) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []
    for packet in scene_prompt_packets:
        scene_number = int(packet.get("sceneNumber", 0) or 0)
        prompt = str(packet.get("prompt") or "").strip()
        image_urls = [
            f"file://{path}"
            for path in [
                _frame_input_path(frame)
                for frame in list(packet.get("frames") or [])
            ]
            if path
        ]
        requests.append(
            {
                "sceneNumber": scene_number,
                "requestedModel": requested_model,
                "modelFamily": model_family,
                "adapterType": _adapter_meta_for_family(model_family).get("adapterType"),
                "generationConfig": {
                    "maxNewTokens": 96,
                    "temperature": 0.0,
                },
                **_adapter_request_for_family(
                    model_family=model_family,
                    prompt=prompt,
                    image_urls=image_urls,
                ),
            }
        )
    return requests


def _select_scene_keyframes(scene_frames: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if len(scene_frames) <= limit:
        return sorted(scene_frames, key=lambda frame: float(frame.get("timestamp_sec", 0.0) or 0.0))

    def priority(frame: dict[str, Any]) -> tuple[int, float, float]:
        reasons = {str(reason).strip() for reason in list(frame.get("sampling_reasons") or [])}
        score = 0
        if reasons.intersection({"hook_dense", "transition_dense"}):
            score += 4
        if "cta_candidate" in reasons:
            score += 3
        if "cut_boundary" in reasons:
            score += 2
        if "body_regular" in reasons:
            score += 1
        quality = float(frame.get("quality_score", 0.0) or 0.0)
        timestamp = -float(frame.get("timestamp_sec", 0.0) or 0.0)
        return (score, quality, timestamp)

    selected = sorted(scene_frames, key=priority, reverse=True)[:limit]
    return sorted(selected, key=lambda frame: float(frame.get("timestamp_sec", 0.0) or 0.0))


def _maybe_preload_local_vlm_backend(model_name: str) -> dict[str, Any]:
    # The local VLM lane is intentionally optional.
    # We only verify that the runtime has the basic import surface for a future backend.
    try:
        import transformers  # noqa: F401
        import torch  # noqa: F401
    except Exception as exc:  # pragma: no cover - environment dependent
        raise RuntimeError(f"local_vlm_backend_unavailable:{exc}") from exc
    if not model_name:
        raise RuntimeError("local_vlm_model_not_configured")
    return {
        "backendType": "transformers_stub",
        "attemptedBackendLoad": True,
        "modelFamily": _resolve_local_vlm_model_family(model_name),
        "heuristicOnly": True,
        **_adapter_meta_for_family(_resolve_local_vlm_model_family(model_name)),
    }


def _disabled_payload(
    reason: str,
    scene_keyframe_packs: dict[str, Any],
    requested_model: str,
    *,
    model_family: str,
    elapsed_ms: float,
    scene_prompt_packets: list[dict[str, Any]],
    adapter_requests: list[dict[str, Any]],
    adapter_plan: dict[str, Any],
) -> dict[str, Any]:
    scene_packs = list(scene_keyframe_packs.get("sceneKeyframePacks") or [])
    return {
        "status": reason,
        "enabled": bool(settings.local_vlm_enabled),
        "mode": "disabled",
        "modelRequested": requested_model,
        "modelUsed": "",
        "modelFamily": model_family,
        "backendType": "disabled",
        "attemptedBackendLoad": False,
        "heuristicOnly": True,
        "promptVersion": LOCAL_VLM_PROMPT_VERSION,
        "contractVersion": LOCAL_VLM_CONTRACT_VERSION,
        "sceneCount": len(scene_packs),
        "keyframeCount": _count_scene_keyframes(scene_packs),
        "summaryCount": 0,
        "latencyMs": elapsed_ms,
        "adapterPlan": adapter_plan,
        "scenePromptPackets": scene_prompt_packets,
        "adapterRequests": adapter_requests,
        "sceneVisualSummaries": [],
        "sceneKeyframePacks": scene_packs,
        "fallbackReason": reason,
    }


def _heuristic_scene_payload(
    *,
    scene_keyframe_packs: dict[str, Any],
    cuts: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    object_timeline: list[dict[str, Any]],
    clip_classification: dict[str, Any],
    requested_model: str,
    model_family: str,
    status: str,
    fallback_reason: str,
    backend_meta: dict[str, Any],
    adapter_plan: dict[str, Any],
    scene_prompt_packets: list[dict[str, Any]],
    adapter_requests: list[dict[str, Any]],
    elapsed_ms: float,
) -> dict[str, Any]:
    clip_summary = dict((clip_classification or {}).get("clip_evidence_summary") or {})
    scene_packs = list(scene_keyframe_packs.get("sceneKeyframePacks") or [])
    clip_scene_map = {
        int(item.get("scene_number", 0) or 0): dict(item)
        for item in list(clip_summary.get("scene_label_summaries") or [])
        if int(item.get("scene_number", 0) or 0) > 0
    }

    scene_visual_summaries: list[dict[str, Any]] = []
    for pack in list(scene_keyframe_packs.get("sceneKeyframePacks") or []):
        scene_number = int(pack.get("sceneNumber", 0) or 0)
        start_sec = float(pack.get("startSec", 0.0) or 0.0)
        end_sec = float(pack.get("endSec", start_sec) or start_sec)
        keyframes = list(pack.get("keyframes") or [])
        cue_text = _first_scene_text(text_events, start_sec, end_sec)
        object_hint = _scene_object_hint(object_timeline, start_sec, end_sec)
        clip_scene = dict(clip_scene_map.get(scene_number) or {})
        dominant_label = str(clip_scene.get("dominant_label") or (clip_classification or {}).get("clip_category") or "").strip()
        quality_hint = _scene_quality_hint(keyframes)
        summary = _compose_scene_summary(
            scene_number=scene_number,
            cue_text=cue_text,
            dominant_label=dominant_label,
            object_hint=object_hint,
            quality_hint=quality_hint,
        )
        hook_contribution = _hook_contribution(scene_number, cuts, cue_text, dominant_label)
        scene_visual_summaries.append(
            {
                "sceneNumber": scene_number,
                "summary": summary,
                "hookContribution": hook_contribution,
                "visibleEvidenceFrameIds": [str(frame.get("frameId") or "").strip() for frame in keyframes if str(frame.get("frameId") or "").strip()][:3],
                "dominantVisualLabel": dominant_label,
                "summarySource": "heuristic_fallback",
            }
        )

    return {
        "status": status,
        "enabled": True,
        "mode": "heuristic_fallback" if status != "backend_ready_heuristic" else "backend_stub",
        "modelRequested": requested_model,
        "modelUsed": "",
        "modelFamily": model_family,
        "backendType": str(backend_meta.get("backendType") or "heuristic"),
        "attemptedBackendLoad": bool(backend_meta.get("attemptedBackendLoad")),
        "heuristicOnly": bool(backend_meta.get("heuristicOnly", True)),
        "promptVersion": LOCAL_VLM_PROMPT_VERSION,
        "contractVersion": LOCAL_VLM_CONTRACT_VERSION,
        "sceneCount": len(scene_packs),
        "keyframeCount": _count_scene_keyframes(scene_packs),
        "summaryCount": len(scene_visual_summaries),
        "latencyMs": elapsed_ms,
        "inputMetrics": _scene_summary_input_metrics(scene_prompt_packets),
        "adapterPlan": adapter_plan,
        "scenePromptPackets": scene_prompt_packets,
        "adapterRequests": adapter_requests,
        "sceneVisualSummaries": scene_visual_summaries,
        "sceneKeyframePacks": scene_packs,
        "fallbackReason": fallback_reason,
    }


def _resolve_local_vlm_model_family(model_name: str) -> str:
    normalized = str(model_name or "").strip().lower()
    if not normalized:
        return ""
    if "smolvlm" in normalized:
        return "smolvlm"
    if "qwen2.5-vl" in normalized or "qwen2_5_vl" in normalized or "qwen-vl" in normalized:
        return "qwen2_5_vl"
    if "internvl" in normalized:
        return "internvl"
    return "generic_vlm"


def _fallback_backend_meta(model_name: str, model_family: str, *, attempted: bool) -> dict[str, Any]:
    return {
        "backendType": "heuristic",
        "attemptedBackendLoad": bool(attempted),
        "modelFamily": model_family or _resolve_local_vlm_model_family(model_name),
        "heuristicOnly": True,
        **_adapter_meta_for_family(model_family or _resolve_local_vlm_model_family(model_name)),
    }


def _scene_summary_input_metrics(scene_prompt_packets: list[dict[str, Any]]) -> dict[str, Any]:
    prompt_lengths = [len(str(packet.get("prompt") or "")) for packet in scene_prompt_packets]
    return {
        "scenePromptCount": len(scene_prompt_packets),
        "promptCharTotal": sum(prompt_lengths),
        "promptCharMax": max(prompt_lengths, default=0),
        "inputImageCount": sum(int(packet.get("inputImageCount", 0) or 0) for packet in scene_prompt_packets),
    }


def _elapsed_ms(started_at: float) -> float:
    return round(max(0.0, (perf_counter() - started_at) * 1000.0), 2)


def _count_scene_keyframes(scene_packs: list[dict[str, Any]]) -> int:
    return sum(len(list(pack.get("keyframes") or [])) for pack in scene_packs or [])


def _frame_path_map(frame_bank: dict[str, Any] | None) -> dict[str, str]:
    frames = list((frame_bank or {}).get("frames") or [])
    result: dict[str, str] = {}
    for frame in frames:
        frame_id = str(frame.get("frame_id") or "").strip()
        local_path = str(frame.get("local_path") or "").strip()
        if frame_id and local_path:
            result[frame_id] = local_path
    return result


def _frame_input_path(frame: dict[str, Any]) -> str:
    if not bool(frame.get("inputAvailable")):
        return ""
    return str(frame.get("localPath") or frame.get("path") or "").strip()


def _load_scene_image_bytes(keyframes: list[dict[str, Any]], max_images: int = 4) -> list[bytes]:
    image_bytes_list: list[bytes] = []
    for frame in keyframes[:max_images]:
        local_path = _frame_input_path(frame)
        if not local_path or not os.path.exists(local_path):
            continue
        try:
            with open(local_path, "rb") as image_file:
                image_bytes_list.append(image_file.read())
        except OSError as exc:
            logger.warning(f"[SceneSummary] scene image read failed: {local_path} | {exc}")
    return image_bytes_list


def _build_scene_prompt_packets(
    *,
    scene_keyframe_packs: dict[str, Any],
    cuts: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    object_timeline: list[dict[str, Any]],
    clip_classification: dict[str, Any],
    model_family: str,
    frame_path_map: dict[str, str],
) -> list[dict[str, Any]]:
    packets: list[dict[str, Any]] = []
    clip_summary = dict((clip_classification or {}).get("clip_evidence_summary") or {})
    clip_scene_map = {
        int(item.get("scene_number", 0) or 0): dict(item)
        for item in list(clip_summary.get("scene_label_summaries") or [])
        if int(item.get("scene_number", 0) or 0) > 0
    }
    for pack in list(scene_keyframe_packs.get("sceneKeyframePacks") or []):
        scene_number = int(pack.get("sceneNumber", 0) or 0)
        start_sec = float(pack.get("startSec", 0.0) or 0.0)
        end_sec = float(pack.get("endSec", start_sec) or start_sec)
        cue_text = _first_scene_text(text_events, start_sec, end_sec)
        object_hint = _scene_object_hint(object_timeline, start_sec, end_sec)
        clip_scene = dict(clip_scene_map.get(scene_number) or {})
        dominant_label = str(clip_scene.get("dominant_label") or (clip_classification or {}).get("clip_category") or "").strip()
        keyframes = []
        for frame in list(pack.get("keyframes") or []):
            frame_id = str(frame.get("frameId") or "").strip()
            local_path = str(frame_path_map.get(frame_id) or "").strip()
            keyframes.append(
                {
                    "frameId": frame_id,
                    "timestampSec": round(float(frame.get("timestampSec", 0.0) or 0.0), 3),
                    "samplingReasons": list(frame.get("samplingReasons") or []),
                    "qualityScore": round(float(frame.get("qualityScore", 0.0) or 0.0), 4),
                    "qualityGrade": str(frame.get("qualityGrade", "") or "").strip(),
                    "inputAvailable": bool(local_path),
                    "localPath": local_path,
                }
            )
        packets.append(
            {
                "sceneNumber": scene_number,
                "timeRange": {
                    "startSec": round(start_sec, 3),
                    "endSec": round(end_sec, 3),
                },
                "promptStyle": _prompt_style_for_family(model_family),
                "prompt": _build_scene_prompt(
                    scene_number=scene_number,
                    cue_text=cue_text,
                    object_hint=object_hint,
                    dominant_label=dominant_label,
                    cut=_cut_for_scene(cuts, scene_number),
                ),
                "dominantVisualLabel": dominant_label,
                "inputImageCount": sum(1 for frame in keyframes if frame.get("inputAvailable")),
                "frames": keyframes,
            }
        )
    return packets


def _build_adapter_plan(
    *,
    requested_model: str,
    model_family: str,
    scene_prompt_packets: list[dict[str, Any]],
    backend_meta: dict[str, Any],
) -> dict[str, Any]:
    input_image_count = sum(int(packet.get("inputImageCount", 0) or 0) for packet in scene_prompt_packets)
    return {
        "contractVersion": LOCAL_VLM_CONTRACT_VERSION,
        "requestedModel": requested_model,
        "modelFamily": model_family,
        "adapterType": str(backend_meta.get("adapterType") or "generic_messages"),
        "messageFormat": str(backend_meta.get("messageFormat") or "chat_messages"),
        "supportsMultiImage": bool(backend_meta.get("supportsMultiImage", False)),
        "supportsVideoInputs": bool(backend_meta.get("supportsVideoInputs", False)),
        "scenePromptCount": len(scene_prompt_packets),
        "inputImageCount": input_image_count,
        "inputTransportReady": input_image_count > 0,
    }


def _adapter_request_for_family(
    *,
    model_family: str,
    prompt: str,
    image_urls: list[str],
) -> dict[str, Any]:
    if model_family == "qwen2_5_vl":
        content = [{"type": "image", "image": image_url} for image_url in image_urls]
        content.append({"type": "text", "text": prompt})
        return {
            "executionMode": "processor_apply_chat_template",
            "messages": [{"role": "user", "content": content}],
            "processorInputs": {
                "textTemplate": "processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)",
                "images": image_urls,
                "videos": [],
                "requiresVisionInfoHelper": "qwen_vl_utils.process_vision_info",
            },
        }
    if model_family == "smolvlm":
        return {
            "executionMode": "processor_chat_template_with_images",
            "messages": [
                {
                    "role": "user",
                    "content": ([{"type": "image"}] * len(image_urls)) + [{"type": "text", "text": prompt}],
                }
            ],
            "processorInputs": {
                "promptText": prompt,
                "images": image_urls,
                "videos": [],
            },
        }
    if model_family == "internvl":
        return {
            "executionMode": "multimodal_messages",
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "image", "image": image_url} for image_url in image_urls]
                    + [{"type": "text", "text": prompt}],
                }
            ],
            "processorInputs": {
                "images": image_urls,
                "videos": [],
                "promptText": prompt,
            },
        }
    return {
        "executionMode": "generic_multimodal_messages",
        "messages": [
            {
                "role": "user",
                "content": [{"type": "image", "image": image_url} for image_url in image_urls]
                + [{"type": "text", "text": prompt}],
            }
        ],
        "processorInputs": {
            "images": image_urls,
            "videos": [],
            "promptText": prompt,
        },
    }


def _adapter_meta_for_family(model_family: str) -> dict[str, Any]:
    normalized = str(model_family or "").strip()
    if normalized == "smolvlm":
        return {
            "adapterType": "smolvlm_messages",
            "messageFormat": "chat_messages",
            "supportsMultiImage": True,
            "supportsVideoInputs": False,
        }
    if normalized == "qwen2_5_vl":
        return {
            "adapterType": "qwen2_5_vl_messages",
            "messageFormat": "multimodal_messages",
            "supportsMultiImage": True,
            "supportsVideoInputs": True,
        }
    if normalized == "internvl":
        return {
            "adapterType": "internvl_messages",
            "messageFormat": "multimodal_messages",
            "supportsMultiImage": True,
            "supportsVideoInputs": False,
        }
    return {
        "adapterType": "generic_messages",
        "messageFormat": "chat_messages",
        "supportsMultiImage": True,
        "supportsVideoInputs": False,
    }


def _gemini_scene_summary_enabled() -> bool:
    return bool(settings.vertex_ai_enabled or settings.gemini_api_key)


def _prompt_style_for_family(model_family: str) -> str:
    if model_family == "qwen2_5_vl":
        return "qwen_scene_fact_extraction"
    if model_family == "smolvlm":
        return "smolvlm_scene_fact_extraction"
    if model_family == "internvl":
        return "internvl_scene_fact_extraction"
    return "generic_scene_fact_extraction"


def _build_scene_prompt(
    *,
    scene_number: int,
    cue_text: str,
    object_hint: str,
    dominant_label: str,
    cut: dict[str, Any],
) -> str:
    duration_sec = round(float((cut or {}).get("duration_sec", 0.0) or 0.0), 3)
    parts = [
        f"Scene {scene_number} visual fact extraction.",
        f"Duration: {duration_sec}s.",
    ]
    if cue_text:
        parts.append(f"Visible text or spoken cue: {cue_text}")
    if dominant_label:
        parts.append(f"CLIP dominant label hint: {dominant_label}")
    if object_hint:
        parts.append(f"Object hint: {object_hint}")
    parts.append(
        "Return only short factual observations about subject, setting, framing, repeated objects, text placement, and scene mood."
    )
    return " ".join(parts)


def _cut_for_scene(cuts: list[dict[str, Any]], scene_number: int) -> dict[str, Any]:
    if scene_number <= 0:
        return {}
    index = scene_number - 1
    if index >= len(cuts):
        return {}
    return dict(cuts[index] or {})


def _first_scene_text(text_events: list[dict[str, Any]], start_sec: float, end_sec: float) -> str:
    for event in text_events or []:
        event_start = float(event.get("start_time_sec", event.get("time_sec", 0.0)) or 0.0)
        event_end = float(event.get("end_time_sec", event_start) or event_start)
        if event_end < start_sec or event_start > end_sec:
            continue
        text = " ".join(str(event.get("text", "")).split())
        if text:
            return text
    return ""


def _scene_object_hint(object_timeline: list[dict[str, Any]], start_sec: float, end_sec: float) -> str:
    overlapping = [
        event for event in object_timeline or []
        if start_sec <= float(event.get("timestamp_sec", 0.0) or 0.0) <= end_sec
    ]
    if not overlapping:
        return ""
    person_frames = sum(1 for event in overlapping if event.get("person_present"))
    product_frames = sum(1 for event in overlapping if event.get("product_present"))
    if product_frames and person_frames:
        return "인물과 제품이 함께 반복 노출됩니다."
    if product_frames:
        return "제품/핸드헬드 오브젝트가 반복 노출됩니다."
    if person_frames:
        return "인물 노출이 중심입니다."
    return ""


def _scene_quality_hint(keyframes: list[dict[str, Any]]) -> str:
    if not keyframes:
        return ""
    avg_quality = sum(float(frame.get("qualityScore", 0.0) or 0.0) for frame in keyframes) / max(len(keyframes), 1)
    if avg_quality >= 0.75:
        return "선명한 keyframe 위주로 묶였습니다."
    if avg_quality >= 0.55:
        return "중간 이상 품질의 keyframe 위주로 묶였습니다."
    return "품질이 고르지 않은 keyframe도 일부 포함됩니다."


def _compose_scene_summary(
    *,
    scene_number: int,
    cue_text: str,
    dominant_label: str,
    object_hint: str,
    quality_hint: str,
) -> str:
    parts: list[str] = []
    if cue_text:
        parts.append(f"{scene_number}번 씬은 '{cue_text}' 문구를 전면에 두고")
    else:
        parts.append(f"{scene_number}번 씬은")
    if dominant_label and dominant_label != "미분류":
        parts.append(f"'{dominant_label}' 시각 문법으로 읽힙니다.")
    else:
        parts.append("핵심 화면 요소를 반복해 읽히는 장면입니다.")
    if object_hint:
        parts.append(object_hint)
    if quality_hint:
        parts.append(quality_hint)
    return " ".join(parts).strip()


def _hook_contribution(scene_number: int, cuts: list[dict[str, Any]], cue_text: str, dominant_label: str) -> str:
    total = len(cuts or [])
    if scene_number == 1:
        if cue_text:
            return f"첫 장면에서 '{cue_text}'를 바로 보여줘 시청자 이탈을 막는 역할을 합니다."
        if dominant_label:
            return f"첫 장면에서 '{dominant_label}' 문법을 먼저 확정해 훅 기여도가 높습니다."
        return "첫 장면이라 훅 기여도가 높습니다."
    if total and scene_number == total:
        return "마지막 장면으로서 앞선 메시지를 정리하고 CTA를 받쳐주는 역할을 합니다."
    return "중간 전개 장면으로서 이해를 이어 주는 역할을 합니다."
