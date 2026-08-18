from __future__ import annotations

from decimal import Decimal
from typing import Any


STYLE_CATEGORIES = (
    "camera",
    "composition",
    "editing",
    "caption",
    "bgm",
    "soundEffects",
    "emotion",
)

STYLE_OBSERVATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "startSec": {"type": "number"},
        "endSec": {"type": "number"},
        "sceneIds": {"type": "array", "minItems": 1, "items": {"type": "string"}},
        "choice": {"type": "string"},
        "pattern": {"type": "string"},
        "effect": {"type": "string"},
        "role": {"type": "string"},
        "intensity": {"type": "string", "enum": ["low", "medium", "high"]},
    },
    "required": ["startSec", "endSec", "sceneIds", "choice", "pattern", "effect", "role", "intensity"],
}

STYLE_CATEGORIES_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        category: {"type": "array", "items": STYLE_OBSERVATION_SCHEMA}
        for category in STYLE_CATEGORIES
    },
    "required": list(STYLE_CATEGORIES),
}


REFERENCE_ANALYSIS_PROMPT = """
Analyze the supplied original short-form video as a BUKAE reference.
Return JSON only. Use only concise, observable evidence grounded in the video.
All required narrative text must be nonblank Korean text; do not invent
techniques or infer meaning with keyword lists or regexes.

Use exactly one chronological unified transcript. Do not split captions and
spoken words into competing lanes, do not emit provider/source evidence, do not
duplicate overlap, and do not expose hidden reasoning.

First enumerate every visual scene or shot transition in source order, including
ordinary low-salience scenes. Every scene must have the exact keys
{id,startSec,endSec,subject,action,camera,framing,composition,captionSignals,
audioSignals,visibleContent,narrativeFunction}. Do not omit a scene and do not
invent a boundary that cannot be grounded in the supplied video.

Then group contiguous scenes into a small number of semantic framework stages.
Every scene id must appear in exactly one stage's sceneIds, in source order; a
stage is not created merely because a shot exists. Every transcriptSegmentIds
reference must resolve. Stage name and contentSummary must be grounded Korean
narrative text.

The seven stage style categories are exactly camera, composition, editing,
caption, bgm, soundEffects, and emotion. Each non-empty observation must have
exactly {startSec,endSec,sceneIds,choice,pattern,effect,role,intensity} and must
be grounded in its referenced scenes. Do not use keyword lists or regexes to
infer meaning.

overallStyle must have exactly the six string keys
{summary,visualTone,editingRhythm,captionStrategy,soundStrategy,emotionalArc};
each value must be grounded Korean narrative text. videoSummary.content,
videoSummary.flow, and threeLineSummary must be nonblank Korean text, and
threeLineSummary must contain exactly three lines. exportPrompt is also a
required nonblank string at the root.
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
        + "Scenes must start at 0, end at the authoritative duration, and be contiguous with no gaps or overlaps."
    )


_SCENE_PROPERTIES: dict[str, Any] = {
    "id": {"type": "string"},
    "startSec": {"type": "number"},
    "endSec": {"type": "number"},
    "subject": {"type": "string"},
    "action": {"type": "string"},
    "camera": {"type": "string"},
    "framing": {"type": "string"},
    "composition": {"type": "string"},
    "captionSignals": {"type": "array", "items": {"type": "string"}},
    "audioSignals": {"type": "array", "items": {"type": "string"}},
    "visibleContent": {"type": "string"},
    "narrativeFunction": {"type": "string"},
}

_FRAMEWORK_STAGE_PROPERTIES: dict[str, Any] = {
    "id": {"type": "string"},
    "name": {"type": "string"},
    "startSec": {"type": "number"},
    "endSec": {"type": "number"},
    "role": {"type": "string"},
    "contentSummary": {"type": "string"},
    "sceneIds": {"type": "array", "minItems": 1, "items": {"type": "string"}},
    "transcriptSegmentIds": {"type": "array", "items": {"type": "string"}},
    "style": STYLE_CATEGORIES_SCHEMA,
}


REFERENCE_ANALYSIS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "schemaVersion": {"type": "string", "enum": ["reference_analysis.v2"]},
        "videoSummary": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "content": {"type": "string"},
                "flow": {"type": "string"},
                "threeLineSummary": {
                    "type": "array",
                    "minItems": 3,
                    "maxItems": 3,
                    "items": {"type": "string"},
                },
            },
            "required": ["content", "flow", "threeLineSummary"],
        },
        "transcriptSegments": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string"},
                    "startSec": {"type": "number"},
                    "endSec": {"type": "number"},
                    "text": {"type": "string"},
                },
                "required": ["id", "startSec", "endSec", "text"],
            },
        },
        "scenes": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": _SCENE_PROPERTIES,
                "required": list(_SCENE_PROPERTIES),
            },
        },
        "frameworkStages": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": _FRAMEWORK_STAGE_PROPERTIES,
                "required": list(_FRAMEWORK_STAGE_PROPERTIES),
            },
        },
        "overallStyle": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                key: {"type": "string"}
                for key in ("summary", "visualTone", "editingRhythm", "captionStrategy", "soundStrategy", "emotionalArc")
            },
            "required": ["summary", "visualTone", "editingRhythm", "captionStrategy", "soundStrategy", "emotionalArc"],
        },
        "exportPrompt": {"type": "string"},
    },
    "required": ["schemaVersion", "videoSummary", "transcriptSegments", "scenes", "frameworkStages", "overallStyle", "exportPrompt"],
}
