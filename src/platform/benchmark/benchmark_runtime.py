from __future__ import annotations

from typing import Any
from uuid import UUID

from src.platform.benchmark.engine_resolver import resolve_benchmark_analysis_engine
from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
from src.utils.json_safety import make_json_safe


async def build_benchmark_analysis_async(context: dict[str, Any]) -> dict[str, Any]:
    """Run the retained Reference V1 analysis path.

    Project benchmark execution was retired. Reject obsolete contexts before
    resolving an engine or materializing a source so they cannot accidentally
    trigger an LLM call through a default branch.
    """
    reference_mode = str(context.get("referenceMode") or "").strip()
    if reference_mode != "REFERENCE_V1":
        raise ValueError("benchmark analysis only supports REFERENCE_V1")

    reference_analysis_id_input = _string_value(context.get("referenceAnalysisId"), "")
    try:
        reference_analysis_id = str(UUID(reference_analysis_id_input))
    except (ValueError, AttributeError) as exc:
        raise ValueError("referenceAnalysisId is required for REFERENCE_V1 analysis") from exc

    source_url = _string_value(
        context.get("normalizedSourceUrl"),
        _string_value(context.get("sourceUrl"), ""),
    )
    if not source_url:
        raise ValueError("benchmark source url is required")

    namespace = f"reference-{reference_analysis_id}"
    source_payload = context.get("source")
    source_duration_sec = context.get("durationSec")
    if source_duration_sec is None and isinstance(source_payload, dict):
        source_duration_sec = source_payload.get("durationSec")

    engine = resolve_benchmark_analysis_engine()
    result = await engine.analyze(
        BenchmarkAnalysisEngineContext(
            project_id=namespace,
            benchmark_submission_id=namespace,
            source_url=source_url,
            user_id=str(context.get("userId") or "").strip(),
            reference_analysis_id=reference_analysis_id_input,
            source_id=str(context.get("sourceId") or "").strip(),
            platform_type=str(context.get("platformType") or "").strip(),
            reference_mode=reference_mode,
            source_duration_sec=source_duration_sec,
            source_text=(source_payload.get("sourceText")
                         if isinstance(source_payload, dict) and isinstance(source_payload.get("sourceText"), str)
                         else None),
            prepared_source_payload=context.get("preparedSource"),
        )
    )
    return make_json_safe(result.to_runtime_payload())


def _string_value(value: Any, default: str = "") -> str:
    text = str(value or "").strip()
    return text if text else default
