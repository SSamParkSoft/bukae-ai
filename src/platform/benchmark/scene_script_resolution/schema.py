from __future__ import annotations

SCENE_SCRIPT_RESOLUTION_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "version": {"type": "string"},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "scene_number": {"type": "number"},
                    "spoken_transcript": {"type": "string"},
                    "spoken_unit_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "spoken_sentence_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "display_script": {"type": "string"},
                    "display_unit_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "display_sentence_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "reason": {"type": "string"},
                    "confidence": {
                        "type": "string",
                        "enum": ["OBSERVED", "PARTIAL", "UNAVAILABLE"],
                    },
                },
                "required": [
                    "scene_number",
                    "spoken_transcript",
                    "display_script",
                    "reason",
                    "confidence",
                ],
            },
        },
    },
    "required": ["version", "scenes"],
}
