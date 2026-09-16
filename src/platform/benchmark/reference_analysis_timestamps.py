from __future__ import annotations

import re
from copy import deepcopy
from decimal import Decimal
from typing import Any

from src.platform.reference_intelligence.contracts import (
    ReferenceIntelligenceContractError,
    ReferenceValidationDiagnostic,
)


_TIMECODE = re.compile(r"[0-9]{2}:[0-5][0-9](?:\.[0-9]{1,3})?")


def _timestamp_error(value: Any, *, field: str) -> ReferenceIntelligenceContractError:
    actual_type = {
        str: "STRING", int: "NUMBER", float: "NUMBER", bool: "BOOLEAN",
        list: "ARRAY", dict: "OBJECT", type(None): "NULL",
    }.get(type(value), "OTHER")
    return ReferenceIntelligenceContractError(
        "reference timestamp must use MM:SS with optional millisecond precision",
        field=field,
        rule="timestamp_format",
        actual_type=actual_type,
        diagnostic=ReferenceValidationDiagnostic(
            validation_path=field,
            validation_rule="timestamp_format",
            expected_category="timestamp_format",
            actual_type=actual_type,
        ),
    )


def _normalize_range(value: Any, *, path: str) -> None:
    if not isinstance(value, dict):
        return  # The canonical validator owns object/array shape checks.
    for source, target in (("startTime", "startSec"), ("endTime", "endSec")):
        raw = value.get(source)
        if target in value or not isinstance(raw, str) or _TIMECODE.fullmatch(raw) is None:
            raise _timestamp_error(raw, field=f"{path}.{source}")
        minutes, seconds = raw.split(":")
        value[target] = float(Decimal(minutes) * 60 + Decimal(seconds))
        del value[source]


def normalize_reference_analysis_timestamps(payload: dict[str, Any]) -> dict[str, Any]:
    """Convert only provider timecode fields; keep the raw repair payload intact."""
    normalized = deepcopy(payload)
    for family in ("transcriptSegments", "scenes", "frameworkStages"):
        items = normalized.get(family)
        if not isinstance(items, list):
            continue
        for index, item in enumerate(items):
            path = f"{family}[{index}]"
            _normalize_range(item, path=path)
            if family == "frameworkStages" and isinstance(item, dict):
                evidence = item.get("videoEvidence")
                if isinstance(evidence, list):
                    for evidence_index, observation in enumerate(evidence):
                        _normalize_range(observation, path=f"{path}.videoEvidence[{evidence_index}]")
    return normalized
