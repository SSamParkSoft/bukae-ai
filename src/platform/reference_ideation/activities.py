"""Temporal entrypoint for reference-based idea generation."""
from __future__ import annotations

from typing import Any

from temporalio import activity
from temporalio.exceptions import ApplicationError

from src.agent.openai_client import (
    OpenAIEmptyResponseError, OpenAIIncompleteResponseError,
    OpenAIMalformedResponseError, OpenAIRefusalError,
)
from src.platform.reference_intelligence.contracts import ReferenceIntelligenceContractError
from src.platform.reference_intelligence.failures import provider_failure_code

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
    try:
        result = await generate_reference_ideation(value)
    except Exception as exc:
        # Input validation stays outside this boundary; only provider output is
        # eligible for MODEL_OUTPUT_INVALID. An arbitrary ValueError is internal.
        if isinstance(exc, ReferenceIntelligenceContractError):
            code = "KOREAN_NARRATIVE_REQUIRED" if exc.rule == "KOREAN_NARRATIVE_REQUIRED" else "MODEL_OUTPUT_INVALID"
        elif isinstance(exc, (OpenAIEmptyResponseError, OpenAIIncompleteResponseError, OpenAIMalformedResponseError, OpenAIRefusalError)):
            code = "MODEL_OUTPUT_INVALID"
        else:
            code = provider_failure_code(exc)
        stage = "VALIDATION" if code in {"KOREAN_NARRATIVE_REQUIRED", "MODEL_OUTPUT_INVALID"} else ("INTERNAL" if code == "INTERNAL" else "GEMINI")
        raise ApplicationError(
            "reference ideation generation failed",
            {"schemaVersion": "reference-ideation.activity-error.v1", "code": code,
             "retryable": False, "referenceIdeationId": value["referenceIdeationId"],
             "sourceIds": value["sourceIds"], "workflowId": value["workflowId"],
             "runId": value["runId"], "applicationAttempt": min(2, _activity_attempt()), "stage": stage},
            type="ReferenceIdeationFailure", non_retryable=True,
        ) from exc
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
