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
Return JSON only. Use detailed, observable evidence grounded in the video.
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
Each stage has exactly {id,name,startSec,endSec,role,contentSummary,sceneIds,
transcriptSegmentIds,integratedInterpretation,videoEvidence}.
Every scene id must appear in exactly one stage's sceneIds, in source order; a
stage is not created merely because a shot exists. Every transcriptSegmentIds
reference must resolve. Stage name and contentSummary must be grounded Korean
narrative text.

Each framework stage must include integratedInterpretation as a concrete Korean
narrative of 3 to 5 complete sentences. Explain what the stage visibly does,
how its scene choices and repeated interactions work together, what production
intent can reasonably be inferred, and what emotion or audience response those
choices are designed to create. Ground every inference in the linked scenes and
transcript. Do not merely repeat the stage name or contentSummary.

Each stage must also include non-empty videoEvidence. Every evidence item has
exactly {startSec,endSec,observation}; keep its range inside the enclosing stage.
Each observation must be one natural paragraph of 2 to 4 complete Korean sentences.
Connect these three parts in order without labels or bullet points: (1) a directly
observable fact, (2) the specific action, reaction, or repeated structure, and
(3) why that evidence supports the stage's integratedInterpretation. Do not stop
at a generic scene summary or merely repeat the stage name or contentSummary.

Bad observation: "차량 안에서 서로 칭찬한다."
Good observation: "차량 안에서 한 인물이 상대의 장점을 구체적으로 언급하면 상대가 웃거나 맞장구치고, 이어서 다음 인물에게도 같은 방식의 칭찬이 반복된다. 이처럼 칭찬과 긍정적인 반응이 인물마다 순차적으로 이어지는 대화 구조는 각자의 성격과 관계성을 자연스럽게 드러낸다. 동시에 서로를 편안하게 인정하는 분위기를 형성해, 장면 전체가 밝고 친밀하게 느껴지도록 만든다."

Server-owned linkage identifiers are added after generation. Do not emit
style, overallStyle, exportPrompt, keyword-derived meaning, or hidden reasoning.
videoSummary.content, videoSummary.flow, and threeLineSummary must be nonblank
Korean text, and threeLineSummary must contain exactly three lines.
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
    "integratedInterpretation": {"type": "string"},
    "videoEvidence": {"type": "array", "minItems": 1, "items": {"type": "object", "additionalProperties": False, "properties": {"startSec": {"type": "number"}, "endSec": {"type": "number"}, "observation": {"type": "string"}}, "required": ["startSec", "endSec", "observation"]}},
}


REFERENCE_ANALYSIS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "schemaVersion": {"type": "string", "enum": ["reference_analysis.v3"]},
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
    },
    "required": ["schemaVersion", "videoSummary", "transcriptSegments", "scenes", "frameworkStages"],
}
