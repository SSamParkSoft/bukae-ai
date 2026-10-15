from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from src.platform.reference_intelligence.contracts import ReferenceIntelligenceContractError


def duration_sec_to_json_number(duration_sec: Decimal) -> float:
    encoded_duration_sec = float(duration_sec)
    if Decimal(str(encoded_duration_sec)) != duration_sec:
        raise ReferenceIntelligenceContractError("durationSec JSON serialization changed the canonical value")
    return encoded_duration_sec


@dataclass(frozen=True)
class BenchmarkAnalysisEngineContext:
    project_id: str
    benchmark_submission_id: str
    source_url: str
    user_id: str = ""
    reference_analysis_id: str = ""
    source_id: str = ""
    platform_type: str = ""
    reference_mode: str = ""
    source_duration_sec: object | None = None
    prepared_source_payload: dict[str, Any] | None = field(default=None, repr=False)
    source_text: str | None = field(default=None, repr=False)


@dataclass
class BenchmarkAnalysisEngineResult:
    reference_analysis_result: dict[str, Any] | None = field(default=None, repr=False)
    reference_application_attempt: int = field(default=1, repr=False)
    reference_duration_sec: Decimal | None = field(default=None, repr=False)

    def to_runtime_payload(self) -> dict[str, Any]:
        if self.reference_duration_sec is None:
            raise ReferenceIntelligenceContractError("Reference result is missing durationSec")
        payload = {
            "durationSec": duration_sec_to_json_number(self.reference_duration_sec),
            "thumbnailStorageKey": None,
            "applicationAttempt": max(1, min(2, int(self.reference_application_attempt or 1))),
        }
        if self.reference_analysis_result is not None:
            payload["referenceAnalysis"] = dict(self.reference_analysis_result)
        return payload


class BenchmarkAnalysisEngine(Protocol):
    async def analyze(self, context: BenchmarkAnalysisEngineContext) -> BenchmarkAnalysisEngineResult:
        ...
