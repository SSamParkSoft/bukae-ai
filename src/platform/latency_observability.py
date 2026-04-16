from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

LATENCY_TRACE_VERSION = "2026.04.latency.v1"


def build_latency_trace(
    *,
    stage: str,
    total_latency_ms: float | int,
    observed_at: str | None = None,
    source: str = "activity",
    segments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    normalized_total_latency_ms = round(max(float(total_latency_ms or 0.0), 0.0), 2)
    normalized_segments = _normalize_segments(segments or [], fallback_total_latency_ms=normalized_total_latency_ms)
    return {
        "trace_version": LATENCY_TRACE_VERSION,
        "stage": _string_value(stage, "unknown"),
        "source": _string_value(source, "activity"),
        "observed_at": observed_at or _utc_timestamp(),
        "total_latency_ms": normalized_total_latency_ms,
        "segment_count": len(normalized_segments),
        "segments": normalized_segments,
    }


def attach_benchmark_latency_trace(
    result: dict[str, Any],
    *,
    total_latency_ms: float | int,
    source: str = "activity",
    segments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    latency_trace = build_latency_trace(
        stage="benchmark",
        total_latency_ms=total_latency_ms,
        source=source,
        segments=segments,
    )
    result["latencyTrace"] = latency_trace

    analysis_raw_payload = dict(result.get("analysisRawPayload") or {})
    analysis_raw_payload["latency_trace"] = latency_trace
    result["analysisRawPayload"] = analysis_raw_payload

    evaluation_trace = dict(result.get("evaluationTrace") or {})
    evaluation_trace["latencyTrace"] = latency_trace
    result["evaluationTrace"] = evaluation_trace
    return result


def attach_planning_latency_trace(result: dict[str, Any], *, total_latency_ms: float | int) -> dict[str, Any]:
    latency_trace = build_latency_trace(stage="planning", total_latency_ms=total_latency_ms)
    result["latencyTrace"] = latency_trace

    planning_surface = dict(result.get("planningSurface") or {})
    planning_surface["latency_trace"] = latency_trace
    result["planningSurface"] = planning_surface

    evaluation_trace = dict(result.get("evaluationTrace") or {})
    evaluation_trace["latencyTrace"] = latency_trace
    result["evaluationTrace"] = evaluation_trace

    planning_artifacts = dict(result.get("planningArtifacts") or {})
    planning_artifacts["planning_surface"] = planning_surface
    planning_artifacts["evaluation_trace"] = evaluation_trace
    planning_artifacts["latency_trace"] = latency_trace
    result["planningArtifacts"] = planning_artifacts
    return result


def attach_generation_latency_trace(result: dict[str, Any], *, total_latency_ms: float | int) -> dict[str, Any]:
    latency_trace = build_latency_trace(stage="generation", total_latency_ms=total_latency_ms)
    result["latencyTrace"] = latency_trace

    qa_surface = dict(result.get("qaSurface") or {})
    qa_surface["latency_trace"] = latency_trace
    result["qaSurface"] = qa_surface

    evaluation_trace = dict(result.get("evaluationTrace") or {})
    evaluation_trace["latencyTrace"] = latency_trace
    result["evaluationTrace"] = evaluation_trace

    guide_content = dict(result.get("guideContent") or {})
    guide_content["qa_surface"] = qa_surface
    guide_content["evaluation_trace"] = evaluation_trace
    guide_content["latency_trace"] = latency_trace
    result["guideContent"] = guide_content
    return result


def _normalize_segments(
    segments: list[dict[str, Any]],
    *,
    fallback_total_latency_ms: float,
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for index, segment in enumerate(segments, start=1):
        name = _string_value(segment.get("name"), f"segment_{index}")
        latency_ms = round(max(float(segment.get("latency_ms") or 0.0), 0.0), 2)
        item = {
            "name": name,
            "latency_ms": latency_ms,
            "share_of_total": round((latency_ms / fallback_total_latency_ms), 4) if fallback_total_latency_ms > 0 else 0.0,
            "status": _string_value(segment.get("status"), "completed"),
        }
        for key in (
            "taxonomy_version",
            "phase",
            "capability",
            "comparison_axis",
            "comparison_lane",
        ):
            if segment.get(key) is None:
                continue
            item[key] = _string_value(segment.get(key), "")
        normalized.append(item)
    if normalized:
        return normalized
    return [
        {
            "name": "end_to_end",
            "latency_ms": fallback_total_latency_ms,
            "share_of_total": 1.0 if fallback_total_latency_ms > 0 else 0.0,
            "status": "completed",
        }
    ]


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = str(value).strip()
    return normalized or fallback


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
