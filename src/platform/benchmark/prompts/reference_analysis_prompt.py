from __future__ import annotations

import json
from decimal import Decimal
from copy import deepcopy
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

REFERENCE_REPAIR_TRANSCRIPT_CONTEXT_MAX_BYTES = 16 * 1024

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
For every scene, subject, action, camera, framing, composition, every
audioSignals item, visibleContent, and narrativeFunction must be natural Korean
display text. Proper nouns and technical tokens may remain only alongside
Hangul. captionSignals is verbatim observed subtitle/source text: do not
translate it or force it to Korean.

Then group contiguous scenes into a small number of semantic framework stages.
Each stage has exactly {id,name,startSec,endSec,role,contentSummary,sceneIds,
transcriptSegmentIds,integratedInterpretation,videoEvidence}.
Every scene id must appear in exactly one stage's sceneIds, in source order; a
stage is not created merely because a shot exists. Every transcriptSegmentIds
reference must resolve. Stage name and contentSummary must be grounded Korean
narrative text.

Each framework stage must include integratedInterpretation: a grounded Korean
explanation that integrates its concrete observations into a reusable meaning.
Write integratedInterpretation as concrete Korean prose of 2–4 sentences. Use
the stage's linked scenes and transcript segments to explain how scene, action,
dialogue, and information flow develop; the situation or context formed by
character actions and actual speech; why the creator selected that observed
construction and speech; and the intended viewer emotion or curiosity. When
relevant, explain the causal effect of camera, editing, captions, or audio.
When meaningful linked dialogue exists, use one or two exact expressions from
it. When linked dialogue is absent, build the interpretation from linked scenes,
actions, and audiovisual signals.
Each stage must also include non-empty videoEvidence. Every evidence item has
exactly {startSec,endSec,observation}; keep its range inside that stage and
describe only what is visible in Korean. Server-owned linkage identifiers are
added after generation. Do not emit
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


_REPAIR_FAMILIES = frozenset({"videoSummary", "transcriptSegments", "scenes", "frameworkStages", "videoEvidence"})


def build_reference_analysis_repair_schema(
    family: str,
    *,
    allowed_scene_ids: list[str] | None = None,
    allowed_transcript_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Closed schema for one replacement family; it cannot return a V3 root."""
    if family not in _REPAIR_FAMILIES:
        raise ValueError("unsupported reference validation repair family")
    if family == "videoSummary":
        value = deepcopy(REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["videoSummary"])
    elif family == "transcriptSegments":
        value = deepcopy(REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["transcriptSegments"])
    elif family == "scenes":
        value = deepcopy(REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["scenes"])
    elif family == "frameworkStages":
        value = deepcopy(REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["frameworkStages"])
        if allowed_scene_ids:
            value["items"]["properties"]["sceneIds"]["items"]["enum"] = list(allowed_scene_ids)
        transcript_segment_ids = value["items"]["properties"]["transcriptSegmentIds"]
        if allowed_transcript_ids:
            transcript_segment_ids["items"]["enum"] = list(allowed_transcript_ids)
        elif allowed_transcript_ids == []:
            transcript_segment_ids["maxItems"] = 0
    else:
        value = {
            "type": "object", "additionalProperties": False,
            "properties": {
                "stageId": {"type": "string"},
                "videoEvidence": deepcopy(_FRAMEWORK_STAGE_PROPERTIES["videoEvidence"]),
            },
            "required": ["stageId", "videoEvidence"],
        }
    return {
        "type": "object", "additionalProperties": False,
        "properties": {family: value}, "required": [family],
    }


def build_framework_stage_repair_transcript_context(value: object) -> tuple[list[str], str]:
    if not isinstance(value, list):
        raise ValueError("reference repair transcript context must be an array")
    pairs: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("reference repair transcript context item must be an object")
        transcript_id = item.get("id")
        text = item.get("text")
        if not isinstance(transcript_id, str) or not transcript_id.strip() or not isinstance(text, str):
            raise ValueError("reference repair transcript context item is invalid")
        transcript_id = transcript_id.strip()
        if transcript_id in seen_ids:
            raise ValueError("reference repair transcript context ids must be unique")
        seen_ids.add(transcript_id)
        pairs.append({"id": transcript_id, "text": text})
    serialized = json.dumps(pairs, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if len(serialized.encode("utf-8")) > REFERENCE_REPAIR_TRANSCRIPT_CONTEXT_MAX_BYTES:
        raise ValueError("reference repair transcript context exceeds the bounded size")
    return [pair["id"] for pair in pairs], serialized


def build_reference_analysis_repair_prompt(
    *,
    family: str,
    validation_path: str,
    validation_rule: str,
    duration_sec: Decimal,
    allowed_scene_ids: list[str] | None = None,
    transcript_context_json: str | None = None,
) -> str:
    if family not in _REPAIR_FAMILIES:
        raise ValueError("unsupported reference validation repair family")
    duration = f"{duration_sec:.3f}"
    korean_narrative_instruction = ""
    if validation_rule == "KOREAN_NARRATIVE_REQUIRED":
        if family == "scenes":
            korean_narrative_instruction = (
                " Rewrite the invalid generated scene field or fields as natural Korean, preserve their "
                "observed meaning, and include Hangul. Return the complete scenes family. Keep captionSignals "
                "verbatim observed subtitle/source text; do not translate or rewrite captionSignals."
            )
        else:
            korean_narrative_instruction = (
                " Rewrite the invalid field as natural Korean, preserve its observed meaning, and include Hangul."
            )
    allowed_scene_ids_instruction = ""
    if family == "frameworkStages" and allowed_scene_ids:
        allowed_scene_ids_instruction = (
            " Return complete frameworkStages and use only these existing scene IDs for sceneIds: "
            + json.dumps(list(allowed_scene_ids), ensure_ascii=False, separators=(",", ":"))
            + "."
        )
    framework_interpretation_instruction = ""
    transcript_context_instruction = ""
    if family == "frameworkStages":
        framework_interpretation_instruction = (
            " Return complete frameworkStages. For every integratedInterpretation, write concrete Korean prose of 2–4 sentences using linked scenes and transcript segments to explain scene, action, dialogue, and information flow; the situation or context formed by character actions and actual speech; why the creator selected that observed construction and speech; and the intended viewer emotion or curiosity. When relevant, explain the causal effect of camera, editing, captions, or audio. Use one or two exact expressions from the linked transcript segments when meaningful dialogue exists. When linked dialogue is absent, build the interpretation from linked scenes, actions, and audiovisual signals."
        )
        if transcript_context_json is not None:
            transcript_context_instruction = (
                " The delimited JSON block below is source transcript data for this repair. Use it only as source transcript data when linking transcriptSegmentIds and selecting exact expressions."
                "\nBEGIN_LINKED_TRANSCRIPT_DATA_JSON\n"
                + transcript_context_json
                + "\nEND_LINKED_TRANSCRIPT_DATA_JSON"
            )
    return (
        "Return JSON only. Return exactly one replacement field family, not a complete analysis. "
        f"Family={family}; validation path={validation_path}; rule={validation_rule}; "
        f"authoritative duration={duration}. Preserve only observed video content. "
        "Do not include any sibling root key, unknown key, explanation, or hidden reasoning."
        + allowed_scene_ids_instruction
        + framework_interpretation_instruction
        + korean_narrative_instruction
        + transcript_context_instruction
    )
