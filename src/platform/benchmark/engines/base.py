from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable, Protocol

from src.platform.reference_intelligence.contracts import ReferenceIntelligenceContractError


BenchmarkEngineProgressCallback = Callable[[dict[str, Any]], None]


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
    progress_callback: BenchmarkEngineProgressCallback | None = None


@dataclass
class BenchmarkAnalysisEngineResult:
    analysis_version: str
    video_type_guess: str
    hook_summary: str
    edit_pace: str
    subtitle_style_summary: str
    narration_style_summary: str
    persuasion_structure_summary: str
    target_audience_guess: str
    adaptable_elements: list[str] = field(default_factory=list)
    do_not_copy_elements: list[str] = field(default_factory=list)
    benchmark_profile: dict[str, Any] = field(default_factory=dict)
    benchmark_dna: dict[str, Any] = field(default_factory=dict)
    risk_report: dict[str, Any] = field(default_factory=dict)
    analysis_raw_payload: dict[str, Any] = field(default_factory=dict)
    reference_thumbnail_storage_key: str | None = field(default=None, repr=False)
    reference_analysis_result: dict[str, Any] | None = field(default=None, repr=False)
    reference_application_attempt: int = field(default=1, repr=False)
    is_reference_result: bool = field(default=False, repr=False)
    reference_duration_sec: Decimal | None = field(default=None, repr=False)

    def to_runtime_payload(self) -> dict[str, Any]:
        payload = {
            "analysisVersion": self.analysis_version,
            "videoTypeGuess": self.video_type_guess,
            "hookSummary": self.hook_summary,
            "editPace": self.edit_pace,
            "subtitleStyleSummary": self.subtitle_style_summary,
            "narrationStyleSummary": self.narration_style_summary,
            "persuasionStructureSummary": self.persuasion_structure_summary,
            "targetAudienceGuess": self.target_audience_guess,
            "adaptableElements": list(self.adaptable_elements),
            "doNotCopyElements": list(self.do_not_copy_elements),
            "benchmarkProfile": dict(self.benchmark_profile),
            "benchmarkDna": dict(self.benchmark_dna),
            "riskReport": dict(self.risk_report),
            "analysisRawPayload": dict(self.analysis_raw_payload),
        }
        if self.is_reference_result:
            if self.reference_duration_sec is None:
                raise ReferenceIntelligenceContractError("Reference result is missing durationSec")
            payload["durationSec"] = duration_sec_to_json_number(self.reference_duration_sec)
            payload["thumbnailStorageKey"] = self.reference_thumbnail_storage_key
            payload["applicationAttempt"] = max(1, min(2, int(self.reference_application_attempt or 1)))
            if self.reference_analysis_result is not None:
                payload["referenceAnalysis"] = dict(self.reference_analysis_result)
        return payload


class BenchmarkAnalysisEngine(Protocol):
    async def analyze(self, context: BenchmarkAnalysisEngineContext) -> BenchmarkAnalysisEngineResult:
        ...
