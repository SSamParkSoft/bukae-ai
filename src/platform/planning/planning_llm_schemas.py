from __future__ import annotations

from typing import Any


def planning_evidence_item_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "evidence_id": {"type": "string"},
            "source": {"type": "string"},
            "insight": {"type": "string"},
            "usage_rule": {"type": "string"},
        },
        "required": ["evidence_id", "source", "insight", "usage_rule"],
    }


def planning_storyboard_beat_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "beat_id": {"type": "string"},
            "beat_goal": {"type": "string"},
            "visual_intent": {"type": "string"},
            "spoken_intent": {"type": "string"},
            "subtitle_intent": {"type": "string"},
            "proof_insertion": {"type": "string"},
            "transition_rule": {"type": "string"},
            "reference_dimensions": {"type": "array", "items": {"type": "string"}},
            "must_show": {"type": "array", "items": {"type": "string"}},
            "must_say": {"type": "array", "items": {"type": "string"}},
            "emotion_target": {"type": "string"},
            "retention_trigger": {"type": "string"},
            "proof_requirement": {"type": "string"},
            "forbidden_moves": {"type": "array", "items": {"type": "string"}},
            "line_budget_chars": {"type": "integer"},
            "subtitle_budget_chars": {"type": "integer"},
        },
        "required": [
            "beat_id",
            "beat_goal",
            "visual_intent",
            "spoken_intent",
            "subtitle_intent",
            "transition_rule",
            "reference_dimensions",
            "must_show",
            "must_say",
            "forbidden_moves",
        ],
    }


def filming_execution_contract_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "beat_id": {"type": "string"},
            "must_show": {"type": "array", "items": {"type": "string"}},
            "must_say": {"type": "array", "items": {"type": "string"}},
            "emotion_target": {"type": "string"},
            "retention_trigger": {"type": "string"},
            "proof_requirement": {"type": "string"},
            "forbidden_moves": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["beat_id", "must_show", "must_say", "forbidden_moves"],
    }


def script_execution_contract_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "beat_id": {"type": "string"},
            "must_say": {"type": "array", "items": {"type": "string"}},
            "line_budget_chars": {"type": "integer"},
            "subtitle_budget_chars": {"type": "integer"},
            "forbidden_moves": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["beat_id", "must_say", "forbidden_moves"],
    }


def filming_guide_blueprint_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "camera_energy": {"type": "string"},
            "subtitle_system": {"type": "string"},
            "face_exposure": {"type": "string"},
            "must_capture_shots": {"type": "array", "items": {"type": "string"}},
            "editing_rules": {"type": "array", "items": {"type": "string"}},
            "proof_focus": {"type": "string"},
            "reference_dimensions": {"type": "array", "items": {"type": "string"}},
            "execution_contract": {
                "type": "array",
                "items": filming_execution_contract_schema(),
            },
        },
        "required": [
            "camera_energy",
            "subtitle_system",
            "face_exposure",
            "must_capture_shots",
            "editing_rules",
        ],
    }


def script_blueprint_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "hook_line_candidates": {"type": "array", "items": {"type": "string"}},
            "beat_script_outline": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "beat_id": {"type": "string"},
                        "spoken_intent": {"type": "string"},
                        "subtitle_intent": {"type": "string"},
                    },
                    "required": ["beat_id", "spoken_intent", "subtitle_intent"],
                },
            },
            "cta_variants": {"type": "array", "items": {"type": "string"}},
            "banned_phrases": {"type": "array", "items": {"type": "string"}},
            "execution_contract": {
                "type": "array",
                "items": script_execution_contract_schema(),
            },
        },
        "required": ["hook_line_candidates", "beat_script_outline", "cta_variants"],
    }


def clarifying_question_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "question_id": {"type": "string"},
            "slot_key": {"type": "string"},
            "title": {"type": "string"},
            "question": {"type": "string"},
            "reference_insight": {"type": "string"},
            "reason_why_asked": {"type": "string"},
            "question_type": {"type": "string"},
            "options": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "option_id": {"type": "string"},
                        "label": {"type": "string"},
                        "value": {"type": "string"},
                    },
                    "required": ["option_id", "label", "value"],
                },
            },
            "allow_custom": {"type": "boolean"},
            "custom_placeholder": {"type": "string"},
            "required": {"type": "boolean"},
            "priority": {"type": "integer"},
        },
        "required": [
            "question_id",
            "slot_key",
            "title",
            "question",
            "reference_insight",
            "reason_why_asked",
            "question_type",
            "options",
            "allow_custom",
            "required",
            "priority",
        ],
    }
