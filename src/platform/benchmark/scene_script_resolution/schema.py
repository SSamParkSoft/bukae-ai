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
                    "display_script": {"type": "string"},
                    "display_script_source": {
                        "type": "string",
                        "enum": ["narration", "subtitle", "mixed", "none"],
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
                    "display_script_source",
                    "reason",
                    "confidence",
                ],
            },
        },
    },
    "required": ["version", "scenes"],
}
