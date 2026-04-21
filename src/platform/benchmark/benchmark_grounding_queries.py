from __future__ import annotations

from typing import Any


def build_benchmark_grounding_query_hints(
    *,
    source_url: str,
    platform_type: str,
    benchmark_profile: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
    content_classification: dict[str, Any],
) -> list[str]:
    overview = dict(benchmark_breakdown.get("overview") or {})
    scenes = list(benchmark_breakdown.get("scenes") or [])

    content_type = (
        _clean(content_classification.get("content_category"))
        or _clean(overview.get("detected_content_type"))
        or "short-form"
    )
    audience = _clean(overview.get("estimated_audience")) or _clean(benchmark_profile.get("target_audience_guess"))
    hook = _clean(overview.get("hook_strategy")) or _clean(benchmark_profile.get("hook_summary"))
    structure = _clean(overview.get("story_structure")) or "hook proof cta"
    visuals = _first_n_strings(overview.get("detected_elements"), 4)
    viral = _first_n_strings(overview.get("viral_elements"), 4)
    scene_roles = _scene_role_terms(scenes)
    source_hint = (
        "youtube shorts"
        if "youtube" in source_url.lower() or platform_type.upper() == "YOUTUBE"
        else platform_type.lower()
    )

    candidates = [
        f"2026 {source_hint} {content_type} short-form trend",
        f"2026 {source_hint} {content_type} hook trend {hook}",
        f"2026 {source_hint} {content_type} editing trend {', '.join(visuals or scene_roles or ['fast cuts'])}",
        f"2026 {source_hint} {content_type} viral format {', '.join(viral or ['retention', 'cta'])}",
        f"2026 {source_hint} {content_type} audience trend {audience or structure}",
    ]

    cleaned: list[str] = []
    seen: set[str] = set()
    for query in candidates:
        normalized = " ".join(str(query or "").split()).strip()
        if not normalized:
            continue
        lowered = normalized.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        cleaned.append(normalized)
    return cleaned[:5]


def _scene_role_terms(scenes: list[dict[str, Any]]) -> list[str]:
    terms: list[str] = []
    for scene in scenes[:4]:
        role = _clean(scene.get("scene_role"))
        if role:
            terms.append(role.replace("_", " "))
    return terms


def _first_n_strings(value: Any, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        normalized = _clean(item)
        if normalized:
            result.append(normalized)
        if len(result) >= limit:
            break
    return result


def _clean(value: Any) -> str:
    text = " ".join(str(value or "").split()).strip()
    return text
