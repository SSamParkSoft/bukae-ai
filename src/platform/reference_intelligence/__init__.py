"""Reference intelligence v1 contracts and transformations."""

from .contracts import (
    BETA_COMMON_REFERENCE_COUNT,
    COMMON_REFERENCE_RESULT_VERSION,
    INDIVIDUAL_REFERENCE_RESULT_VERSION,
    PROMPT_REQUEST_VERSION,
    PROMPT_RESPONSE_VERSION,
    REFERENCE_METADATA_VERSION,
    REFERENCE_PROMPT_PHASES,
    REFERENCE_RESULT_MAX_BYTES,
    PROMPT_MAX_BYTES,
    build_common_reference_result,
    build_individual_reference_result,
    build_prompt_request,
    build_prompt_response,
    build_reference_metadata,
    generate_reference_prompt_text,
    validate_cleanup_receipt,
)

__all__ = [
    "BETA_COMMON_REFERENCE_COUNT",
    "COMMON_REFERENCE_RESULT_VERSION",
    "INDIVIDUAL_REFERENCE_RESULT_VERSION",
    "PROMPT_REQUEST_VERSION",
    "PROMPT_RESPONSE_VERSION",
    "REFERENCE_METADATA_VERSION",
    "REFERENCE_PROMPT_PHASES",
    "REFERENCE_RESULT_MAX_BYTES",
    "PROMPT_MAX_BYTES",
    "build_common_reference_result",
    "build_individual_reference_result",
    "build_prompt_request",
    "build_prompt_response",
    "build_reference_metadata",
    "generate_reference_prompt_text",
    "validate_cleanup_receipt",
]
