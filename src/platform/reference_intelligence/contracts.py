from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import defaultdict
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable
from uuid import UUID


INDIVIDUAL_REFERENCE_RESULT_VERSION = "reference-individual.v1"
REFERENCE_ANALYSIS_RESULT_VERSION = "reference_analysis.v3"
REFERENCE_STYLE_CATEGORIES = (
    "camera",
    "composition",
    "editing",
    "caption",
    "bgm",
    "soundEffects",
    "emotion",
)
REFERENCE_OVERALL_STYLE_FIELDS = (
    "summary",
    "visualTone",
    "editingRhythm",
    "captionStrategy",
    "soundStrategy",
    "emotionalArc",
)
REFERENCE_RESULT_FIELDS = (
    "schemaVersion",
    "videoSummary",
    "transcriptSegments",
    "scenes",
    "frameworkStages",
)
REFERENCE_SCENE_FIELDS = (
    "id",
    "startSec",
    "endSec",
    "subject",
    "action",
    "camera",
    "framing",
    "composition",
    "captionSignals",
    "audioSignals",
    "visibleContent",
    "narrativeFunction",
)
REFERENCE_STAGE_FIELDS = (
    "id",
    "name",
    "startSec",
    "endSec",
    "role",
    "contentSummary",
    "sceneIds",
    "transcriptSegmentIds",
    "integratedInterpretation",
    "videoEvidence",
)
COMMON_REFERENCE_RESULT_VERSION = "reference-common.v3"
PROMPT_REQUEST_VERSION = "reference-prompt.request.v1"
PROMPT_RESPONSE_VERSION = "reference-prompt.v1"
REFERENCE_METADATA_VERSION = "reference-metadata.v1"
REFERENCE_RESULT_MAX_BYTES = 262144
PROMPT_MAX_BYTES = 65536
BETA_COMMON_REFERENCE_COUNT = 2
MAX_COMMON_REFERENCE_COUNT = 5
MAX_REFERENCE_DURATION_SEC = 180.0
MAX_QUOTE_BYTES = 500
MAX_QUOTE_COUNT = 100
REFERENCE_PROMPT_PHASES = (
    "PHASE_1",
    "PHASE_2",
    "PHASE_3",
    "PHASE_4",
    "PHASE_5",
)
REFERENCE_PROMPT_PHASE_LABELS = {
    "PHASE_1": "제작 목표 확인",
    "PHASE_2": "레퍼런스 활용 방향 결정",
    "PHASE_3": "새 영상 프레임워크 설계",
    "PHASE_4": "검토와 보완",
    "PHASE_5": "다음 제작 작업 선택",
}
REFERENCE_PLATFORMS = {"INSTAGRAM", "YOUTUBE", "TIKTOK"}
COMMON_PLAN_NAMES = {"BETA": BETA_COMMON_REFERENCE_COUNT, "PRO": MAX_COMMON_REFERENCE_COUNT}
REFERENCE_ANALYSIS_ROOT_FIELDS = REFERENCE_RESULT_FIELDS
REFERENCE_ANALYSIS_VIDEO_SUMMARY_FIELDS = ("content", "flow", "threeLineSummary")
REFERENCE_ANALYSIS_TRANSCRIPT_FIELDS = ("id", "startSec", "endSec", "text")
REFERENCE_ANALYSIS_FRAMEWORK_STAGE_FIELDS = REFERENCE_STAGE_FIELDS
REFERENCE_ANALYSIS_STYLE_DIMENSIONS = REFERENCE_STYLE_CATEGORIES
REFERENCE_ANALYSIS_STYLE_OBSERVATION_FIELDS = (
    "startSec",
    "endSec",
    "sceneIds",
    "choice",
    "pattern",
    "effect",
    "role",
    "intensity",
)
REFERENCE_ANALYSIS_STYLE_INTENSITIES = ("low", "medium", "high")
REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS = REFERENCE_OVERALL_STYLE_FIELDS


@dataclass(frozen=True)
class ReferenceValidationDiagnostic:
    validation_path: str
    validation_rule: str
    expected_category: str
    actual_type: str
    actual_count: int | None = None


class ReferenceIntelligenceContractError(ValueError):
    """Raised when a reference-intelligence transport cannot be formed safely."""

    def __init__(
        self,
        message: str,
        *,
        field: str = "",
        rule: str = "",
        actual_type: str = "",
        actual_count: int | None = None,
        diagnostic: ReferenceValidationDiagnostic | None = None,
    ) -> None:
        super().__init__(message)
        self.field = field
        self.rule = rule
        self.actual_type = actual_type
        self.actual_count = actual_count
        self.diagnostic = diagnostic


_STRUCTURAL_VALIDATION_RULES = frozenset({
    "object", "array", "unknown_keys", "nonempty_text", "uuid", "version",
    "finite_number", "exact_count_3", "nonempty_array",
})
_ALLOW_SEMANTIC_WARNING = ContextVar("reference_allow_semantic_warning", default=False)


def reference_validation_repair_family(
    diagnostic: ReferenceValidationDiagnostic | None,
) -> str | None:
    """Return the one safe replacement family, never a generic retry class."""
    if diagnostic is None:
        return None
    path = diagnostic.validation_path
    if path.startswith("videoEvidence") or ".videoEvidence" in path:
        return "videoEvidence"
    if diagnostic.validation_rule in _STRUCTURAL_VALIDATION_RULES:
        return None
    if path.startswith("videoSummary"):
        return "videoSummary"
    if path.startswith("transcriptSegments"):
        return "transcriptSegments"
    if path.startswith("scenes"):
        return "scenes"
    if path.startswith("frameworkStages"):
        return "frameworkStages"
    return None


def reference_validation_is_semantic(diagnostic: ReferenceValidationDiagnostic | None) -> bool:
    return bool(diagnostic and diagnostic.validation_rule == "KOREAN_NARRATIVE_REQUIRED")


def _actual_type(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "BOOLEAN"
    if isinstance(value, dict):
        return "OBJECT"
    if isinstance(value, list):
        return "ARRAY"
    if isinstance(value, str):
        return "STRING"
    if isinstance(value, (int, float)):
        return "NUMBER"
    return "OTHER"


def _bounded_count(value: Any) -> int | None:
    if not isinstance(value, int):
        return None
    return max(0, min(1000, value))


def _contract_error(
    message: str,
    *,
    field: str,
    rule: str,
    value: Any = None,
    actual_count: int | None = None,
) -> ReferenceIntelligenceContractError:
    return ReferenceIntelligenceContractError(
        message,
        field=field,
        rule=rule,
        actual_type=_actual_type(value),
        actual_count=_bounded_count(actual_count),
    )


def _reference_validation_boundary(function):
    def wrapped(*args, **kwargs):
        token = _ALLOW_SEMANTIC_WARNING.set(bool(kwargs.get("allow_semantic_warnings", False)))
        try:
            return function(*args, **kwargs)
        except ReferenceIntelligenceContractError as exc:
            if exc.diagnostic is None:
                message = str(exc)
                if "must satisfy 0 <= startSec < endSec" in message:
                    exc.field, exc.rule = exc.field or "range", exc.rule or "range_within_duration"
                elif "stage bounds must match" in message:
                    exc.field, exc.rule = exc.field or "frameworkStages", exc.rule or "scene_bounds_match"
                elif "sceneIds must be contiguous" in message:
                    exc.field, exc.rule = exc.field or "frameworkStages", exc.rule or "scene_ids_contiguous"
                elif "must own every scene" in message:
                    exc.field, exc.rule = exc.field or "frameworkStages", exc.rule or "scene_ownership"
                elif "must be ordered" in message:
                    exc.field, exc.rule = exc.field or "reference_result", exc.rule or "ordered"
                exc.diagnostic = ReferenceValidationDiagnostic(
                    exc.field or "reference_result",
                    exc.rule or "UNLABELED_CONTRACT_BRANCH",
                    exc.rule or "LABELED_CONTRACT_METADATA_REQUIRED",
                    exc.actual_type or "UNSPECIFIED",
                    exc.actual_count,
                )
            raise
        finally:
            _ALLOW_SEMANTIC_WARNING.reset(token)
    return wrapped


def _require_dict(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _contract_error(f"{field} must be an object", field=field, rule="object", value=value)
    return value


def _reject_unknown_keys(value: dict[str, Any], allowed: Iterable[str], field: str) -> None:
    unknown = sorted(set(value).difference(allowed))
    if unknown:
        raise _contract_error(
            f"{field} contains unknown keys: {', '.join(unknown)}",
            field=field,
            rule="unknown_keys",
            value=unknown,
        )


def _require_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _contract_error(f"{field} must be a non-empty string", field=field, rule="nonempty_text", value=value)
    return value.strip()


def _require_korean_narrative(value: Any, field: str) -> str:
    text = _require_text(value, field)
    normalized = unicodedata.normalize("NFKC", text)
    if not re.search(r"[\uac00-\ud7a3]", normalized):
        if _ALLOW_SEMANTIC_WARNING.get():
            return normalized
        raise _contract_error(
            "reference narrative must contain Korean text",
            field=field,
            rule="KOREAN_NARRATIVE_REQUIRED",
            value=value,
        )
    return normalized


def _optional_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _private_thumbnail_storage_key(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ReferenceIntelligenceContractError("thumbnailStorageKey must be a string or null")
    return value.strip()


def _require_uuid(value: Any, field: str) -> str:
    text = _require_text(value, field)
    try:
        return str(UUID(text))
    except (ValueError, AttributeError) as exc:
        raise _contract_error(f"{field} must be a UUID", field=field, rule="uuid", value=value) from exc


def _finite_number(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise _contract_error(f"{field} must be finite", field=field, rule="finite_number", value=value)
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise _contract_error(f"{field} must be finite", field=field, rule="finite_number", value=value) from exc
    if not math.isfinite(number):
        raise _contract_error(f"{field} must be finite", field=field, rule="finite_number", value=value)
    return number


def _finite_decimal(value: Any, field: str) -> Decimal:
    if isinstance(value, bool):
        raise _contract_error(f"{field} must be finite", field=field, rule="finite_number", value=value)
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise _contract_error(f"{field} must be finite", field=field, rule="finite_number", value=value) from exc
    if not number.is_finite():
        raise _contract_error(f"{field} must be finite", field=field, rule="finite_number", value=value)
    return number


def require_canonical_duration_sec(value: Any) -> Decimal:
    if value is None or isinstance(value, (bool, str)):
        raise _contract_error("durationSec must be a JSON number", field="durationSec", rule="finite_number", value=value)
    duration = _finite_decimal(value, "durationSec")
    if duration <= 0 or duration > Decimal("180.000"):
        raise _contract_error("durationSec must be a positive canonical scale-three value <= 180.000", field="durationSec", rule="canonical_duration", value=value)
    try:
        canonical_duration = duration.quantize(Decimal("0.001"))
    except InvalidOperation as exc:
        raise _contract_error("durationSec must be a positive canonical scale-three value <= 180.000", field="durationSec", rule="canonical_duration", value=value) from exc
    if canonical_duration != duration:
        raise _contract_error("durationSec must be a positive canonical scale-three value <= 180.000", field="durationSec", rule="canonical_duration", value=value)
    return canonical_duration


def _strict_range(start: Any, end: Any, *, field: str, duration_sec: Decimal) -> tuple[float, float]:
    start_number = _finite_decimal(start, f"{field}.startSec")
    end_number = _finite_decimal(end, f"{field}.endSec")
    if start_number < 0 or not start_number < end_number or end_number > duration_sec:
        raise _contract_error(
            f"{field} must satisfy 0 <= startSec < endSec <= {duration_sec}",
            field=field,
            rule="range_within_duration",
            value={"startSec": start, "endSec": end},
        )
    return float(start_number), float(end_number)


def _canonical_bytes(payload: dict[str, Any]) -> int:
    return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _assert_size(payload: dict[str, Any], limit: int, label: str) -> dict[str, Any]:
    size = _canonical_bytes(payload)
    if size > limit:
        raise _contract_error(f"{label} exceeds {limit} canonical UTF-8 bytes: {size}", field="reference_result", rule="max_bytes", value=payload, actual_count=size)
    return payload


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _string_list(value: Any, field: str, *, allow_empty: bool = True) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ReferenceIntelligenceContractError(f"{field} must be an array")
    result = []
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise ReferenceIntelligenceContractError(f"{field}[{index}] must be a string")
        text = item.strip()
        if text or allow_empty:
            result.append(text)
    return result


def _source_metadata(source: dict[str, Any]) -> dict[str, Any]:
    platform = _require_text(source.get("platform"), "source.platform").upper()
    if platform not in REFERENCE_PLATFORMS:
        raise ReferenceIntelligenceContractError(f"unsupported source.platform: {platform}")
    duration = _finite_number(source.get("durationSec"), "source.durationSec")
    if duration < 0 or duration > MAX_REFERENCE_DURATION_SEC:
        raise ReferenceIntelligenceContractError("source.durationSec must be between 0 and 180")
    return {
        "originalUrl": _require_text(source.get("originalUrl"), "source.originalUrl"),
        "platform": platform,
        "platformVideoId": _require_text(source.get("platformVideoId"), "source.platformVideoId"),
        "durationSec": duration,
    }


def _timecode(value: dict[str, Any], field: str, *, duration_sec: float) -> dict[str, Any]:
    item = _require_dict(value, field)
    start = _finite_number(item.get("startTimeSec"), f"{field}.startTimeSec")
    end = _finite_number(item.get("endTimeSec"), f"{field}.endTimeSec")
    if start < 0 or end <= start or end > duration_sec:
        raise ReferenceIntelligenceContractError(f"{field} has an invalid ordered range")
    return start, end


def _validate_ranges(items: list[dict[str, Any]], field: str, *, duration_sec: float) -> None:
    previous_end = 0.0
    for index, item in enumerate(items):
        start, end = _timecode(item, f"{field}[{index}]", duration_sec=duration_sec)
        if index and start < previous_end:
            raise ReferenceIntelligenceContractError(f"{field} must be ordered and non-overlapping")
        previous_end = end


def _quote(value: Any, field: str) -> dict[str, str] | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        text = value.strip()
    elif isinstance(value, dict):
        text = _optional_text(value.get("text"))
    else:
        raise ReferenceIntelligenceContractError(f"{field} must be a string or object")
    if not text:
        return None
    if len(text.encode("utf-8")) > MAX_QUOTE_BYTES:
        raise ReferenceIntelligenceContractError(f"{field}.text exceeds {MAX_QUOTE_BYTES} UTF-8 bytes")
    return {"text": text}


def _summary_lines(stored: dict[str, Any], raw: dict[str, Any]) -> list[str]:
    existing = stored.get("summary3Lines") or raw.get("summary3Lines")
    if existing is not None:
        lines = _string_list(existing, "summary3Lines", allow_empty=False)
        if len(lines) != 3:
            raise ReferenceIntelligenceContractError("summary3Lines must contain exactly three strings")
        return lines
    evidence = raw.get("analysis_evidence_summary") or {}
    candidates = [
        stored.get("hookSummary"),
        stored.get("persuasionStructureSummary"),
        stored.get("targetAudienceGuess"),
        evidence.get("headline") if isinstance(evidence, dict) else None,
    ]
    lines = [str(value).strip() for value in candidates if isinstance(value, str) and value.strip()]
    if len(lines) < 3:
        raise ReferenceIntelligenceContractError("stored structured result cannot provide summary3Lines")
    return lines[:3]


def _raw_tabs(stored: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    raw = stored.get("analysisRawPayload")
    raw = raw if isinstance(raw, dict) else {}
    tabs = raw.get("normalized_analysis_tabs")
    if not isinstance(tabs, dict):
        tabs = stored.get("normalizedAnalysisTabs")
    if not isinstance(tabs, dict):
        tabs = {}
    return raw, tabs


def _scene_list(raw: dict[str, Any], tabs: dict[str, Any]) -> list[dict[str, Any]]:
    structure = tabs.get("structure") if isinstance(tabs.get("structure"), dict) else {}
    scenes = structure.get("scenes")
    if not isinstance(scenes, list):
        breakdown = raw.get("benchmark_breakdown")
        scenes = breakdown.get("scenes") if isinstance(breakdown, dict) else []
    if not isinstance(scenes, list) or not scenes:
        raise ReferenceIntelligenceContractError("stored structured result has no timeline scenes")
    return [item for item in scenes if isinstance(item, dict)]


def _scene_range(scene: dict[str, Any], index: int, duration_sec: float) -> tuple[float, float]:
    start = scene.get("start_time_sec", scene.get("startTimeSec"))
    end = scene.get("end_time_sec", scene.get("endTimeSec"))
    if start is None or end is None:
        time_range = str(scene.get("time_range") or scene.get("timeRange") or "")
        values = re.findall(r"\d+(?:\.\d+)?", time_range)
        if len(values) >= 2:
            start, end = values[-2:]
    if start is None or end is None:
        raise ReferenceIntelligenceContractError(f"timeline scene {index} has no timecode")
    start_number = _finite_number(start, f"timeline[{index}].startTimeSec")
    end_number = _finite_number(end, f"timeline[{index}].endTimeSec")
    if start_number < 0 or end_number <= start_number or end_number > duration_sec:
        raise ReferenceIntelligenceContractError(f"timeline scene {index} has an invalid timecode")
    return start_number, end_number


def _timeline(scenes: list[dict[str, Any]], duration_sec: float) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, scene in enumerate(scenes):
        start, end = _scene_range(scene, index, duration_sec)
        scene_number = scene.get("scene_number", scene.get("sceneNumber", index + 1))
        moment_id = _require_text(scene.get("momentId") or f"scene-{scene_number}", f"timeline[{index}].momentId")
        summary = _require_text(
            scene.get("summary") or scene.get("visual_summary") or scene.get("scene_point") or scene.get("why_it_works"),
            f"timeline[{index}].summary",
        )
        role = _require_text(scene.get("role") or scene.get("scene_role") or "", f"timeline[{index}].role")
        result.append({
            "momentId": moment_id,
            "startTimeSec": start,
            "endTimeSec": end,
            "summary": summary,
            "role": role,
        })
    _validate_ranges(result, "timeline", duration_sec=duration_sec)
    return result


def _observed_values(scene: dict[str, Any], keys: Iterable[str]) -> list[str]:
    values: list[str] = []
    for key in keys:
        value = scene.get(key)
        if isinstance(value, list):
            values.extend(str(item).strip() for item in value if str(item).strip())
        elif isinstance(value, str) and value.strip():
            values.append(value.strip())
    return list(dict.fromkeys(values))


def _techniques(scene: dict[str, Any], existing: Any = None) -> dict[str, list[str]]:
    if isinstance(existing, dict):
        return {
            "shooting": _string_list(existing.get("shooting"), "techniques.shooting"),
            "editing": _string_list(existing.get("editing"), "techniques.editing"),
            "captions": _string_list(existing.get("captions"), "techniques.captions"),
            "sound": _string_list(existing.get("sound"), "techniques.sound"),
        }
    return {
        "shooting": _observed_values(scene, ("camera_language", "cameraLanguage", "visual_summary")),
        "editing": _observed_values(scene, ("transition_type", "transitionType", "editing_takeaway")),
        "captions": _observed_values(scene, ("subtitle_summary", "subtitleSummary", "on_screen_text")),
        "sound": _observed_values(scene, ("narration_excerpt", "narrationExcerpt", "scene_transcript")),
    }


def _important_moment(
    item: dict[str, Any],
    *,
    fallback: dict[str, Any],
    index: int,
    duration_sec: float,
) -> dict[str, Any]:
    source = {**fallback, **item}
    start, end = _scene_range(source, index, duration_sec)
    moment_id = _require_text(source.get("momentId") or f"important-{index + 1}", "importantMoments.momentId")
    meaning = _require_text(
        source.get("meaning") or source.get("scene_point") or source.get("why_it_works") or source.get("summary"),
        "importantMoments.meaning",
    )
    quote = _quote(source.get("quote") or source.get("narration_excerpt") or source.get("narrationExcerpt"), "importantMoments.quote")
    return {
        "momentId": moment_id,
        "startTimeSec": start,
        "endTimeSec": end,
        "quote": quote,
        "meaning": meaning,
    }


def _metric_explanations(raw: dict[str, Any], tabs: dict[str, Any], existing: Any = None) -> list[dict[str, Any]]:
    if isinstance(existing, list):
        result = []
        for index, item in enumerate(existing):
            obj = _require_dict(item, f"metricExplanations[{index}]")
            value = _finite_number(obj.get("value"), f"metricExplanations[{index}].value")
            result.append({
                "value": value,
                "unit": _require_text(obj.get("unit"), f"metricExplanations[{index}].unit"),
                "meaning": _require_text(obj.get("meaning"), f"metricExplanations[{index}].meaning"),
            })
        return result
    metrics = raw.get("scene_pacing_metrics")
    if not isinstance(metrics, dict):
        structure = tabs.get("structure") if isinstance(tabs.get("structure"), dict) else {}
        metrics = structure.get("pacingMetrics") if isinstance(structure.get("pacingMetrics"), dict) else {}
    units = {
        "avg_cut_duration_sec": "seconds",
        "avgCutDurationSec": "seconds",
        "cut_density_per_10_sec": "cuts/10s",
        "cutDensityPer10Sec": "cuts/10s",
        "cut_count": "cuts",
        "cutCount": "cuts",
        "duration_sec": "seconds",
        "durationSec": "seconds",
    }
    result = []
    for key, value in metrics.items():
        if key in {"basis", "pace_label", "paceLabel"} or not isinstance(value, (int, float)):
            continue
        if not math.isfinite(float(value)):
            continue
        result.append({
            "value": float(value),
            "unit": units.get(key, "value"),
            "meaning": key,
        })
    return result


def _style(stored: dict[str, Any], raw: dict[str, Any], tabs: dict[str, Any]) -> dict[str, list[str]]:
    existing = stored.get("style") or raw.get("style")
    if isinstance(existing, dict):
        return {key: _string_list(existing.get(key), f"style.{key}") for key in ("visual", "editing", "captions", "sound", "delivery")}
    profile = stored.get("benchmarkProfile") if isinstance(stored.get("benchmarkProfile"), dict) else {}
    dna = stored.get("benchmarkDna") if isinstance(stored.get("benchmarkDna"), dict) else {}
    raw_evidence = raw.get("analysis_evidence_summary") if isinstance(raw.get("analysis_evidence_summary"), dict) else {}
    return {
        "visual": _observed_values({**profile, **raw_evidence}, ("visual_style", "visualStyle", "visual_summary")),
        "editing": _observed_values({**profile, **raw_evidence}, ("editing_style", "editingStyle", "edit_pace")),
        "captions": _observed_values({**profile, **raw_evidence}, ("subtitle_style_summary", "subtitleStyleSummary", "subtitle_summary")),
        "sound": _observed_values({**profile, **raw_evidence}, ("audio_style_guess", "audioStyle", "narration_style_summary")),
        "delivery": _observed_values({**profile, **dna}, ("delivery_style", "deliveryStyle", "narration_style_summary", "cta_style")),
    }


def _lenses(stored: dict[str, Any], raw: dict[str, Any]) -> list[dict[str, Any]]:
    existing = stored.get("lenses") or raw.get("lenses") or raw.get("analysis_lenses")
    if existing is None:
        return []
    if not isinstance(existing, list):
        raise ReferenceIntelligenceContractError("lenses must be an array")
    result = []
    for index, item in enumerate(existing):
        obj = _require_dict(item, f"lenses[{index}]")
        result.append({
            "lensId": _require_text(obj.get("lensId") or obj.get("id") or f"lens-{index + 1}", f"lenses[{index}].lensId"),
            "label": _require_text(obj.get("label") or obj.get("title"), f"lenses[{index}].label"),
            "summary": _require_text(obj.get("summary") or obj.get("meaning"), f"lenses[{index}].summary"),
        })
    return result


def _framework_steps(
    stored: dict[str, Any],
    raw: dict[str, Any],
    tabs: dict[str, Any],
    scenes: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
    duration_sec: float,
) -> list[dict[str, Any]]:
    structure = tabs.get("structure") if isinstance(tabs.get("structure"), dict) else {}
    source_steps = stored.get("frameworkSteps") or raw.get("frameworkSteps") or structure.get("frameworkSteps")
    source_steps = source_steps if isinstance(source_steps, list) and source_steps else None
    if source_steps is None:
        source_steps = structure.get("storySegments")
    if not isinstance(source_steps, list) or not source_steps:
        source_steps = [
            {
                "stepId": item["momentId"],
                "title": item["role"],
                "summary": item["summary"],
                "primaryRole": item["role"],
                "scenes": [item],
                "_sourceScene": scenes[index],
            }
            for index, item in enumerate(timeline)
        ]
    scene_by_id = {item["momentId"]: item for item in timeline}
    result = []
    for index, raw_step in enumerate(source_steps):
        step = _require_dict(raw_step, f"frameworkSteps[{index}]")
        references = step.get("scenes") or step.get("importantMoments") or step.get("sceneIds") or []
        if not isinstance(references, list):
            references = []
        fallback_scene = timeline[min(index, len(timeline) - 1)]
        raw_fallback_scene = step.get("_sourceScene") if isinstance(step.get("_sourceScene"), dict) else scenes[min(index, len(scenes) - 1)]
        moments: list[dict[str, Any]] = []
        for moment_index, reference in enumerate(references):
            if isinstance(reference, str) and reference in scene_by_id:
                moments.append(_important_moment(scene_by_id[reference], fallback=fallback_scene, index=moment_index, duration_sec=duration_sec))
            elif isinstance(reference, dict):
                moments.append(_important_moment(reference, fallback=fallback_scene, index=moment_index, duration_sec=duration_sec))
        if not moments:
            moments = [_important_moment(raw_fallback_scene, fallback=raw_fallback_scene, index=0, duration_sec=duration_sec)]
        step_id = _require_text(step.get("stepId") or step.get("id") or f"framework-{index + 1}", f"frameworkSteps[{index}].stepId")
        title = _require_text(step.get("title") or step.get("name") or step.get("role") or fallback_scene["role"], f"frameworkSteps[{index}].title")
        summary = _require_text(step.get("summary") or step.get("meaning") or fallback_scene["summary"], f"frameworkSteps[{index}].summary")
        existing_techniques = step.get("techniques")
        techniques = _techniques(step, existing_techniques)
        if not any(techniques.values()):
            techniques = _techniques(raw_fallback_scene)
        result.append({
            "stepId": step_id,
            "title": title,
            "primaryRole": _require_text(step.get("primaryRole") or step.get("role") or fallback_scene["role"], f"frameworkSteps[{index}].primaryRole"),
            "secondaryRoles": _string_list(step.get("secondaryRoles"), f"frameworkSteps[{index}].secondaryRoles"),
            "summary": summary,
            "importantMoments": moments,
            "techniques": techniques,
            "metricExplanations": _metric_explanations(raw, tabs, step.get("metricExplanations")),
        })
    quote_count = sum(1 for step in result for moment in step["importantMoments"] if moment.get("quote"))
    if quote_count > MAX_QUOTE_COUNT:
        raise ReferenceIntelligenceContractError("quote count exceeds 100")
    return result


def build_reference_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    request = _require_dict(payload, "reference metadata payload")
    source = _source_metadata(request)
    result = {
        "schemaVersion": REFERENCE_METADATA_VERSION,
        "sourceId": _require_uuid(request.get("sourceId"), "sourceId"),
        **source,
    }
    return _assert_size(result, REFERENCE_RESULT_MAX_BYTES, "reference metadata payload")


def build_individual_reference_result(
    stored_result: dict[str, Any],
    *,
    reference_analysis_id: str,
    source_id: str,
    source: dict[str, Any],
    generated_at: str | None = None,
) -> dict[str, Any]:
    stored = _require_dict(stored_result, "stored individual result")
    if stored.get("schemaVersion") == INDIVIDUAL_REFERENCE_RESULT_VERSION:
        result = deepcopy(stored)
        result["referenceAnalysisId"] = _require_uuid(reference_analysis_id, "referenceAnalysisId")
        result["sourceId"] = _require_uuid(source_id, "sourceId")
        result["source"] = _source_metadata(source)
        if "thumbnailStorageKey" in result:
            result["thumbnailStorageKey"] = _private_thumbnail_storage_key(result["thumbnailStorageKey"])
        return _assert_size(result, REFERENCE_RESULT_MAX_BYTES, "IndividualReferenceResult")
    raw, tabs = _raw_tabs(stored)
    normalized_source = _source_metadata(source)
    timeline = _timeline(_scene_list(raw, tabs), normalized_source["durationSec"])
    result = {
        "schemaVersion": INDIVIDUAL_REFERENCE_RESULT_VERSION,
        "referenceAnalysisId": _require_uuid(reference_analysis_id, "referenceAnalysisId"),
        "sourceId": _require_uuid(source_id, "sourceId"),
        "source": normalized_source,
        "summary3Lines": _summary_lines(stored, raw),
        "timeline": timeline,
        "frameworkSteps": _framework_steps(stored, raw, tabs, _scene_list(raw, tabs), timeline, normalized_source["durationSec"]),
        "style": _style(stored, raw, tabs),
        "lenses": _lenses(stored, raw),
        "generatedAt": generated_at or _now_iso(),
    }
    if "thumbnailStorageKey" in stored:
        result["thumbnailStorageKey"] = _private_thumbnail_storage_key(stored["thumbnailStorageKey"])
    return _assert_size(result, REFERENCE_RESULT_MAX_BYTES, "IndividualReferenceResult")


@_reference_validation_boundary
def build_reference_analysis_result(
    stored_result: dict[str, Any],
    *,
    reference_analysis_id: str,
    source_id: str,
    duration_sec: Decimal,
    allow_semantic_warnings: bool = False,
) -> dict[str, Any]:
    """Validate and canonicalize the closed V2 single-call reference result."""
    value = _require_dict(stored_result, "reference analysis result")
    _reject_unknown_keys(value, REFERENCE_RESULT_FIELDS, "reference analysis result")
    if value.get("schemaVersion") != REFERENCE_ANALYSIS_RESULT_VERSION:
        raise _contract_error(
            "reference analysis schemaVersion is invalid",
            field="schemaVersion",
            rule="version",
            value=value.get("schemaVersion"),
        )
    _require_uuid(reference_analysis_id, "referenceAnalysisId")
    _require_uuid(source_id, "sourceId")
    canonical_duration = require_canonical_duration_sec(duration_sec)

    summary = _require_dict(value.get("videoSummary"), "videoSummary")
    _reject_unknown_keys(summary, ("content", "flow", "threeLineSummary"), "videoSummary")
    lines = summary.get("threeLineSummary")
    if not isinstance(lines, list) or len(lines) != 3 or any(not isinstance(item, str) or not item.strip() for item in lines):
        raise _contract_error(
            "videoSummary.threeLineSummary must contain exactly 3 nonblank strings",
            field="videoSummary.threeLineSummary",
            rule="exact_count_3",
            value=lines,
            actual_count=len(lines) if isinstance(lines, list) else None,
        )
    normalized_summary_lines = [
        _require_korean_narrative(item, f"videoSummary.threeLineSummary[{index}]")
        for index, item in enumerate(lines)
    ]

    transcript = _canonical_transcript_segments(value.get("transcriptSegments"), duration_sec=canonical_duration)
    transcript_ids = {item["id"] for item in transcript}
    scenes = _canonical_scenes(value.get("scenes"), duration_sec=canonical_duration)
    scene_ids = {item["id"] for item in scenes}
    scene_index = {item["id"]: index for index, item in enumerate(scenes)}

    stages = value.get("frameworkStages")
    if not isinstance(stages, list) or not stages:
        raise _contract_error("frameworkStages must be a non-empty array", field="frameworkStages", rule="nonempty_array", value=stages, actual_count=len(stages) if isinstance(stages, list) else None)
    seen_stage_ids: set[str] = set()
    owned_scene_ids: list[str] = []
    normalized_stages: list[dict[str, Any]] = []
    previous_stage_start = -1.0
    for index, raw_stage in enumerate(stages):
        stage = _require_dict(raw_stage, f"frameworkStages[{index}]")
        _reject_unknown_keys(stage, REFERENCE_STAGE_FIELDS, f"frameworkStages[{index}]")
        stage_id = _require_text(stage.get("id"), f"frameworkStages[{index}].id")
        if stage_id in seen_stage_ids:
            raise _contract_error("framework stage ids must be unique", field=f"frameworkStages[{index}].id", rule="unique", value=stage_id)
        seen_stage_ids.add(stage_id)
        start, end = _strict_range(
            stage.get("startSec"), stage.get("endSec"),
            field=f"frameworkStages[{index}]", duration_sec=canonical_duration,
        )
        if start < previous_stage_start:
            raise _contract_error("framework stages must be ordered", field=f"frameworkStages[{index}].startSec", rule="ordered", value=start)
        previous_stage_start = start
        stage_scene_ids = _strict_string_list(
            stage.get("sceneIds"), f"frameworkStages[{index}].sceneIds", require_nonempty=True
        )
        if any(scene_id not in scene_ids for scene_id in stage_scene_ids):
            raise _contract_error("framework stage references an unknown scene", field=f"frameworkStages[{index}].sceneIds", rule="known_scene_reference", value=stage_scene_ids)
        stage_indices = [scene_index[scene_id] for scene_id in stage_scene_ids]
        if stage_indices != list(range(stage_indices[0], stage_indices[-1] + 1)):
            raise _contract_error("framework stage sceneIds must be contiguous and ordered", field=f"frameworkStages[{index}].sceneIds", rule="contiguous_ordered", value=stage_scene_ids)
        first_scene = scenes[stage_indices[0]]
        last_scene = scenes[stage_indices[-1]]
        start = first_scene["startSec"]
        end = last_scene["endSec"]
        transcript_segment_ids = _strict_string_list(
            stage.get("transcriptSegmentIds"), f"frameworkStages[{index}].transcriptSegmentIds"
        )
        if any(segment_id not in transcript_ids for segment_id in transcript_segment_ids):
            raise _contract_error("framework stage references an unknown transcript segment", field=f"frameworkStages[{index}].transcriptSegmentIds", rule="known_transcript_reference", value=transcript_segment_ids)
        owned_scene_ids.extend(stage_scene_ids)
        normalized_stages.append({
            "id": stage_id,
            "name": _require_korean_narrative(stage.get("name"), f"frameworkStages[{index}].name"),
            "startSec": start,
            "endSec": end,
            "role": _require_text(stage.get("role"), f"frameworkStages[{index}].role"),
            "contentSummary": _require_korean_narrative(stage.get("contentSummary"), f"frameworkStages[{index}].contentSummary"),
            "sceneIds": stage_scene_ids,
            "transcriptSegmentIds": transcript_segment_ids,
            "integratedInterpretation": _require_korean_narrative(stage.get("integratedInterpretation"), f"frameworkStages[{index}].integratedInterpretation"),
            "videoEvidence": _canonical_video_evidence(stage.get("videoEvidence"), f"frameworkStages[{index}].videoEvidence", reference_analysis_id, stage_id, start, end, canonical_duration),
        })
    if owned_scene_ids != [scene["id"] for scene in scenes]:
        raise _contract_error("framework stages must own every scene exactly once in source order", field="frameworkStages", rule="scene_ownership", value=owned_scene_ids, actual_count=len(owned_scene_ids))

    result = {
        "schemaVersion": REFERENCE_ANALYSIS_RESULT_VERSION,
        "videoSummary": {
            "content": _require_korean_narrative(summary.get("content"), "videoSummary.content"),
            "flow": _require_korean_narrative(summary.get("flow"), "videoSummary.flow"),
            "threeLineSummary": normalized_summary_lines,
        },
        "transcriptSegments": transcript,
        "scenes": scenes,
        "frameworkStages": normalized_stages,
    }
    return _assert_size(result, REFERENCE_RESULT_MAX_BYTES, "ReferenceAnalysisResult")


def _canonical_video_evidence(value: Any, field: str, analysis_id: str, stage_id: str, stage_start: Decimal, stage_end: Decimal, duration: Decimal) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise _contract_error("videoEvidence must be a non-empty array", field=field, rule="nonempty_array", value=value, actual_count=len(value) if isinstance(value, list) else None)
    result = []
    for index, raw in enumerate(value):
        item_field = f"{field}[{index}]"
        item = _require_dict(raw, item_field)
        _reject_unknown_keys(item, ("referenceAnalysisId", "frameworkStageId", "startSec", "endSec", "observation"), item_field)
        # Provider IDs are descriptive duplicates of the owning canonical context.
        start, end = _strict_range(item.get("startSec"), item.get("endSec"), field=item_field, duration_sec=duration)
        if start < stage_start or end > stage_end:
            raise _contract_error("videoEvidence range must be inside stage", field=item_field, rule="within_stage", value={"startSec": item.get("startSec"), "endSec": item.get("endSec")})
        result.append({"referenceAnalysisId": analysis_id, "frameworkStageId": stage_id, "startSec": start, "endSec": end, "observation": _require_korean_narrative(item.get("observation"), f"{item_field}.observation")})
    return result


def _strict_string_list(value: Any, field: str, *, require_nonempty: bool = False) -> list[str]:
    if not isinstance(value, list):
        raise _contract_error(f"{field} must be an array", field=field, rule="array", value=value)
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or (require_nonempty and not item.strip()):
            raise _contract_error(f"{field}[{index}] must be a non-empty string", field=f"{field}[{index}]", rule="nonempty_text", value=item)
        result.append(item.strip())
    return result


def _canonical_scenes(value: Any, *, duration_sec: Decimal) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise _contract_error("scenes must be a non-empty array", field="scenes", rule="nonempty_array", value=value, actual_count=len(value) if isinstance(value, list) else None)
    result: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, raw_scene in enumerate(value):
        scene = _require_dict(raw_scene, f"scenes[{index}]")
        _reject_unknown_keys(scene, REFERENCE_SCENE_FIELDS, f"scenes[{index}]")
        scene_id = _require_text(scene.get("id"), f"scenes[{index}].id")
        if scene_id in seen_ids:
            raise _contract_error("scene ids must be unique", field=f"scenes[{index}].id", rule="unique", value=scene_id)
        seen_ids.add(scene_id)
        start, end = _strict_range(
            scene.get("startSec"), scene.get("endSec"),
            field=f"scenes[{index}]", duration_sec=duration_sec,
        )
        result.append({
            "id": scene_id,
            "startSec": start,
            "endSec": end,
            "subject": _require_korean_narrative(scene.get("subject"), f"scenes[{index}].subject"),
            "action": _require_korean_narrative(scene.get("action"), f"scenes[{index}].action"),
            "camera": _require_korean_narrative(scene.get("camera"), f"scenes[{index}].camera"),
            "framing": _require_korean_narrative(scene.get("framing"), f"scenes[{index}].framing"),
            "composition": _require_korean_narrative(scene.get("composition"), f"scenes[{index}].composition"),
            "captionSignals": _strict_string_list(scene.get("captionSignals"), f"scenes[{index}].captionSignals"),
            "audioSignals": [
                _require_korean_narrative(item, f"scenes[{index}].audioSignals[{audio_index}]")
                for audio_index, item in enumerate(
                    _strict_string_list(scene.get("audioSignals"), f"scenes[{index}].audioSignals")
                )
            ],
            "visibleContent": _require_korean_narrative(scene.get("visibleContent"), f"scenes[{index}].visibleContent"),
            "narrativeFunction": _require_korean_narrative(scene.get("narrativeFunction"), f"scenes[{index}].narrativeFunction"),
        })
    if result[0]["startSec"] != 0.0:
        raise _contract_error("scenes must start at 0", field="scenes[0].startSec", rule="starts_at_zero", value=result[0]["startSec"])
    if result[-1]["endSec"] != float(duration_sec):
        raise _contract_error("scenes must end at durationSec", field=f"scenes[{len(result) - 1}].endSec", rule="ends_at_duration", value=result[-1]["endSec"])
    for index in range(len(result) - 1):
        if result[index]["endSec"] != result[index + 1]["startSec"]:
            raise _contract_error("scenes must be contiguous with no gaps or overlaps", field=f"scenes[{index + 1}].startSec", rule="contiguous", value=result[index + 1]["startSec"])
    return result


def _canonical_transcript_segments(value: Any, *, duration_sec: Decimal) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise _contract_error("transcriptSegments must be an array", field="transcriptSegments", rule="array", value=value)
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    previous_start = -1.0
    for index, raw_segment in enumerate(value):
        segment = _require_dict(raw_segment, f"transcriptSegments[{index}]")
        _reject_unknown_keys(segment, ("id", "startSec", "endSec", "text"), f"transcriptSegments[{index}]")
        segment_id = _require_text(segment.get("id"), f"transcriptSegments[{index}].id")
        if segment_id in seen:
            raise _contract_error("transcript segment ids must be unique", field=f"transcriptSegments[{index}].id", rule="unique", value=segment_id)
        start = _finite_decimal(segment.get("startSec"), f"transcriptSegments[{index}].startSec")
        end = min(_finite_decimal(segment.get("endSec"), f"transcriptSegments[{index}].endSec"), duration_sec)
        if start < 0 or not start < end:
            raise _contract_error("transcript segment must have an ordered in-duration range", field=f"transcriptSegments[{index}]", rule="ordered_range", value=segment)
        start, end = float(start), float(end)
        if start < previous_start or end < start:
            raise _contract_error("transcript segments must be ordered", field=f"transcriptSegments[{index}].startSec", rule="ordered", value=start)
        text = segment.get("text")
        if not isinstance(text, str):
            raise _contract_error(f"transcriptSegments[{index}].text must be a string", field=f"transcriptSegments[{index}].text", rule="nonempty_text", value=text)
        seen.add(segment_id)
        previous_start = start
        result.append({"id": segment_id, "startSec": start, "endSec": end, "text": text})
    return result


def _canonical_style(
    value: Any,
    field: str,
    *,
    duration_sec: Decimal,
    scene_ids: set[str],
) -> dict[str, list[dict[str, Any]]]:
    style = _require_dict(value, field)
    _reject_unknown_keys(style, REFERENCE_STYLE_CATEGORIES, field)
    return {
        key: _canonical_observations(
            style.get(key),
            f"{field}.{key}",
            duration_sec=duration_sec,
            scene_ids=scene_ids,
        )
        for key in REFERENCE_STYLE_CATEGORIES
    }


def _canonical_observations(
    value: Any,
    field: str,
    *,
    duration_sec: Decimal,
    scene_ids: set[str],
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ReferenceIntelligenceContractError(f"{field} must be an array")
    result = []
    for index, raw_observation in enumerate(value):
        observation = _require_dict(raw_observation, f"{field}[{index}]")
        _reject_unknown_keys(
            observation,
            ("startSec", "endSec", "sceneIds", "choice", "pattern", "effect", "role", "intensity"),
            f"{field}[{index}]",
        )
        intensity = _require_text(observation.get("intensity"), f"{field}[{index}].intensity").lower()
        if intensity not in {"low", "medium", "high"}:
            raise ReferenceIntelligenceContractError(f"{field}[{index}].intensity is invalid")
        start, end = _strict_range(
            observation.get("startSec"), observation.get("endSec"),
            field=f"{field}[{index}]", duration_sec=duration_sec,
        )
        observation_scene_ids = _strict_string_list(
            observation.get("sceneIds"), f"{field}[{index}].sceneIds", require_nonempty=True
        )
        if any(scene_id not in scene_ids for scene_id in observation_scene_ids):
            raise ReferenceIntelligenceContractError(f"{field}[{index}] references an unknown scene")
        result.append({
            "startSec": start,
            "endSec": end,
            "sceneIds": observation_scene_ids,
            "choice": _require_text(observation.get("choice"), f"{field}[{index}].choice"),
            "pattern": _require_text(observation.get("pattern"), f"{field}[{index}].pattern"),
            "effect": _require_text(observation.get("effect"), f"{field}[{index}].effect"),
            "role": _require_text(observation.get("role"), f"{field}[{index}].role"),
            "intensity": intensity,
        })
    return result


def _plan_count(plan: Any) -> int:
    normalized = _require_text(plan, "plan").upper()
    if normalized not in COMMON_PLAN_NAMES:
        raise ReferenceIntelligenceContractError("plan must be Beta or Pro")
    return COMMON_PLAN_NAMES[normalized]


def _framework_tree(result: dict[str, Any]) -> list[dict[str, Any]]:
    tree = []
    scenes_by_id = {scene["id"]: scene for scene in result.get("scenes") or []}
    for stage in result.get("frameworkStages") or []:
        important_moments = []
        for scene_id in stage.get("sceneIds") or []:
            scene = scenes_by_id[scene_id]
            important_moments.append({
                "momentId": scene["id"],
                "startTimeSec": scene["startSec"],
                "endTimeSec": scene["endSec"],
                "quote": None,
                "meaning": scene["narrativeFunction"],
            })
        techniques = {
            category: [
                {
                    "choice": observation["choice"],
                    "pattern": observation["pattern"],
                    "effect": observation["effect"],
                    "role": observation["role"],
                    "intensity": observation["intensity"],
                    "sceneIds": observation["sceneIds"],
                }
                for observation in stage.get("style", {}).get(category, [])
            ]
            for category in REFERENCE_STYLE_CATEGORIES
        }
        tree.append({
            "nodeId": stage["id"],
            "title": stage["name"],
            "role": stage["role"],
            "summary": stage["contentSummary"],
            "importantMoments": important_moments,
            "techniques": techniques,
            "children": [],
        })
    return tree


def _common_input_evidence(individual_results: list[dict[str, Any]]) -> tuple[list[str], dict[tuple[str, str, Decimal, Decimal, str], str]]:
    """Return ordered sources and the only V3 evidence tuples a Common result may cite."""
    if not 2 <= len(individual_results) <= MAX_COMMON_REFERENCE_COUNT:
        raise ReferenceIntelligenceContractError("common analysis requires between 2 and 5 completed V3 results")
    source_ids: list[str] = []
    analysis_ids: set[str] = set()
    evidence: dict[tuple[str, str, Decimal, Decimal, str], str] = {}
    for index, candidate in enumerate(individual_results):
        envelope = _require_dict(candidate, f"individualResults[{index}]")
        if envelope.get("schemaVersion") != "reference-analysis-activity-result.v3":
            raise _contract_error("Common input must be a completed V3 activity result", field=f"individualResults[{index}].schemaVersion", rule="version", value=envelope.get("schemaVersion"))
        if envelope.get("contractVersion") != REFERENCE_ANALYSIS_RESULT_VERSION:
            raise _contract_error("Common input contractVersion must be reference_analysis.v3", field=f"individualResults[{index}].contractVersion", rule="version", value=envelope.get("contractVersion"))
        source_id = _require_uuid(envelope.get("sourceId"), f"individualResults[{index}].sourceId")
        analysis_id = _require_uuid(envelope.get("referenceAnalysisId"), f"individualResults[{index}].referenceAnalysisId")
        result = _require_dict(envelope.get("result"), f"individualResults[{index}].result")
        if result.get("schemaVersion") != REFERENCE_ANALYSIS_RESULT_VERSION:
            raise _contract_error("Common input result must be reference_analysis.v3", field=f"individualResults[{index}].result.schemaVersion", rule="version", value=result.get("schemaVersion"))
        if source_id in source_ids or analysis_id in analysis_ids:
            raise _contract_error("Common input source and analysis identities must be unique", field=f"individualResults[{index}]", rule="unique_id", value=envelope)
        source_ids.append(source_id)
        analysis_ids.add(analysis_id)
        stages = result.get("frameworkStages")
        if not isinstance(stages, list):
            raise _contract_error("Common input frameworkStages must be an array", field=f"individualResults[{index}].result.frameworkStages", rule="array", value=stages)
        for stage_index, stage_value in enumerate(stages):
            stage = _require_dict(stage_value, f"individualResults[{index}].result.frameworkStages[{stage_index}]")
            stage_id = _require_text(stage.get("id"), f"individualResults[{index}].result.frameworkStages[{stage_index}].id")
            stage_evidence = stage.get("videoEvidence")
            if not isinstance(stage_evidence, list) or not stage_evidence:
                raise _contract_error("Common input requires non-empty videoEvidence", field=f"individualResults[{index}].result.frameworkStages[{stage_index}].videoEvidence", rule="nonempty_array", value=stage_evidence)
            for evidence_index, evidence_value in enumerate(stage_evidence):
                item = _require_dict(evidence_value, f"individualResults[{index}].result.frameworkStages[{stage_index}].videoEvidence[{evidence_index}]")
                _reject_unknown_keys(item, ("referenceAnalysisId", "frameworkStageId", "startSec", "endSec", "observation"), "videoEvidence")
                if _require_uuid(item.get("referenceAnalysisId"), "videoEvidence.referenceAnalysisId") != analysis_id or _require_text(item.get("frameworkStageId"), "videoEvidence.frameworkStageId") != stage_id:
                    raise ReferenceIntelligenceContractError("Common input videoEvidence identity does not match its stage")
                start = _finite_decimal(item.get("startSec"), "videoEvidence.startSec")
                end = _finite_decimal(item.get("endSec"), "videoEvidence.endSec")
                if start < 0 or end < start:
                    raise ReferenceIntelligenceContractError("videoEvidence must satisfy 0 <= startSec <= endSec")
                observation = _require_text(item.get("observation"), "videoEvidence.observation")
                digest = hashlib.sha256(observation.encode("utf-8")).hexdigest()
                key = (analysis_id, stage_id, start, end, digest)
                if key in evidence:
                    raise ReferenceIntelligenceContractError("Common input videoEvidence tuples must be unique")
                evidence[key] = observation
    return source_ids, evidence


def build_common_evidence_catalog(individual_results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Assign stable in-memory IDs to the only V3 evidence a Common result may cite."""
    _, permitted_evidence = _common_input_evidence(individual_results)
    catalog: dict[str, dict[str, Any]] = {}
    for index, ((analysis_id, stage_id, start, end, digest), observation) in enumerate(permitted_evidence.items(), start=1):
        evidence_id = f"ev-{index:03d}"
        catalog[evidence_id] = {
            "evidenceRef": {
                "referenceAnalysisId": analysis_id,
                "frameworkStageId": stage_id,
                "startSec": float(start),
                "endSec": float(end),
                "observationSha256": digest,
            },
            "observation": observation,
        }
    return catalog


def _canonical_external_evidence(
    value: Any,
    *,
    grounded_evidence: set[tuple[str, str, str, str]] | None,
    permitted_evidence: dict[tuple[str, str, Decimal, Decimal, str], str],
) -> list[dict[str, Any]] | None:
    if value is None:
        return None
    if not isinstance(value, list) or not value:
        raise ReferenceIntelligenceContractError("externalEvidence must be omitted, null, or a non-empty array")
    if grounded_evidence is None:
        raise ReferenceIntelligenceContractError("externalEvidence requires a grounded research result")
    normalized: list[dict[str, Any]] = []
    for index, item_value in enumerate(value):
        item = _require_dict(item_value, f"externalEvidence[{index}]")
        _reject_unknown_keys(item, ("claim", "sourceTitle", "publisher", "url", "grounding"), f"externalEvidence[{index}]")
        canonical = {
            "claim": _require_text(item.get("claim"), f"externalEvidence[{index}].claim"),
            "sourceTitle": _require_text(item.get("sourceTitle"), f"externalEvidence[{index}].sourceTitle"),
            "publisher": _require_text(item.get("publisher"), f"externalEvidence[{index}].publisher"),
            "url": _require_text(item.get("url"), f"externalEvidence[{index}].url"),
        }
        from urllib.parse import urlparse
        parsed = urlparse(canonical["url"])
        if parsed.scheme != "https" or not parsed.netloc:
            raise ReferenceIntelligenceContractError("externalEvidence.url must be an absolute HTTPS URL")
        identity = (canonical["claim"], canonical["sourceTitle"], canonical["publisher"], canonical["url"])
        if identity not in grounded_evidence:
            raise ReferenceIntelligenceContractError("externalEvidence must be returned by the grounded research call")
        grounding = _require_dict(item.get("grounding"), f"externalEvidence[{index}].grounding")
        _reject_unknown_keys(grounding, ("evidenceRefs", "supportingExcerpt"), f"externalEvidence[{index}].grounding")
        references = grounding.get("evidenceRefs")
        if not isinstance(references, list) or not 1 <= len(references) <= 4:
            raise ReferenceIntelligenceContractError("externalEvidence.grounding.evidenceRefs must contain one to four items")
        canonical_refs: list[dict[str, Any]] = []
        seen_refs: set[tuple[str, str, Decimal, Decimal, str]] = set()
        for ref_index, ref_value in enumerate(references):
            ref = _require_dict(ref_value, f"externalEvidence[{index}].grounding.evidenceRefs[{ref_index}]")
            _reject_unknown_keys(ref, ("referenceAnalysisId", "frameworkStageId", "startSec", "endSec", "observationSha256"), f"externalEvidence[{index}].grounding.evidenceRefs[{ref_index}]")
            analysis_id = _require_uuid(ref.get("referenceAnalysisId"), f"externalEvidence[{index}].grounding.evidenceRefs[{ref_index}].referenceAnalysisId")
            stage_id = _require_text(ref.get("frameworkStageId"), f"externalEvidence[{index}].grounding.evidenceRefs[{ref_index}].frameworkStageId")
            start = _finite_decimal(ref.get("startSec"), f"externalEvidence[{index}].grounding.evidenceRefs[{ref_index}].startSec")
            end = _finite_decimal(ref.get("endSec"), f"externalEvidence[{index}].grounding.evidenceRefs[{ref_index}].endSec")
            digest = _require_text(ref.get("observationSha256"), f"externalEvidence[{index}].grounding.evidenceRefs[{ref_index}].observationSha256")
            key = (analysis_id, stage_id, start, end, digest)
            if start < 0 or end < start or key not in permitted_evidence or key in seen_refs:
                raise ReferenceIntelligenceContractError("externalEvidence grounding must resolve to unique submitted V3 evidence")
            seen_refs.add(key)
            canonical_refs.append({"referenceAnalysisId": analysis_id, "frameworkStageId": stage_id, "startSec": float(start), "endSec": float(end), "observationSha256": digest})
        canonical["grounding"] = {
            "evidenceRefs": canonical_refs,
            "supportingExcerpt": _require_text(grounding.get("supportingExcerpt"), f"externalEvidence[{index}].grounding.supportingExcerpt"),
        }
        normalized.append(canonical)
    return normalized


@_reference_validation_boundary
def build_common_reference_result(
    individual_results: list[dict[str, Any]],
    raw_result: dict[str, Any],
    *,
    grounded_evidence: set[tuple[str, str, str, str]] | None = None,
) -> dict[str, Any]:
    """Validate the closed, evidence-resolvable Common v3 result."""
    results = [_require_dict(item, f"individualResults[{index}]") for index, item in enumerate(individual_results)]
    source_ids, permitted_evidence = _common_input_evidence(results)
    raw = _require_dict(raw_result, "commonResult")
    _reject_unknown_keys(raw, ("schemaVersion", "sourceIds", "insights"), "commonResult")
    if raw.get("schemaVersion") != COMMON_REFERENCE_RESULT_VERSION:
        raise _contract_error("Common result must be reference-common.v3", field="commonResult.schemaVersion", rule="version", value=raw.get("schemaVersion"))
    raw_source_ids = raw.get("sourceIds")
    if raw_source_ids != source_ids:
        raise ReferenceIntelligenceContractError("Common result sourceIds must preserve submitted source order")
    insights_value = raw.get("insights")
    if not isinstance(insights_value, list) or not 3 <= len(insights_value) <= 4:
        raise ReferenceIntelligenceContractError("Common result insights must contain exactly 3 or 4 items")
    insights: list[dict[str, Any]] = []
    fingerprints: set[tuple[str, str]] = set()
    for index, value in enumerate(insights_value):
        insight = _require_dict(value, f"commonResult.insights[{index}]")
        _reject_unknown_keys(insight, ("title", "concept", "abstraction", "creativeRecombination", "transfer", "evidence", "externalEvidence"), f"commonResult.insights[{index}]")
        canonical = {
            "title": _require_text(insight.get("title"), f"commonResult.insights[{index}].title"),
            "concept": _require_text(insight.get("concept"), f"commonResult.insights[{index}].concept"),
            "abstraction": _require_text(insight.get("abstraction"), f"commonResult.insights[{index}].abstraction"),
            "transfer": _require_text(insight.get("transfer"), f"commonResult.insights[{index}].transfer"),
        }
        fingerprint = (canonical["title"], canonical["concept"])
        if fingerprint in fingerprints:
            raise ReferenceIntelligenceContractError("Common insights must be nonduplicate")
        fingerprints.add(fingerprint)
        def canonical_evidence(value: Any, field: str) -> dict[str, Any]:
            item = _require_dict(value, field)
            _reject_unknown_keys(item, ("evidenceRef", "observation"), field)
            ref = _require_dict(item.get("evidenceRef"), f"{field}.evidenceRef")
            _reject_unknown_keys(ref, ("referenceAnalysisId", "frameworkStageId", "startSec", "endSec", "observationSha256"), f"{field}.evidenceRef")
            analysis_id = _require_uuid(ref.get("referenceAnalysisId"), f"{field}.evidenceRef.referenceAnalysisId")
            stage_id = _require_text(ref.get("frameworkStageId"), f"{field}.evidenceRef.frameworkStageId")
            start = _finite_decimal(ref.get("startSec"), f"{field}.evidenceRef.startSec")
            end = _finite_decimal(ref.get("endSec"), f"{field}.evidenceRef.endSec")
            digest = _require_text(ref.get("observationSha256"), f"{field}.evidenceRef.observationSha256")
            observation = _require_text(item.get("observation"), f"{field}.observation")
            key = (analysis_id, stage_id, start, end, digest)
            if not re.fullmatch(r"[0-9a-f]{64}", digest) or start < 0 or end < start or digest != hashlib.sha256(observation.encode("utf-8")).hexdigest() or permitted_evidence.get(key) != observation:
                raise ReferenceIntelligenceContractError("Common evidence must resolve exactly to submitted V3 videoEvidence")
            return {"evidenceRef": {"referenceAnalysisId": analysis_id, "frameworkStageId": stage_id, "startSec": float(start), "endSec": float(end), "observationSha256": digest}, "observation": observation}
        evidence_value = insight.get("evidence")
        if not isinstance(evidence_value, list) or not 2 <= len(evidence_value) <= 8:
            raise ReferenceIntelligenceContractError("Common insight evidence must contain two to eight items")
        evidence = [canonical_evidence(item, f"commonResult.insights[{index}].evidence[{item_index}]") for item_index, item in enumerate(evidence_value)]
        if len({item["evidenceRef"]["referenceAnalysisId"] for item in evidence}) < 2:
            raise ReferenceIntelligenceContractError("Common insight evidence must use at least two analyses")
        canonical["evidence"] = evidence
        recombination = _require_dict(insight.get("creativeRecombination"), f"commonResult.insights[{index}].creativeRecombination")
        _reject_unknown_keys(recombination, ("intent", "elements", "expectedEffect"), "creativeRecombination")
        elements = recombination.get("elements")
        if not isinstance(elements, list) or len(elements) < 2:
            raise ReferenceIntelligenceContractError("creativeRecombination.elements must contain at least two items")
        canonical_elements: list[dict[str, Any]] = []
        element_analysis_ids: set[str] = set()
        for element_index, element_value in enumerate(elements):
            element = _require_dict(element_value, f"creativeRecombination.elements[{element_index}]")
            _reject_unknown_keys(element, ("evidenceRef", "observation", "structuralRole"), f"creativeRecombination.elements[{element_index}]")
            canonical_element = canonical_evidence(
                {"evidenceRef": element.get("evidenceRef"), "observation": element.get("observation")},
                f"creativeRecombination.elements[{element_index}]",
            )
            canonical_element["structuralRole"] = _require_text(element.get("structuralRole"), f"creativeRecombination.elements[{element_index}].structuralRole")
            canonical_elements.append(canonical_element)
            element_analysis_ids.add(canonical_element["evidenceRef"]["referenceAnalysisId"])
        canonical["creativeRecombination"] = {"intent": _require_text(recombination.get("intent"), "creativeRecombination.intent"), "elements": canonical_elements, "expectedEffect": _require_text(recombination.get("expectedEffect"), "creativeRecombination.expectedEffect")}
        if len(canonical["creativeRecombination"]["elements"]) < 2:
            raise ReferenceIntelligenceContractError("creativeRecombination.elements are invalid")
        if len(element_analysis_ids) < 2:
            raise ReferenceIntelligenceContractError("creativeRecombination.elements must use at least two analyses")
        external_evidence = _canonical_external_evidence(insight.get("externalEvidence"), grounded_evidence=grounded_evidence, permitted_evidence=permitted_evidence)
        if external_evidence is not None:
            canonical["externalEvidence"] = external_evidence
        insights.append(canonical)
    return _assert_size({"schemaVersion": COMMON_REFERENCE_RESULT_VERSION, "sourceIds": list(source_ids), "insights": insights}, REFERENCE_RESULT_MAX_BYTES, "CommonReferenceResult")


def _prompt_common_fields(
    *,
    prompt_id: str,
    source_type: str,
    source_id: str,
    phase: str,
    question_number: int,
    status: str,
    prompt_text: str,
) -> dict[str, Any]:
    prompt_id = _require_uuid(prompt_id, "promptId")
    source_id = _require_uuid(source_id, "sourceId")
    source_type = _require_text(source_type, "sourceType")
    phase = _require_text(phase, "phase")
    if phase not in REFERENCE_PROMPT_PHASES:
        raise ReferenceIntelligenceContractError("phase must be PHASE_1 through PHASE_5")
    if not isinstance(question_number, int) or question_number < 1:
        raise ReferenceIntelligenceContractError("questionNumber must be a positive integer")
    return {
        "promptId": prompt_id,
        "sourceType": source_type,
        "sourceId": source_id,
        "phase": phase,
        "questionNumber": question_number,
        "status": _require_text(status, "status"),
        "promptText": _require_text(prompt_text, "promptText"),
    }


def build_prompt_request(
    *,
    prompt_id: str,
    source_type: str,
    source_id: str,
    phase: str,
    question_number: int,
    status: str,
    prompt_text: str,
) -> dict[str, Any]:
    fields = _prompt_common_fields(
        prompt_id=prompt_id, source_type=source_type, source_id=source_id, phase=phase,
        question_number=question_number, status=status, prompt_text=prompt_text,
    )
    result = {"schemaVersion": PROMPT_REQUEST_VERSION, **fields}
    return _assert_size(result, PROMPT_MAX_BYTES, "PromptRequest")


def build_prompt_response(
    *,
    prompt_id: str,
    source_type: str,
    source_id: str,
    phase: str,
    question_number: int,
    status: str,
    prompt_text: str,
    failure: str | None = None,
) -> dict[str, Any]:
    fields = _prompt_common_fields(
        prompt_id=prompt_id, source_type=source_type, source_id=source_id, phase=phase,
        question_number=question_number, status=status, prompt_text=prompt_text,
    )
    result = {
        "promptId": fields.pop("promptId"),
        "schemaVersion": PROMPT_RESPONSE_VERSION,
        **fields,
        "failure": None if failure is None else _require_text(failure, "failure"),
    }
    return _assert_size(result, PROMPT_MAX_BYTES, "PromptResponse")


def generate_reference_prompt_text(reference_payload: dict[str, Any], *, phase: str, question_number: int) -> str:
    payload = _require_dict(reference_payload, "reference payload")
    if payload.get("schemaVersion") == REFERENCE_ANALYSIS_RESULT_VERSION:
        raise ReferenceIntelligenceContractError("REFERENCE_PROMPT_UNSUPPORTED: V3 reference results do not expose an export prompt")
    if payload.get("schemaVersion") not in {INDIVIDUAL_REFERENCE_RESULT_VERSION, COMMON_REFERENCE_RESULT_VERSION}:
        raise ReferenceIntelligenceContractError("prompt input must be a saved reference result")
    if phase not in REFERENCE_PROMPT_PHASES:
        raise ReferenceIntelligenceContractError("phase must be PHASE_1 through PHASE_5")
    phase_label = REFERENCE_PROMPT_PHASE_LABELS[phase]
    if payload.get("schemaVersion") == INDIVIDUAL_REFERENCE_RESULT_VERSION:
        summary = " / ".join(payload.get("summary3Lines") or [])
        evidence = ", ".join(step.get("title", "") for step in payload.get("frameworkSteps") or [])
    else:
        summary = " / ".join(
            line
            for source in payload.get("sourceSummaries") or []
            for line in source.get("summary3Lines") or []
        )
        evidence = ", ".join(pattern.get("semanticRole", "") for pattern in payload.get("patterns") or [])
    checklist = " -> ".join(REFERENCE_PROMPT_PHASE_LABELS[item] for item in REFERENCE_PROMPT_PHASES)
    return (
        f"체크리스트: {checklist}\n"
        f"현재 단계: {phase_label} ({phase})\n"
        f"예상 질문 번호: {question_number}\n"
        f"저장된 레퍼런스 근거: {summary}\n"
        f"동적 프레임워크 근거: {evidence}\n"
        "저장된 structured result만 사용해 다음 질문 하나를 답하세요. 이미지, 파일, 내부 영상 URL을 요청하지 말고 전체 대본이나 촬영가이드를 시작부터 생성하지 마세요."
    )


def validate_cleanup_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    value = _require_dict(receipt, "cleanup receipt")
    expected = {
        "receiptVersion", "sourceId", "workFileId", "cleanupStatus", "idempotencyKey",
        "deadlineAt", "recordedAt", "attempt", "deletedAt", "error",
    }
    if set(value) != expected:
        raise ReferenceIntelligenceContractError("cleanup receipt fields do not match the canonical DTO")
    if value["receiptVersion"] != "reference_cleanup_receipt.v1":
        raise ReferenceIntelligenceContractError("invalid cleanup receipt version")
    _require_uuid(value["sourceId"], "sourceId")
    _require_uuid(value["workFileId"], "workFileId")
    if value["cleanupStatus"] not in {"DELETED", "FAILED_RETRYABLE", "EXPIRED"}:
        raise ReferenceIntelligenceContractError("invalid cleanupStatus")
    if not isinstance(value["idempotencyKey"], str) or not value["idempotencyKey"].strip():
        raise ReferenceIntelligenceContractError("idempotencyKey is required")
    if not isinstance(value["attempt"], int) or value["attempt"] < 1:
        raise ReferenceIntelligenceContractError("attempt must be a positive integer")
    if value["deletedAt"] is not None and not isinstance(value["deletedAt"], str):
        raise ReferenceIntelligenceContractError("deletedAt must be null or timestamp")
    if value["error"] is not None and not isinstance(value["error"], str):
        raise ReferenceIntelligenceContractError("error must be null or string")
    return deepcopy(value)
