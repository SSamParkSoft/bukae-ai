from __future__ import annotations

from typing import Any

from src.platform.reference_intelligence.contracts import (
    REFERENCE_ANALYSIS_FRAMEWORK_STAGE_FIELDS,
    REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS,
    REFERENCE_ANALYSIS_ROOT_FIELDS,
    REFERENCE_ANALYSIS_STYLE_DIMENSIONS,
    REFERENCE_ANALYSIS_STYLE_INTENSITIES,
    REFERENCE_ANALYSIS_STYLE_OBSERVATION_FIELDS,
    REFERENCE_ANALYSIS_TRANSCRIPT_FIELDS,
    REFERENCE_ANALYSIS_VIDEO_SUMMARY_FIELDS,
)


REFERENCE_ANALYSIS_PROMPT = """
Analyze the supplied original short-form video as a BUKAE reference.
Return JSON only. Use only observations grounded in the video.

Produce one chronological unified transcript. Do not distinguish captions from
spoken words, do not emit provider/source evidence, and do not duplicate overlap.
Create semantic framework stages in source order. Preserve exact timestamps and
make every stage reference existing transcript segment ids. Return every required
field; never omit it or use null. All required text must be nonblank Korean text.

Use schemaVersion reference_analysis.v1. videoSummary.content and
videoSummary.flow must be nonblank; threeLineSummary must contain exactly three
nonblank Korean lines. Transcript and framework IDs are nonblank and unique;
times are finite and source ordered. Each framework stage has a nonblank name,
role, and contentSummary, and transcriptSegmentIds is an array (it may be empty)
whose values refer to transcript ids.

Every framework stage contains all style arrays: camera, composition, editing,
caption, bgm, soundEffects, and emotion. Style observations use
{startSec,endSec,description,role,intensity}; intensity is low, medium, or high.
camera must be a non-empty array grounded in visible framing, camera position,
movement, or deliberate visual stability. Other style arrays may be empty when
the video has no grounded observation; do not invent techniques.

overallStyle must contain nonblank summary, visualTone, editingRhythm,
captionStrategy, soundStrategy, and emotionalArc. exportPrompt must be nonblank.
""".strip()


REFERENCE_ANALYSIS_REPAIR_PROMPTS = {
    "summary": "Correct the complete JSON response: provide every required nonblank video summary text, exactly three nonblank summary lines, the exact schema version, and a nonblank exportPrompt.",
    "transcript": "Correct the complete JSON response: provide a typed chronological transcript with nonblank unique ids and finite ordered timestamps. Do not omit required transcript fields or use null.",
    "framework": "Correct the complete JSON response: provide a non-empty typed frameworkStages array with nonblank unique stage fields, finite source-ordered times, and transcriptSegmentIds arrays that only reference transcript ids.",
    "style": "Correct the complete JSON response: every framework stage must provide all typed style arrays. camera is a non-empty array of grounded camera/framing/movement/stability observations; do not omit style fields, use null, or invent evidence.",
    "overall_style": "Correct the complete JSON response: overallStyle must provide nonblank summary, visualTone, editingRhythm, captionStrategy, soundStrategy, and emotionalArc grounded in the supplied video. Do not omit a key or use null.",
    "result_size": "Correct the complete JSON response: keep the required structured result concise enough to fit the response contract while preserving grounded observations and required fields.",
}

_REFERENCE_ANALYSIS_KOREAN_REPAIR_PROMPTS = {
    "SUMMARY": "Correct the complete JSON response: provide Korean narrative text containing at least one Hangul syllable for videoSummary.content, videoSummary.flow, and every threeLineSummary line. Do not echo rejected text.",
    "FRAMEWORK": "Correct the complete JSON response: provide Korean narrative text containing at least one Hangul syllable for every framework stage name and contentSummary. Do not echo rejected text.",
    "OVERALL_STYLE": "Correct the complete JSON response: provide Korean narrative text containing at least one Hangul syllable for every overallStyle field. Do not echo rejected text.",
}


def build_reference_analysis_korean_repair_instruction(group: str) -> str:
    """Return the fixed safe Korean narrative repair instruction for one field family."""
    try:
        return _REFERENCE_ANALYSIS_KOREAN_REPAIR_PROMPTS[group]
    except KeyError as exc:
        raise ValueError("unsupported Korean narrative repair group") from exc


REFERENCE_ANALYSIS_STYLE_CAMERA_RETRY_PROMPT = REFERENCE_ANALYSIS_REPAIR_PROMPTS["style"]


_STYLE_OBSERVATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "startSec": {"type": "number"},
        "endSec": {"type": "number"},
        "description": {"type": "string"},
        "role": {"type": "string"},
        "intensity": {"type": "string", "enum": list(REFERENCE_ANALYSIS_STYLE_INTENSITIES)},
    },
    "required": list(REFERENCE_ANALYSIS_STYLE_OBSERVATION_FIELDS),
}

def _style_array_schema(*, min_items: int | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "array", "items": _STYLE_OBSERVATION_SCHEMA}
    if min_items is not None:
        schema["minItems"] = min_items
    return schema


REFERENCE_ANALYSIS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "schemaVersion": {"type": "string", "enum": ["reference_analysis.v1"]},
        "videoSummary": {
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "flow": {"type": "string"},
                "threeLineSummary": {"type": "array", "minItems": 3, "maxItems": 3, "items": {"type": "string"}},
            },
            "required": list(REFERENCE_ANALYSIS_VIDEO_SUMMARY_FIELDS),
        },
        "transcriptSegments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "startSec": {"type": "number"},
                    "endSec": {"type": "number"},
                    "text": {"type": "string"},
                },
                "required": list(REFERENCE_ANALYSIS_TRANSCRIPT_FIELDS),
            },
        },
        "frameworkStages": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "startSec": {"type": "number"},
                    "endSec": {"type": "number"},
                    "role": {"type": "string"},
                    "contentSummary": {"type": "string"},
                    "transcriptSegmentIds": {"type": "array", "items": {"type": "string"}},
                    "style": {
                        "type": "object",
                        "properties": {
                            key: _style_array_schema(min_items=1 if key == "camera" else None)
                            for key in REFERENCE_ANALYSIS_STYLE_DIMENSIONS
                        },
                        "required": list(REFERENCE_ANALYSIS_STYLE_DIMENSIONS),
                    },
                },
                "required": list(REFERENCE_ANALYSIS_FRAMEWORK_STAGE_FIELDS),
            },
        },
        "overallStyle": {
            "type": "object",
            "properties": {key: {"type": "string"} for key in REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS},
            "required": list(REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS),
        },
        "exportPrompt": {"type": "string"},
    },
    "required": list(REFERENCE_ANALYSIS_ROOT_FIELDS),
}
