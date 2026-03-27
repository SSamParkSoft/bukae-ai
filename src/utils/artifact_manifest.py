from __future__ import annotations

import hashlib
import json
import mimetypes
from datetime import datetime, timezone
from typing import Any


ARTIFACT_MANIFEST_VERSION = "2026.03.v1"
DEFAULT_ARTIFACT_VERSION = "v1"


def build_text_artifact_manifest_entry(
    *,
    artifact_name: str,
    storage_path: str,
    public_url: str,
    content: str,
    artifact_version: str = DEFAULT_ARTIFACT_VERSION,
    content_type: str | None = None,
    preview_limit: int = 400,
) -> dict[str, Any]:
    serialized_content = str(content)
    resolved_content_type = content_type or _guess_content_type(storage_path)
    content_checksum = hashlib.sha256(serialized_content.encode("utf-8")).hexdigest()
    content_size_bytes = len(serialized_content.encode("utf-8"))
    content_preview = _build_content_preview(serialized_content, preview_limit=preview_limit)
    return {
        "artifact_name": artifact_name,
        "artifact_version": artifact_version,
        "storage_path": storage_path,
        "public_url": public_url,
        "content_type": resolved_content_type,
        "content_checksum": content_checksum,
        "content_size_bytes": content_size_bytes,
        "content_preview": content_preview,
    }


def build_generation_artifact_manifest(
    *,
    job_id: str,
    guide_content: dict[str, Any],
    guide_storage_path: str,
    guide_url: str,
    script_markdown: str,
    script_storage_path: str,
    script_url: str,
    artifact_version: str = DEFAULT_ARTIFACT_VERSION,
) -> dict[str, Any]:
    guide_serialized = json.dumps(guide_content, ensure_ascii=False, indent=2, sort_keys=True)
    script_serialized = str(script_markdown)
    artifacts = [
        build_text_artifact_manifest_entry(
            artifact_name="guide",
            storage_path=guide_storage_path,
            public_url=guide_url,
            content=guide_serialized,
            artifact_version=artifact_version,
            content_type="application/json",
        ),
        build_text_artifact_manifest_entry(
            artifact_name="script",
            storage_path=script_storage_path,
            public_url=script_url,
            content=script_serialized,
            artifact_version=artifact_version,
            content_type="text/markdown",
        ),
    ]
    return {
        "manifest_version": ARTIFACT_MANIFEST_VERSION,
        "artifact_group": "generation",
        "job_id": job_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "artifacts": artifacts,
        "summary": {
            "artifact_count": len(artifacts),
            "artifact_versions": sorted({entry["artifact_version"] for entry in artifacts}),
            "total_size_bytes": sum(int(entry["content_size_bytes"]) for entry in artifacts),
        },
    }


def _guess_content_type(storage_path: str) -> str:
    guessed_content_type, _ = mimetypes.guess_type(storage_path)
    if guessed_content_type:
        return guessed_content_type
    if storage_path.endswith(".md"):
        return "text/markdown"
    if storage_path.endswith(".json"):
        return "application/json"
    return "application/octet-stream"


def _build_content_preview(content: str, *, preview_limit: int = 400) -> str:
    normalized = " ".join(str(content).strip().split())
    if preview_limit <= 0:
        return ""
    return normalized[:preview_limit]
