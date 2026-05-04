from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from src.agent.llm_client import llm_client
from src.platform.benchmark.benchmark_deep_dive_schema import build_benchmark_deep_dive_schema
from src.platform.benchmark.benchmark_grounding_queries import build_benchmark_grounding_query_hints
from src.utils.json_safety import make_json_safe
from src.utils.settings import settings
from src.utils.runtime_logger import logger


async def build_grounded_deep_dive_analysis(
    *,
    benchmark_submission_id: str,
    source_url: str,
    platform_type: str,
    benchmark_profile: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    content_classification: dict[str, Any],
    clip_classification: dict[str, Any],
    analysis_evidence_summary: dict[str, Any],
    transcript_segments: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    force_refresh: bool = False,
) -> dict[str, Any]:
    if not settings.benchmark_deep_dive_llm_enabled:
        return _disabled_payload("llm_disabled")

    if not settings.vertex_ai_enabled and not settings.gemini_api_key:
        return _disabled_payload("missing_api_key")

    prompt_name = "benchmark_deep_dive_prompt"
    prompt_data = llm_client.load_prompt(prompt_name)
    prompt_version = llm_client.resolve_prompt_version(prompt_name)
    schema = build_benchmark_deep_dive_schema()
    query_hints = build_benchmark_grounding_query_hints(
        source_url=source_url,
        platform_type=platform_type,
        benchmark_profile=benchmark_profile,
        benchmark_breakdown=benchmark_breakdown,
        content_classification=content_classification,
    )
    clip_evidence_summary = _summarize_clip_evidence(clip_classification)
    object_evidence_summary = _summarize_object_evidence(benchmark_breakdown)
    ocr_timeline_summary = _summarize_ocr_timeline(text_events)
    compact_evidence = _build_deep_dive_compact_evidence(
        benchmark_profile=benchmark_profile,
        benchmark_breakdown=benchmark_breakdown,
        content_classification=content_classification,
        clip_evidence_summary=clip_evidence_summary,
        object_evidence_summary=object_evidence_summary,
        analysis_evidence_summary=analysis_evidence_summary,
        transcript_segments=transcript_segments,
        text_events=text_events,
        ocr_timeline_summary=ocr_timeline_summary,
        query_hints=query_hints,
    )
    compact_evidence_hash = _hash_payload(compact_evidence)
    cache_key = _build_cache_key(
        source_url=source_url,
        platform_type=platform_type,
        prompt_version=prompt_version,
        model_name=settings.benchmark_deep_dive_model_name,
        compact_evidence_hash=compact_evidence_hash,
    )
    cached = None if force_refresh else _load_cached_payload(cache_key)
    if cached is not None:
        cached["cache_status"] = "HIT"
        cached["cache_key_version"] = "source_evidence_v1"
        cached["compact_evidence_hash"] = compact_evidence_hash
        return cached

    prompt = prompt_data.get("prompt_template", "").format(
        source_url=source_url,
        platform_type=platform_type,
        benchmark_compact_evidence_dump=_dump(compact_evidence),
        benchmark_profile_dump=_dump(compact_evidence.get("benchmark_profile")),
        benchmark_breakdown_dump=_dump(compact_evidence.get("reference_structure")),
        content_classification_dump=_dump(compact_evidence.get("content_classification")),
        clip_evidence_summary_dump=_dump(clip_evidence_summary),
        object_evidence_summary_dump=_dump(object_evidence_summary),
        analysis_evidence_dump=_dump(compact_evidence.get("analysis_evidence")),
        transcript_dump=_dump(compact_evidence.get("transcript_summary")),
        text_events_dump=_dump(compact_evidence.get("text_event_summary")),
        ocr_timeline_summary_dump=_dump(ocr_timeline_summary),
        grounding_query_hints_dump=_dump(query_hints),
    )
    input_metrics = {
        "prompt_length": len(prompt),
        "system_instruction_length": len(str(prompt_data.get("system_instruction") or "")),
        "schema_keys": ",".join(list((schema.get("properties") or {}).keys())[:12]),
        "query_hint_count": len(query_hints),
        "benchmark_scene_count": len(list((benchmark_breakdown or {}).get("scenes") or [])),
        "compact_scene_count": len(
            list((compact_evidence.get("reference_structure") or {}).get("representative_scenes") or [])
        ),
        "compact_evidence_length": len(_dump(compact_evidence)),
    }

    try:
        logger.info(
            "[BenchmarkDeepDive] grounded deep dive 생성 시작 "
            f"benchmark_submission_id={benchmark_submission_id} platform_type={platform_type} "
            f"prompt_version={prompt_version} prompt_length={input_metrics['prompt_length']} "
            f"system_instruction_length={input_metrics['system_instruction_length']} "
            f"query_hint_count={input_metrics['query_hint_count']} "
            f"benchmark_scene_count={input_metrics['benchmark_scene_count']}"
        )
        result = await llm_client.generate_grounded_json_structured_async(
            system_instruction=str(prompt_data.get("system_instruction") or ""),
            prompt=prompt,
            schema=schema,
            route="review",
            model_name=settings.benchmark_deep_dive_model_name,
            temperature=0.2,
            prompt_name=prompt_name,
            timeout_seconds=settings.benchmark_deep_dive_timeout_seconds,
        )
        payload = _normalize_deep_dive_payload(
            make_json_safe(result),
            query_hints=query_hints,
            prompt_version=prompt_version,
            source_url=source_url,
            benchmark_breakdown=benchmark_breakdown,
            text_events=text_events,
            clip_classification=clip_classification,
        )
        payload["status"] = "COMPLETED"
        payload["prompt_version"] = prompt_version
        payload["model_name"] = settings.benchmark_deep_dive_model_name
        payload["query_hints"] = query_hints
        payload["llm_input_metrics"] = input_metrics
        payload["cache_status"] = "MISS"
        payload["cache_key_version"] = "source_evidence_v1"
        payload["compact_evidence_hash"] = compact_evidence_hash
        _store_cached_payload(cache_key, payload)
        return payload
    except Exception as error:
        logger.warning(
            "[BenchmarkDeepDive] grounded deep dive 생성 실패",
            extra={
                "source_url": source_url,
                "benchmark_submission_id": benchmark_submission_id,
                "platform_type": platform_type,
                "prompt_version": prompt_version,
                "error_type": error.__class__.__name__,
                "error_message": str(error),
            },
        )
        return _failed_payload(
            query_hints=query_hints,
            prompt_version=prompt_version,
            error=error,
            source_url=source_url,
            benchmark_breakdown=benchmark_breakdown,
            text_events=text_events,
            clip_classification=clip_classification,
        )


def _dump(value: Any) -> str:
    return json.dumps(make_json_safe(value), ensure_ascii=False, indent=2)


def _hash_payload(value: Any) -> str:
    raw = json.dumps(make_json_safe(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _build_deep_dive_compact_evidence(
    *,
    benchmark_profile: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    content_classification: dict[str, Any],
    clip_evidence_summary: dict[str, Any],
    object_evidence_summary: dict[str, Any],
    analysis_evidence_summary: dict[str, Any],
    transcript_segments: list[dict[str, Any]],
    text_events: list[dict[str, Any]],
    ocr_timeline_summary: dict[str, Any],
    query_hints: list[str],
) -> dict[str, Any]:
    scenes = list((benchmark_breakdown or {}).get("scenes") or [])
    overview = dict((benchmark_breakdown or {}).get("overview") or {})
    return {
        "benchmark_profile": _compact_mapping(
            benchmark_profile,
            keys=[
                "benchmark_cluster",
                "profile_summary",
                "hook_summary",
                "target_audience_guess",
                "video_type_guess",
                "edit_pace",
                "subtitle_density",
                "narration_mode",
                "recommended_focus_points",
            ],
            max_items=12,
        ),
        "reference_structure": {
            "overview": _compact_mapping(
                overview,
                keys=[
                    "core_summary",
                    "hook_strategy",
                    "story_structure",
                    "persuasion_structure",
                    "cta_strategy",
                    "estimated_audience",
                    "editing_style",
                    "subtitle_style",
                ],
                max_items=10,
            ),
            "scene_count": len(scenes),
            "representative_scenes": _compact_representative_scenes(scenes),
        },
        "content_classification": _compact_mapping(
            content_classification,
            keys=["content_category", "category", "confidence", "reason", "matched_keywords"],
            max_items=8,
        ),
        "clip_evidence_summary": clip_evidence_summary,
        "object_evidence_summary": object_evidence_summary,
        "analysis_evidence": _compact_mapping(
            analysis_evidence_summary,
            keys=[
                "headline",
                "hook_summary",
                "visual_summary",
                "object_summary",
                "text_area_summary",
                "cta_summary",
                "proof_summary",
                "focus_points",
                "key_points",
                "summary_lines",
            ],
            max_items=12,
            max_text=360,
        ),
        "transcript_summary": _compact_transcript_summary(transcript_segments),
        "text_event_summary": _compact_text_event_summary(text_events),
        "ocr_timeline_summary": ocr_timeline_summary,
        "grounding_query_hints": list(query_hints or [])[:6],
    }


def _compact_representative_scenes(scenes: list[dict[str, Any]], *, max_count: int = 8) -> list[dict[str, Any]]:
    selected_indexes: list[int] = []
    for index, scene in enumerate(scenes):
        role = str(scene.get("scene_role") or scene.get("role") or "").strip().lower()
        if role in {"hook", "problem", "context", "proof", "story", "demo", "cta", "closing"}:
            selected_indexes.append(index)
    selected_indexes.extend(range(min(3, len(scenes))))
    if scenes:
        selected_indexes.append(len(scenes) - 1)

    unique_indexes: list[int] = []
    for index in selected_indexes:
        if 0 <= index < len(scenes) and index not in unique_indexes:
            unique_indexes.append(index)
        if len(unique_indexes) >= max_count:
            break

    return [_compact_scene_for_deep_dive(scenes[index], fallback_number=index + 1) for index in unique_indexes]


def _compact_scene_for_deep_dive(scene: dict[str, Any], *, fallback_number: int) -> dict[str, Any]:
    subtitle_texts = [
        _clip_text(item, limit=80)
        for item in list(scene.get("subtitle_texts") or scene.get("ocr_texts") or [])[:4]
        if str(item).strip()
    ]
    return {
        "scene_number": int(scene.get("scene_number") or fallback_number),
        "scene_role": _clip_text(scene.get("scene_role") or scene.get("role"), limit=40),
        "time_range": _clip_text(scene.get("time_range"), limit=60),
        "scene_summary": _first_non_empty_text(
            scene.get("scene_summary"),
            scene.get("visual_summary"),
            scene.get("summary"),
            limit=260,
        ),
        "why_it_works": _clip_text(scene.get("why_it_works"), limit=240),
        "transfer_note": _clip_text(scene.get("transfer_note"), limit=220),
        "quoted_ocr": subtitle_texts,
        "quoted_transcript": _clip_text(
            scene.get("narration_excerpt") or scene.get("transcript_excerpt") or scene.get("spoken_text"),
            limit=180,
        ),
        "object_summary": _clip_text(scene.get("object_summary"), limit=220),
    }


def _compact_transcript_summary(transcript_segments: list[dict[str, Any]], *, max_count: int = 8) -> dict[str, Any]:
    segments = []
    for segment in list(transcript_segments or [])[:max_count]:
        text = _clip_text(segment.get("text") or segment.get("transcript") or segment.get("sentence"), limit=180)
        if not text:
            continue
        segments.append(
            {
                "start_sec": _round_float(segment.get("start") or segment.get("start_time") or segment.get("start_time_sec")),
                "end_sec": _round_float(segment.get("end") or segment.get("end_time") or segment.get("end_time_sec")),
                "text": text,
            }
        )
    return {
        "segment_count": len(list(transcript_segments or [])),
        "representative_segments": segments,
    }


def _compact_text_event_summary(text_events: list[dict[str, Any]]) -> dict[str, Any]:
    events = []
    prioritized = [
        event
        for event in list(text_events or [])
        if str(event.get("emphasis") or "").strip().lower() in {"hook", "cta"}
    ]
    prioritized.extend(list(text_events or [])[:4])
    seen_texts: set[str] = set()
    for event in prioritized:
        text = _event_text(event)
        if not text or text in seen_texts:
            continue
        seen_texts.add(text)
        events.append(
            {
                "text": _clip_text(text, limit=100),
                "emphasis": _clip_text(event.get("emphasis"), limit=40),
                "start_sec": _round_float(event.get("start_time_sec") or event.get("time_sec")),
                "duration_sec": _round_float(event.get("duration_sec")),
                "large_text": bool(event.get("large_text")),
                "has_number": bool(event.get("has_number")),
                "number_tokens": list(event.get("number_tokens") or [])[:6],
            }
        )
        if len(events) >= 8:
            break
    return {
        "event_count": len(list(text_events or [])),
        "representative_events": events,
    }


def _compact_mapping(
    value: dict[str, Any],
    *,
    keys: list[str],
    max_items: int,
    max_text: int = 260,
) -> dict[str, Any]:
    source = dict(value or {})
    compact: dict[str, Any] = {}
    for key in keys:
        if key not in source:
            continue
        compact_value = _compact_value(source.get(key), max_text=max_text)
        if compact_value not in ("", [], {}):
            compact[key] = compact_value
        if len(compact) >= max_items:
            break
    if compact:
        return compact
    for key, raw_value in source.items():
        compact_value = _compact_value(raw_value, max_text=max_text)
        if compact_value not in ("", [], {}):
            compact[str(key)] = compact_value
        if len(compact) >= max_items:
            break
    return compact


def _compact_value(value: Any, *, max_text: int) -> Any:
    if isinstance(value, str):
        return _clip_text(value, limit=max_text)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        compact_list = []
        for item in value[:8]:
            if isinstance(item, dict):
                compact_list.append(_compact_mapping(item, keys=list(item.keys())[:8], max_items=8, max_text=max_text))
            else:
                compact_list.append(_compact_value(item, max_text=max_text))
        return compact_list
    if isinstance(value, dict):
        return _compact_mapping(value, keys=list(value.keys())[:8], max_items=8, max_text=max_text)
    return _clip_text(value, limit=max_text)


def _first_non_empty_text(*values: Any, limit: int) -> str:
    for value in values:
        text = _clip_text(value, limit=limit)
        if text:
            return text
    return ""


def _clip_text(value: Any, *, limit: int) -> str:
    text = " ".join(str(value or "").split()).strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit].rstrip()}..."


def _round_float(value: Any) -> float:
    try:
        return round(float(value or 0.0), 3)
    except Exception:
        return 0.0


def _summarize_ocr_timeline(text_events: list[dict[str, Any]]) -> dict[str, Any]:
    hook_events = [event for event in text_events or [] if str(event.get("emphasis", "")).strip().lower() == "hook"]
    body_events = [event for event in text_events or [] if str(event.get("emphasis", "")).strip().lower() == "body"]
    cta_events = [event for event in text_events or [] if str(event.get("emphasis", "")).strip().lower() == "cta"]
    all_events = list(text_events or [])
    max_area = max((float(event.get("area_ratio_max", 0.0) or 0.0) for event in all_events), default=0.0)
    large_events = [event for event in all_events if event.get("large_text")]
    number_events = [event for event in all_events if event.get("has_number")]
    return {
        "hook_event_count": len(hook_events),
        "body_event_count": len(body_events),
        "cta_event_count": len(cta_events),
        "large_text_event_count": len(large_events),
        "number_emphasis_count": len(number_events),
        "max_text_area_ratio": round(max_area, 5),
        "number_tokens": _collect_number_tokens(all_events)[:12],
        "hook_lead_text": _event_text(hook_events[0] if hook_events else {}),
        "cta_lead_text": _event_text(cta_events[-1] if cta_events else {}),
        "hook_duration_total_sec": round(sum(float(event.get("duration_sec", 0.0) or 0.0) for event in hook_events), 3),
        "cta_duration_total_sec": round(sum(float(event.get("duration_sec", 0.0) or 0.0) for event in cta_events), 3),
        "representative_events": [
            {
                "text": _clip_text(_event_text(event), limit=140),
                "emphasis": str(event.get("emphasis", "")).strip(),
                "start_time_sec": round(float(event.get("start_time_sec", event.get("time_sec", 0.0)) or 0.0), 3),
                "end_time_sec": round(float(event.get("end_time_sec", event.get("time_sec", 0.0)) or 0.0), 3),
                "duration_sec": round(float(event.get("duration_sec", 0.0) or 0.0), 3),
                "occurrence_count": int(event.get("occurrence_count", 1) or 1),
                "area_ratio_max": round(float(event.get("area_ratio_max", 0.0) or 0.0), 5),
                "large_text": bool(event.get("large_text")),
                "has_number": bool(event.get("has_number")),
                "number_tokens": list(event.get("number_tokens") or [])[:8],
            }
            for event in (hook_events[:2] + body_events[:2] + cta_events[-2:])[:6]
            if _event_text(event)
        ],
    }


def _summarize_clip_evidence(clip_classification: dict[str, Any]) -> dict[str, Any]:
    clip_summary = dict((clip_classification or {}).get("clip_evidence_summary") or {})
    clip_frame_evidence = list((clip_classification or {}).get("clip_frame_evidence") or [])
    representative_frames = list(clip_summary.get("representative_frames") or [])
    if not representative_frames:
        representative_frames = [
            {
                "timestamp_sec": round(float(frame.get("timestamp_sec", 0.0) or 0.0), 3),
                "top_label": str(frame.get("top_label") or "").strip(),
                "top_confidence": round(float(frame.get("top_confidence", 0.0) or 0.0), 4),
                "sampling_reasons": list(frame.get("sampling_reasons") or []),
            }
            for frame in clip_frame_evidence[:4]
            if str(frame.get("top_label") or "").strip()
        ]
    return {
        "clip_category": str((clip_classification or {}).get("clip_category", "미분류") or "미분류"),
        "clip_confidence": round(float((clip_classification or {}).get("clip_confidence", 0.0) or 0.0), 4),
        "clip_model_name": str((clip_classification or {}).get("clip_model_name", "") or ""),
        "clip_model_family": str((clip_classification or {}).get("clip_model_family", "") or ""),
        "clip_frame_source": str((clip_classification or {}).get("clip_frame_source", "") or ""),
        "clip_frame_count": int((clip_classification or {}).get("clip_frame_count", 0) or 0),
        "dominant_label": str(clip_summary.get("dominant_label", "") or ""),
        "dominant_frame_count": int(clip_summary.get("dominant_frame_count", 0) or 0),
        "dominant_frame_ratio": round(float(clip_summary.get("dominant_frame_ratio", 0.0) or 0.0), 3),
        "hook_frame_count": int(clip_summary.get("hook_frame_count", 0) or 0),
        "cta_frame_count": int(clip_summary.get("cta_frame_count", 0) or 0),
        "secondary_labels": [
            str(item).strip()
            for item in list(clip_summary.get("secondary_labels") or [])
            if str(item).strip()
        ],
        "scene_label_summaries": [
            {
                "scene_number": int(item.get("scene_number", 0) or 0),
                "stage_bucket": str(item.get("stage_bucket", "") or ""),
                "scene_label": str(item.get("scene_label", "") or ""),
                "dominant_label": str(item.get("dominant_label", "") or ""),
                "frame_count": int(item.get("frame_count", 0) or 0),
                "dominant_frame_ratio": round(float(item.get("dominant_frame_ratio", 0.0) or 0.0), 3),
                "summary_line": " ".join(str(item.get("summary_line", "")).split()).strip(),
            }
            for item in list(clip_summary.get("scene_label_summaries") or [])[:8]
        ],
        "visual_motif_clusters": [
            {
                "label": str(item.get("label", "") or ""),
                "frame_count": int(item.get("frame_count", 0) or 0),
                "frame_ratio": round(float(item.get("frame_ratio", 0.0) or 0.0), 3),
                "scene_numbers": [int(value) for value in list(item.get("scene_numbers") or []) if str(value).strip()],
                "summary_line": " ".join(str(item.get("summary_line", "")).split()).strip(),
            }
            for item in list(clip_summary.get("visual_motif_clusters") or [])[:6]
        ],
        "representative_frames": representative_frames[:4],
        "summary_line": " ".join(str(clip_summary.get("summary_line", "")).split()).strip(),
    }


def _summarize_object_evidence(benchmark_breakdown: dict[str, Any]) -> dict[str, Any]:
    scenes = list((benchmark_breakdown or {}).get("scenes") or [])
    scene_evidence = list((benchmark_breakdown or {}).get("scene_evidence") or [])
    max_len = max(len(scenes), len(scene_evidence))
    summaries: list[dict[str, Any]] = []
    total_person_frames = 0
    total_product_frames = 0
    max_person_ratio = 0.0
    max_product_ratio = 0.0

    for index in range(max_len):
        scene = dict(scenes[index] if index < len(scenes) else {})
        evidence = dict(scene_evidence[index] if index < len(scene_evidence) else {})
        object_events = list(evidence.get("object_events") or scene.get("object_events") or [])
        summary = str(scene.get("object_summary") or evidence.get("object_summary") or "").strip()
        person_frames = sum(1 for event in object_events if event.get("person_present"))
        product_frames = sum(1 for event in object_events if event.get("product_present"))

        if object_events:
            max_person_ratio = max(
                max_person_ratio,
                max(float(event.get("person_ratio", 0.0) or 0.0) for event in object_events),
            )
            max_product_ratio = max(
                max_product_ratio,
                max(float(event.get("product_ratio", 0.0) or 0.0) for event in object_events),
            )

        total_person_frames += person_frames
        total_product_frames += product_frames
        if not _is_object_summary_usable(summary) and not person_frames and not product_frames:
            continue

        summaries.append(
            {
                "scene_number": int(scene.get("scene_number") or evidence.get("scene_number") or index + 1),
                "scene_role": str(scene.get("scene_role") or ""),
                "time_range": str(scene.get("time_range") or ""),
                "object_summary": summary or _object_counts_line(person_frames, product_frames),
                "person_frame_count": person_frames,
                "product_frame_count": product_frames,
                "max_person_ratio": round(
                    max((float(event.get("person_ratio", 0.0) or 0.0) for event in object_events), default=0.0),
                    4,
                ),
                "max_product_ratio": round(
                    max((float(event.get("product_ratio", 0.0) or 0.0) for event in object_events), default=0.0),
                    4,
                ),
            }
        )

    summary_line = ""
    if summaries:
        lead = summaries[0]
        summary_line = (
            f"오브젝트 타임라인 기준 {len(summaries)}개 씬에서 인물/제품 신호가 확인됩니다. "
            f"대표 씬은 {lead['scene_number']}번이며, {lead['object_summary']}"
        )

    return {
        "scene_count": max_len,
        "scenes_with_object_signal": len(summaries),
        "person_frame_count": total_person_frames,
        "product_frame_count": total_product_frames,
        "max_person_ratio": round(max_person_ratio, 4),
        "max_product_ratio": round(max_product_ratio, 4),
        "scene_object_summaries": summaries[:6],
        "summary_line": summary_line,
    }


def _event_text(event: dict[str, Any]) -> str:
    return str(event.get("text", "")).strip()


def _collect_number_tokens(text_events: list[dict[str, Any]]) -> list[str]:
    tokens: list[str] = []
    for event in text_events or []:
        for token in list(event.get("number_tokens") or []):
            text = str(token).strip()
            if text and text not in tokens:
                tokens.append(text)
    return tokens


def _disabled_payload(reason: str) -> dict[str, Any]:
    return {
        "schema_version": "2026.04.deep-dive.v2",
        "status": "DISABLED",
        "disabled_reason": reason,
        "intrinsic_analysis": _empty_intrinsic(),
        "trend_overlay": _empty_trend_overlay(),
        "grounding": {
            "queries": [],
            "sources": [],
            "grounded_claims": [],
        },
        "final_deep_dive": _empty_final_deep_dive(),
    }


def _failed_payload(
    *,
    query_hints: list[str],
    prompt_version: str,
    error: Exception,
    source_url: str,
    benchmark_breakdown: dict[str, Any],
    text_events: list[dict[str, Any]],
    clip_classification: dict[str, Any],
) -> dict[str, Any]:
    fallback = _fallback_from_intrinsic(
        benchmark_breakdown=benchmark_breakdown,
        source_url=source_url,
        text_events=text_events,
        clip_classification=clip_classification,
    )
    return {
        "schema_version": "2026.04.deep-dive.v2",
        "status": "FAILED",
        "prompt_version": prompt_version,
        "error_type": error.__class__.__name__,
        "error_message": str(error),
        "intrinsic_analysis": fallback["intrinsic_analysis"],
        "trend_overlay": _empty_trend_overlay(),
        "grounding": {
            "queries": list(query_hints),
            "sources": [],
            "grounded_claims": [],
        },
        "final_deep_dive": fallback["final_deep_dive"],
    }


def _empty_intrinsic() -> dict[str, Any]:
    return {
        "analysis_summary_long": "",
        "hook_breakdown": "",
        "plot_breakdown": "",
        "editing_breakdown": "",
        "target_audience_profile": "",
        "target_audience_keywords": [],
        "viral_point_breakdown": "",
        "viral_point_cards": [],
        "audience_and_viral_breakdown": "",
        "scene_narratives": [],
    }


def _empty_trend_overlay() -> dict[str, Any]:
    return {
        "trend_summary": "",
        "format_context": "",
        "hook_trend_context": "",
        "editing_trend_context": "",
        "cta_trend_context": "",
        "audience_trend_context": "",
    }


def _empty_final_deep_dive() -> dict[str, Any]:
    return {
        "analysis_summary_long": "",
        "benchmark_deep_dive_long": "",
        "applied_takeaways": [],
    }


def _normalize_deep_dive_payload(
    payload: dict[str, Any],
    *,
    query_hints: list[str],
    prompt_version: str,
    source_url: str,
    benchmark_breakdown: dict[str, Any],
    text_events: list[dict[str, Any]],
    clip_classification: dict[str, Any],
) -> dict[str, Any]:
    normalized = dict(payload or {})
    normalized.setdefault("schema_version", "2026.04.deep-dive.v2")
    fallback = _fallback_from_intrinsic(
        benchmark_breakdown=benchmark_breakdown,
        source_url=source_url,
        text_events=text_events,
        clip_classification=clip_classification,
    )
    normalized["intrinsic_analysis"] = {
        **_empty_intrinsic(),
        **dict(normalized.get("intrinsic_analysis") or {}),
    }
    intrinsic = normalized["intrinsic_analysis"]
    if not str(intrinsic.get("target_audience_profile") or "").strip():
        intrinsic["target_audience_profile"] = fallback["intrinsic_analysis"]["target_audience_profile"]
    intrinsic["target_audience_keywords"] = _normalize_keyword_list(
        intrinsic.get("target_audience_keywords"),
        fallback_text=intrinsic.get("target_audience_profile"),
    )
    if not str(intrinsic.get("viral_point_breakdown") or "").strip():
        intrinsic["viral_point_breakdown"] = fallback["intrinsic_analysis"]["viral_point_breakdown"]
    intrinsic["viral_point_cards"] = _normalize_viral_point_cards(
        intrinsic.get("viral_point_cards"),
        fallback_text=intrinsic.get("viral_point_breakdown"),
    )
    if not str(intrinsic.get("audience_and_viral_breakdown") or "").strip():
        intrinsic["audience_and_viral_breakdown"] = fallback["intrinsic_analysis"]["audience_and_viral_breakdown"]
    _enrich_intrinsic_with_ocr_timeline(intrinsic, text_events)
    _enrich_intrinsic_with_clip_evidence(intrinsic, clip_classification)
    _enrich_intrinsic_with_object_evidence(intrinsic, benchmark_breakdown)
    normalized["trend_overlay"] = {
        **_empty_trend_overlay(),
        **dict(normalized.get("trend_overlay") or {}),
    }
    grounding = dict(normalized.get("grounding") or {})
    grounding_sources = _normalize_grounding_sources(grounding.get("sources"))
    grounding_claims = _normalize_grounding_claims(grounding.get("grounded_claims"), grounding_sources)
    normalized["grounding"] = {
        "queries": _normalize_queries(grounding.get("queries") or query_hints),
        "sources": grounding_sources,
        "grounded_claims": grounding_claims,
    }
    final_deep_dive = {
        **_empty_final_deep_dive(),
        **dict(normalized.get("final_deep_dive") or {}),
    }
    if not str(final_deep_dive.get("analysis_summary_long") or "").strip():
        final_deep_dive["analysis_summary_long"] = fallback["final_deep_dive"]["analysis_summary_long"]
    if not str(final_deep_dive.get("benchmark_deep_dive_long") or "").strip():
        final_deep_dive["benchmark_deep_dive_long"] = fallback["final_deep_dive"]["benchmark_deep_dive_long"]
    if not list(final_deep_dive.get("applied_takeaways") or []):
        final_deep_dive["applied_takeaways"] = fallback["final_deep_dive"]["applied_takeaways"]
    _enrich_final_deep_dive_with_ocr_timeline(final_deep_dive, text_events)
    _enrich_final_deep_dive_with_clip_evidence(final_deep_dive, clip_classification)
    _enrich_final_deep_dive_with_object_evidence(final_deep_dive, benchmark_breakdown)
    normalized["final_deep_dive"] = final_deep_dive
    normalized["prompt_version"] = prompt_version
    return normalized


def _normalize_queries(value: Any) -> list[str]:
    queries = []
    for item in list(value or []):
        text = " ".join(str(item or "").split()).strip()
        if text and text not in queries:
            queries.append(text)
    return queries[:5]


def _normalize_keyword_list(value: Any, *, fallback_text: Any = "") -> list[str]:
    if isinstance(value, list):
        raw_items = [str(item).strip() for item in value if str(item).strip()]
    else:
        raw = str(value or "").strip()
        raw_items = [item.strip() for item in raw.replace("·", ",").split(",") if item.strip()]
    if not raw_items:
        raw = str(fallback_text or "").strip()
        raw_items = [item.strip() for item in raw.replace("·", ",").split(",") if item.strip()]
    keywords: list[str] = []
    for item in raw_items:
        cleaned = item
        for phrase in ("핵심 시청자", "핵심 타겟", "가장 잘 맞는", "숏폼입니다", "입니다"):
            cleaned = cleaned.replace(phrase, "")
        cleaned = cleaned.strip(" .")
        if len(cleaned) > 24:
            cleaned = cleaned[:24].rstrip()
        if cleaned and cleaned not in keywords:
            keywords.append(cleaned)
        if len(keywords) >= 5:
            break
    return keywords


def _normalize_viral_point_cards(value: Any, *, fallback_text: Any = "") -> list[dict[str, str]]:
    cards: list[dict[str, str]] = []
    if isinstance(value, list):
        for item in value:
            if not isinstance(item, dict):
                continue
            title = _compact_text(item.get("title"), max_len=18) or "바이럴 포인트"
            mechanism = _compact_text(item.get("mechanism"), max_len=80)
            summary = _compact_text(item.get("summary"), max_len=120)
            evidence = _compact_text(item.get("evidence"), max_len=140)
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
    return _fallback_viral_point_cards(fallback_text)


def _fallback_viral_point_cards(value: Any) -> list[dict[str, str]]:
    text = _compact_text(value, max_len=600)
    if not text:
        return []
    chunks = [
        chunk.strip()
        for chunk in text.replace("\n", " ").replace("。", ".").split(".")
        if chunk.strip()
    ]
    cards: list[dict[str, str]] = []
    for index, chunk in enumerate(chunks[:3]):
        title = ["초반 정지 장치", "완시 유도 장치", "행동 유도 장치"][min(index, 2)]
        cards.append(
            {
                "title": title,
                "mechanism": "확인된 반응 장치를 기반으로 한 바이럴 메커니즘",
                "summary": _compact_text(chunk, max_len=120),
                "evidence": _compact_text(chunk, max_len=140),
            }
        )
    return cards


def _compact_text(value: Any, *, max_len: int) -> str:
    text = " ".join(str(value or "").split()).strip()
    if len(text) > max_len:
        text = text[:max_len].rstrip()
    return text


def _normalize_grounding_sources(value: Any) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for item in list(value or []):
        source = {
            "title": " ".join(str((item or {}).get("title") or "").split()).strip(),
            "url": " ".join(str((item or {}).get("url") or "").split()).strip(),
            "publisher": " ".join(str((item or {}).get("publisher") or "").split()).strip(),
            "published_at": " ".join(str((item or {}).get("published_at") or "").split()).strip(),
            "reason_used": " ".join(str((item or {}).get("reason_used") or "").split()).strip(),
        }
        if not source["url"] or source["url"] in seen_urls:
            continue
        if not source["title"]:
            source["title"] = source["url"]
        if not source["publisher"]:
            source["publisher"] = "unknown"
        if not source["published_at"]:
            source["published_at"] = "unknown"
        if not source["reason_used"]:
            source["reason_used"] = "trend context"
        seen_urls.add(source["url"])
        normalized.append(source)
    return normalized[:6]


def _normalize_grounding_claims(value: Any, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    valid_urls = {item["url"] for item in sources}
    normalized: list[dict[str, Any]] = []
    for item in list(value or []):
        claim = " ".join(str((item or {}).get("claim") or "").split()).strip()
        confidence_note = " ".join(str((item or {}).get("confidence_note") or "").split()).strip()
        source_urls = [
            " ".join(str(url or "").split()).strip()
            for url in list((item or {}).get("source_urls") or [])
            if " ".join(str(url or "").split()).strip() in valid_urls
        ]
        if not claim:
            continue
        normalized.append(
            {
                "claim": claim,
                "source_urls": source_urls[:3],
                "confidence_note": confidence_note or "grounded",
            }
        )
    return normalized[:8]


def _fallback_from_intrinsic(
    *,
    benchmark_breakdown: dict[str, Any],
    source_url: str,
    text_events: list[dict[str, Any]],
    clip_classification: dict[str, Any],
) -> dict[str, Any]:
    overview = dict(benchmark_breakdown.get("overview") or {})
    scenes = list(benchmark_breakdown.get("scenes") or [])
    scene_narratives = []
    takeaways = []
    for scene in scenes[:5]:
        narrative = {
            "scene_number": int(scene.get("scene_number", 0) or 0),
            "scene_role": str(scene.get("scene_role") or ""),
            "time_range": str(scene.get("time_range") or ""),
            "scene_summary": str(scene.get("visual_summary") or ""),
            "why_it_works": str(scene.get("why_it_works") or ""),
            "transfer_note": str(scene.get("transfer_note") or scene.get("editing_takeaway") or ""),
            "quoted_ocr": list(scene.get("subtitle_texts") or [])[:2],
            "quoted_transcript": (
                [str(scene.get("narration_excerpt") or "").strip()]
                if str(scene.get("narration_excerpt") or "").strip()
                else []
            ),
        }
        scene_narratives.append(narrative)
        transfer_note = narrative["transfer_note"]
        if transfer_note and transfer_note not in takeaways:
            takeaways.append(transfer_note)

    intrinsic = {
        "analysis_summary_long": str(overview.get("core_summary") or f"{source_url} benchmark 기반 기본 분석"),
        "hook_breakdown": str(overview.get("hook_strategy") or ""),
        "plot_breakdown": str(overview.get("story_structure") or ""),
        "editing_breakdown": str(overview.get("editing_style") or ""),
        "target_audience_profile": str(overview.get("estimated_audience") or "").strip(),
        "target_audience_keywords": _normalize_keyword_list([], fallback_text=overview.get("estimated_audience")),
        "viral_point_breakdown": _build_fallback_viral_breakdown(overview, scenes),
        "viral_point_cards": [],
        "audience_and_viral_breakdown": "",
        "scene_narratives": scene_narratives,
    }
    intrinsic["viral_point_cards"] = _normalize_viral_point_cards(
        [],
        fallback_text=intrinsic["viral_point_breakdown"],
    )
    intrinsic["audience_and_viral_breakdown"] = " ".join(
        item for item in [
            intrinsic["target_audience_profile"],
            intrinsic["viral_point_breakdown"],
        ] if item
    ).strip()
    _enrich_intrinsic_with_ocr_timeline(intrinsic, text_events)
    _enrich_intrinsic_with_clip_evidence(intrinsic, clip_classification)
    _enrich_intrinsic_with_object_evidence(intrinsic, benchmark_breakdown)
    final_deep_dive = {
        "analysis_summary_long": intrinsic["analysis_summary_long"],
        "benchmark_deep_dive_long": " ".join(
            part for part in [
                intrinsic["hook_breakdown"],
                intrinsic["plot_breakdown"],
                intrinsic["editing_breakdown"],
                intrinsic["audience_and_viral_breakdown"],
            ] if part
        ).strip(),
        "applied_takeaways": takeaways[:5],
    }
    _enrich_final_deep_dive_with_ocr_timeline(final_deep_dive, text_events)
    _enrich_final_deep_dive_with_clip_evidence(final_deep_dive, clip_classification)
    _enrich_final_deep_dive_with_object_evidence(final_deep_dive, benchmark_breakdown)
    return {
        "intrinsic_analysis": intrinsic,
        "final_deep_dive": final_deep_dive,
    }


def _build_fallback_viral_breakdown(overview: dict[str, Any], scenes: list[dict[str, Any]]) -> str:
    viral_elements = [str(v).strip() for v in list(overview.get("viral_elements") or []) if str(v).strip()]
    hook_scene = next((scene for scene in scenes if str(scene.get("scene_role") or "").lower() == "hook"), None)
    cta_scene = next((scene for scene in scenes if str(scene.get("scene_role") or "").lower() == "cta"), None)
    parts = []
    if viral_elements:
        parts.append(f"바이럴 포인트는 {', '.join(viral_elements[:4])}처럼 반응을 빠르게 만드는 장치에 있습니다.")
    elif hook_scene:
        hook_line = str(
            hook_scene.get("visual_summary")
            or hook_scene.get("scene_point")
            or hook_scene.get("narration_excerpt")
            or ""
        ).strip()
        if hook_line:
            parts.append(f"초반에는 '{hook_line}' 같은 훅 장면이 시선을 먼저 붙잡는 반응 포인트로 읽힙니다.")
    if cta_scene:
        cta_line = str(
            cta_scene.get("narration_summary")
            or cta_scene.get("narration_excerpt")
            or cta_scene.get("scene_point")
            or ""
        ).strip()
        if cta_line:
            parts.append(f"마무리에서는 '{cta_line}' 같은 문장으로 행동 유도를 붙입니다.")
    return " ".join(parts).strip()


def _enrich_intrinsic_with_ocr_timeline(intrinsic: dict[str, Any], text_events: list[dict[str, Any]]) -> None:
    ocr_summary = _summarize_ocr_timeline(text_events)
    hook_hint = _build_hook_ocr_hint(ocr_summary)
    cta_hint = _build_cta_ocr_hint(ocr_summary)
    editing_hint = _build_editing_ocr_hint(ocr_summary)

    if hook_hint:
        intrinsic["hook_breakdown"] = _append_if_missing(str(intrinsic.get("hook_breakdown") or ""), hook_hint)
    if editing_hint:
        intrinsic["editing_breakdown"] = _append_if_missing(str(intrinsic.get("editing_breakdown") or ""), editing_hint)
    if cta_hint:
        intrinsic["viral_point_breakdown"] = _append_if_missing(
            str(intrinsic.get("viral_point_breakdown") or ""),
            cta_hint,
        )
        intrinsic["audience_and_viral_breakdown"] = _append_if_missing(
            str(intrinsic.get("audience_and_viral_breakdown") or ""),
            cta_hint,
        )


def _enrich_intrinsic_with_clip_evidence(intrinsic: dict[str, Any], clip_classification: dict[str, Any]) -> None:
    clip_summary = _summarize_clip_evidence(clip_classification)
    visual_hint = _build_clip_visual_hint(clip_summary)
    if not visual_hint:
        return
    intrinsic["editing_breakdown"] = _append_if_missing(str(intrinsic.get("editing_breakdown") or ""), visual_hint)
    intrinsic["viral_point_breakdown"] = _append_if_missing(
        str(intrinsic.get("viral_point_breakdown") or ""),
        visual_hint,
    )
    intrinsic["audience_and_viral_breakdown"] = _append_if_missing(
        str(intrinsic.get("audience_and_viral_breakdown") or ""),
        visual_hint,
    )


def _enrich_intrinsic_with_object_evidence(intrinsic: dict[str, Any], benchmark_breakdown: dict[str, Any]) -> None:
    object_hint = _build_object_visual_hint(_summarize_object_evidence(benchmark_breakdown))
    if not object_hint:
        return
    intrinsic["editing_breakdown"] = _append_if_missing(str(intrinsic.get("editing_breakdown") or ""), object_hint)
    intrinsic["viral_point_breakdown"] = _append_if_missing(
        str(intrinsic.get("viral_point_breakdown") or ""),
        object_hint,
    )
    intrinsic["audience_and_viral_breakdown"] = _append_if_missing(
        str(intrinsic.get("audience_and_viral_breakdown") or ""),
        object_hint,
    )
    hook_summary = _first_object_scene_hint(_summarize_object_evidence(benchmark_breakdown), role="hook")
    if hook_summary:
        intrinsic["hook_breakdown"] = _append_if_missing(str(intrinsic.get("hook_breakdown") or ""), hook_summary)


def _enrich_final_deep_dive_with_ocr_timeline(
    final_deep_dive: dict[str, Any],
    text_events: list[dict[str, Any]],
) -> None:
    ocr_summary = _summarize_ocr_timeline(text_events)
    hook_hint = _build_hook_ocr_hint(ocr_summary)
    cta_hint = _build_cta_ocr_hint(ocr_summary)
    summary_hint = _join_non_empty([hook_hint, cta_hint]).strip()
    if summary_hint:
        final_deep_dive["analysis_summary_long"] = _append_if_missing(
            str(final_deep_dive.get("analysis_summary_long") or ""),
            summary_hint,
        )
        final_deep_dive["benchmark_deep_dive_long"] = _append_if_missing(
            str(final_deep_dive.get("benchmark_deep_dive_long") or ""),
            summary_hint,
        )


def _enrich_final_deep_dive_with_clip_evidence(
    final_deep_dive: dict[str, Any],
    clip_classification: dict[str, Any],
) -> None:
    visual_hint = _build_clip_visual_hint(_summarize_clip_evidence(clip_classification))
    if not visual_hint:
        return
    final_deep_dive["analysis_summary_long"] = _append_if_missing(
        str(final_deep_dive.get("analysis_summary_long") or ""),
        visual_hint,
    )
    final_deep_dive["benchmark_deep_dive_long"] = _append_if_missing(
        str(final_deep_dive.get("benchmark_deep_dive_long") or ""),
        visual_hint,
    )


def _enrich_final_deep_dive_with_object_evidence(
    final_deep_dive: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
) -> None:
    object_hint = _build_object_visual_hint(_summarize_object_evidence(benchmark_breakdown))
    if not object_hint:
        return
    final_deep_dive["analysis_summary_long"] = _append_if_missing(
        str(final_deep_dive.get("analysis_summary_long") or ""),
        object_hint,
    )
    final_deep_dive["benchmark_deep_dive_long"] = _append_if_missing(
        str(final_deep_dive.get("benchmark_deep_dive_long") or ""),
        object_hint,
    )


def _build_hook_ocr_hint(ocr_summary: dict[str, Any]) -> str:
    hook_count = int(ocr_summary.get("hook_event_count", 0) or 0)
    hook_text = str(ocr_summary.get("hook_lead_text", "")).strip()
    hook_duration = float(ocr_summary.get("hook_duration_total_sec", 0.0) or 0.0)
    visual_weight = _build_text_visual_weight_hint(ocr_summary)
    if not hook_count:
        return ""
    if hook_text:
        return (
            f"초반 자막도 강하게 개입합니다. '{hook_text}' 같은 훅 자막이 {hook_count}개 포착됐고 "
            f"총 {round(hook_duration, 3)}초 동안 초반 메시지를 고정합니다. {visual_weight}".strip()
        )
    return (
        f"초반 훅 자막 이벤트 {hook_count}개가 포착돼 첫 메시지를 화면에서도 반복 고정합니다. "
        f"{visual_weight}"
    ).strip()


def _build_cta_ocr_hint(ocr_summary: dict[str, Any]) -> str:
    cta_count = int(ocr_summary.get("cta_event_count", 0) or 0)
    cta_text = str(ocr_summary.get("cta_lead_text", "")).strip()
    cta_duration = float(ocr_summary.get("cta_duration_total_sec", 0.0) or 0.0)
    if not cta_count:
        return ""
    if cta_text:
        return (
            f"마지막에는 '{cta_text}' 같은 CTA 자막이 {cta_count}개 포착됐고 "
            f"총 {round(cta_duration, 3)}초 동안 행동 방향을 다시 고정합니다."
        )
    return f"마지막 CTA 자막 이벤트 {cta_count}개가 포착돼 행동 유도를 한 번 더 화면에 고정합니다."


def _build_editing_ocr_hint(ocr_summary: dict[str, Any]) -> str:
    body_count = int(ocr_summary.get("body_event_count", 0) or 0)
    visual_weight = _build_text_visual_weight_hint(ocr_summary)
    if not body_count and not visual_weight:
        return ""
    if not body_count:
        return visual_weight
    return (
        f"중반 설명 자막 이벤트 {body_count}개가 이어져 장면 이해를 자막으로 계속 밀어주는 편집입니다. "
        f"{visual_weight}"
    ).strip()


def _build_text_visual_weight_hint(ocr_summary: dict[str, Any]) -> str:
    large_count = int(ocr_summary.get("large_text_event_count", 0) or 0)
    number_count = int(ocr_summary.get("number_emphasis_count", 0) or 0)
    max_area = float(ocr_summary.get("max_text_area_ratio", 0.0) or 0.0)
    tokens = [str(token).strip() for token in list(ocr_summary.get("number_tokens") or []) if str(token).strip()]
    parts: list[str] = []
    if large_count:
        parts.append(
            f"대형 자막 이벤트 {large_count}개가 있고 최대 화면 점유율은 약 {round(max_area * 100, 1)}%입니다."
        )
    if number_count:
        token_hint = f"({', '.join(tokens[:5])})" if tokens else ""
        parts.append(f"숫자 강조 자막 이벤트 {number_count}개가 포착됩니다{token_hint}.")
    return " ".join(parts).strip()


def _build_clip_visual_hint(clip_summary: dict[str, Any]) -> str:
    dominant_label = str(clip_summary.get("dominant_label", "") or clip_summary.get("clip_category", "")).strip()
    if not dominant_label or dominant_label == "미분류":
        return ""
    dominant_frame_count = int(clip_summary.get("dominant_frame_count", 0) or 0)
    total_frames = int(clip_summary.get("clip_frame_count", 0) or 0)
    hook_frame_count = int(clip_summary.get("hook_frame_count", 0) or 0)
    cta_frame_count = int(clip_summary.get("cta_frame_count", 0) or 0)
    representative_frames = list(clip_summary.get("representative_frames") or [])
    scene_label_summaries = list(clip_summary.get("scene_label_summaries") or [])
    visual_motif_clusters = list(clip_summary.get("visual_motif_clusters") or [])
    lead_hint = ""
    if representative_frames:
        lead = representative_frames[0]
        lead_hint = (
            f"가장 강한 프레임은 {round(float(lead.get('timestamp_sec', 0.0) or 0.0), 3)}초 지점에서 "
            f"{str(lead.get('top_label') or dominant_label).strip()}로 읽힙니다."
        )

    parts = []
    if total_frames and dominant_frame_count:
        parts.append(
            f"시각 프레임 기준으로는 '{dominant_label}' 문법이 우세합니다. "
            f"대표 프레임 {total_frames}장 중 {dominant_frame_count}장이 같은 라벨로 수렴합니다."
        )
    else:
        parts.append(f"시각 프레임 기준으로는 '{dominant_label}' 문법이 우세합니다.")
    if hook_frame_count:
        parts.append(f"초반/전환 구간 프레임 {hook_frame_count}장에서도 이 문법이 반복됩니다.")
    if cta_frame_count:
        parts.append(f"마지막 CTA 후보 프레임 {cta_frame_count}장까지 같은 인상이 이어집니다.")
    if scene_label_summaries:
        lead_scene = scene_label_summaries[0]
        parts.append(
            f"씬 단위로도 {len(scene_label_summaries)}개 구간 라벨이 정리되며 "
            f"첫 구간은 '{str(lead_scene.get('dominant_label') or dominant_label).strip()}'로 읽힙니다."
        )
    if visual_motif_clusters:
        lead_motif = visual_motif_clusters[0]
        parts.append(
            f"가장 반복된 시각 모티프는 '{str(lead_motif.get('label') or dominant_label).strip()}' 계열이며 "
            f"{int(lead_motif.get('frame_count', 0) or 0)}개 프레임에서 반복됩니다."
        )
    model_name = str(clip_summary.get("clip_model_name", "") or "").strip()
    model_family = str(clip_summary.get("clip_model_family", "") or "").strip()
    if model_name:
        family_hint = f" ({model_family})" if model_family else ""
        parts.append(f"사용된 vision encoder는 {model_name}{family_hint}입니다.")
    if lead_hint:
        parts.append(lead_hint)
    return " ".join(parts).strip()


def _build_object_visual_hint(object_summary: dict[str, Any]) -> str:
    scene_summaries = list(object_summary.get("scene_object_summaries") or [])
    if not scene_summaries:
        return ""
    scene_count = int(object_summary.get("scenes_with_object_signal", 0) or len(scene_summaries))
    person_count = int(object_summary.get("person_frame_count", 0) or 0)
    product_count = int(object_summary.get("product_frame_count", 0) or 0)
    lead = scene_summaries[0]
    parts = [
        f"오브젝트 타임라인 기준으로는 {scene_count}개 씬에서 인물/제품 신호가 확인됩니다.",
        f"대표 씬은 {int(lead.get('scene_number', 1) or 1)}번이며, {str(lead.get('object_summary') or '').strip()}",
    ]
    if person_count or product_count:
        parts.append(f"누적 프레임 신호는 인물 {person_count}개, 제품/핸드헬드 오브젝트 {product_count}개입니다.")
    return " ".join(part for part in parts if part.strip()).strip()


def _first_object_scene_hint(object_summary: dict[str, Any], *, role: str) -> str:
    target_role = role.strip().lower()
    for scene in list(object_summary.get("scene_object_summaries") or []):
        scene_role = str(scene.get("scene_role") or "").strip().lower()
        if scene_role != target_role:
            continue
        summary = str(scene.get("object_summary") or "").strip()
        if summary:
            return f"초반 훅 오브젝트 근거도 있습니다. {summary}"
    return ""


def _is_object_summary_usable(summary: str) -> bool:
    text = " ".join(str(summary or "").split()).strip()
    if not text:
        return False
    weak_markers = ("아직 충분하지", "신호는 약합니다", "감지 없음")
    return not any(marker in text for marker in weak_markers)


def _object_counts_line(person_frames: int, product_frames: int) -> str:
    parts: list[str] = []
    if person_frames:
        parts.append(f"인물 {person_frames}개 프레임")
    if product_frames:
        parts.append(f"제품/핸드헬드 오브젝트 {product_frames}개 프레임")
    return ", ".join(parts)


def _append_if_missing(base: str, addition: str) -> str:
    base_text = " ".join(str(base or "").split()).strip()
    addition_text = " ".join(str(addition or "").split()).strip()
    if not addition_text:
        return base_text
    if addition_text in base_text:
        return base_text
    if not base_text:
        return addition_text
    return f"{base_text} {addition_text}"


def _join_non_empty(parts: list[str]) -> str:
    return " ".join(part.strip() for part in parts if str(part).strip())


def _cache_dir() -> str:
    return os.path.join(settings.temp_dir, "deep_dive_cache")


def _build_cache_key(
    *,
    source_url: str,
    platform_type: str,
    prompt_version: str,
    model_name: str,
    compact_evidence_hash: str,
) -> str:
    raw = "|".join(
        [
            "source_evidence_v1",
            _normalize_cache_source_url(source_url),
            str(platform_type or "").strip().upper(),
            str(prompt_version or "").strip(),
            str(model_name or "").strip(),
            str(compact_evidence_hash or "").strip(),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalize_cache_source_url(source_url: str) -> str:
    return str(source_url or "").strip()


def _cache_path(cache_key: str) -> str:
    return os.path.join(_cache_dir(), f"{cache_key}.json")


def _load_cached_payload(cache_key: str) -> dict[str, Any] | None:
    if not settings.benchmark_deep_dive_cache_enabled:
        return None
    path = _cache_path(cache_key)
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return None


def _store_cached_payload(cache_key: str, payload: dict[str, Any]) -> None:
    if not settings.benchmark_deep_dive_cache_enabled:
        return
    try:
        os.makedirs(_cache_dir(), exist_ok=True)
        with open(_cache_path(cache_key), "w", encoding="utf-8") as handle:
            json.dump(make_json_safe(payload), handle, ensure_ascii=False, indent=2)
    except Exception:
        return
