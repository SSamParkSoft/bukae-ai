from __future__ import annotations

from copy import deepcopy
from typing import Any

from src.platform.benchmark_fixture_library import fixture_benchmark_ids

_DEFAULT_EVALUATION_FIXTURE_SET_ID = "core-regression"

_EVALUATION_FIXTURE_SETS: dict[str, dict[str, Any]] = {
    "core-regression": {
        "label": "Core planning and generation regression",
        "description": "GPU 없이 planning/generation 회귀를 가장 먼저 확인하는 기본 fixture 세트",
        "fixtures": [
            {
                "fixture_id": "product-hook-proof-fastcut",
                "requested_reference_points": ["hook_idea", "proof", "cta"],
                "expected_video_type": "PRODUCT_PROMOTION",
                "focus": ["selection_fidelity", "proof_coverage", "cta_clarity"],
            },
            {
                "fixture_id": "testimonial-demo-cta",
                "requested_reference_points": ["tone", "proof", "cta"],
                "expected_video_type": "PRODUCT_PROMOTION",
                "focus": ["persuasion", "proof_coverage", "brand_voice_fit"],
            },
            {
                "fixture_id": "talking-head-problem-solution",
                "requested_reference_points": ["hook_idea", "tone", "structure"],
                "expected_video_type": "PERSONAL_BRANDING",
                "focus": ["originality", "guide_script_consistency", "shootability"],
            },
        ],
    },
    "planning-smoke": {
        "label": "Planning smoke coverage",
        "description": "planningArtifacts와 reference selection 품질을 빠르게 확인하는 경량 fixture 세트",
        "fixtures": [
            {
                "fixture_id": "product-hook-proof-fastcut",
                "requested_reference_points": ["hook_idea", "proof"],
                "expected_video_type": "PRODUCT_PROMOTION",
                "focus": ["selection_fidelity", "hook_strength"],
            },
            {
                "fixture_id": "talking-head-problem-solution",
                "requested_reference_points": ["tone", "structure"],
                "expected_video_type": "PERSONAL_BRANDING",
                "focus": ["structure", "brand_voice_fit"],
            },
        ],
    },
}


def evaluation_fixture_set_ids() -> list[str]:
    return sorted(_EVALUATION_FIXTURE_SETS.keys())


def get_evaluation_fixture_set(set_id: str = _DEFAULT_EVALUATION_FIXTURE_SET_ID) -> dict[str, Any]:
    resolved_id = _resolve_evaluation_fixture_set_id(set_id)
    fixture_set = deepcopy(_EVALUATION_FIXTURE_SETS[resolved_id])
    fixture_set["set_id"] = resolved_id
    fixture_set["fixture_count"] = len(list(fixture_set.get("fixtures") or []))
    return fixture_set


def build_evaluation_fixture_contexts(
    set_id: str = _DEFAULT_EVALUATION_FIXTURE_SET_ID,
    *,
    project_id_prefix: str = "eval",
) -> list[dict[str, Any]]:
    fixture_set = get_evaluation_fixture_set(set_id)
    contexts: list[dict[str, Any]] = []
    for index, fixture in enumerate(list(fixture_set.get("fixtures") or []), start=1):
        fixture_id = str(fixture.get("fixture_id") or "").strip()
        contexts.append(
            {
                "projectId": f"{project_id_prefix}-{fixture_set['set_id']}-{index}",
                "benchmarkSubmissionId": f"{project_id_prefix}-{fixture_id}-{index}",
                "sourceUrl": f"fixture://{fixture_id}",
                "normalizedSourceUrl": f"fixture://{fixture_id}",
                "platformType": "FIXTURE",
                "requestedReferencePoints": list(fixture.get("requested_reference_points") or []),
                "expectedVideoType": str(fixture.get("expected_video_type") or "").strip(),
                "evaluationFocus": list(fixture.get("focus") or []),
                "evaluationSetId": fixture_set["set_id"],
            }
        )
    return contexts


def _resolve_evaluation_fixture_set_id(set_id: str) -> str:
    normalized = str(set_id or _DEFAULT_EVALUATION_FIXTURE_SET_ID).strip().lower()
    aliases = {
        "default": _DEFAULT_EVALUATION_FIXTURE_SET_ID,
        "core": "core-regression",
        "smoke": "planning-smoke",
    }
    candidate = aliases.get(normalized, normalized)
    if candidate not in _EVALUATION_FIXTURE_SETS:
        available = ", ".join(evaluation_fixture_set_ids())
        raise ValueError(f"unknown evaluation fixture set id: {set_id}. available={available}")
    known_fixture_ids = set(fixture_benchmark_ids())
    unknown_fixture_ids = [
        str(fixture.get("fixture_id") or "")
        for fixture in list(_EVALUATION_FIXTURE_SETS[candidate].get("fixtures") or [])
        if str(fixture.get("fixture_id") or "") not in known_fixture_ids
    ]
    if unknown_fixture_ids:
        missing = ", ".join(sorted(set(unknown_fixture_ids)))
        raise ValueError(f"evaluation fixture set '{candidate}' references unknown fixtures: {missing}")
    return candidate


__all__ = [
    "build_evaluation_fixture_contexts",
    "evaluation_fixture_set_ids",
    "get_evaluation_fixture_set",
]
