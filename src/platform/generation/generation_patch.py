from __future__ import annotations

from copy import deepcopy
from typing import Any

from src.platform.generation.generation_artifacts import build_script_markdown


SCENE_PATCH_FIELDS = {
    "subject",
    "shot_type",
    "camera_action",
    "narration",
    "subtitle_text",
    "director_note",
    "must_show",
    "must_say",
    "proof_requirement",
    "forbidden_moves",
    "scene_emphasis",
    "retention_trigger",
    "emotion_target",
}

GUIDE_PATCH_FIELDS = {
    "hook_strategy",
    "viral_point",
    "benchmark_rationale",
}


def apply_generation_patches(
    *,
    filming_guide: dict[str, Any],
    script_markdown: str,
    patch_response: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    updated_guide = deepcopy(filming_guide)
    scene_patches = _patch_list(patch_response.get("scene_patches") or patch_response.get("script_patches"))
    guide_patches = _patch_list(patch_response.get("filming_guide_patches") or patch_response.get("guide_patches"))
    _apply_scene_patches(updated_guide, scene_patches)
    _apply_guide_patches(updated_guide, guide_patches)
    updated_script = build_script_markdown(updated_guide) if scene_patches else str(script_markdown or "")
    return updated_guide, updated_script


def _apply_scene_patches(filming_guide: dict[str, Any], patches: list[dict[str, Any]]) -> None:
    scenes = list(filming_guide.get("scenes") or [])
    for patch in patches:
        scene = _find_scene(scenes, patch)
        if scene is None:
            continue
        updates = dict(patch.get("updates") or {})
        if not updates:
            updates = {
                key: patch.get(key)
                for key in SCENE_PATCH_FIELDS
                if key in patch
            }
        for field, value in updates.items():
            field_name = str(field)
            if field_name not in SCENE_PATCH_FIELDS or value is None:
                continue
            scene[field_name] = value


def _apply_guide_patches(filming_guide: dict[str, Any], patches: list[dict[str, Any]]) -> None:
    for patch in patches:
        path = str(patch.get("path") or patch.get("target") or "").strip()
        value = patch.get("value", patch.get("new_value"))
        if not path or value is None:
            continue
        if path in GUIDE_PATCH_FIELDS:
            filming_guide[path] = value
            continue
        if path.startswith("delivery_strategy."):
            _set_nested(filming_guide.setdefault("delivery_strategy", {}), path.split(".", 1)[1], value)
            continue
        if path.startswith("camera_guide."):
            _set_nested(filming_guide.setdefault("camera_guide", {}), path.split(".", 1)[1], value)
            continue
        if path.startswith("layout_guide."):
            _set_nested(filming_guide.setdefault("layout_guide", {}), path.split(".", 1)[1], value)
            continue
        if path.startswith("differentiation."):
            _set_nested(filming_guide.setdefault("differentiation", {}), path.split(".", 1)[1], value)


def _find_scene(scenes: list[Any], patch: dict[str, Any]) -> dict[str, Any] | None:
    scene_number = patch.get("scene_number")
    if scene_number is None:
        scene_number = patch.get("row_index")
    beat_id = str(patch.get("beat_id") or "").strip()
    scene_role = str(patch.get("scene_role") or "").strip()
    try:
        desired_number = int(scene_number) if scene_number is not None else None
    except (TypeError, ValueError):
        desired_number = None
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        if desired_number is not None and int(scene.get("scene_number", 0) or 0) == desired_number:
            return scene
        if beat_id and str(scene.get("beat_id") or "").strip() == beat_id:
            return scene
    if scene_role:
        for scene in scenes:
            if isinstance(scene, dict) and str(scene.get("scene_role") or "").strip() == scene_role:
                return scene
    return None


def _patch_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, dict)]


def _set_nested(root: dict[str, Any], path: str, value: Any) -> None:
    current = root
    parts = [part for part in str(path).split(".") if part]
    if not parts:
        return
    for part in parts[:-1]:
        next_value = current.setdefault(part, {})
        if not isinstance(next_value, dict):
            next_value = {}
            current[part] = next_value
        current = next_value
    current[parts[-1]] = value


__all__ = ["apply_generation_patches"]
