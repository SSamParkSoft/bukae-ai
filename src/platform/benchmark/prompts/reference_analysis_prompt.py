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
""".strip()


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
                    "style": {"type": "object"},
                },
                "required": ["id", "name", "startSec", "endSec", "role", "contentSummary", "transcriptSegmentIds", "style"],
            },
        },
        "overallStyle": {"type": "object"},
        "exportPrompt": {"type": "string"},
    },
    "required": ["schemaVersion", "videoSummary", "transcriptSegments", "frameworkStages", "overallStyle", "exportPrompt"],
}
