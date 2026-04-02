from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from src.agent.llm_client import llm_client
from src.platform.benchmark_deep_dive_schema import build_benchmark_deep_dive_schema
from src.platform.benchmark_grounding_queries import build_benchmark_grounding_query_hints
from src.utils.json_safety import make_json_safe
from src.utils.settings import settings
from src.utils.status_logger import logger


async def build_grounded_deep_dive_analysis(
    *,
    benchmark_submission_id: str,
    source_url: str,
    platform_type: str,
    benchmark_profile: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    content_classification: dict[str, Any],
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
    cache_key = _build_cache_key(
        benchmark_submission_id=benchmark_submission_id,
        source_url=source_url,
        platform_type=platform_type,
        prompt_version=prompt_version,
        model_name=settings.benchmark_deep_dive_model_name,
    )
    cached = None if force_refresh else _load_cached_payload(cache_key)
    if cached is not None:
        cached["cache_status"] = "HIT"
        return cached

    prompt = prompt_data.get("prompt_template", "").format(
        source_url=source_url,
        platform_type=platform_type,
        benchmark_profile_dump=_dump(benchmark_profile),
        benchmark_breakdown_dump=_dump(benchmark_breakdown),
        content_classification_dump=_dump(content_classification),
        analysis_evidence_dump=_dump(analysis_evidence_summary),
        transcript_dump=_dump((transcript_segments or [])[:12]),
        text_events_dump=_dump((text_events or [])[:20]),
        grounding_query_hints_dump=_dump(query_hints),
    )

    try:
        logger.info(
            "[BenchmarkDeepDive] grounded deep dive 생성 시작",
            extra={
                "source_url": source_url,
                "benchmark_submission_id": benchmark_submission_id,
                "platform_type": platform_type,
                "prompt_version": prompt_version,
                "query_hint_count": len(query_hints),
            },
        )
        result = await llm_client.generate_grounded_json_structured_async(
            system_instruction=str(prompt_data.get("system_instruction") or ""),
            prompt=prompt,
            schema=schema,
            route="review",
            model_name=settings.benchmark_deep_dive_model_name,
            temperature=0.2,
        )
        payload = _normalize_deep_dive_payload(
            make_json_safe(result),
            query_hints=query_hints,
            prompt_version=prompt_version,
            source_url=source_url,
            benchmark_breakdown=benchmark_breakdown,
        )
        payload["status"] = "COMPLETED"
        payload["prompt_version"] = prompt_version
        payload["model_name"] = settings.benchmark_deep_dive_model_name
        payload["query_hints"] = query_hints
        payload["cache_status"] = "MISS"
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
        )


def _dump(value: Any) -> str:
    return json.dumps(make_json_safe(value), ensure_ascii=False, indent=2)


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
) -> dict[str, Any]:
    fallback = _fallback_from_intrinsic(benchmark_breakdown=benchmark_breakdown, source_url=source_url)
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
        "viral_point_breakdown": "",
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
) -> dict[str, Any]:
    normalized = dict(payload or {})
    normalized.setdefault("schema_version", "2026.04.deep-dive.v2")
    fallback = _fallback_from_intrinsic(benchmark_breakdown=benchmark_breakdown, source_url=source_url)
    normalized["intrinsic_analysis"] = {
        **_empty_intrinsic(),
        **dict(normalized.get("intrinsic_analysis") or {}),
    }
    intrinsic = normalized["intrinsic_analysis"]
    if not str(intrinsic.get("target_audience_profile") or "").strip():
        intrinsic["target_audience_profile"] = fallback["intrinsic_analysis"]["target_audience_profile"]
    if not str(intrinsic.get("viral_point_breakdown") or "").strip():
        intrinsic["viral_point_breakdown"] = fallback["intrinsic_analysis"]["viral_point_breakdown"]
    if not str(intrinsic.get("audience_and_viral_breakdown") or "").strip():
        intrinsic["audience_and_viral_breakdown"] = fallback["intrinsic_analysis"]["audience_and_viral_breakdown"]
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


def _fallback_from_intrinsic(*, benchmark_breakdown: dict[str, Any], source_url: str) -> dict[str, Any]:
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
            "quoted_transcript": [str(scene.get("narration_excerpt") or "").strip()] if str(scene.get("narration_excerpt") or "").strip() else [],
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
        "viral_point_breakdown": _build_fallback_viral_breakdown(overview, scenes),
        "audience_and_viral_breakdown": "",
        "scene_narratives": scene_narratives,
    }
    intrinsic["audience_and_viral_breakdown"] = " ".join(
        item for item in [
            intrinsic["target_audience_profile"],
            intrinsic["viral_point_breakdown"],
        ] if item
    ).strip()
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


def _cache_dir() -> str:
    return os.path.join(settings.temp_dir, "deep_dive_cache")


def _build_cache_key(
    *,
    benchmark_submission_id: str,
    source_url: str,
    platform_type: str,
    prompt_version: str,
    model_name: str,
) -> str:
    raw = "|".join([benchmark_submission_id, source_url, platform_type, prompt_version, model_name])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cache_path(cache_key: str) -> str:
    return os.path.join(_cache_dir(), f"{cache_key}.json")


def _load_cached_payload(cache_key: str) -> dict[str, Any] | None:
    if not settings.benchmark_deep_dive_cache_enabled:
        return None
    path = _cache_path(cache_key)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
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
