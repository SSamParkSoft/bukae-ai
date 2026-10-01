"""Reference intelligence v1 contracts and transformations."""

from .contracts import (
    BETA_COMMON_REFERENCE_COUNT,
    COMMON_REFERENCE_RESULT_VERSION,
    INDIVIDUAL_REFERENCE_RESULT_VERSION,
    REFERENCE_METADATA_VERSION,
    REFERENCE_RESULT_MAX_BYTES,
    build_common_reference_result,
    build_individual_reference_result,
    build_reference_metadata,
)

__all__ = [
    "BETA_COMMON_REFERENCE_COUNT",
    "COMMON_REFERENCE_RESULT_VERSION",
    "INDIVIDUAL_REFERENCE_RESULT_VERSION",
    "REFERENCE_METADATA_VERSION",
    "REFERENCE_RESULT_MAX_BYTES",
    "build_common_reference_result",
    "build_individual_reference_result",
    "build_reference_metadata",
]
