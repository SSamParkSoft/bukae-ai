def build_source_video_storage_key(job_id: str) -> str:
    return f"sources/{job_id}/source_video.mp4"


def build_artifact_storage_key(job_id: str, filename: str) -> str:
    return f"artifacts/{job_id}/{filename}"


def build_artifact_manifest_storage_key(job_id: str) -> str:
    return build_artifact_storage_key(job_id, "artifact_manifest.json")
