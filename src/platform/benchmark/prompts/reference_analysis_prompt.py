from __future__ import annotations

from decimal import Decimal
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


def build_reference_analysis_prompt(*, duration_sec: Decimal) -> str:
    if not isinstance(duration_sec, Decimal) or not duration_sec.is_finite() or duration_sec.as_tuple().exponent != -3:
        raise ValueError("durationSec must be a finite scale-three Decimal")
    if duration_sec <= 0 or duration_sec > Decimal("180.000"):
        raise ValueError("durationSec must be in (0, 180.000]")
    duration = f"{duration_sec:.3f}"
    return (
        REFERENCE_ANALYSIS_PROMPT
        + "\n\n"
        + f"Authoritative actual video duration: {duration} seconds.\n"
        + f"Every timestamp must satisfy 0 <= startSec < endSec <= {duration}.\n"
        + "Use seconds only, ground every interval in the supplied video, and do not invent or repair timestamps."
    )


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
