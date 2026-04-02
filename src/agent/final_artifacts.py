from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any

from src.utils.artifact_manifest import build_generation_artifact_manifest
from src.utils.storage_paths import build_artifact_manifest_storage_key, build_artifact_storage_key


def publish_generation_artifacts(
    *,
    job_id: str,
    filming_guide_json: dict[str, Any],
    script_markdown: str,
    temp_dir: str,
    upload_file: Callable[[str, str], str],
) -> dict[str, Any]:
    os.makedirs(temp_dir, exist_ok=True)
    guide_path = os.path.join(temp_dir, f"{job_id}_guide.json")
    script_path = os.path.join(temp_dir, f"{job_id}_script.md")
    manifest_path = os.path.join(temp_dir, f"{job_id}_artifact_manifest.json")

    with open(guide_path, "w", encoding="utf-8") as guide_file:
        json.dump(filming_guide_json, guide_file, ensure_ascii=False, indent=2)

    with open(script_path, "w", encoding="utf-8") as script_file:
        script_file.write(script_markdown)

    guide_storage_key = build_artifact_storage_key(job_id, "guide.json")
    script_storage_key = build_artifact_storage_key(job_id, "script.md")
    manifest_storage_key = build_artifact_manifest_storage_key(job_id)

    guide_url = upload_file(guide_path, guide_storage_key)
    script_url = upload_file(script_path, script_storage_key)

    artifact_manifest = build_generation_artifact_manifest(
        job_id=job_id,
        guide_content=filming_guide_json,
        guide_storage_path=guide_storage_key,
        guide_url=guide_url,
        script_markdown=script_markdown,
        script_storage_path=script_storage_key,
        script_url=script_url,
    )

    with open(manifest_path, "w", encoding="utf-8") as manifest_file:
        json.dump(artifact_manifest, manifest_file, ensure_ascii=False, indent=2)

    manifest_url = upload_file(manifest_path, manifest_storage_key)
    return {
        "guide_path": guide_path,
        "guide_url": guide_url,
        "script_path": script_path,
        "script_url": script_url,
        "manifest_path": manifest_path,
        "manifest_url": manifest_url,
        "artifact_manifest": artifact_manifest,
        "evaluation_trace": dict(artifact_manifest.get("evaluation_trace") or {}),
        "guide_storage_key": guide_storage_key,
        "script_storage_key": script_storage_key,
        "manifest_storage_key": manifest_storage_key,
    }
