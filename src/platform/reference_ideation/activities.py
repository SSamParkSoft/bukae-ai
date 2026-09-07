"""Temporal entrypoint for reference-based idea generation."""
from __future__ import annotations

from typing import Any

from temporalio import activity

from src.platform.activities.reference_intelligence_activities import _activity_attempt
from src.platform.contracts import REFERENCE_ACTIVITY_ANALYZE_IDEATION
from src.platform.reference_ideation.runtime import (
    REFERENCE_IDEATION_ACTIVITY_RESULT_VERSION,
    build_reference_ideation_input,
    generate_reference_ideation,
)


@activity.defn(name=REFERENCE_ACTIVITY_ANALYZE_IDEATION)
async def analyze_reference_ideation(payload: dict[str, Any]) -> dict[str, Any]:
    value = build_reference_ideation_input(payload)
    result = await generate_reference_ideation(value)
    return {
        "schemaVersion": REFERENCE_IDEATION_ACTIVITY_RESULT_VERSION,
        "contractVersion": value["contractVersion"],
        "referenceIdeationId": value["referenceIdeationId"],
        "sourceIds": value["sourceIds"],
        "workflowId": value["workflowId"],
        "runId": value["runId"],
        "applicationAttempt": _activity_attempt(),
        "result": result,
    }
