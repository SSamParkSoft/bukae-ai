from __future__ import annotations

from typing import Any


REFERENCE_ANALYSIS_PROMPT = """
Analyze the supplied original short-form video as a BUKAE reference.
Return JSON only. Use only observations grounded in the video.

Produce one chronological unified transcript. Do not distinguish captions from
spoken words, do not emit provider/source evidence, and do not duplicate overlap.
Create semantic framework stages in source order. Preserve exact timestamps and
make every stage reference existing transcript segment ids.

videoSummary.threeLineSummary must contain exactly three nonblank Korean lines.
Style observations must use {startSec,endSec,description,role,intensity}, with
intensity one of low, medium, high. IDs are nonblank unique strings.
Every framework stage must include style.camera as a non-empty array. Each
camera observation must be grounded in visible framing, camera position, camera
movement, or deliberate visual stability in the supplied video. Do not omit it,
return null, or invent an unobserved camera technique.
""".strip()


REFERENCE_ANALYSIS_STYLE_CAMERA_RETRY_PROMPT = """
Correct the complete JSON response. Every framework stage must provide
style.camera as a non-empty array of grounded camera/framing/movement/stability
observations using the required observation fields. Do not omit style.camera or
use null or an empty array. Keep every observation grounded in the supplied video.
""".strip()


_STYLE_OBSERVATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "startSec": {"type": "number"},
        "endSec": {"type": "number"},
        "description": {"type": "string"},
        "role": {"type": "string"},
        "intensity": {"type": "string", "enum": ["low", "medium", "high"]},
    },
    "required": ["startSec", "endSec", "description", "role", "intensity"],
}


_STYLE_KEYS = ("camera", "composition", "editing", "caption", "bgm", "soundEffects", "emotion")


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
            "required": ["content", "flow", "threeLineSummary"],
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
                "required": ["id", "startSec", "endSec", "text"],
            },
        },
        "frameworkStages": {
            "type": "array",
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
                            for key in _STYLE_KEYS
                        },
                        "required": list(_STYLE_KEYS),
                    },
                },
                "required": ["id", "name", "startSec", "endSec", "role", "contentSummary", "transcriptSegmentIds", "style"],
            },
        },
        "overallStyle": {"type": "object"},
        "exportPrompt": {"type": "string"},
    },
    "required": ["schemaVersion", "videoSummary", "transcriptSegments", "frameworkStages", "overallStyle", "exportPrompt"],
}
