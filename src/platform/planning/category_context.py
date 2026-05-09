from __future__ import annotations

from typing import Any

from src.domain.category_profiles import PRODUCT_PROMOTION, build_category_profile

_CATEGORY_KEYS = (
    "category",
    "contentCategory",
    "content_category",
    "projectCategory",
    "project_category",
)

_CATEGORY_VARIANT_KEYS = (
    "categoryVariant",
    "category_variant",
    "frontendCategoryKey",
    "frontend_category_key",
    "planningCategoryKey",
    "planning_category_key",
    "videoCategory",
    "video_category",
    "categoryKey",
    "category_key",
)

_NESTED_CONTEXT_KEYS = (
    "normalizedPayload",
    "normalized_payload",
    "intakeContext",
    "intake_context",
    "fixed_inputs",
    "fixedInputs",
    "productFactSheet",
    "product_fact_sheet",
    "payload",
)


def resolve_planning_category_context(context: dict[str, Any] | None) -> dict[str, Any]:
    payload = dict(context or {})
    category = _first_context_value(payload, _CATEGORY_KEYS) or PRODUCT_PROMOTION
    variant = _first_context_value(payload, _CATEGORY_VARIANT_KEYS)
    profile = build_category_profile(category, variant)
    return {
        "category": profile["category"],
        "variant": profile["variant"],
        "profile": profile,
    }


def _first_context_value(context: dict[str, Any], keys: tuple[str, ...]) -> str:
    for payload in _walk_context_dicts(context):
        for key in keys:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def _walk_context_dicts(context: dict[str, Any]) -> list[dict[str, Any]]:
    seen: set[int] = set()
    ordered: list[dict[str, Any]] = []
    stack = [context]
    while stack:
        payload = stack.pop(0)
        if not isinstance(payload, dict):
            continue
        marker = id(payload)
        if marker in seen:
            continue
        seen.add(marker)
        ordered.append(payload)
        for key in _NESTED_CONTEXT_KEYS:
            nested = payload.get(key)
            if isinstance(nested, dict):
                stack.append(nested)
    return ordered


__all__ = ["resolve_planning_category_context"]
